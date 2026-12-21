"""Relais DSU cote hote (meme logique que dsu_relay_host.py), en arriere-plan, sans affichage.

  ami   : dsu_agent.py --> UDP listen (HELLO = octet 0, DATA = octet 1 + paquet DSU)
  Cemu  : profil DSU sur l'adresse cemu (127.0.0.1:26761)
Le numero DSU de l'ami (friend_slot chez sc2dsu) apparait dans Cemu sous le numero slot ; CRC32 recalcules.

Plusieurs amis : le relais garde tous les agents admis (code de session), mais un seul est ACTIF : seule sa manette va
a Cemu, et seul lui recoit les demandes de Cemu. Les autres attendent. Le tout premier ami arrive devient actif ; le
meme PC que l'actif reprend sa place s'il relance son agent (actif muet depuis LOST s). Quand l'actif part (ou est
retire), le GamePad ne passe JAMAIS tout seul a un autre ami : il reste libre pour l'hote (retour automatique, voir
core.GP_RETURN_AFTER) ; l'hote le redonne avec set_active (bouton « Donner le GamePad »).

Etat neutre : Cemu garde indefiniment le dernier etat recu d'une manette DSU (le personnage continue d'avancer). Le
relais envoie donc a Cemu une manette au repos (boutons relaches, sticks au centre, gyro a 0) a chaque bascule, quand
l'ami actif n'envoie plus rien depuis SILENT s (renvoye chaque seconde tant qu'il se tait), quand l'actif est oublie,
et sur demande (neutral(), quand l'hote reprend ou redonne le GamePad).

Test de connexion (bouton de l'ami) : TEST = octet 2 + identifiant (8 octets) + numero + heure. Renvoye tel quel a
l'expediteur et compte par identifiant (test_count) ; n'en fait jamais un agent (la vraie manette n'est pas derangee).
"""
import select
import socket
import struct
import threading
import time
import zlib

XBOX_MAC = b"NWXB"       # 21/12 : manette Xbox de l'ami (engine/xinput.py, adresse DSU 4E:57:58:42:00:N)

HELLO, DATA, TEST = b"\x00", b"\x01", b"\x02"
TEST_MAX = 400    # paquets de test comptes au plus par identifiant (au dela : ni renvoyes ni comptes)
MSG_INFO, MSG_DATA = 0x100001, 0x100002
MSG_RUMBLE = 0x100003   # Cemu NetWiimote -> agent de l'ami : vibration d'une manette (octet 21 = numero, 29 = force)
ALIVE = 3.0       # agent vivant : un paquet recu depuis moins de 3 s
LOST = 10.0       # actif muet depuis 10 s : son PC peut reprendre la place (agent relance), jamais un autre ami
FORGET = 30.0     # agent oublie (plus affiche)
SILENT = 1.5      # actif sans donnees manette depuis 1,5 s : Cemu recoit l'etat neutre
NEUTRAL_REPEAT = 1.0


def pad_kind(data):
    """Message d'un agent -> "xbox" (paquet de donnees d'une manette Xbox), "dsu" (autre manette), None (autre)."""
    if len(data) < 33 or data[:1] != DATA or data[1:5] != b"DSUS" or struct.unpack_from("<I", data, 17)[0] != MSG_DATA:
        return None
    return "xbox" if data[25:29] == XBOX_MAC else "dsu"


def parse_addr(a):
    h, p = a.rsplit(":", 1)
    return h, int(p)


def fix_crc(pkt):
    pkt[8:12] = b"\x00\x00\x00\x00"
    pkt[8:12] = struct.pack("<I", zlib.crc32(bytes(pkt)) & 0xFFFFFFFF)
    return bytes(pkt)


def from_cemu(data, slot, friend):
    """Cemu -> ami : numero slot -> numero friend. None = ne pas transmettre."""
    if len(data) < 20 or data[:4] != b"DSUC":
        return data
    pkt = bytearray(data)
    kind = struct.unpack_from("<I", pkt, 16)[0]
    if kind == MSG_INFO and len(pkt) >= 28:
        count = min(struct.unpack_from("<i", pkt, 20)[0], 4)
        if slot not in pkt[24:24 + max(count, 0)]:
            return None
        struct.pack_into("<i", pkt, 20, 1)
        pkt[24:28] = bytes([friend, 0, 0, 0])
        return fix_crc(pkt)
    if kind == MSG_DATA and len(pkt) >= 22 and pkt[20] == 1:   # demande par numero
        if pkt[21] != slot:
            return None
        pkt[21] = friend
        return fix_crc(pkt)
    if kind == MSG_RUMBLE:                                     # vibration : seulement l'ami de cette place
        if len(pkt) < 30 or pkt[20] != 1 or pkt[21] != slot:
            return None
        pkt[21] = friend
        return fix_crc(pkt)
    return data


