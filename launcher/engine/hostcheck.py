"""Premier lancement guide, etape B : test cote HOTE (sans reseau ni ami). Ne modifie RIEN, nulle part.

Lignes : {"level": ok|warn|error, "title", "text", "action"} (vert, orange, rouge ; action = « Fais ceci », ou "").
  1. Pare-feu      : regles du lanceur lues dans le registre (lecture seule) et comparees aux reseaux autorises calcules
                     EN MEMOIRE (cartes reseau + config/pare-feu_reseaux.json lu seulement : rien n'est ecrit, au
                     contraire de Firewall.networks) ;
  2. Cemu          : Cemu NetWiimote trouve (cemu\\Cemu.exe de l'installation, sinon Cemu_2.6_Net a cote du lanceur) et
                     reconnu (le mot « NetWiimote » est dans l'exe) ;
  3. Cles Cemu     : keys.txt present ? SEULEMENT os.path.isfile : jamais ouvert, lu, copie ni ecrit. Dossier de Cemu
                     comme Cemu le choisit : <exe>\\portable\\, sinon <exe> s'il contient settings.xml, sinon
                     %APPDATA%\\Cemu. Attention : Cemu cree lui-meme un keys.txt d'exemple au premier jeu chiffre ;
  4. Profils       : sauvegarde des profils de manettes faite (config/sauvegarde_profils_cemu.json lu), sinon nombre de
                     profils a sauvegarder (liste du dossier seulement) ;
  5. Python        : Python des ponts (pyenv : celui du paquet d'abord) et module hidapi ;
  6. PC            : carte graphique, ecrans, WebView2 (nettest.pc_lines, sans la ligne decodage, propre a l'ami) ;
  7. ffmpeg, MediaMTX, sc2dsu : trouves la ou le lanceur les cherche ;
  8. Dolphin Bar ou Wiimote : peripheriques presents (USB 057E:0306/0330 = Dolphin Bar ; Bluetooth = Wiimote).
Chaque mesure est isolee : une erreur donne une ligne orange « test impossible », jamais d'exception.
Le rapport (texte a copier) ne contient ni chemin complet, ni nom de compte, ni adresse IP, ni cle."""
import json
import os
import subprocess
import time

from . import cemu_backup
from . import firewall as fw
from . import nettest
from . import pyenv
from . import settings
from .stream import tools

LAUNCHER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKER = b"NetWiimote"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
SETUP = "relance le setup NetWiimote (Modifier / Reinstaller) et coche « %s »"

