"""Moteur du launcher NetWiimote : aucune dependance a l'interface.

Ordres (voir core.Engine) :
  start_relay(...) / stop_relay()   relais DSU de l'hote
  get_state()                       tout l'etat d'un coup (dict simple, convertible en JSON)
  set_name(cle, pseudo)             pseudo d'un joueur (cle net:N, dsu:N ou place:N ; vide = "Joueur N")
  swap_players(a, b)                le joueur a echange son numero avec le joueur (ou la place libre) b
  give_gamepad(cle)                 le GamePad (joueur 1) passe a ce joueur (pour l'instant : dsu:N)
  swap(a, b) / gamepad_dsu(n)       ordres bruts vers Cemu (tests)
get_state() contient players, free_places et waiting (voir players.build).
Chaque ordre qui change quelque chose renvoie {"ok": bool, "message": str}.
"""
from .core import Engine
from .friend import Friend

__all__ = ["Engine", "Friend"]
