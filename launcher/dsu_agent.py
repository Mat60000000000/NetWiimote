#!/usr/bin/env python3
"""
dsu_agent.py - A lancer sur le PC de l'AMI (celui qui a la Steam Controller et sc2dsu).

C'est l'ami qui ouvre la connexion vers le PC de l'hote (comme le bridge Wiimote) :
aucune connexion entrante n'est necessaire chez l'ami (pas de pare-feu a regler).
Il transmet les paquets DSU entre sc2dsu (127.0.0.1:26760) et dsu_relay_host.py chez l'hote.

Vibration (Cemu NetWiimote) : le message DSU 0x100003 venu de l'hote n'est PAS donne a sc2dsu ; l'agent fait vibrer
le Steam Controller 2 lui-meme (hidapi, interface FF00:0001, comme outils_essais/vibration_sc2). Arret tout seul si plus
aucun message de vibration pendant 0,5 s, et a la fermeture. Vibration impossible : ignoree, le reste continue.
Manette Xbox (22/12/2026, --rumble-to-target, donne par le lanceur avec --target 127.0.0.1:26762) : le message de
vibration est transmis tel quel au serveur DSU des manettes Xbox du lanceur (engine/xinput.py), qui fait vibrer la
manette de ce numero (XInputSetState) ; la Steam Controller n'est alors jamais touchee.

Toucher de l'ecran du GamePad (21/12/2026) : la fenetre video de l'ami (engine/stream/viewer_app.py) envoie ses
appuis a l'agent, en local seulement (127.0.0.1:26771, --touch-port). L'agent les met dans le « pave tactile » (point 1)
des paquets DSU qu'il envoie deja a l'hote ; Cemu fait de ce point le toucher de l'ecran du GamePad
(DSUController::get_position : x / 1920, y / 942). Rien d'autre ne passe par le reseau : meme chemin, meme filtre et
meme debit que la manette (seul l'ami qui tient le GamePad est lu par Cemu, voir engine/dsu_relay.py) ; la souris
de l'hote n'est jamais touchee. Appui sans nouvelles depuis 1 s (fenetre fermee) : relache tout seul.

Usage :  py -3.13 dsu_agent.py --host 192.168.1.20:26770
"""
import argparse
import select
import socket
import struct
import threading
import time
import zlib

HELLO, DATA = b"\x00", b"\x01"
MSG_RUMBLE = 0x100003
MSG_DATA = 0x100002
TOUCH_PORT = 26771        # toucher de l'ecran du GamePad : 127.0.0.1 SEULEMENT (fenetre video -> agent)
TOUCH_MAGIC = b"NWT1"     # NWT1 + session (4) + numero (4) + appui (1) + x (2) + y (2) ; x, y = 0..65535 (proportion)
TOUCH_LEN = 17
TOUCH_RELEASE = 1.0       # appui sans nouvelles depuis 1 s (la fenetre renvoie l'appui toutes les 0,25 s) : relache
TOUCH_RATE = 250          # messages locaux acceptes par seconde, au plus (le reste est ignore)
TOUCH_PUSH_GAP = 0.008    # un changement de toucher part tout de suite vers l'hote, au plus toutes les 8 ms
TPAD_W, TPAD_H = 1920, 942    # pave tactile DSU tel que Cemu le lit (DSUController::get_position)
TPAD_OFS = 56             # point 1 du pave dans un paquet de donnees DSU : actif, numero, x (2), y (2)
VALVE, SC2_PIDS = 0x28DE, (0x1302, 0x1303, 0x1304, 0x1305)    # Steam Controller 2 : cable, Bluetooth, dongles
RUMBLE_TIMEOUT = 0.5      # plus de message de vibration depuis 0,5 s : arret
RUMBLE_EVERY = 0.04       # la manette coupe seule apres ~50 ms sans rapport : on le renvoie toutes les 40 ms
RUMBLE_RETRY = 5.0        # manette introuvable : nouvel essai au plus toutes les 5 s


def is_rumble(pkt):
    return len(pkt) >= 30 and pkt[:4] == b"DSUC" and struct.unpack_from("<I", pkt, 16)[0] == MSG_RUMBLE


def rumble_report(force):
    """Rapport HID 0x80 (10 octets) du pilote SDL3 Steam Controller 2 ; force 0..255 -> vitesse 0..65535."""
    v = max(0, min(255, int(force))) * 257
    return struct.pack("<BBHHbHb", 0x80, 0, 0, v, 0, v, 0)