def to_cemu(data, slot, friend):
    """ami -> Cemu : numero friend -> numero slot. Renvoie (paquet ou None, numero vu)."""
    if len(data) < 21 or data[:4] != b"DSUS":
        return data, None
    kind = struct.unpack_from("<I", data, 16)[0]
    if kind not in (MSG_INFO, MSG_DATA):
        return data, None
    seen = data[20]
    if seen != friend:
        return None, seen
    pkt = bytearray(data)
    pkt[20] = slot
    return fix_crc(pkt), seen


def neutral_packet(last, number_step=1, elapsed_us=0, slot=0):
    """Paquet DSU 'manette au repos' pour Cemu : copie du dernier paquet envoye (meme manette, meme numero, meme
    gravite) avec boutons relaches, sticks au centre, gachettes et pave tactile a 0, gyro a 0. Sans dernier paquet :
    un paquet complet (manette connectee, a plat)."""
    if last is not None and len(last) >= 100:
        pkt = bytearray(last)
    else:
        pkt = bytearray(100)
        pkt[0:4] = b"DSUS"
        struct.pack_into("<HH", pkt, 4, 1001, 84)
        struct.pack_into("<I", pkt, 16, MSG_DATA)
        pkt[20], pkt[21], pkt[22], pkt[23], pkt[30], pkt[31] = slot, 2, 2, 1, 5, 1   # connectee, manette, pleine, active
        struct.pack_into("<3f", pkt, 76, 0.0, -1.0, 0.0)
    pkt[36:40] = b"\x00\x00\x00\x00"                 # boutons, PS, clic du pave
    pkt[40:44] = b"\x80\x80\x80\x80"                 # sticks au centre
    pkt[44:68] = bytes(24)                            # boutons analogiques, gachettes, deux points du pave tactile
    struct.pack_into("<3f", pkt, 88, 0.0, 0.0, 0.0)   # gyro : immobile (l'accelerometre garde la derniere gravite)
    num = struct.unpack_from("<I", pkt, 32)[0]
    struct.pack_into("<I", pkt, 32, (num + number_step) & 0xFFFFFFFF)
    ts = struct.unpack_from("<Q", pkt, 68)[0]
    struct.pack_into("<Q", pkt, 68, (ts + max(int(elapsed_us), 1)) & 0xFFFFFFFFFFFFFFFF)
    return fix_crc(pkt)


