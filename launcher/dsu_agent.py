#!/usr/bin/env python3
"""
dsu_agent.py - A lancer sur le PC de l'AMI (celui qui a la Steam Controller et sc2dsu).

C'est l'ami qui ouvre la connexion vers le PC de l'hote (comme le bridge Wiimote) :
aucune connexion entrante n'est necessaire chez l'ami (pas de pare-feu a regler).
Il transmet les paquets DSU entre sc2dsu (127.0.0.1:26760) et dsu_relay_host.py chez l'hote.

Usage :  py -3.13 dsu_agent.py --host 192.168.1.20:26770
"""
import argparse
import select
import socket
import time

HELLO, DATA = b"\x00", b"\x01"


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
