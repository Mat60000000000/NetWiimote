"""Manettes branchees sur le PC de l'hote (« Mes manettes ») : sc2dsu lance ici sert la Steam Controller en DSU sur
127.0.0.1:26760 (manette DSU 0). Rien de propre a un emulateur : l'emulateur lit ce serveur DSU comme un autre.
Le relais des amis sert Cemu sur 127.0.0.1:26761 : pas de conflit."""
import threading
import time

from .friend import DSU_PORT, LAUNCHER_DIR, Proc, find_sc2dsu, image_name, query_dsu_pads, running_images

LOCAL_ADDR = "127.0.0.1:%d" % DSU_PORT
POLL = 2.0
SC2DSU_INSTALL = "winget install NightHammer1000.sc2dsu"


def sc2dsu_running():
    exe = find_sc2dsu()
    return bool(running_images() & ({"sc2dsu.exe"} | ({image_name(exe)} if exe else set())))


class LocalPads:
    def __init__(self, cwd=LAUNCHER_DIR, port=DSU_PORT):
        self._cwd = cwd
        self._port = port
        self._lock = threading.Lock()
        self._proc = None              # sc2dsu lance par nous (Proc) ; None s'il tourne deja ou s'il est arrete
        self._error = None
        self._up = None                # sc2dsu tourne (lance par nous ou non)
        self._pads = None              # {numero: etat} d'apres sc2dsu (2 = connectee)
        self._running = True
        self._wake = threading.Event()
        threading.Thread(target=self._loop, name="LocalPads", daemon=True).start()

    def start(self):
        if sc2dsu_running():
            with self._lock:
                self._error = None
            self._wake.set()
            return {"ok": True, "message": "sc2dsu tourne deja sur ce PC : je l'utilise"}
        exe = find_sc2dsu()
        if exe is None:
            with self._lock:
                self._error = "sc2dsu introuvable : relance le setup NetWiimote et coche « sc2dsu », puis relance le lanceur"
            return {"ok": False, "message": self._error}
        try:
            proc = Proc([exe], self._cwd, new_console=True)      # fenetre separee, comme chez l'ami
        except OSError as e:
            with self._lock:
                self._error = "sc2dsu n'a pas pu etre lance : %s" % e
            return {"ok": False, "message": self._error}
        with self._lock:
            self._proc, self._error = proc, None
        self._wake.set()
        return {"ok": True, "message": "sc2dsu lance sur ce PC (la manette apparait en quelques secondes)"}

    def stop(self):
        """Arrete sc2dsu seulement s'il a ete lance par le lanceur."""
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is None:
            return {"ok": False, "message": "sc2dsu n'a pas ete lance par le lanceur : ferme sa fenetre toi-meme"}
        proc.stop()
        self._wake.set()
        return {"ok": True, "message": "sc2dsu arrete"}

    def close(self):
        self._running = False
        self._wake.set()
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is not None:
            proc.stop()

    def _loop(self):
        while self._running:
            up = sc2dsu_running()
            pads = query_dsu_pads(self._port) if up else {}
            with self._lock:
                self._up, self._pads = up, pads
                if self._proc is not None and not self._proc.alive():
                    self._proc = None
            self._wake.wait(POLL)
            self._wake.clear()

    def first_pad(self):
        """Numero DSU de la premiere manette connectee, ou None."""
        with self._lock:
            pads = self._pads or {}
        connected = sorted(n for n, s in pads.items() if s == 2)
        return connected[0] if connected else None

    def state(self):
        with self._lock:
            up, pads, ours, error = self._up, self._pads, self._proc is not None, self._error
        connected = sorted(n for n, s in (pads or {}).items() if s == 2)
        if error and not up:
            sc2 = {"level": "error", "text": error}
        elif up is None:
            sc2 = {"level": "wait", "text": "verification..."}
        elif up:
            sc2 = {"level": "ok", "text": "lance par le lanceur" if ours else "deja lance (je ne le fermerai pas)"}
        else:
            sc2 = {"level": "off", "text": "arrete"}
        if not up:
            pad = {"level": "off", "text": "-"}
        elif not pads:
            pad = {"level": "wait", "text": "sc2dsu ne repond pas encore"}
        elif connected:
            pad = {"level": "ok", "text": "Steam Controller detectee (manette DSU %s, %s)" % (
                ", ".join(map(str, connected)), LOCAL_ADDR)}
        else:
            pad = {"level": "wait", "text": "aucune manette : Steam Controller allumee ? un seul sc2dsu ouvert ?"}
        return {"sc2dsu": sc2, "pad": pad, "running": bool(up), "ours": ours, "pads": connected, "addr": LOCAL_ADDR}
