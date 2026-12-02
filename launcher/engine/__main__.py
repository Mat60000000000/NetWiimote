"""Test du moteur sans interface :  py -m engine   (depuis le dossier launcher)
   py -m engine --no-relay    seulement les joueurs, sans le relais
Ctrl+C pour arreter."""
import sys
import time

from .core import Engine
from .players import display_name


def show(state):
    c, r = state["cemu"], state["relay"]
    print("---- %s" % (c.get("time") or ""))
    if r.get("running"):
        print("Relais : ami %s %s | Cemu %s | ami->Cemu %d | Cemu->ami %d | numero vu chez l'ami : %s" % (
            r["agent"] or "-", "(vivant)" if r["agent_alive"] else "(silencieux)", r["cemu"] or "-",
            r["packets_to_cemu"], r["packets_to_friend"], r["seen_slots"] or "aucun"))
    else:
        print("Relais : arrete" + (" (%s)" % r["error"] if r.get("error") else ""))
    if not c["ok"]:
        print("Cemu : %s" % c["error"])
    else:
        print("Jeu en cours : %s" % c["game"] if c.get("game") else "Aucun jeu")
    for p in state["players"]:
        print("  Joueur %d : %s | %s%s | %s [%s]" % (p["place"], display_name(p), p["kind"],
              " (GamePad)" if p["gamepad"] and p["kind"] != "GamePad" else "", p["device"], p["key"]))
    for f in state["free_places"]:
        print("  (place %d libre : %s, %s)" % (f["place"], f["kind"], f["reason"]))
    for w in state["waiting"]:
        print("  (en attente : %s, %s, pas encore dans la partie)" % (display_name(w), w["device"]))


def main():
    eng = Engine()
    if "--no-relay" not in sys.argv:
        print(eng.start_relay()["message"])
    try:
        while True:
            time.sleep(2.2)
            show(eng.get_state())
    except KeyboardInterrupt:
        pass
    finally:
        eng.close()


main()