class DsuRelay:
    def __init__(self, listen="0.0.0.0:26770", cemu="127.0.0.1:26761", slot=1, friend_slot=0, allow=None):
        """allow(ip) -> bool : seules ces adresses peuvent envoyer leur manette (code de session) ; None = toutes."""
        self._allow = allow
        self.listen = parse_addr(listen)
        self.cemu_addr = parse_addr(cemu)
        self.slot = int(slot)
        self.friend = int(friend_slot)
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._error = None
        self._agent = None                     # agent ACTIF (adresse ip, port)
        self._had_agent = False                # un ami a deja eu le GamePad : plus de prise automatique par un autre
        self._agent_seen = 0.0
        self._agents = {}                      # tous les agents admis : adresse -> dernier paquet
        self._kinds = {}                       # 21/12 : adresse -> "xbox" (manette Xbox) ou "dsu" (autre manette DSU)
        self._cemu = None
        self._cemu_seen = 0.0
        self._n_down = 0
        self._n_up = 0
        self._seen_slots = set()
        self._not_admitted = None              # (adresse, moment) : manette refusee faute de code de session
        self._front = None                     # prise vers Cemu (pour l'etat neutre envoye hors du fil)
        self._last_data = None                 # dernier paquet manette envoye a Cemu (deja au numero slot)
        self._last_data_t = 0.0                # moment de ce paquet (donnees de l'ami actif)
        self._neutral_t = None                 # dernier etat neutre envoye (None : derniere chose envoyee = vraie manette)
        self._neutral_count = 0
        self._neutral_reason = None
        self._tests = {}                       # identifiant de test -> paquets recus (les 20 derniers tests)

    def test_count(self, test_id):
        with self._lock:
            return self._tests.get(test_id, 0)

    def _test(self, up, data, addr):
        if self._allow is not None and not self._allow(addr[0]):
            return
        if len(data) < 19:
            return
        tid = data[1:9].hex()
        with self._lock:
            n = self._tests.get(tid, 0)
            if n >= TEST_MAX:
                return
            if tid not in self._tests and len(self._tests) >= 20:
                self._tests.pop(next(iter(self._tests)))
            self._tests[tid] = n + 1
        try:
            up.sendto(data[:64], addr)
        except OSError:
            pass

    def start(self):
        """Ouvre les deux ports et lance le fil. Renvoie {"ok", "message"}."""
        up = front = None
        try:
            up = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            up.bind(self.listen)
            front = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            front.bind(self.cemu_addr)
        except OSError as e:
            for s in (up, front):
                if s is not None:
                    s.close()
            which = "%s:%d" % (self.cemu_addr if up is not None and front is not None else self.listen)
            self._error = "port %s deja pris ou refuse (dsu_relay_host.py ou dsu_relay.py tourne encore ?) : %s" % (which, e)
            return {"ok": False, "message": self._error}
        self._error = None
        self._running = True
        self._front = front
        self._thread = threading.Thread(target=self._loop, args=(up, front), name="DsuRelay", daemon=True)
        self._thread.start()
        return {"ok": True, "message": "relais demarre"}

    def stop(self):
        self._running = False
        if self._thread is not None:
            self._thread.join(2.0)
            self._thread = None

    def set_active(self, ip):
        """L'ami de cette adresse devient l'actif (sa manette va a Cemu). {"ok", "message"}."""
        now = time.monotonic()
        with self._lock:
            cands = [(seen, a) for a, seen in self._agents.items() if a[0] == ip and now - seen < ALIVE]
            if not cands:
                return {"ok": False, "message": "la manette DSU de %s n'est pas connectee au relais" % ip}
            addr = max(cands)[1]                 # meme PC relance : le plus recent
            switched = addr != self._agent
            if switched:
                self._agent, self._agent_seen, self._had_agent = addr, self._agents[addr], True
                self._seen_slots = set()
                self._last_data_t = time.monotonic()  # le nouveau n'a encore rien envoye : pas de "silence" tout de suite
        if switched:
            self._send_neutral("bascule vers %s" % ip)   # l'ancien ne doit pas laisser une touche enfoncee
        return {"ok": True, "message": "manette DSU de %s branchee sur Cemu" % ip}

    def forget(self, ip):
        """Beta (Expulser / Bannir) : oublie tout de suite les manettes de cette adresse (en attente ou active). Si c'etait
        l'active : Cemu recoit une manette au repos et plus personne n'est actif (un autre ami admis peut le devenir).
        Ses paquets suivants sont deja refuses par allow(). Renvoie {"was_active", "forgotten"}."""
        with self._lock:
            mine = [a for a in self._agents if a[0] == ip]
            for a in mine:
                del self._agents[a]
            was_active = self._agent is not None and self._agent[0] == ip
            if was_active:
                self._agent = None
                self._seen_slots = set()
        if was_active:
            self._send_neutral("%s retire par l'hote" % ip)
        return {"was_active": was_active, "forgotten": len(mine)}

    def neutral(self, reason="demande de l'hote"):
        """Envoie tout de suite a Cemu une manette au repos (le prochain paquet de l'ami actif la remplace)."""
        return self._send_neutral(reason)

    def _send_neutral(self, reason):
        now = time.monotonic()
        with self._lock:
            front, cemu, last = self._front, self._cemu, self._last_data
            if front is None or not self._running:
                return False
            elapsed = (now - (self._neutral_t or self._last_data_t or now)) * 1e6
        if cemu is None:
            return False                         # Cemu n'a encore rien demande : il n'a donc aucun etat a remettre a zero
        pkt = neutral_packet(last, 1, elapsed, self.slot)
        try:
            front.sendto(pkt, cemu)
        except OSError:
            return False
        with self._lock:
            self._last_data = pkt                # le suivant continue la numerotation et l'horodatage
            self._neutral_t = now
            self._neutral_count += 1
            self._neutral_reason = "%s (%s)" % (reason, time.strftime("%H:%M:%S"))
        return True

    def state(self):
        now = time.monotonic()
        with self._lock:
            for a in [a for a, seen in self._agents.items() if now - seen > FORGET and a != self._agent]:
                del self._agents[a]
            if self._agent is not None and now - self._agents.get(self._agent, 0.0) > FORGET:
                del self._agents[self._agent]    # l'actif est parti depuis 30 s : retire (l'etat neutre est deja envoye)
                self._agent = None
            for a in [a for a in self._kinds if a not in self._agents]:
                del self._kinds[a]
            agents = [{"addr": "%s:%d" % a, "ip": a[0], "alive": now - seen < ALIVE, "active": a == self._agent,
                       "kind": self._kinds.get(a)}
                      for a, seen in sorted(self._agents.items())]
            return {
                "running": self._running,
                "error": self._error,
                "listen": "%s:%d" % self.listen,
                "cemu_addr": "%s:%d" % self.cemu_addr,
                "slot": self.slot,
                "friend_slot": self.friend,
                "agent": "%s:%d" % self._agent if self._agent else None,
                "agent_alive": self._agent is not None and now - self._agent_seen < ALIVE,
                "agent_kind": self._kinds.get(self._agent) if self._agent else None,     # 21/12 : "xbox", "dsu", None
                "cemu": "%s:%d" % self._cemu if self._cemu else None,
                "cemu_alive": self._cemu is not None and now - self._cemu_seen < ALIVE,
                "packets_to_cemu": self._n_down,
                "packets_to_friend": self._n_up,
                "seen_slots": sorted(self._seen_slots),
                "agents": agents,
                "waiting": [a["ip"] for a in agents if a["alive"] and not a["active"]],
                "not_admitted": "%s:%d" % self._not_admitted[0] if self._not_admitted and now - self._not_admitted[1] < 5 else None,
                "neutral_sent": self._neutral_count,
                "neutral_last": self._neutral_reason,
            }

    def _loop(self, up, front):
        try:
            while self._running:
                ready, _, _ = select.select([up, front], [], [], 0.25)
                now = time.monotonic()
                self._check_silence(now)
                for s in ready:
                    try:
                        data, addr = s.recvfrom(4096)
                    except OSError:
                        continue                 # ConnectionReset sous Windows : on ignore
                    if s is up and data[:1] == TEST:
                        self._test(up, data, addr)
                    elif s is up:
                        self._from_agent(up, front, data, addr, now)
                    else:
                        self._from_cemu(up, data, addr, now)
        except Exception as e:                   # ne doit pas arriver ; on le montre au lieu de mourir en silence
            with self._lock:
                self._error = "relais arrete : %s" % e
        finally:
            self._running = False
            up.close()
            front.close()

    def _takes_over(self, addr, now):
        """(verrou tenu) Ce paquet rend-il cet agent actif tout seul ? Oui pour le tout premier ami (personne n'a encore
        eu le GamePad), et pour le MEME PC que l'actif muet depuis LOST s (agent relance : autre port). Jamais un AUTRE
        ami a la place d'un ami parti ou retire : le GamePad reste libre pour l'hote."""
        if self._agent is None:
            return not self._had_agent
        return addr != self._agent and addr[0] == self._agent[0] and now - self._agent_seen >= LOST

    def _check_silence(self, now):
        """Ami actif muet (lanceur ferme, manette eteinte, reseau coupe) : manette au repos, renvoyee chaque seconde."""
        with self._lock:
            if self._last_data is None or self._cemu is None:
                return
            quiet = now - self._last_data_t >= SILENT
            due = self._neutral_t is None or now - self._neutral_t >= NEUTRAL_REPEAT
            who = self._agent[0] if self._agent else "personne"
        if quiet and due:
            self._send_neutral("%s ne repond plus" % who)

    def _from_agent(self, up, front, data, addr, now):
        if self._allow is not None and not self._allow(addr[0]):
            with self._lock:
                self._not_admitted = (addr, now)
            return
        kind = pad_kind(data)
        with self._lock:
            self._agents[addr] = now
            if kind:
                self._kinds[addr] = kind
            if self._takes_over(addr, now):
                self._agent, self._had_agent = addr, True   # tout premier ami, ou meme PC relance
                self._seen_slots = set()         # (l'etat neutre a deja ete envoye pendant le silence de l'ancien)
            if addr != self._agent:
                return                           # en attente : sa manette ne va pas a Cemu
            self._agent_seen = now
            cemu = self._cemu
        if data[:1] != DATA or cemu is None:
            return
        out, seen = to_cemu(data[1:], self.slot, self.friend)
        with self._lock:
            if seen is not None:
                self._seen_slots.add(seen)
        if out is not None:
            try:
                front.sendto(out, cemu)
            except OSError:
                return
            with self._lock:
                self._n_down += 1
                if len(out) >= 100 and struct.unpack_from("<I", out, 16)[0] == MSG_DATA:
                    self._last_data, self._last_data_t, self._neutral_t = out, now, None

    def _from_cemu(self, up, data, addr, now):
        with self._lock:
            self._cemu = addr
            self._cemu_seen = now
            agent = self._agent
        out = from_cemu(data, self.slot, self.friend)
        if out is not None and agent is not None:
            try:
                up.sendto(DATA + out, agent)
            except OSError:
                return
            with self._lock:
                self._n_up += 1
