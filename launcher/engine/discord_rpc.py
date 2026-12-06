r"""Beta : client Discord (Rich Presence + invitations), sans aucune dependance (tube \\.\pipe\discord-ipc-N, struct,
json, ctypes). Meme logique de tube que outils_essais\discord_rpc\essai_discord.py (teste en vrai le 06/12/2026) :
  - UN SEUL fil : on lit seulement quand des octets sont la (PeekNamedPipe), puis lecture bloquante de l'en-tete
    (8 octets petit-boutiste : opcode, longueur) et de la longueur annoncee ; les ecritures (un seul envoi par message)
    se font entre deux lectures. (Un fil bloque en lecture empechait l'envoi : Discord fermait avec 1006.)
  - tubes discord-ipc-0 a 9, le premier qui s'ouvre.
DiscordRpc.update(enabled, activity, join) ne bloque jamais (il note ce qui est voulu) ; un fil a part (daemon) fait le
reste : connexion, poignee de main, SET_ACTIVITY, SUBSCRIBE ACTIVITY_JOIN, PING/PONG. Discord absent ou connexion
perdue : nouvel essai silencieux toutes les 15 s. Aucune exception ne sort d'ici. ACTIVITY_JOIN_REQUEST (demande
pour rejoindre sans invitation) est ignore : invitations explicites seulement. Le secret n'est jamais ecrit nulle part
(ni etat, ni journal) : il va seulement a on_join."""
import json
import os
import struct
import threading
import time
import uuid

CLIENT_ID = "1579251571752050708"           # en CHAINE (Discord refuse un nombre)
PIPE = r"\\.\pipe\discord-ipc-%d"
RETRY = 15.0                                # Discord absent / connexion perdue : nouvel essai toutes les 15 s
READY_WAIT = 10.0                           # poignee de main envoyee : READY attendu au plus 10 s
TICK = 0.2
OP_HANDSHAKE, OP_FRAME, OP_CLOSE, OP_PING, OP_PONG = 0, 1, 2, 3, 4


def encode(op, payload):
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return struct.pack("<II", op, len(data)) + data


def read_exact(stream, n):
    buf = b""
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            raise EOFError("Discord a ferme la connexion")
        buf += chunk
    return buf


def read_message(stream):
    op, length = struct.unpack("<II", read_exact(stream, 8))
    data = read_exact(stream, length) if length else b""
    try:
        return op, (json.loads(data.decode("utf-8")) if data else {})
    except ValueError:
        return op, {}


def handshake(client_id=CLIENT_ID):
    return {"v": 1, "client_id": client_id}


def set_activity(pid, activity):
    """activity None : efface le statut."""
    args = {"pid": pid}
    if activity is not None:
        args["activity"] = activity
    return {"cmd": "SET_ACTIVITY", "nonce": str(uuid.uuid4()), "args": args}


def subscribe(evt, on=True):
    return {"cmd": "SUBSCRIBE" if on else "UNSUBSCRIBE", "evt": evt, "nonce": str(uuid.uuid4()), "args": {}}


class PipeStream:
    """Tube nomme ouvert en binaire sans tampon ; available() = octets en attente (PeekNamedPipe, ne bloque jamais)."""

    def __init__(self, path):
        import ctypes
        import msvcrt
        from ctypes import wintypes
        self.f = open(path, "r+b", buffering=0)
        self._h = msvcrt.get_osfhandle(self.f.fileno())
        self._k32, self._ct, self._wt = ctypes.windll.kernel32, ctypes, wintypes

    def available(self):
        n = self._wt.DWORD(0)
        if not self._k32.PeekNamedPipe(self._wt.HANDLE(self._h), None, 0, None, self._ct.byref(n), None):
            raise EOFError("tube ferme par Discord")
        return n.value

    def read(self, n):
        return self.f.read(n)

    def write(self, data):
        n = self.f.write(data)                    # un seul envoi pour tout le message
        if n != len(data):
            raise OSError("ecriture incomplete")

    def close(self):
        try:
            self.f.close()
        except OSError:
            pass


def open_pipe(pattern=PIPE):
    """Premier tube discord-ipc-0..9 qui s'ouvre, sinon None (Discord pas lance)."""
    for i in range(10):
        try:
            return PipeStream(pattern % i)
        except OSError:
            continue
    return None


