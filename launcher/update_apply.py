"""update_apply.py - remplace les fichiers du lanceur ami par la nouvelle version, puis le relance.

Lance par le lanceur (engine/updater.py) APRES avoir copie ce script hors du dossier du lanceur, avec un seul
argument : le chemin d'un fichier plan.json (chemins avec espaces sans souci) :
  {"pid": lanceur a attendre, "install": dossier du lanceur, "new": dossier de la nouvelle version (extraite),
   "expected_id": empreinte attendue apres copie, "from_id", "from_version", "to_version",
   "relaunch": ["cmd", ...] commande de relance, "start_timeout": s, "update_pack": chemin de update_pack.py}
Etapes (toutes ecrites dans <install>/config/mise_a_jour.txt) :
  1. attendre la fermeture du lanceur (30 s au plus ; sinon rien n'est touche) ;
  2. copie de la version actuelle dans <install>/ancienne_version (une seule copie : la precedente est remplacee) ;
  3. copie de la nouvelle version (config/ garde tel quel : pseudo, adresse, code, reglages) ; fichiers disparus retires ;
  4. verification de l'empreinte ; sinon retour a l'ancienne version ;
  5. relance ; si la nouvelle version n'ecrit pas config/maj_ok.json a temps : arret, retour a l'ancienne, relance.
Resultat dans <install>/config/mise_a_jour.json (affiche dans « Details techniques »).
INTOUCHABLES (double securite, en plus des exclusions de update_pack.files) : config/, python/, sc2dsu/,
unins*.exe, unins*.dat, lancer_netwiimote.bat a la racine : jamais copies, ecrases ni supprimes, ni a la mise a jour
ni au retour arriere (installation par le setup : son Python embarque et son desinstalleur restent en place)."""
import fnmatch
import ctypes
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time

NO_WINDOW = 0x08000000
KEEP_CONFIG = "config"
BACKUP = "ancienne_version"
TMP = "maj_tmp"
INTOUCHABLES_DOSSIERS = ("config", "python", "sc2dsu", "cemu", "tools")   # cemu, tools : setup hote (5d)
INTOUCHABLES_MOTIFS = ("unins*.exe", "unins*.dat", "lancer_netwiimote.bat")


def intouchable(rel):
    """rel : nom relatif avec / (comme update_pack.files)."""
    parts = rel.replace("\\", "/").split("/")
    top = parts[0].lower()
    if top in INTOUCHABLES_DOSSIERS:
        return True
    return len(parts) == 1 and any(fnmatch.fnmatch(top, m) for m in INTOUCHABLES_MOTIFS)

plan = {}
log_path = None