WIIMOTE_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$n = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match '_VID&0002057E_PID&0(306|330)' }).Count
ConvertTo-Json -Compress -InputObject @{ bluetooth = $n }
"""


def line(level, title, text, action=""):
    return {"level": level, "title": title, "text": text, "action": action}


# ---------------------------------------------------------------- mesures par defaut (remplacables dans les bancs)
def bluetooth_wiimotes():
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                        WIIMOTE_PS], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=NO_WINDOW, timeout=30)
    return int(json.loads((r.stdout or "").strip() or "{}").get("bluetooth", 0))


def _find_bars():
    from . import dolphinbar
    return dolphinbar.find_bars()


def _find_sc2dsu():
    from .friend import find_sc2dsu
    return find_sc2dsu()


def default_probes():
    return {
        "read_rules": fw.read_rules,
        "adapters": fw.detect_adapters,
        "find_python": pyenv.find_python,
        "has_hid": pyenv.has_hid,
        "pc_lines": nettest.pc_lines,
        "find_ffmpeg": tools.find_ffmpeg,
        "ffmpeg_ok": lambda exe: tools.ffmpeg_has_filter(exe, "gfxcapture"),
        "find_mediamtx": tools.find_mediamtx,
        "find_sc2dsu": _find_sc2dsu,
        "find_bars": _find_bars,
        "bluetooth_wiimotes": bluetooth_wiimotes,
    }


# ---------------------------------------------------------------- chaque test
def check_firewall(p, config_dir):
    title = "Pare-feu"
    try:
        rules = p["read_rules"]()
    except Exception as e:
        return [line("warn", title, "regles illisibles (%s)" % type(e).__name__,
                     "ouvre la page hote et clique « Relire » dans « Pare-feu de ce PC »")]
    data = settings.load(fw.NETS_FILE, fw.NETS_DEFAULTS, config_dir)          # lecture seule
    try:
        adapters = p["adapters"]()
    except Exception:
        adapters = []
    nets = fw.compute_networks(adapters, data["extra"], data["wireguard_seen"])
    if not data["seeded"]:
        known = set(nets["all"])
        extra = list(data["extra"]) + [x for x in fw.seed_from_rules(rules, known) if x not in data["extra"]]
        nets = fw.compute_networks(adapters, extra, data["wireguard_seen"])
    ts = bool(nets.get("tailscale_ifaces"))
    if not nets["all"] and not ts:
        return [line("error", title, "aucun reseau local prive trouve sur ce PC",
                     "branche ce PC a ta box (cable ou Wi-Fi), ou ajoute ton reseau dans « Reseaux en plus » "
                     "(page hote, Pare-feu de ce PC)")]
    st = fw.rule_status(rules, nets["all"], ts)
    bad = [e for e in st if e["level"] != "ok"]
    if not bad:
        where = (["reseau local"] if nets["all"] else []) + (["WireGuard"] if nets["wireguard"] else []) + \
                (["Tailscale"] if ts else []) + (["reseaux en plus"] if nets["extra"] else [])
        return [line("ok", title, "les %d regles sont en place (%s)" % (len(st), ", ".join(where)))]
    missing = sum(1 for e in bad if e["text"] == "manquante")
    parts = (["%d manquante%s" % (missing, "s" if missing > 1 else "")] if missing else []) + \
            (["%d a mettre a jour" % (len(bad) - missing)] if len(bad) > missing else [])
    return [line("error", title, "regles du lanceur : " + ", ".join(parts) + " (tes amis ne pourront pas se connecter)",
                 "clique « Configurer le pare-feu » (page hote) et reponds « Oui » a Windows")]


def find_cemu(launcher_dir):
    for rel in (("cemu", "Cemu.exe"), ("..", "Cemu_2.6_Net", "Cemu.exe")):
        path = os.path.normpath(os.path.join(launcher_dir, *rel))
        if os.path.isfile(path):
            return path
    return None


def is_netwiimote(exe, chunk=1 << 20):
    """Vrai si le mot « NetWiimote » est dans l'exe (lecture seule, morceaux de 1 Mo)."""
    tail = b""
    with open(exe, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                return False
            if MARKER in tail + b:
                return True
            tail = b[-len(MARKER):]


def cemu_data_dir(exe, appdata):
    """Dossier des donnees de Cemu, choisi comme Cemu (CemuApp::DeterminePaths, Windows)."""
    if exe:
        d = os.path.dirname(exe)
        if os.path.isdir(os.path.join(d, "portable")):
            return os.path.join(d, "portable")
        if os.path.exists(os.path.join(d, "settings.xml")):
            return d
    return os.path.join(appdata or "", "Cemu")


def check_cemu(launcher_dir):
    title = "Cemu NetWiimote"
    exe = find_cemu(launcher_dir)
    if not exe:
        return [line("error", title, "introuvable", "reinstalle NetWiimote avec le setup (il contient Cemu NetWiimote)")], None
    where = "dans le dossier NetWiimote (cemu)" if os.path.basename(os.path.dirname(exe)).lower() == "cemu" else \
        "a cote du lanceur (Cemu_2.6_Net)"
    try:
        ours = is_netwiimote(exe)
    except OSError as e:
        return [line("warn", title, "trouve %s mais illisible (%s)" % (where, type(e).__name__),
                     "un antivirus bloque-t-il Cemu.exe ?")], exe
    if not ours:
        return [line("error", title, "un Cemu.exe est %s, mais ce n'est pas Cemu NetWiimote" % where,
                     "reinstalle NetWiimote avec le setup (le Cemu officiel ne recoit pas les Wiimotes des amis)")], exe
    return [line("ok", title, "trouve %s" % where)], exe


def check_keys(exe, appdata):
    title = "Cles de Cemu (keys.txt)"
    data_dir = cemu_data_dir(exe, appdata)
    if os.path.isfile(os.path.join(data_dir, "keys.txt")):        # jamais ouvert : existence seulement
        return [line("ok", title, "fichier present (le lanceur ne l'ouvre pas)")]
    if not os.path.isdir(data_dir):
        return [line("warn", title, "Cemu n'a encore jamais ete lance sur ce PC",
                     "lance Cemu NetWiimote une fois et suis son assistant ; si tes jeux sont en .wud ou .wux, "
                     "mets tes cles dans keys.txt (NetWiimote ne fournit ni jeux ni cles)")]
    return [line("warn", title, "keys.txt absent (utile seulement pour les jeux en .wud ou .wux)",
                 "si tes jeux sont en .wud ou .wux, mets tes cles dans keys.txt (dossier de Cemu) ; "
                 "NetWiimote ne fournit ni jeux ni cles")]


def check_profiles(config_dir, appdata):
    title = "Profils de manettes Cemu"
    mark = settings.load(cemu_backup.MARK_FILE, {cemu_backup.KEY: None}, config_dir).get(cemu_backup.KEY)
    if isinstance(mark, dict) and mark.get("path"):
        return [line("ok", title, "sauvegardes le %s (%d profil%s, dossier %s)" %
                     (mark.get("time") or "?", int(mark.get("count") or 0), "s" if int(mark.get("count") or 0) > 1 else "",
                      os.path.basename(str(mark["path"]))))]
    src = os.path.join(appdata or "", "Cemu", "controllerProfiles")
    n = len(cemu_backup._profiles(src))                              # liste du dossier seulement
    if not n:
        return [line("ok", title, "aucun profil pour l'instant (rien a sauvegarder)")]
    return [line("warn", title, "%d profil%s pas encore sauvegarde%s" % (n, "s" if n > 1 else "", "s" if n > 1 else ""),
                 "coche « beta » et ouvre la page hote : ils sont copies une fois, automatiquement, a cote de l'original")]


def check_python(p):
    title = "Python (Wiimotes de ce PC)"
    py = p["find_python"]()
    if not py.get("ok"):
        return [line("error", title, "introuvable", "reinstalle NetWiimote avec le setup (il contient Python)")]
    bundled = py.get("cmd") and os.path.basename(str(py["cmd"][0])).lower() == "python.exe" and \
        os.path.basename(os.path.dirname(str(py["cmd"][0]))).lower() == "python"
    who = "Python %s%s" % (py.get("version") or "?", " (fourni avec NetWiimote)" if bundled else "")
    if p["has_hid"](py["cmd"]):
        return [line("ok", title, who + ", module hidapi present")]
    return [line("warn", title, who + ", module hidapi absent",
                 "seulement si tu joues avec une Wiimote sur ce PC : clique « Chercher les Wiimotes » (page hote), "
                 "le lanceur l'installe tout seul (connexion Internet)")]


def check_pc(p):
    out = []
    for l in p["pc_lines"](None):
        if l["title"].startswith("Decodage"):
            continue                                   # propre a l'ami (il recoit l'image)
        level = l["level"] if l["level"] in ("ok", "warn", "error") else "warn"
        out.append(line(level, l["title"], l["text"], l["action"] or ("" if level == "ok" else "rien d'obligatoire")))
    return out


def _where(path, launcher_dir):
    p = os.path.normcase(os.path.abspath(path))
    if p.startswith(os.path.normcase(os.path.abspath(launcher_dir)) + os.sep):
        return "dans le dossier NetWiimote"
    if "winget" in p:
        return "installe par winget"
    if os.path.basename(os.path.dirname(p)) == "mediamtx":
        return "a cote du lanceur"
    return "trouve dans le PATH" if os.path.dirname(p) else "trouve"


def check_tools(p, launcher_dir):
    out = []
    ff = p["find_ffmpeg"]()
    if not ff:
        out.append(line("warn", "ffmpeg", "absent : tes amis ne verront pas l'image (TV, GamePad)", SETUP % "ffmpeg"))
    elif not p["ffmpeg_ok"](ff):
        out.append(line("warn", "ffmpeg", "trop ancien (%s) : il faut ffmpeg 8 ou plus" % _where(ff, launcher_dir),
                        SETUP % "ffmpeg"))
    else:
        out.append(line("ok", "ffmpeg", _where(ff, launcher_dir)))
    mtx = p["find_mediamtx"]()
    out.append(line("ok", "MediaMTX", _where(mtx, launcher_dir)) if mtx else
               line("warn", "MediaMTX", "absent : tes amis ne verront pas l'image (TV, GamePad)", SETUP % "MediaMTX"))
    sc = p["find_sc2dsu"]()
    out.append(line("ok", "sc2dsu (Steam Controller)", _where(sc, launcher_dir)) if sc else
               line("warn", "sc2dsu (Steam Controller)", "absent (utile seulement avec une Steam Controller sur ce PC)",
                    SETUP % "sc2dsu"))
    return out


def check_wiimotes(p):
    title = "Dolphin Bar ou Wiimote (sur ce PC)"
    bars, err = p["find_bars"]()
    try:
        bt = p["bluetooth_wiimotes"]()
    except Exception:
        bt = 0
    if bars:
        t = "Dolphin Bar branchee" if len(bars) == 1 else "%d Dolphin Bar branchees" % len(bars)
        return [line("ok", title, t + (" + %d Wiimote Bluetooth" % bt if bt else "") + " (mode 4)")]
    if bt:
        return [line("ok", title, "%d Wiimote%s appairee%s en Bluetooth" % (bt, "s" if bt > 1 else "", "s" if bt > 1 else ""))]
    return [line("warn", title, "aucune" + (" (liste illisible)" if err else ""),
                 "seulement si tu joues aussi avec une Wiimote ici : branche la Dolphin Bar (mode 4) "
                 "ou appaire la Wiimote en Bluetooth ; tes amis, eux, utilisent leur propre Wiimote")]


# ---------------------------------------------------------------- tout le test
def run(config_dir=settings.CONFIG_DIR, launcher_dir=LAUNCHER_DIR, appdata=None, probes=None, progress=lambda t: None):
    """{"lines": [...], "counts": {"ok", "warn", "error"}, "report": texte a copier}. Jamais d'exception."""
    p = default_probes()
    p.update(probes or {})
    appdata = appdata if appdata is not None else os.environ.get("APPDATA", "")
    lines, exe = [], None

    def step(name, fn):
        progress(name)
        try:
            return fn()
        except Exception as e:
            return [line("warn", name, "test impossible (%s)" % type(e).__name__, "refais le test plus tard")]

    lines += step("Pare-feu", lambda: check_firewall(p, config_dir))
    try:
        progress("Cemu NetWiimote")
        cemu_lines, exe = check_cemu(launcher_dir)
    except Exception as e:
        cemu_lines = [line("warn", "Cemu NetWiimote", "test impossible (%s)" % type(e).__name__, "refais le test plus tard")]
    lines += cemu_lines
    lines += step("Cles de Cemu (keys.txt)", lambda: check_keys(exe, appdata))
    lines += step("Profils de manettes Cemu", lambda: check_profiles(config_dir, appdata))
    lines += step("Python (Wiimotes de ce PC)", lambda: check_python(p))
    lines += step("Carte graphique et ecrans", lambda: check_pc(p))
    lines += step("ffmpeg, MediaMTX, sc2dsu", lambda: check_tools(p, launcher_dir))
    lines += step("Dolphin Bar ou Wiimote (sur ce PC)", lambda: check_wiimotes(p))
    counts = {k: sum(1 for l in lines if l["level"] == k) for k in ("ok", "warn", "error")}
    # nom du compte Windows masque dans les chemins (lignes affichees et rapport copie)
    return nettest.mask_result({"lines": lines, "counts": counts, "report": make_report(lines)})


def make_report(lines):
    mark = {"ok": "OK  ", "warn": "ATTENTION", "error": "PROBLEME"}
    rows = ["Test du PC hote NetWiimote - %s" % time.strftime("%Y-%m-%d %H:%M"), ""]
    for l in lines:
        rows.append("[%s] %s : %s" % (mark.get(l["level"], l["level"]), l["title"], l["text"]))
        if l["action"]:
            rows.append("        -> Fais ceci : %s" % l["action"])
    return "\n".join(rows) + "\n"
