"""Manettes Xbox (360, One, Series ; USB ou Bluetooth) lues par XInput et servies en DSU (21/12/2026).

Lecture : xinput1_4.dll de Windows (repli xinput1_3 / xinput9_1_0), par ctypes : aucune dependance, aucun
telechargement. Jusqu'a 4 manettes (numeros XInput 0 a 3).

Serveur DSU (protocole « cemuhook », comme sc2dsu) sur 127.0.0.1 SEULEMENT (port 26762), dans un fil du lanceur
(LocalServer : aucun processus de plus) :
  - chez l'ami (engine/friend.py) : dsu_agent.py le relaie vers l'hote (--target 127.0.0.1:26762), comme sc2dsu pour la
    Steam Controller ; choisi seulement sans Steam Controller (voir Friend._pad_source) ;
  - chez l'hote (engine/local_pads.py, « Mes manettes ») : Cemu y lit la manette Xbox de l'hote pour le GamePad.
Numeros DSU : la premiere manette branchee prend le 0, la suivante le 1... ; une manette debranchee libere son numero,
rebranchee elle reprend le plus petit numero libre (le GamePad de l'ami suit la manette 0).

Disposition DSU = celle d'une manette PlayStation, a la meme PLACE que les boutons Xbox (comme sc2dsu pour la Steam
Controller) : A = Croix (bas), B = Rond (droite), X = Carre (gauche), Y = Triangle (haut), LB/RB = L1/R1, gachettes =
L2/R2 analogiques (+ bouton numerique au-dela de 30/255, seuil de XInput), Back = Share, Start = Options, clics des
sticks = L3/R3, croix directionnelle. Le profil Cemu du GamePad (« Ami DSU relais », « Hote DSU local ») marche donc
tel quel. Pas de gyroscope : horodatage du mouvement toujours a 0 (Cemu n'integre jamais de mouvement pour elle),
gyro a 0. Pas de bouton Guide (XInput ne le donne pas).
Adresse « MAC » DSU = 4E:57:58:42:00:<numero> (« NWXB ») : l'hote reconnait une manette Xbox (nom « Xbox »).

Vibration (22/12/2026) : le message DSU 0x100003 du Cemu NetWiimote (meme message que pour la Steam Controller :
octet 20 = 1, octet 21 = numero DSU, octet 28 = moteur (0 = les deux, 1 = gauche, 2 = droit), octet 29 = force 0..255)
fait vibrer la manette XInput de CE numero DSU, et elle seule (XInputSetState). Chez l'hote, Cemu l'envoie directement
ici (profil « Hote DSU local ») ; chez l'ami, il passe par le relais de l'hote puis dsu_agent.py --rumble-to-target.
Force limitee a RUMBLE_MAX (75 % des moteurs). Plus de demande depuis RUMBLE_TIMEOUT (1 s ; Cemu la renvoie toutes les
100 ms), manette debranchee, arret du serveur ou du lanceur : vibration remise a 0."""
import atexit
import ctypes
import select
import socket
import struct
import time
import weakref
import zlib

PORT = 26762
MAX_PADS = 4
MAC_PREFIX = b"NWXB"
TRIGGER_THRESHOLD = 30          # XINPUT_GAMEPAD_TRIGGER_THRESHOLD
SUBSCRIBE_FOR = 5.0             # client DSU sans nouvelle demande de donnees depuis 5 s : plus rien ne lui est envoye
POLL = 0.004                    # lecture des manettes branchees : 250 fois par seconde
RESEND = 0.02                   # meme etat : renvoye au moins toutes les 20 ms (Cemu garde le dernier etat)
SCAN_ABSENT = 1.0               # numeros XInput sans manette : regardes une fois par seconde (appel lent sans manette)
MSG_VERSION, MSG_INFO, MSG_DATA = 0x100000, 0x100001, 0x100002
MSG_RUMBLE = 0x100003           # vibration (Cemu NetWiimote), voir plus haut
RUMBLE_TIMEOUT = 1.0            # plus de demande de vibration depuis 1 s : arret
RUMBLE_MAX = 49152              # force maximale des moteurs : 75 % de 65535
ERROR_SUCCESS = 0

