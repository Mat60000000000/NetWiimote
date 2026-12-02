"""Processus surveilles (ffmpeg, MediaMTX) : lancement sans fenetre, dernieres lignes de sortie, arret propre,
et nettoyage des processus laisses par un lanceur qui aurait plante (numeros notes dans config\\stream_pids.json)."""
import collections
import json
import os
import subprocess
import threading
import time

from .tools import NO_WINDOW


class PidFile:
    """Numeros des processus lances par le lanceur, pour les arreter au demarrage suivant s'il a plante."""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()

    def _read(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(self.path + ".tmp", self.path)
        except OSError:
            pass

    def set(self, name, pid, image):
        with self._lock:
            data = self._read()
            if pid is None:
                data.pop(name, None)
            else:
                data[name] = {"pid": pid, "image": image}
            self._write(data)

    def clear(self):
        with self._lock:
            self._write({})

    def kill_leftovers(self):
        """Arrete les processus notes qui tournent encore (seulement si le numero correspond toujours au meme programme)."""
        with self._lock:
            data = self._read()
            killed = []
            for name, e in data.items():
                pid, image = e.get("pid"), (e.get("image") or "").lower()
                if not pid or not image:
                    continue
                try:
                    out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"], capture_output=True,
                                         text=True, timeout=5, creationflags=NO_WINDOW).stdout.lower()
                except (OSError, subprocess.SubprocessError):
                    continue
                if '"%s"' % image in out:
                    subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=NO_WINDOW)
                    killed.append("%s (%d)" % (name, pid))
            self._write({})
            return killed


class Managed:
    """Un processus externe : start(), alive(), stop(), tail()."""

    def __init__(self, name, pidfile=None, keep_lines=60):
        self.name = name
        self._pidfile = pidfile
        self._proc = None
        self._lines = collections.deque(maxlen=keep_lines)
        self._lock = threading.Lock()
        self.started_at = 0.0
        self.exit_code = None

    def start(self, cmd, cwd=None):
        self.stop()
        self._lines.clear()
        self.exit_code = None
        self._proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      creationflags=NO_WINDOW)
        self.started_at = time.time()
        if self._pidfile:
            self._pidfile.set(self.name, self._proc.pid, os.path.basename(cmd[0]))
        threading.Thread(target=self._read, args=(self._proc,), name="out-" + self.name, daemon=True).start()

    def _read(self, proc):
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                with self._lock:
                    self._lines.append(line)

    def alive(self):
        if self._proc is None:
            return False
        code = self._proc.poll()
        if code is not None:
            self.exit_code = code
            return False
        return True

    def ran_for(self):
        return time.time() - self.started_at if self._proc else 0.0

    def stop(self, quit_key=None, timeout=3.0):
        """Arret : d'abord poliment (touche quit_key sur l'entree, ex. 'q' pour ffmpeg), puis de force."""
        proc, self._proc = self._proc, None
        if proc is None:
            return
        if proc.poll() is None:
            try:
                if quit_key:
                    proc.stdin.write(quit_key.encode())
                    proc.stdin.flush()
                    proc.wait(timeout)
            except (OSError, subprocess.TimeoutExpired):
                pass
            if proc.poll() is None:
                proc.kill()
                try:
                    proc.wait(timeout)
                except subprocess.TimeoutExpired:
                    pass
        self.exit_code = proc.poll()
        if self._pidfile:
            self._pidfile.set(self.name, None, None)

    def tail(self, n=5):
        with self._lock:
            return list(self._lines)[-n:]


def cleanup_orphans(mediamtx_exe, config_path, rtsp_port, dry_run=False):
    """Arrete les mediamtx.exe / ffmpeg.exe de la diffusion laisses par un lanceur hote ferme ou plante.
    Reconnus par leur chemin complet, rien d'autre n'est touche :
      mediamtx.exe : l'exe de CE lanceur (chemin complet) ou notre config/mediamtx.yml dans la ligne de commande ;
      ffmpeg.exe   : envoie a notre MediaMTX (rtsp://127.0.0.1:<port RTSP>/ dans la ligne de commande).
    Orphelin = son parent n'est plus un lanceur NetWiimote vivant (ceux d'un autre lanceur hote ouvert sont gardes).
    Renvoie (arretes, gardes) : listes de "nom (numero)"."""
    from .. import procs
    allp = procs.all_processes()
    if allp is None:
        return [], []
    by_pid = {p["pid"]: p for p in allp}
    exe = os.path.normcase(os.path.abspath(mediamtx_exe)) if mediamtx_exe else None
    cfg = os.path.normcase(os.path.abspath(config_path))
    rtsp = "rtsp://127.0.0.1:%d/" % rtsp_port
    me = os.getpid()
    killed, kept = [], []
    for p in allp:
        name = p["name"].lower()
        if name == "mediamtx.exe":
            ours = (exe and os.path.normcase(p["path"]) == exe) or cfg in os.path.normcase(p["cmd"])
        elif name == "ffmpeg.exe":
            ours = rtsp in p["cmd"]
        else:
            continue
        if not ours or p["parent"] == me:
            continue
        label = "%s (%d)" % (p["name"], p["pid"])
        parent = by_pid.get(p["parent"])
        if parent is not None and procs.is_launcher(parent):
            kept.append(label)                            # un autre lanceur hote ouvert : on n'y touche pas
            continue
        if dry_run or procs.kill_tree(p["pid"]):
            killed.append(label)
    return killed, kept