def log(text):
    line = "%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), text)
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def result(ok, detail):
    data = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "ok": ok, "detail": detail,
            "from": plan.get("from_version"), "to": plan.get("to_version")}
    try:
        with open(os.path.join(plan["install"], KEEP_CONFIG, "mise_a_jour.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass
    log(("REUSSIE : " if ok else "ECHEC : ") + detail)


def wait_pid(pid, timeout):
    """Vrai quand le processus est termine."""
    if not pid:
        return True
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, int(pid))         # SYNCHRONIZE
    if not h:
        return True                                         # deja termine
    try:
        return k32.WaitForSingleObject(h, int(timeout * 1000)) == 0
    finally:
        k32.CloseHandle(h)


def load_pack(path):
    spec = importlib.util.spec_from_file_location("update_pack_maj", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def copy_tree_files(pack, src, dst):
    """Copie les fichiers du lanceur de src dans dst (dossiers crees). Renvoie l'ensemble des noms relatifs."""
    names = set()
    for path, rel in pack.files(src):
        if intouchable(rel):
            log("intouchable, non copie : %s" % rel)
            continue
        target = os.path.join(dst, *rel.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(path, target)
        names.add(rel)
    return names


def install_files(pack, src, install):
    """Met la version src dans install : copie, puis retire les fichiers du lanceur qui ne sont plus dans src."""
    before = {rel for _, rel in pack.files(install)}
    after = copy_tree_files(pack, src, install)
    for name in ("version.txt", "LISEZ_MOI.txt", "SIGNATURE.json"):
        p = os.path.join(src, name)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(install, name))
        elif name == "SIGNATURE.json":           # 5c : version non signee, l'ancienne signature ne vaut plus pour elle
            try:
                os.remove(os.path.join(install, name))
            except OSError:
                pass
    # config : seulement les fichiers qui manquent chez l'ami (ses reglages restent)
    cfg_src = os.path.join(src, KEEP_CONFIG)
    if os.path.isdir(cfg_src):
        os.makedirs(os.path.join(install, KEEP_CONFIG), exist_ok=True)
        for name in os.listdir(cfg_src):
            dst = os.path.join(install, KEEP_CONFIG, name)
            if os.path.isfile(os.path.join(cfg_src, name)) and not os.path.exists(dst):
                shutil.copy2(os.path.join(cfg_src, name), dst)
    for rel in sorted(before - after):
        if intouchable(rel):
            log("intouchable, garde : %s" % rel)
            continue
        try:
            os.remove(os.path.join(install, *rel.split("/")))
        except OSError:
            pass


def kill_launcher(install):
    """Arrete le lanceur relance (et ses enfants) : seulement les processus dont la ligne de commande contient
    le chemin de app.py ou d'un .bat de lancement de CE dossier (la console du .bat aussi)."""
    marks = [os.path.normcase(os.path.join(install, n)) for n in ("app.py", "lancer_launcher.bat", "INSTALLER_ET_JOUER.bat")]
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe' or Name='pythonw.exe' or Name='py.exe' or Name='cmd.exe'\" | "
          "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                             text=True, creationflags=NO_WINDOW, timeout=20).stdout
        data = json.loads(out or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return
    for d in data if isinstance(data, list) else [data]:
        line = os.path.normcase(d.get("CommandLine") or "")
        if any(m in line for m in marks):
            subprocess.run(["taskkill", "/PID", str(d["ProcessId"]), "/T", "/F"], capture_output=True,
                           creationflags=NO_WINDOW, timeout=10)


def relaunch():
    # installation par le setup : son Python embarque directement (marche aussi apres un retour a une version sans .bat)
    pyw = os.path.join(plan["install"], "python", "pythonw.exe")
    cmd = [pyw, os.path.join(plan["install"], "app.py")] if os.path.isfile(pyw) else plan["relaunch"]
    log("relance : %s" % " ".join(cmd))
    subprocess.Popen(cmd, cwd=plan["install"], creationflags=NO_WINDOW)


def started(expected, timeout):
    marker = os.path.join(plan["install"], KEEP_CONFIG, "maj_ok.json")
    end = time.time() + timeout
    while time.time() < end:
        try:
            with open(marker, encoding="utf-8") as f:
                if json.load(f).get("id") == expected:
                    return True
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    return False


def rollback(pack, why):
    install = plan["install"]
    backup = os.path.join(install, BACKUP)
    log("retour a l'ancienne version (%s)" % why)
    try:
        install_files(pack, backup, install)
        log("ancienne version remise")
    except OSError as e:
        log("retour impossible : %s (l'ancienne version reste dans %s)" % (e, backup))
        result(False, "%s ; retour impossible : %s : copie a la main le dossier %s" % (why, e, BACKUP))
        return
    result(False, "%s : ancienne version remise" % why)
    try:
        os.remove(os.path.join(install, KEEP_CONFIG, "maj_ok.json"))
    except OSError:
        pass
    relaunch()


def main():
    global plan, log_path
    with open(sys.argv[1], encoding="utf-8") as f:
        plan = json.load(f)
    install = plan["install"]
    log_path = os.path.join(install, KEEP_CONFIG, "mise_a_jour.txt")
    log("---- mise a jour %s -> %s (dossier %s)" % (plan.get("from_version"), plan.get("to_version"), install))
    if plan.get("requirements_changed"):
        log("requirements.txt a change : relance par %s (installe les nouvelles dependances)" % plan.get("bat"))
    if not wait_pid(plan.get("pid"), 30):
        result(False, "le lanceur ne s'est pas ferme en 30 s : rien n'a ete change")
        return
    log("lanceur ferme")
    pack = load_pack(plan["update_pack"])
    backup = os.path.join(install, BACKUP)
    try:
        shutil.rmtree(backup, ignore_errors=True)                 # une seule ancienne version : la derniere
        copy_tree_files(pack, install, backup)
        for name in ("version.txt", "LISEZ_MOI.txt", "SIGNATURE.json"):
            if os.path.isfile(os.path.join(install, name)):
                shutil.copy2(os.path.join(install, name), os.path.join(backup, name))
        log("ancienne version copiee dans %s" % BACKUP)
    except OSError as e:
        result(False, "copie de sauvegarde impossible (%s) : rien n'a ete change" % e)
        return
    try:
        install_files(pack, plan["new"], install)
        log("nouveaux fichiers copies")
    except OSError as e:
        rollback(pack, "copie de la nouvelle version interrompue (%s)" % e)
        return
    got = pack.content_id(install)
    if got != plan["expected_id"]:
        rollback(pack, "empreinte inattendue apres copie (%s au lieu de %s)" % (got, plan["expected_id"]))
        return
    log("empreinte verifiee (%s)" % got)
    try:
        os.remove(os.path.join(install, KEEP_CONFIG, "maj_ok.json"))
    except OSError:
        pass
    relaunch()
    if started(plan["expected_id"], plan.get("start_timeout", 45)):
        result(True, "version %s installee et lancee" % plan.get("to_version"))
        shutil.rmtree(os.path.join(install, TMP), ignore_errors=True)
        return
    kill_launcher(install)
    rollback(pack, "la nouvelle version ne demarre pas (%d s)" % plan.get("start_timeout", 45))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                       # jamais d'arret muet
        log("erreur inattendue : %s: %s" % (type(e).__name__, e))