# boutons XInput
UP, DOWN, LEFT, RIGHT = 0x0001, 0x0002, 0x0004, 0x0008
START, BACK, LTHUMB, RTHUMB = 0x0010, 0x0020, 0x0040, 0x0080
LB, RB, A, B, X, Y = 0x0100, 0x0200, 0x1000, 0x2000, 0x4000, 0x8000


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short),
                ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short)]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_uint), ("Gamepad", XINPUT_GAMEPAD)]


class XINPUT_VIBRATION(ctypes.Structure):
    _fields_ = [("wLeftMotorSpeed", ctypes.c_ushort), ("wRightMotorSpeed", ctypes.c_ushort)]


def motor_speed(force):
    """Force DSU 0..255 -> vitesse d'un moteur XInput 0..RUMBLE_MAX."""
    return (max(0, min(255, int(force))) * RUMBLE_MAX + 127) // 255


def load_dll():
    """xinput1_4 (Windows 8 et plus), sinon xinput1_3, sinon xinput9_1_0 ; None si aucune (pas Windows)."""
    for name in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
        try:
            return ctypes.WinDLL(name)
        except (OSError, AttributeError):
            continue
    return None


class Reader:
    """Lit les manettes XInput. dll : objet avec XInputGetState(index, byref(XINPUT_STATE)) -> code (tests : fausse
    DLL). Aucune exception ne sort d'ici : DLL absente ou erreur = aucune manette."""

    def __init__(self, dll=None, clock=time.monotonic):
        self._dll = dll if dll is not None else load_dll()
        self._clock = clock
        self._absent_check = {}              # numero XInput sans manette -> prochain essai

    @property
    def available(self):
        return self._dll is not None

    def read(self, index, force=False):
        """dict (buttons, lt, rt, lx, ly, rx, ry) de la manette XInput index, ou None (pas de manette)."""
        if self._dll is None:
            return None
        now = self._clock()
        if not force and now < self._absent_check.get(index, 0.0):
            return None
        try:
            st = XINPUT_STATE()
            code = self._dll.XInputGetState(int(index), ctypes.byref(st))
        except Exception:
            code = -1
        if code != ERROR_SUCCESS:
            self._absent_check[index] = now + SCAN_ABSENT
            return None
        self._absent_check.pop(index, None)
        g = st.Gamepad
        return {"buttons": int(g.wButtons), "lt": int(g.bLeftTrigger), "rt": int(g.bRightTrigger),
                "lx": int(g.sThumbLX), "ly": int(g.sThumbLY), "rx": int(g.sThumbRX), "ry": int(g.sThumbRY)}

    def vibrate(self, index, left, right):
        """Moteurs gauche et droit de la manette XInput index (0..65535, bornes a RUMBLE_MAX). True si accepte.
        Jamais d'exception : DLL absente, manette debranchee ou erreur = False."""
        if self._dll is None:
            return False
        try:
            v = XINPUT_VIBRATION(max(0, min(RUMBLE_MAX, int(left))), max(0, min(RUMBLE_MAX, int(right))))
            return self._dll.XInputSetState(int(index), ctypes.byref(v)) == ERROR_SUCCESS
        except Exception:
            return False

    def connected(self):
        """Numeros XInput des manettes branchees maintenant (lecture forcee des 4)."""
        return [i for i in range(MAX_PADS) if self.read(i, force=True) is not None]


def count_connected(dll=None):
    """Nombre de manettes Xbox branchees (detection « Mon materiel », test de l'ami). Jamais d'exception."""
    try:
        return len(Reader(dll).connected())
    except Exception:
        return 0


def _axis(v):
    """-32768..32767 -> 0..255 (128 = centre)."""
    return max(0, min(255, (int(v) + 32768) >> 8))


