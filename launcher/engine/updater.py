"""Mise a jour en un clic, cote ami.

L'hote annonce sa version dans chaque reponse du canal des roles ("update" : version, id, size, sha256, protocol,
min_protocol). Si l'id differe du notre : bandeau « Mise a jour disponible ». Au clic (Updater.start) :
  1. telechargement chez l'hote : GET http://<hote>:26792/update/zip?code=<code de session> (amis admis seulement) ;
  2. taille et SHA-256 verifies, extraction dans <lanceur>/maj_tmp (aucun chemin hors de ce dossier), fichiers
     essentiels presents, empreinte du contenu = celle annoncee ;
  3. « Quitter » propre (ponts, recherche, agent DSU, fenetres : fonction stop donnee par Friend) ;
  4. update_apply.py copie HORS du dossier du lanceur (dossier temporaire) et lance a part, avec un plan.json ;
  5. le lanceur se ferme (fonction exit donnee par l'application) ; update_apply.py remplace les fichiers, garde
     config/, une seule ancienne_version, et relance (INSTALLER_ET_JOUER.bat si requirements.txt a change).
Au demarrage, la nouvelle version ecrit config/maj_ok.json (mark_started) : update_apply.py sait qu'elle demarre.

Signature (etape 5c, engine/signature_maj.py) : apres l'etape 2, la nouvelle version est verifiee SUR CE PC (l'hote
n'est pas cru) avec la cle publique officielle :
  - officielle : on continue ;
  - test (pas de SIGNATURE.json, versions de developpement de l'hote) : on continue, message discret ;
  - fausse (signature illisible, cle inconnue ou retiree, fichiers modifies) ou version signee PLUS ANCIENNE que
    celle installee : arret avant tout remplacement, avertissement ; « Mettre a jour quand meme » (start(force=True))
    relance pour CETTE version de l'hote seulement (meme empreinte)."""
import hashlib
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from . import update_pack
from . import procs
from . import signature_maj

PORT = 26792
TMP = "maj_tmp"
DETACHED = 0x00000008 | 0x00000200 | 0x01000000      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | BREAKAWAY_FROM_JOB
START_TIMEOUT = 45          # la nouvelle version doit demarrer en 45 s (300 s par INSTALLER_ET_JOUER.bat)
INSTALLER_TIMEOUT = 300
TEMP_PREFIX = "netwiimote_maj_"            # %TEMP%\netwiimote_maj_<hasard> : script de remplacement (apply)
TEMP_MAX_AGE = 3600.0                      # efface seulement si rien n'y a change depuis 1 h (jamais celui en cours)


def clean_old_temp(tmpdir=None, max_age=TEMP_MAX_AGE, now=None, keep=()):
    """Efface les anciens dossiers %TEMP%/netwiimote_maj_* (le lanceur ne les effacait jamais). Celui d'une mise a
    jour en cours n'est jamais touche : un dossier dont un fichier a change depuis moins de max_age est garde, ainsi
    que ceux de keep. Ce prefixe seulement, dossiers seulement. Ne leve jamais. Renvoie les noms effaces."""
    removed = []
    try:
        tmpdir = tmpdir or tempfile.gettempdir()
        now = time.time() if now is None else now
        for name in sorted(os.listdir(tmpdir)):
            path = os.path.join(tmpdir, name)
            if not name.lower().startswith(TEMP_PREFIX) or name in keep or os.path.islink(path) or not os.path.isdir(path):
                continue
            newest = os.path.getmtime(path)
            for base, dirs, files in os.walk(path):
                for n in dirs + files:
                    try:
                        newest = max(newest, os.path.getmtime(os.path.join(base, n)))
                    except OSError:
                        newest = now
            if now - newest < max_age:
                continue
            shutil.rmtree(path, ignore_errors=True)
            if not os.path.exists(path):
                removed.append(name)
    except Exception:
        pass
    return removed


