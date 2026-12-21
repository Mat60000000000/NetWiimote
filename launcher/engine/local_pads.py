"""Manettes branchees sur le PC de l'hote (« Mes manettes ») : sc2dsu lance ici sert la Steam Controller en DSU sur
127.0.0.1:26760 (manette DSU 0). Rien de propre a un emulateur : l'emulateur lit ce serveur DSU comme un autre.
Le relais des amis sert Cemu sur 127.0.0.1:26761 : pas de conflit.
21/12 : manette Xbox branchee sur ce PC (XInput) : des qu'il y en a une, le lanceur la sert en DSU sur 127.0.0.1:26762
(engine/xinput.py, fil du lanceur, aucune action). La Steam Controller de sc2dsu reste prioritaire (comme avant) ; sans
elle, « Prendre le GamePad avec ma manette » prend la manette Xbox (appareil « Xbox (manette de ce PC) »)."""
import threading
import time

from .friend import DSU_PORT, LAUNCHER_DIR, Proc, find_sc2dsu, image_name, query_dsu_pads, running_images
from . import xinput

LOCAL_ADDR = "127.0.0.1:%d" % DSU_PORT
XBOX_ADDR = "127.0.0.1:%d" % xinput.PORT
POLL = 2.0
SC2DSU_INSTALL = "winget install NightHammer1000.sc2dsu"


def sc2dsu_running():
    exe = find_sc2dsu()
    return bool(running_images() & ({"sc2dsu.exe"} | ({image_name(exe)} if exe else set())))


class LocalPads:
    def __init__(self, cwd=LAUNCHER_DIR, port=DSU_PORT, xbox_port=xinput.PORT, xbox_reader=None, xbox_count=None):
        self._cwd = cwd
        self._port = port
        self._xbox_port = xbox_port
        self._xbox = xinput.LocalServer(xbox_port, reader=xbox_reader)   # lance a la premiere manette Xbox vue
        self._xbox_count = xbox_count or xinput.count_connected         # tests : fausse fonction
        self._xbox_pads = {}           # {numero DSU: 2} des manettes Xbox de ce PC
        self._xbox_error = None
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
        self._xbox.stop()

    def _xbox_tick(self):
        """Manettes Xbox de ce PC : serveur lance a la premiere vue (puis il suit debranchement / rebranchement).
        Port deja pris (un lanceur ami sur ce PC sert deja les Xbox) : on lit ce serveur-la. Jamais d'exception."""
        try:
            if self._xbox.running:
                return self._xbox.pads(), None
            if self._xbox_count() <= 0:
                return {}, None
            r = self._xbox.start()
            if r["ok"]:
                time.sleep(0.05)
                return self._xbox.pads(), None
            return {n: s for n, s in query_dsu_pads(self._xbox_port).items() if s == 2}, None
        except Exception as e:
            return {}, "manette Xbox : %s" % type(e).__name__

    def _loop(self):
        while self._running:
            up = sc2dsu_running()
            pads = query_dsu_pads(self._port) if up else {}
            xpads, xerr = self._xbox_tick()
            with self._lock:
                self._up, self._pads = up, pads
                self._xbox_pads, self._xbox_error = xpads, xerr
                if self._proc is not None and not self._proc.alive():
                    self._proc = None
            self._wake.wait(POLL)
            self._wake.clear()

    def _source(self):
        """(verrou tenu) ("steam" | "xbox" | None, numeros connectes, adresse) : Steam Controller d'abord (comme avant)."""
        sc = sorted(n for n, s in (self._pads or {}).items() if s == 2) if self._up else []
        if sc:
            return "steam", sc, LOCAL_ADDR
        xb = sorted(n for n, s in (self._xbox_pads or {}).items() if s == 2)
        if xb:
            return "xbox", xb, "127.0.0.1:%d" % self._xbox_port
        return None, [], LOCAL_ADDR

    def first_pad(self):
        """Numero DSU de la premiere manette connectee, ou None."""
        with self._lock:
            _, pads, _ = self._source()
        return pads[0] if pads else None

    def state(self):
        with self._lock:
            up, pads, ours, error = self._up, self._pads, self._proc is not None, self._error
            kind, using, addr = self._source()
            xpads = sorted(n for n, s in (self._xbox_pads or {}).items() if s == 2)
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
        if xpads:                                       # 21/12 : manette Xbox de ce PC
            xb = {"level": "ok", "text": "%d manette(s) Xbox branchee(s) (%s)%s" % (
                len(xpads), "127.0.0.1:%d" % self._xbox_port,
                "" if kind == "xbox" else " : la Steam Controller passe d'abord")}
            if kind == "xbox":
                pad = {"level": "ok", "text": "manette Xbox (manette DSU %s, %s)" % (", ".join(map(str, using)), addr)}
        else:
            xb = {"level": "off", "text": "aucune manette Xbox branchee"}
        return {"sc2dsu": sc2, "pad": pad, "running": bool(up) or kind == "xbox", "sc2dsu_up": bool(up), "ours": ours,
                "pads": using, "addr": addr, "kind": kind, "xbox": xb}