class DiscordRpc:
    def __init__(self, client_id=CLIENT_ID, on_join=None, opener=None, clock=time.monotonic, retry=RETRY,
                 ready_wait=READY_WAIT, thread=True, pid=None):
        self._client_id = client_id
        self.on_join = on_join
        self._opener = opener or open_pipe
        self._clock, self._retry, self._ready_wait = clock, retry, ready_wait
        self._use_thread = thread
        self._pid = pid or os.getpid()
        self._lock = threading.Lock()
        self._enabled, self._activity, self._join = False, None, False      # ce qui est voulu
        self._s = None                    # tube ouvert
        self._ready = False
        self._deadline = 0.0              # READY attendu avant ce moment
        self._sent_activity = None        # dernier statut envoye (None : rien / efface)
        self._activity_sent = False
        self._subscribed = False
        self._next_try = 0.0
        self._error = None                # derniere erreur (texte court, jamais de secret)
        self._stop = threading.Event()
        self._thread = None

    # ---- appele par le lanceur (ne bloque jamais, aucune exception) ----
    def update(self, enabled, activity=None, join=False):
        try:
            with self._lock:
                if enabled and not self._enabled:
                    self._next_try = 0.0          # case cochee : essai tout de suite
                self._enabled, self._activity, self._join = bool(enabled), activity, bool(join)
            if enabled and self._use_thread and self._thread is None and not self._stop.is_set():
                self._thread = threading.Thread(target=self._run, name="DiscordRpc", daemon=True)
                self._thread.start()
        except Exception:
            pass

    def state(self):
        with self._lock:
            return {"enabled": self._enabled, "connected": self._s is not None, "ready": self._ready,
                    "error": self._error}

    def close(self):
        try:
            self._stop.set()
            with self._lock:
                self._enabled = False
            self._disconnect(retry=False)
        except Exception:
            pass

    # ---- fil ----
    def _run(self):
        while not self._stop.wait(TICK):
            self.tick()

    def _disconnect(self, retry=True, error=None):
        s, self._s = self._s, None
        self._ready, self._subscribed, self._activity_sent, self._sent_activity = False, False, False, None
        if error is not None:
            self._error = error
        if retry:
            self._next_try = self._clock() + self._retry
        if s is not None:
            try:
                s.close()
            except Exception:
                pass

    def _send(self, op, payload):
        self._s.write(encode(op, payload))

    def tick(self):
        """Un pas : (de)connexion, envois en attente, messages arrives. Aucune exception."""
        try:
            with self._lock:
                enabled, activity, join = self._enabled, self._activity, self._join
            now = self._clock()
            if not enabled:
                if self._s is not None:
                    self._disconnect(retry=False)       # Discord efface le statut a la deconnexion
                return
            if self._s is None:
                if now < self._next_try:
                    return
                s = self._opener()
                if s is None:
                    self._next_try = now + self._retry
                    self._error = "Discord pas lancé"
                    return
                self._s, self._ready, self._deadline = s, False, now + self._ready_wait
                self._send(OP_HANDSHAKE, handshake(self._client_id))
            for _ in range(20):                           # messages deja arrives
                if self._s is None or self._s.available() < 8:
                    break
                self._handle(*read_message(self._s))
            if self._s is None:
                return
            if not self._ready:
                if self._clock() >= self._deadline:
                    self._disconnect(error="Discord n'a pas répondu à la poignée de main")
                return
            if not self._activity_sent or activity != self._sent_activity:
                self._send(OP_FRAME, set_activity(self._pid, activity))
                self._sent_activity, self._activity_sent = activity, True
            if join != self._subscribed:
                self._send(OP_FRAME, subscribe("ACTIVITY_JOIN", join))
                self._subscribed = join
        except Exception as e:
            try:
                self._disconnect(error="connexion à Discord perdue (%s)" % type(e).__name__)
            except Exception:
                pass

    def _handle(self, op, msg):
        if op == OP_PING:
            self._send(OP_PONG, msg)
            return
        if op == OP_CLOSE:
            code = msg.get("code") if isinstance(msg, dict) else None
            self._disconnect(error="Discord a fermé la connexion (%s)" % code)
            return
        if not isinstance(msg, dict):
            return
        cmd, evt, data = msg.get("cmd"), msg.get("evt"), msg.get("data")
        if evt == "ERROR":
            d = data if isinstance(data, dict) else {}
            self._error = "Discord a refusé %s (%s)" % (cmd, str(d.get("message") or d.get("code") or "?")[:120])
        elif cmd == "DISPATCH" and evt == "READY":
            self._ready, self._error = True, None
        elif cmd == "DISPATCH" and evt == "ACTIVITY_JOIN":
            secret = (data or {}).get("secret") if isinstance(data, dict) else None
            if self.on_join is not None:
                try:
                    self.on_join(secret)
                except Exception:
                    pass
        # ACTIVITY_JOIN_REQUEST, ACTIVITY_SPECTATE, reponses aux commandes : ignores