def clean_old_temp_async():
    """Au demarrage du lanceur (app.py) : clean_old_temp dans un fil a part (jamais bloquant)."""
    threading.Thread(target=clean_old_temp, name="nettoyage_maj", daemon=True).start()


def local_info(root):
    sig = signature_maj.read(root)[0]
    return {"version": update_pack.read_version(root) or "de developpement", "id": update_pack.content_id(root),
            "signature": sig if isinstance(sig, dict) else None}


def mark_started(root, config_dir):
    """Appele au demarrage du lanceur : « cette version demarre » (lu par update_apply.py)."""
    try:
        os.makedirs(config_dir, exist_ok=True)
        with open(os.path.join(config_dir, "maj_ok.json"), "w", encoding="utf-8") as f:
            json.dump({"id": update_pack.content_id(root), "pid": os.getpid(), "time": time.strftime("%H:%M:%S")}, f)
    except OSError:
        pass


def last_result(config_dir):
    try:
        with open(os.path.join(config_dir, "mise_a_jour.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def log_tail(config_dir, n=12):
    try:
        with open(os.path.join(config_dir, "mise_a_jour.txt"), encoding="utf-8") as f:
            return [l.rstrip() for l in f.readlines()[-n:]]
    except OSError:
        return []


def safe_extract(data, dest):
    """Extrait le zip dans dest/<DOSSIER> ; refuse tout chemin absolu ou qui sortirait de dest. Renvoie la racine."""
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest)
    root_abs = os.path.abspath(dest)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            name = info.filename
            if name.startswith(("/", "\\")) or ":" in name or ".." in name.replace("\\", "/").split("/"):
                raise ValueError("chemin refuse dans le zip : %s" % name)
            if not name.startswith(update_pack.DOSSIER + "/"):
                raise ValueError("fichier hors du dossier %s : %s" % (update_pack.DOSSIER, name))
            target = os.path.abspath(os.path.join(dest, *name.split("/")))
            if not target.startswith(root_abs + os.sep):
                raise ValueError("chemin refuse dans le zip : %s" % name)
            if name.endswith("/"):
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    return os.path.join(dest, update_pack.DOSSIER)


class Updater:
    def __init__(self, root, config_dir):
        self.root = os.path.abspath(root)
        self.config_dir = config_dir
        self._lock = threading.Lock()
        self._busy = False
        self._status = None              # {"level", "text"} de la mise a jour en cours / ratee
        self._local = None
        self.timeout = 20.0
        self.relaunch_cmd = None         # tests : commande de relance imposee (sinon le .bat du lanceur)
        self.start_timeout = None
        self._warning = None             # signature fausse ou version plus ancienne : {"id", "etat", "raison", ...}
        self._note = None                # version de test de l'hote : message discret

    def local(self):
        with self._lock:
            if self._local is None:
                self._local = local_info(self.root)
            return dict(self._local)

    def state(self, host_info, refused_mandatory=False):
        local = self.local()
        available = bool(host_info and host_info.get("id") and host_info["id"] != local["id"])
        mandatory = bool(available and (refused_mandatory or update_pack.PROTOCOL < int(host_info.get("min_protocol") or 1)))
        with self._lock:
            busy, status, warning, note = self._busy, self._status, self._warning, self._note
        hid = (host_info or {}).get("id")
        if warning and warning.get("id") != hid:          # l'hote a change de version : l'avertissement ne vaut plus
            warning = None
        if available and not note and host_info.get("signee") is False:
            note = "version de test de l'hote (non signee)"
        return {"local": dict(local, signature=bool(local.get("signature"))), "host": host_info, "available": available,
                "mandatory": mandatory, "busy": busy, "status": status, "warning": warning,
                "note": note if available else None, "last": last_result(self.config_dir), "log": log_tail(self.config_dir)}

    def _set(self, level, text):
        with self._lock:
            self._status = {"level": level, "text": text}

    def start(self, host, code, host_info, stop_fn, exit_fn, force=False):
        """Lance la mise a jour (fil a part). stop_fn() : Quitter propre et attente ; exit_fn() : ferme le lanceur.
        force=True (« Mettre a jour quand meme ») : accepte l'avertissement de signature de CETTE version seulement."""
        with self._lock:
            if self._busy:
                return {"ok": True, "message": "mise a jour deja en cours"}
            if not host_info or not host_info.get("id"):
                return {"ok": False, "message": "version de l'hote inconnue : rejoins d'abord l'hote"}
            accepted = None
            if force:
                if not self._warning or self._warning.get("id") != host_info["id"]:
                    return {"ok": False, "message": "rien a accepter : clique sur « Mettre a jour »"}
                accepted = host_info["id"]
            self._warning = None
            self._busy = True
            self._status = {"level": "wait", "text": "telechargement de la version %s..." % host_info.get("version")}
        threading.Thread(target=self._run, args=(host, code, host_info, stop_fn, exit_fn, accepted), daemon=True).start()
        return {"ok": True, "message": "mise a jour en cours..."}

    def _fail(self, text):
        self._set("error", "mise a jour impossible : %s (ta version actuelle continue de marcher)" % text)
        with self._lock:
            self._busy = False
        try:
            with open(os.path.join(self.config_dir, "mise_a_jour.txt"), "a", encoding="utf-8") as f:
                f.write("%s  ECHEC avant remplacement : %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
        except OSError:
            pass

    def _signature_warning(self, sig, host_info, accepted):
        """None : on continue. Sinon l'avertissement a afficher (signature fausse ou version plus ancienne, pas encore
        acceptee par « Mettre a jour quand meme ») : rien ne doit etre remplace."""
        self._log("signature de la version %s : %s (%s)%s" % (host_info.get("version"), sig["etat"], sig["raison"],
                                                              " - acceptee quand meme" if accepted else ""))
        with self._lock:
            self._note = "version de test de l'hote (non signee)" if sig["etat"] == "test" else None
        if sig["etat"] == "fausse" or sig["plus_ancienne"]:
            if accepted == host_info.get("id"):
                return None
            if sig["plus_ancienne"]:
                text = ("La version de l'hote (%s) est plus ANCIENNE que la tienne (%s). Mettre a jour la remplacerait "
                        "par une version plus vieille." % (sig["version"], (self.local().get("signature") or {}).get("version")))
            else:
                text = ("Attention : cette version n'est pas une version officielle de NetWiimote (%s). Elle a peut-etre "
                        "ete modifiee. Ne mets a jour que si tu as confiance en l'hote." % sig["raison"])
            return {"id": host_info.get("id"), "etat": sig["etat"], "raison": sig["raison"],
                    "plus_ancienne": sig["plus_ancienne"], "text": text}
        return None

    def _log(self, line):
        try:
            os.makedirs(self.config_dir, exist_ok=True)
            with open(os.path.join(self.config_dir, "mise_a_jour.txt"), "a", encoding="utf-8") as f:
                f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
        except OSError:
            pass

    def download(self, host, code, host_info):
        url = "http://%s:%d/update/zip?%s" % (host, PORT, urllib.parse.urlencode({"code": code or ""}))
        with urllib.request.urlopen(url, timeout=self.timeout) as r:
            data = r.read(int(host_info["size"]) + 1)
        if len(data) != int(host_info["size"]):
            raise ValueError("telechargement incomplet (%d octets sur %d) : connexion coupee ?" % (len(data), host_info["size"]))
        if hashlib.sha256(data).hexdigest() != host_info["sha256"]:
            raise ValueError("fichier abime (SHA-256 different de celui annonce par l'hote)")
        return data

    def _run(self, host, code, host_info, stop_fn, exit_fn, accepted=None):
        try:
            data = self.download(host, code, host_info)
        except urllib.error.HTTPError as e:
            return self._fail("l'hote refuse (%d) : code de session juste ?" % e.code)
        except http.client.HTTPException as e:
            return self._fail("telechargement interrompu (%s) : connexion coupee ?" % e.__class__.__name__)
        except (OSError, ValueError) as e:
            return self._fail(str(e))
        self._set("wait", "verification de la nouvelle version...")
        try:
            new_root = safe_extract(data, os.path.join(self.root, TMP))
            missing = [r for r in update_pack.REQUIRED if not os.path.isfile(os.path.join(new_root, *r.split("/")))]
            if missing:
                raise ValueError("fichiers manquants : %s" % ", ".join(missing))
            got = update_pack.content_id(new_root)
            if got != host_info["id"]:
                raise ValueError("contenu inattendu (empreinte %s au lieu de %s)" % (got, host_info["id"]))
            sig = signature_maj.check(new_root, update_pack.files, installed=self.local().get("signature"))
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            shutil.rmtree(os.path.join(self.root, TMP), ignore_errors=True)
            return self._fail(str(e))
        warning = self._signature_warning(sig, host_info, accepted)
        if warning:                                        # rien n'est remplace ; maj_tmp efface AVANT l'affichage
            shutil.rmtree(os.path.join(self.root, TMP), ignore_errors=True)
            with self._lock:
                self._warning = warning
                self._status = {"level": "error", "text": "mise a jour arretee avant tout changement : voir l'avertissement"}
                self._busy = False
            return
        # dependances : si requirements.txt change, la relance passe par l'installateur (qui installe ce qui manque)
        def read(p):
            try:
                with open(p, "rb") as f:
                    return f.read()
            except OSError:
                return b""
        reqs_changed = read(os.path.join(self.root, "requirements.txt")) != read(os.path.join(new_root, "requirements.txt"))
        bat = "INSTALLER_ET_JOUER.bat" if reqs_changed else "lancer_launcher.bat"
        self._set("wait", "fermeture propre des manettes avant le remplacement...")
        try:
            stop_fn()
        except Exception:
            pass
        tmp = tempfile.mkdtemp(prefix=TEMP_PREFIX)
        script = os.path.join(tmp, "update_apply.py")
        shutil.copy2(os.path.join(new_root, "update_apply.py"), script)    # le script de la NOUVELLE version, hors du lanceur
        plan = {"pid": os.getpid(), "install": self.root, "new": new_root, "expected_id": host_info["id"],
                "from_id": self.local()["id"], "from_version": self.local()["version"], "to_version": host_info.get("version"),
                "relaunch": self.relaunch_cmd or ["cmd", "/c", "start", "", "/D", self.root, "cmd", "/c", os.path.join(self.root, bat)],
                "start_timeout": self.start_timeout or (INSTALLER_TIMEOUT if reqs_changed else START_TIMEOUT),
                "update_pack": os.path.join(new_root, "engine", "update_pack.py"), "requirements_changed": reqs_changed,
                "bat": bat}
        plan_path = os.path.join(tmp, "plan.json")
        with open(plan_path, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
        try:
            spawn_detached([sys.executable, script, plan_path], tmp)
        except OSError as e:
            return self._fail("script de remplacement impossible a lancer : %s" % e)
        self._set("wait", "remplacement des fichiers puis relance%s..." % (
            " par INSTALLER_ET_JOUER.bat (nouvelles dependances)" if reqs_changed else ""))
        time.sleep(0.5)
        exit_fn()


def spawn_detached(cmd, cwd):
    """Processus qui survit a la fermeture du lanceur (hors de la tache de py.exe). Repli : creation par WMI."""
    try:
        subprocess.Popen(cmd, cwd=cwd, creationflags=DETACHED, close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    except OSError:
        pass                                   # la tache interdit d'en sortir : WMI cree le processus a part
    line = subprocess.list2cmdline(cmd)
    ps = ("$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=%s; "
          "CurrentDirectory=%s}; exit $r.ReturnValue") % (ps_quote(line), ps_quote(cwd))
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                       creationflags=procs.NO_WINDOW, timeout=30)
    if r.returncode != 0:
        raise OSError("creation du processus refusee (%d)" % r.returncode)


def ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"
