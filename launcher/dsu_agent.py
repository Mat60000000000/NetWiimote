#!/usr/bin/env python3
"""
dsu_agent.py - A lancer sur le PC de l'AMI (celui qui a la Steam Controller et sc2dsu).

C'est l'ami qui ouvre la connexion vers le PC de l'hote (comme le bridge Wiimote) :
aucune connexion entrante n'est necessaire chez l'ami (pas de pare-feu a regler).
Il transmet les paquets DSU entre sc2dsu (127.0.0.1:26760) et dsu_relay_host.py chez l'hote.

Vibration (Cemu NetWiimote) : le message DSU 0x100003 venu de l'hote n'est PAS donne a sc2dsu ; l'agent fait vibrer
le Steam Controller 2 lui-meme (hidapi, interface FF00:0001, comme outils_essais/vibration_sc2). Arret tout seul si plus
aucun message de vibration pendant 0,5 s, et a la fermeture. Vibration impossible : ignoree, le reste continue.

Usage :  py -3.13 dsu_agent.py --host 192.168.1.20:26770
"""
import argparse
import select
import socket
import struct
import threading
import time

HELLO, DATA = b"\x00", b"\x01"
MSG_RUMBLE = 0x100003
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


def parse(a):
    h, p = a.rsplit(":", 1)
    return h, int(p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True, help="PC de l'hote, ip:port (ex: 192.168.1.20:26770)")
    ap.add_argument("--target", default="127.0.0.1:26760", help="serveur DSU local (sc2dsu)")
    args = ap.parse_args()
    host, target = parse(args.host), parse(args.target)
    up = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    local = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    local.connect(target)
    print("Agent DSU : sc2dsu %s:%d  <->  hote %s:%d" % (target + host))
    print("Laisse cette fenetre ouverte. Ctrl+C pour arreter.")
    rumble = Rumble()
    try:
        loop(up, local, host, rumble)
    finally:
        rumble.close()                      # fermeture : vibration 0


def loop(up, local, host, rumble):
    last_hello = 0.0
    last_down = 0.0
    last_stat = time.monotonic()
    n_up = n_down = 0
    warned = False
    while True:
        now = time.monotonic()
        if now - last_hello > 0.5:
            last_hello = now
            try:
                up.sendto(HELLO, host)
            except OSError as e:
                print("Envoi impossible vers l'hote :", e)
        ready, _, _ = select.select([up, local], [], [], 0.2)
        for s in ready:
            try:
                data = s.recv(4096)
            except OSError:
                continue            # sc2dsu pas lance
            if s is up:
                if data[:1] == DATA:
                    if is_rumble(data[1:]):         # vibration : pour la manette, pas pour sc2dsu
                        rumble.on_message(data[1:])
                        continue
                    try:
                        local.send(data[1:])
                    except OSError:
                        pass
                    n_down += 1
                    last_down = now
            else:
                try:
                    up.sendto(DATA + data, host)
                except OSError:
                    pass
                n_up += 1
        if now - last_stat > 5.0:
            last_stat = now
            print("sc2dsu->hote: %d paquets | hote->sc2dsu: %d paquets" % (n_up, n_down))
            if n_down == 0 and not warned:
                warned = True
                print("(Cemu ne s'est pas encore connecte chez l'hote - c'est normal tant qu'il n'est pas lance.)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