def dsu_fields(pad):
    """Etat XInput -> (octet boutons 1, octet boutons 2, lx, ly, rx, ry, 12 octets analogiques) DSU.
    Haut du stick = 255 (convention DSU, Cemu : axe y positif vers le haut)."""
    b = pad["buttons"]
    b1 = ((b & BACK) and 0x01) | ((b & LTHUMB) and 0x02) | ((b & RTHUMB) and 0x04) | ((b & START) and 0x08) | \
         ((b & UP) and 0x10) | ((b & RIGHT) and 0x20) | ((b & DOWN) and 0x40) | ((b & LEFT) and 0x80)
    lt, rt = pad["lt"], pad["rt"]
    b2 = ((lt > TRIGGER_THRESHOLD) and 0x01) | ((rt > TRIGGER_THRESHOLD) and 0x02) | ((b & LB) and 0x04) | \
         ((b & RB) and 0x08) | ((b & Y) and 0x10) | ((b & B) and 0x20) | ((b & A) and 0x40) | ((b & X) and 0x80)
    on = lambda m: 255 if b & m else 0
    analog = bytes([on(LEFT), on(DOWN), on(RIGHT), on(UP),          # croix : gauche, bas, droite, haut
                    on(Y), on(B), on(A), on(X),                     # Triangle, Rond, Croix, Carre
                    on(RB), on(LB), rt, lt])                        # R1, L1, R2, L2
    return int(b1), int(b2), _axis(pad["lx"]), _axis(pad["ly"]), _axis(pad["rx"]), _axis(pad["ry"]), analog


def _header(body, server_id):
    pkt = bytearray(b"DSUS" + struct.pack("<HHII", 1001, len(body), 0, server_id) + body)
    pkt[8:12] = struct.pack("<I", zlib.crc32(bytes(pkt)) & 0xFFFFFFFF)
    return bytes(pkt)


def mac(slot):
    return MAC_PREFIX + bytes([0, slot & 0xFF])


def port_info(slot, connected):
    """11 octets : numero, etat (2 = connectee), modele (1 = sans gyro), connexion (1), adresse, batterie (5 = pleine)."""
    if not connected:
        return bytes([slot, 0, 0, 0]) + bytes(6) + bytes([0])
    return bytes([slot, 2, 1, 1]) + mac(slot) + bytes([5])


def info_packet(slot, connected, server_id):
    return _header(struct.pack("<I", MSG_INFO) + port_info(slot, connected) + b"\x00", server_id)


def version_packet(server_id):
    return _header(struct.pack("<IH", MSG_VERSION, 1001), server_id)


def data_packet(slot, number, pad, server_id):
    """Paquet de donnees DSU (100 octets) d'une manette Xbox connectee."""
    b1, b2, lx, ly, rx, ry, analog = dsu_fields(pad)
    body = (struct.pack("<I", MSG_DATA) + port_info(slot, True) + b"\x01" + struct.pack("<I", number & 0xFFFFFFFF)
            + bytes([b1, b2, 0, 0, lx, ly, rx, ry]) + analog + bytes(12)      # Guide, pave tactile : rien
            + struct.pack("<Q", 0)                                            # pas de mouvement (pas de gyroscope)
            + struct.pack("<3f", 0.0, -1.0, 0.0) + struct.pack("<3f", 0.0, 0.0, 0.0))
    return _header(body, server_id)


_SERVERS = weakref.WeakSet()    # serveurs vivants : vibration remise a 0 a la sortie du lanceur (atexit)


@atexit.register
def _stop_all_rumble():
    for srv in list(_SERVERS):
        srv.stop_rumble()


