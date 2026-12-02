"""Python utilise pour lancer les scripts de l'ami (dsu_agent.py, wiimote_bridge.py), comme les .bat :
Python du paquet (dossier « python » a cote du lanceur, installateur) s'il existe, sinon py -3.13 de preference ;
module hid (hidapi) installe au besoin avec pip (jamais pour le Python du paquet : il l'a deja)."""
import os
import subprocess

from . import procs

NO_WINDOW = 0x08000000 if os.name == "nt" else 0
CANDIDATES = (["py", "-3.13"], ["py"], ["python"])
INSTALL_PY = "winget install -e --id Python.Python.3.13"
LAUNCHER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def bundled_python(launcher_dir=None):
    """python.exe du paquet (<lanceur>/python/python.exe, mis par l'installateur) ; None s'il n'existe pas."""
    path = os.path.join(launcher_dir or LAUNCHER_DIR, "python", "python.exe")
    return path if os.path.isfile(path) else None


def run(cmd, timeout=30, track=False):
    """Delai depasse : py.exe ET le python.exe qu'il a lance sont tues (procs.run), rien ne reste en vie."""
    return procs.run(cmd, timeout, track)


def find_python(candidates=None, launcher_dir=None):
    """{"ok", "cmd", "version", "warning", "error"}. Sans candidates : le Python du paquet d'abord (s'il existe), puis
    CANDIDATES comme avant."""
    bundled = None
    if candidates is None:
        bundled = bundled_python(launcher_dir)
        candidates = ([[bundled]] if bundled else []) + [list(c) for c in CANDIDATES]
    for cmd in candidates:
        try:
            r = run(list(cmd) + ["-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])"], 20)
        except (OSError, subprocess.SubprocessError):
            continue
        version = r.stdout.strip()
        if r.returncode != 0 or not version:
            continue
        warning = None
        if list(cmd) != ["py", "-3.13"] and not (bundled and list(cmd) == [bundled]):
            warning = ("Python 3.13 absent : j'utilise Python %s. Si hidapi ne s'installe pas, installe Python 3.13 : %s"
                       % (version, INSTALL_PY))
        return {"ok": True, "cmd": list(cmd), "version": version, "warning": warning, "error": None}
    return {"ok": False, "cmd": None, "version": None, "warning": None,
            "error": "Python 3.13 n'est pas installe. Installe-le avec :  %s  puis relance le lanceur." % INSTALL_PY}


def has_hid(cmd):
    try:
        return run(list(cmd) + ["-c", "import hid"], 20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def ensure_hid(cmd):
    """Comme les .bat : import hid, sinon pip install hidapi. {"ok", "message", "installed"}."""
    if has_hid(cmd):
        return {"ok": True, "message": "module hidapi present", "installed": False}
    try:
        r = run(list(cmd) + ["-m", "pip", "install", "hidapi"], 300)
        detail = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
    except (OSError, subprocess.SubprocessError) as e:
        detail = [str(e)]
    if has_hid(cmd):
        return {"ok": True, "message": "module hidapi installe", "installed": True}
    return {"ok": False, "installed": False,
            "message": "le module hidapi n'a pas pu etre installe (%s -m pip install hidapi) : %s" % (" ".join(cmd), detail[0])}
