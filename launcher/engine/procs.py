"""Processus lances par le lanceur ami : arret complet (avec leurs enfants) et nettoyage des orphelins.

Sous Windows, « py -3.13 script.py » lance py.exe, qui lance python.exe : arreter seulement py.exe peut laisser
python.exe en vie. Un wiimote_bridge.py ou un find_wiimotes.py orphelin garde alors la Dolphin Bar ouverte
(« Wiimote pas encore trouvee » a la session suivante). D'ou :
  kill_tree(pid)       arrete le processus ET ses enfants (taskkill /T /F) ;
  run(cmd, timeout)    comme subprocess.run, mais au delai depasse tout l'arbre est tue ;
  cleanup(dir, ...)    tue les wiimote_bridge.py / find_wiimotes.py DE CE DOSSIER de lanceur encore en vie
                       (ligne de commande qui contient le chemin complet du script), sauf ceux a garder.
Aucun autre programme Python n'est touche : seule la ligne de commande avec le chemin de nos scripts compte."""
import json
import os
import subprocess
import threading

NO_WINDOW = 0x08000000 if os.name == "nt" else 0
SCRIPTS = ("wiimote_bridge.py", "find_wiimotes.py")

_lock = threading.Lock()
_running = {}            # pid -> Popen des commandes run(track=True) en cours (recherche des Wiimotes)


def kill_tree(pid):
    if not pid:
        return False
    try:
        r = subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True,
                           creationflags=NO_WINDOW, timeout=10)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError, ValueError):
        return False


def run(cmd, timeout=30, track=False):
    """subprocess.run(capture_output, text) ; delai depasse : tout l'arbre est tue, puis TimeoutExpired."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True,
                         creationflags=NO_WINDOW)
    if track:
        with _lock:
            _running[p.pid] = p
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(p.pid)
        try:
            p.communicate(timeout=5)
        except subprocess.SubprocessError:
            pass
        raise
    finally:
        if track:
            with _lock:
                _running.pop(p.pid, None)
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def tracked():
    """pid des commandes run(track=True) en cours (14/12 : le bouton interrompt SEULEMENT celles-la)."""
    with _lock:
        return list(_running)


def kill_tracked():
    """Arrete les commandes run(track=True) en cours (recherche lancee juste avant Quitter)."""
    with _lock:
        pids = list(_running)
    for pid in pids:
        kill_tree(pid)
    return len(pids)


def list_python():
    """[(pid, parent, ligne de commande)] des python.exe / pythonw.exe / py.exe ; [] si illisible."""
    if os.name != "nt":
        return []
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe' or Name='pythonw.exe' or Name='py.exe'\" | "
          "Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           text=True, creationflags=NO_WINDOW, timeout=20)
        data = json.loads(r.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    if isinstance(data, dict):
        data = [data]
    return [(d.get("ProcessId"), d.get("ParentProcessId"), d.get("CommandLine") or "") for d in data]


def cleanup(launcher_dir, keep=(), slot=None):
    """Tue nos wiimote_bridge.py / find_wiimotes.py encore en vie, sauf les pids de keep et leurs enfants.
    slot : seulement le pont de ce numero (et les recherches). Renvoie le nombre de processus arretes."""
    paths = [os.path.normcase(os.path.join(os.path.abspath(launcher_dir), s)) for s in SCRIPTS]
    procs = list_python()
    keep = {int(k) for k in keep if k}
    keep |= {pid for pid, parent, _ in procs if parent in keep}          # python.exe lance par un py.exe garde
    me = os.getpid()
    killed = 0
    for pid, parent, cmd in procs:
        if pid in keep or pid == me:
            continue
        low = os.path.normcase(cmd)
        if paths[0] in low:
            if slot is not None and ("--slot %d" % slot) not in cmd and ("--slot\" \"%d" % slot) not in cmd:
                continue
        elif paths[1] not in low:
            continue
        if kill_tree(pid):
            killed += 1
    return killed


# ---------------------------------------------------------------- tous les processus, ports pris (hote)
def _ps_json(script, timeout=20):
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                           text=True, creationflags=NO_WINDOW, timeout=timeout)
        data = json.loads(r.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return [data] if isinstance(data, dict) else data


def all_processes():
    """[{pid, parent, name, path, cmd}] de tous les processus ; None si illisible."""
    if os.name != "nt":
        return None
    data = _ps_json("Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,ExecutablePath,"
                    "CommandLine | ConvertTo-Json -Compress")
    if data is None:
        return None
    return [{"pid": d.get("ProcessId"), "parent": d.get("ParentProcessId"), "name": d.get("Name") or "",
             "path": d.get("ExecutablePath") or "", "cmd": d.get("CommandLine") or ""} for d in data]


def is_launcher(p):
    """Processus Python qui fait tourner un lanceur NetWiimote (app.py)."""
    return p["name"].lower() in ("python.exe", "pythonw.exe", "py.exe") and "app.py" in p["cmd"].lower()


def port_owners(tcp=(), udp=()):
    """{("TCP"|"UDP", port): (pid, nom du programme)} des ports demandes qui sont pris ; {} si illisible."""
    if os.name != "nt" or not (tcp or udp):
        return {}
    parts = []
    if tcp:
        parts.append("Get-NetTCPConnection -State Listen -LocalPort %s -ErrorAction SilentlyContinue | "
                     "ForEach-Object { [pscustomobject]@{p='TCP'; port=$_.LocalPort; pid=$_.OwningProcess} }"
                     % ",".join(str(int(x)) for x in tcp))
    if udp:
        parts.append("Get-NetUDPEndpoint -LocalPort %s -ErrorAction SilentlyContinue | "
                     "ForEach-Object { [pscustomobject]@{p='UDP'; port=$_.LocalPort; pid=$_.OwningProcess} }"
                     % ",".join(str(int(x)) for x in udp))
    script = ("$r = @(%s); $r | ForEach-Object { $n = (Get-Process -Id $_.pid -ErrorAction SilentlyContinue).Name; "
              "[pscustomobject]@{p=$_.p; port=$_.port; pid=$_.pid; name=$n} } | ConvertTo-Json -Compress") % "; ".join(parts)
    data = _ps_json(script) or []
    out = {}
    for d in data:
        if d.get("pid"):
            name = d.get("name") or "?"
            out[(d["p"], int(d["port"]))] = (int(d["pid"]), name if name.endswith(".exe") or name == "?" else name + ".exe")
    return out


def port_message(owners):
    """Phrase claire pour le premier port pris, ou None."""
    for (proto, port), (pid, name) in sorted(owners.items(), key=lambda kv: kv[0][1]):
        return "le port %s %d est deja utilise par le processus %s (numero %d) : ferme-le" % (proto, port, name, pid)
    return None