class Server:
    """Serveur DSU des manettes Xbox. send(paquet, adresse) envoie ; tick(now) lit les manettes et envoie aux abonnes."""

    def __init__(self, reader, send, server_id=None, clock=time.monotonic, log=print):
        self._reader, self._send, self._clock, self._log = reader, send, clock, log
        self.server_id = server_id if server_id is not None else (int(time.time()) & 0x7FFFFFFF) | 1
        self.slots = {}                 # numero XInput -> numero DSU
        self.pads = {}                  # numero DSU -> dernier etat lu
        self._numbers = {}              # numero DSU -> numero de paquet
        self._sent = {}                 # (client, numero DSU) -> (etat, moment)
        self.clients = {}               # adresse -> {"until": moment, "slots": set ou None (toutes)}
        self._summary = None
        self.rumble = {}                # numero XInput -> {"left", "right", "last"} : vibration demandee
        self._applied = {}              # numero XInput -> (gauche, droit) envoye a la manette (absent = 0)
        self._rumble_logged = False
        _SERVERS.add(self)

    # -- demandes des clients (Cemu, ou l'agent DSU qui relaie Cemu)
    def handle(self, data, addr):
        try:
            if len(data) < 20 or data[:4] != b"DSUC":
                return
            kind = struct.unpack_from("<I", data, 16)[0]
            now = self._clock()
            if kind == MSG_VERSION:
                self._send(version_packet(self.server_id), addr)
            elif kind == MSG_INFO and len(data) >= 24:
                count = max(0, min(struct.unpack_from("<i", data, 20)[0], 4))
                for s in data[24:24 + count]:
                    if s < MAX_PADS:
                        self._send(info_packet(s, s in self.pads, self.server_id), addr)
            elif kind == MSG_DATA:
                flags = data[20] if len(data) > 20 else 0
                slot = data[21] if len(data) > 21 else 0
                c = self.clients.setdefault(addr, {"until": 0.0, "slots": set()})
                c["until"] = now + SUBSCRIBE_FOR
                if flags == 1 and c["slots"] is not None:
                    c["slots"].add(slot)
                else:
                    c["slots"] = None                       # toutes les manettes (par adresse : on ne trie pas)
            elif kind == MSG_RUMBLE:
                self._on_rumble(data, now)
        except Exception:
            pass

    # -- vibration (message 0x100003)
    def _on_rumble(self, data, now):
        """Seulement par numero (octet 20 = 1) et seulement la manette de ce numero DSU ; inconnu : ignore."""
        if len(data) < 30 or data[20] != 1:
            return
        index = next((i for i, s in self.slots.items() if s == data[21]), None)
        if index is None:
            return
        motor, speed = data[28], motor_speed(data[29])
        r = self.rumble.setdefault(index, {"left": 0, "right": 0, "last": now})
        if motor in (0, 1):
            r["left"] = speed
        if motor in (0, 2):
            r["right"] = speed
        r["last"] = now
        if speed and not self._rumble_logged:            # journal : une seule ligne, a la premiere vibration
            self._rumble_logged = True
            try:
                self._log("manettes Xbox : vibration demandee par le jeu (DSU %d)" % data[21])
            except Exception:
                pass
        self._apply_rumble(now)

    def _apply_rumble(self, now):
        """Envoie aux manettes la vibration voulue, seulement quand elle change. 0 si plus de demande depuis
        RUMBLE_TIMEOUT ou si la manette est debranchee."""
        for index in set(self.rumble) | set(self._applied):
            r = self.rumble.get(index)
            if r is not None and (index not in self.slots or now - r["last"] >= RUMBLE_TIMEOUT):
                del self.rumble[index]                       # debranchee ou sans nouvelles : oubliee
                r = None
            want = (r["left"], r["right"]) if r is not None else (0, 0)
            if want == self._applied.get(index, (0, 0)):
                continue
            ok = self._reader.vibrate(index, *want)
            if want == (0, 0):
                self._applied.pop(index, None)               # arret : jamais redemande (debranchee : refuse, normal)
            elif ok:
                self._applied[index] = want
            # refus d'une vibration : redemande au prochain tour tant que la demande est fraiche

    def stop_rumble(self):
        """Tout a 0 (arret du serveur, du lanceur). Jamais d'exception."""
        try:
            for index in set(self.rumble) | set(self._applied):
                self._reader.vibrate(index, 0, 0)
            self.rumble.clear()
            self._applied.clear()
        except Exception:
            pass

    # -- lecture des manettes et envoi
    def poll(self):
        """Lit les 4 numeros XInput ; met a jour la correspondance XInput -> DSU. Renvoie True si elle a change."""
        before = dict(self.slots)
        for i in range(MAX_PADS):
            pad = self._reader.read(i)
            if pad is None:
                if i in self.slots:                          # debranchee : son numero DSU est libere
                    s = self.slots.pop(i)
                    self.pads.pop(s, None)
                continue
            if i not in self.slots:                          # branchee : le plus petit numero DSU libre
                free = [s for s in range(MAX_PADS) if s not in self.slots.values()]
                if not free:
                    continue
                self.slots[i] = free[0]
            self.pads[self.slots[i]] = pad
        changed = before != self.slots
        if changed:
            self._report()
        return changed

    def _report(self):
        text = ("manettes Xbox : %d branchee(s) (%s)" % (len(self.slots), ", ".join(
            "XInput %d -> DSU %d" % (i, s) for i, s in sorted(self.slots.items())))) if self.slots else \
            "manettes Xbox : aucune branchee"
        if text != self._summary:                            # journal : seulement quand ca change
            self._summary = text
            try:
                self._log(text)
            except Exception:
                pass

    def tick(self):
        now = self._clock()
        self.poll()
        self._apply_rumble(now)
        for addr in [a for a, c in self.clients.items() if c["until"] < now]:
            del self.clients[addr]
            for k in [k for k in self._sent if k[0] == addr]:
                del self._sent[k]
        for addr, c in list(self.clients.items()):
            for slot, pad in sorted(self.pads.items()):
                if c["slots"] is not None and slot not in c["slots"]:
                    continue
                last = self._sent.get((addr, slot))
                if last is not None and last[0] == pad and now - last[1] < RESEND:
                    continue
                n = self._numbers.get(slot, 0) + 1
                self._numbers[slot] = n
                try:
                    self._send(data_packet(slot, n, pad, self.server_id), addr)
                except Exception:
                    pass
                self._sent[(addr, slot)] = (pad, now)