class Rumble:
    """Vibration du Steam Controller 2. Aucune exception ne sort d'ici ; sans hidapi ou sans manette : rien."""

    def __init__(self, hid_module=None, clock=time.monotonic, thread=True):
        self._hid, self._clock, self._use_thread = hid_module, clock, thread
        self._lock = threading.Lock()
        self._force, self._index, self._last = 0, 0, -1e9
        self._dev, self._dev_index, self._on, self._retry = None, None, False, 0.0
        self._stop = threading.Event()
        self._thread = None

    def on_message(self, pkt):
        try:
            with self._lock:
                self._index, self._force, self._last = pkt[21], pkt[29], self._clock()
            if self._use_thread and self._thread is None:
                self._thread = threading.Thread(target=self._run, name="vibration", daemon=True)
                self._thread.start()
        except Exception:
            pass

    def _run(self):
        while not self._stop.wait(RUMBLE_EVERY):
            self.tick()

    def _paths(self, index):
        if self._hid is None:
            import hid  # noqa: pip install hidapi (deja la pour les Wiimotes)
            self._hid = hid
        found = [d for d in self._hid.enumerate(VALVE, 0) if d.get("product_id") in SC2_PIDS]
        ff = [d for d in found if d.get("usage_page") == 0xFF00 and d.get("usage") == 1]
        ff = sorted(ff or found, key=lambda d: (d.get("interface_number") if d.get("interface_number") is not None else 99))
        # place de la manette (numero sc2dsu) -> meme rang ; puis les autres
        return ([ff[index]] if index < len(ff) else []) + [d for i, d in enumerate(ff) if i != index]

    def _close_dev(self):
        dev, self._dev, self._dev_index = self._dev, None, None
        if dev is not None:
            try:
                dev.close()
            except Exception:
                pass

    def _open(self, index):
        for d in self._paths(index):
            dev = None
            try:
                dev = self._hid.device()
                dev.open_path(d["path"])
                n = dev.write(rumble_report(0))
                if n is not None and n >= 0:
                    self._dev, self._dev_index = dev, index
                    return True
            except Exception:
                pass
            try:
                if dev is not None:
                    dev.close()
            except Exception:
                pass
        return False

    def _write(self, force):
        try:
            n = self._dev.write(rumble_report(force))
            if n is None or n < 0:
                raise OSError("ecriture refusee")
            return True
        except Exception:
            self._close_dev()
            self._retry = self._clock() + RUMBLE_RETRY
            return False

    def tick(self):
        try:
            with self._lock:
                force, index, last = self._force, self._index, self._last
            now = self._clock()
            want = force if force and now - last < RUMBLE_TIMEOUT else 0
            if want:
                if self._dev is not None and self._dev_index != index:
                    self._write(0)
                    self._close_dev()
                if self._dev is None and now >= self._retry:
                    try:
                        ok = self._open(index)
                    except Exception:
                        ok = False
                    if not ok:
                        self._retry = now + RUMBLE_RETRY
                if self._dev is not None and self._write(want):
                    self._on = True
            elif self._on:
                self._on = False
                if self._dev is not None:
                    self._write(0)
        except Exception:
            pass

    def close(self):
        try:
            self._stop.set()
            with self._lock:
                self._force = 0
            if self._dev is not None:
                self._write(0)
            self._close_dev()
        except Exception:
            pass


def touch_message(session, seq, down, x, y):
    """Message local de la fenetre video : x, y = proportion de l'image du jeu (0 a 1)."""
    q = lambda v: int(round(max(0.0, min(1.0, float(v))) * 65535))
    return TOUCH_MAGIC + struct.pack("<IIBHH", int(session) & 0xFFFFFFFF, int(seq) & 0xFFFFFFFF, 1 if down else 0,
                                     q(x), q(y))


def fix_crc(pkt):
    pkt[8:12] = b"\x00\x00\x00\x00"
    pkt[8:12] = struct.pack("<I", zlib.crc32(bytes(pkt)) & 0xFFFFFFFF)
    return bytes(pkt)


def is_pad_data(pkt):
    return len(pkt) >= 100 and pkt[:4] == b"DSUS" and struct.unpack_from("<I", pkt, 16)[0] == MSG_DATA


class Touch:
    """Etat du toucher venu de la fenetre video. Aucune exception ne sort d'ici."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self.down, self.x, self.y = False, 0, 0
        self.session, self.seq, self.last = None, 0, 0.0
        self.touch_id = 0
        self.presses = 0
        self._window, self._count = 0.0, 0

    def on_message(self, data, addr):
        """Message local ; True si le toucher a change (a envoyer tout de suite)."""
        try:
            if not addr or addr[0] != "127.0.0.1" or len(data) != TOUCH_LEN or data[:4] != TOUCH_MAGIC:
                return False
            now = self._clock()
            if now - self._window >= 1.0:
                self._window, self._count = now, 0
            self._count += 1
            if self._count > TOUCH_RATE:
                return False                                  # limite de debit
            session, seq, down, x, y = struct.unpack_from("<IIBHH", data, 4)
            if session == self.session and seq <= self.seq:
                return False                                  # message en retard (les appels arrivent dans le desordre)
            self.session, self.seq, self.last = session, seq, now
            x = min(TPAD_W - 1, (x * TPAD_W + 32768) // 65536)
            y = min(TPAD_H - 1, (y * TPAD_H + 32768) // 65536)
            down = bool(down)
            if down and not self.down:
                self.touch_id = (self.touch_id + 1) & 0xFF
                self.presses += 1
            changed = (down, x, y) != (self.down, self.x, self.y)
            self.down, self.x, self.y = down, x, y
            return changed
        except Exception:
            return False

    def expire(self):
        """Appui sans nouvelles depuis TOUCH_RELEASE : relache ; True si ca vient d'arriver."""
        if self.down and self._clock() - self.last >= TOUCH_RELEASE:
            self.down = False
            return True
        return False

    def apply(self, pkt):
        """Paquet de donnees DSU vers l'hote : avec le point touche (appui en cours), sinon tel quel."""
        try:
            if not self.down or not is_pad_data(pkt):
                return pkt
            b = bytearray(pkt)
            b[TPAD_OFS] = 1
            b[TPAD_OFS + 1] = self.touch_id
            struct.pack_into("<HH", b, TPAD_OFS + 2, self.x, self.y)
            return fix_crc(b)
        except Exception:
            return pkt


