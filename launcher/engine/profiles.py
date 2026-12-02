"""Profils des joueurs cote HOTE (27/11/2026, etape 3 du plan « profils » ; pas encore de reseau).

Un profil par joueur (cle stable : "hote" pour l'hote, plus tard l'adresse ou la cle de l'ami), en memoire.
Regle : une couleur n'est prise que par UN seul joueur. Premier arrive, premier servi : si un joueur demande une
couleur deja prise, il est refuse avec un message clair et garde sa couleur d'avant.
Profil absent (ami sans profil, ancien lanceur) : photo par defaut (photo = None, photo_default = True) et couleur par
defaut = premiere couleur libre de la palette, dans l'ordre (elle est alors prise comme une autre).
Ne touche ni au pont Wiimote, ni a Cemu, ni a l'attribution des manettes.
"""
import itertools
import threading

from .profile import PALETTE, COLOR_IDS, SYMBOL_IDS

_NAMES = {c["id"]: c["name"] for c in PALETTE}


def color_name(cid):
    return _NAMES.get(cid, cid or "?")


class PlayerProfiles:
    def __init__(self):
        self._lock = threading.Lock()
        self._players = {}                 # cle -> {"name", "color", "color_default", "photo", "symbol", "order"}
        self._order = itertools.count()

    # ---- interne (verrou pris) ----
    def _owner(self, color):
        return next((k for k, p in self._players.items() if p["color"] == color), None)

    def _first_free(self):
        taken = {p["color"] for p in self._players.values()}
        return next((c for c in COLOR_IDS if c not in taken), None)

    def _refused(self, key, color):
        other = self._players[self._owner(color)]
        return {"ok": False, "message": "la couleur %s est deja prise par %s : choisis-en une autre" % (
            color_name(color), other["name"]), "taken_by": other["name"]}

    # ---- arrivee, depart ----
    def join(self, key, name, profile=None):
        """Un joueur arrive (ou renvoie son profil). profile : {"color", "photo", "symbol"} ou None (profil absent).
        Renvoie {"ok", "message", "profile"} ; ok False si sa couleur etait deja prise (il a alors une couleur par defaut,
        ou garde la sienne s'il en avait deja une)."""
        profile = profile or {}
        with self._lock:
            p = self._players.get(key)
            if p is None:
                p = {"name": name or key, "color": None, "color_default": True, "photo": None, "symbol": "none",
                     "order": next(self._order)}
                self._players[key] = p
            p["name"] = name or p["name"]
            p["photo"] = profile.get("photo") or None
            sym = profile.get("symbol")
            p["symbol"] = sym if (sym in SYMBOL_IDS or (isinstance(sym, str) and sym.startswith("img:"))) else "none"
            want = profile.get("color")
            result = {"ok": True, "message": "profil de %s enregistre" % p["name"]}
            if want in COLOR_IDS:
                owner = self._owner(want)
                if owner is None or owner == key:
                    p["color"], p["color_default"] = want, False
                else:
                    result = self._refused(key, want)
            if p["color"] is None:                      # profil absent, ou couleur refusee sans couleur d'avant
                p["color"], p["color_default"] = self._first_free(), True
            return dict(result, profile=self._view(key))

    def leave(self, key):
        """Le joueur part : sa couleur est liberee."""
        with self._lock:
            p = self._players.pop(key, None)
        if p is None:
            return {"ok": False, "message": "joueur inconnu"}
        return {"ok": True, "message": "%s est parti : couleur %s liberee" % (p["name"], color_name(p["color"]))}

    def set_color(self, key, color):
        if color not in COLOR_IDS:
            return {"ok": False, "message": "couleur inconnue"}
        with self._lock:
            p = self._players.get(key)
            if p is None:
                return {"ok": False, "message": "joueur inconnu"}
            owner = self._owner(color)
            if owner is not None and owner != key:
                return self._refused(key, color)
            p["color"], p["color_default"] = color, False
        return {"ok": True, "message": "couleur %s prise par %s" % (color_name(color), p["name"])}

    # ---- lecture ----
    def _view(self, key):
        p = self._players[key]
        return {"key": key, "name": p["name"], "color": p["color"], "color_default": p["color_default"],
                "photo": p["photo"], "photo_default": p["photo"] is None, "symbol": p["symbol"]}

    def get(self, key):
        with self._lock:
            return self._view(key) if key in self._players else None

    def all(self):
        with self._lock:
            return [self._view(k) for k in sorted(self._players, key=lambda k: self._players[k]["order"])]

    def taken(self):
        """{couleur: nom du joueur} des couleurs prises."""
        with self._lock:
            return {p["color"]: p["name"] for p in self._players.values() if p["color"]}