class LocalServer:
    """Le serveur DSU des manettes Xbox, dans un fil du lanceur (ami pendant la session, hote des qu'une manette Xbox
    est branchee). 127.0.0.1 seulement. start() -> {"ok", "message"} ; port deja pris : ok False, rien ne plante."""

    def __init__(self, port=PORT, reader=None, log=None):
        self.port = int(port)
        self._reader = reader
        self._log = log or (lambda t: None)
        self._sock = None
        self._thread = None
        self._stop = None
        self.server = None
        self.error = None

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        import threading
        if self.running:
            return {"ok": True, "message": "serveur des manettes Xbox deja lance"}
        reader = self._reader or Reader()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("127.0.0.1", self.port))
        except OSError as e:
            sock.close()
            self.error = "port 127.0.0.1:%d deja pris (%s)" % (self.port, e)
            return {"ok": False, "message": self.error}
        self._sock, self.error = sock, None
        self._stop = threading.Event()

        def send(pkt, addr):
            try:
                sock.sendto(pkt, addr)
            except OSError:
                pass

        self.server = Server(reader, send, log=self._log)
        self.server.poll()
        self._thread = threading.Thread(target=self._run, args=(sock, self.server, self._stop), name="XboxDSU",
                                        daemon=True)
        self._thread.start()
        return {"ok": True, "message": "serveur des manettes Xbox lance (127.0.0.1:%d)" % self.port}

    @staticmethod
    def _run(sock, srv, stop):
        next_poll = 0.0
        try:
            while not stop.is_set():
                wait = max(0.0, min(POLL, next_poll - time.monotonic()))
                try:
                    ready, _, _ = select.select([sock], [], [], wait)
                except (OSError, ValueError):
                    break
                if ready:
                    try:
                        data, addr = sock.recvfrom(1024)
                    except OSError:
                        data, addr = None, None          # ConnectionReset sous Windows : ignore
                    if data and addr and addr[0] == "127.0.0.1":
                        srv.handle(data, addr)
                if time.monotonic() >= next_poll:
                    next_poll = time.monotonic() + POLL
                    try:
                        srv.tick()
                    except Exception:
                        pass                              # une erreur de lecture ne tue jamais le serveur
        finally:
            srv.stop_rumble()                             # arret : aucune manette ne reste en train de vibrer
            try:
                sock.close()
            except OSError:
                pass

    def stop(self):
        stop, thread = self._stop, self._thread
        self._thread = None
        if stop is not None:
            stop.set()
        if thread is not None:
            thread.join(1.0)
        if self.server is not None:
            self.server.stop_rumble()                     # au cas ou le fil ne se serait pas arrete a temps

    def pads(self):
        """{numero DSU: 2} des manettes Xbox branchees (vide si le serveur est arrete)."""
        srv = self.server
        if srv is None or not self.running:
            return {}
        return {s: 2 for s in dict(srv.pads)}