def parse(a):
    h, p = a.rsplit(":", 1)
    return h, int(p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True, help="PC de l'hote, ip:port (ex: 192.168.1.20:26770)")
    ap.add_argument("--target", default="127.0.0.1:26760", help="serveur DSU local (sc2dsu)")
    ap.add_argument("--touch-port", type=int, default=TOUCH_PORT,
                    help="toucher de l'ecran du GamePad venu de la fenetre video (127.0.0.1 seulement ; 0 = sans)")
    ap.add_argument("--rumble-to-target", action="store_true",
                    help="vibration transmise au serveur DSU local (manette Xbox du lanceur) au lieu du Steam Controller")
    args = ap.parse_args()
    host, target = parse(args.host), parse(args.target)
    up = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    local = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    local.connect(target)
    print("Agent DSU : sc2dsu %s:%d  <->  hote %s:%d" % (target + host))
    print("Laisse cette fenetre ouverte. Ctrl+C pour arreter.")
    touch_sock = None
    if args.touch_port:
        try:
            touch_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            touch_sock.bind(("127.0.0.1", args.touch_port))
        except OSError as e:
            touch_sock = None
            print("toucher de l'ecran du GamePad indisponible (port local %d : %s)" % (args.touch_port, e))
    rumble = Rumble()
    if args.rumble_to_target:
        print("vibration : transmise au serveur des manettes Xbox du lanceur (%s:%d)" % target)
    try:
        loop(up, local, host, rumble, Touch() if touch_sock else None, touch_sock, args.rumble_to_target)
    finally:
        rumble.close()                      # fermeture : vibration 0


def loop(up, local, host, rumble, touch=None, touch_sock=None, rumble_to_target=False):
    last_hello = 0.0
    last_down = 0.0
    last_stat = time.monotonic()
    n_up = n_down = 0
    warned = False
    last_pad = None             # dernier paquet de donnees de sc2dsu (sans toucher) : recopie pour un toucher immediat
    push = False                # toucher change, pas encore envoye
    last_push = 0.0
    presses = 0
    socks = [up, local] + ([touch_sock] if touch is not None and touch_sock is not None else [])
    while True:
        now = time.monotonic()
        if now - last_hello > 0.5:
            last_hello = now
            try:
                up.sendto(HELLO, host)
            except OSError as e:
                print("Envoi impossible vers l'hote :", e)
        if touch is not None and touch.expire():
            push = True
        if push and last_pad is not None and now - last_push >= TOUCH_PUSH_GAP:
            push, last_push = False, now           # changement de toucher : tout de suite, sans attendre sc2dsu
            try:
                up.sendto(DATA + touch.apply(last_pad), host)
            except OSError:
                pass
        ready, _, _ = select.select(socks, [], [], 0.01 if push else 0.2)
        for s in ready:
            if s is touch_sock:
                try:
                    data, addr = s.recvfrom(64)
                except OSError:
                    continue
                if touch.on_message(data, addr):
                    push = True
                continue
            try:
                data = s.recv(4096)
            except OSError:
                continue            # sc2dsu pas lance
            if s is up:
                if data[:1] == DATA:
                    if is_rumble(data[1:]):         # vibration : pour la manette, pas pour sc2dsu
                        if rumble_to_target:        # manette Xbox : le serveur du lanceur la fait vibrer
                            try:
                                local.send(data[1:])
                            except OSError:
                                pass
                        else:
                            rumble.on_message(data[1:])
                        continue
                    try:
                        local.send(data[1:])
                    except OSError:
                        pass
                    n_down += 1
                    last_down = now
            else:
                if touch is not None and is_pad_data(data):
                    last_pad = data
                    data = touch.apply(data)
                    if push:
                        push, last_push = False, now       # ce paquet porte deja le toucher
                try:
                    up.sendto(DATA + data, host)
                except OSError:
                    pass
                n_up += 1
        if now - last_stat > 5.0:
            last_stat = now
            print("sc2dsu->hote: %d paquets | hote->sc2dsu: %d paquets" % (n_up, n_down))
            if touch is not None and touch.presses != presses:     # seulement quand ca change
                presses = touch.presses
                print("toucher de l'ecran du GamePad : %d appui(s) depuis le debut" % presses)
            if n_down == 0 and not warned:
                warned = True
                print("(Cemu ne s'est pas encore connecte chez l'hote - c'est normal tant qu'il n'est pas lance.)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
