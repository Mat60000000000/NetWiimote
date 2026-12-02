"""Etat des manettes par place (etape 7, premiere partie, 29/11/2026, MODE BETA seulement).

Un petit mot par place : "ok" (connectee, vert), "perdue" (Wiimote perdue / deconnectee, orange), "aucune" (pas de manette,
gris). Le rouge « plus de pile » viendra plus tard.
Sources (lecture seule, aucune commande a Cemu, rien dans le pont Wiimote) :
  - l'etat de Cemu deja releve (place avec manette connectee ou non) ;
  - le mot envoye par chaque lanceur ami beta dans sa demande de chaque seconde : wm=2:ok,3:perdue (pont -> mot) ;
  - les ponts annonces par les amis encore presents (un pont annonce mais pas connecte dans Cemu = Wiimote perdue).
Anti-clignotement : « ok » -> « perdue » seulement si la perte dure LOST_AFTER s ; le retour a « ok » est immediat.
"""
import threading
import time

LOST_AFTER = 2.5          # une coupure plus courte ne passe pas a l'orange
REPORT_FOR = 5.0          # mot d'un ami valable 5 s (comme « ami connecte » du canal des roles)
WORDS = ("ok", "perdue", "aucune")


def parse_report(text):
    """"2:ok,3:perdue" -> {2: "ok", 3: "perdue"} (le reste est ignore)."""
    out = {}
    for part in str(text or "").split(",")[:4]:
        slot, _, word = part.partition(":")
        if slot.strip().isdigit() and 0 <= int(slot) <= 3 and word in WORDS:
            out[int(slot)] = word
    return out


class PadStates:
    def __init__(self, view_fn, beta_fn=lambda: True, clock=time.monotonic):
        """view_fn() -> {"players": [{"place", "key"}], "free": [places], "places": [(place, pont)],
        "friends": {ip: [ponts annonces]}}"""
        self._view = view_fn
        self._beta = beta_fn
        self._now = clock
        self._lock = threading.Lock()
        self._reports = {}       # pont -> (mot, moment, ip)
        self._shown = {}         # place -> mot affiche
        self._lost_since = {}    # place -> debut de la perte (pas encore affichee)
        self._reporters = {}     # ip -> dernier mot recu (ami beta) ; les autres (anciens lanceurs) n'ont pas d'etat

    def enabled(self):
        try:
            return bool(self._beta())
        except Exception:
            return False

    def forget(self, ip):
        """Beta (Expulser / Bannir) : oublie tout de suite ce que cet ami a dit de ses manettes."""
        with self._lock:
            self._reporters.pop(ip, None)
            for s in [s for s, r in self._reports.items() if r[2] == ip]:
                del self._reports[s]

    def report(self, ip, text):
        now = self._now()
        with self._lock:
            self._reporters[ip] = now
            for slot, word in parse_report(text).items():
                self._reports[slot] = (word, now, ip)

    def _raw(self, v, now):
        """Mot brut par place, avant l'anti-clignotement."""
        reports = {s: w for s, (w, t, ip) in self._reports.items() if now - t <= REPORT_FOR}
        beta_ips = {ip for ip, t in self._reporters.items() if now - t <= REPORT_FOR}
        friends = v.get("friends") or {}
        announced = {s for ip, slots in friends.items() if ip in beta_ips for s in slots or []}
        old = {s for ip, slots in friends.items() if ip not in beta_ips for s in slots or []}   # anciens lanceurs
        slot_of = dict(v.get("places") or [])
        raw = {}
        for p in v.get("players") or []:
            key = p.get("key") or ""
            if key.startswith("net:") and int(key[4:]) in old and int(key[4:]) not in announced:
                continue                            # Wiimote d'un ancien lanceur / ami sans beta : pas d'etat, comme avant
            if key.startswith("net:") and reports.get(int(key[4:])) == "perdue":
                raw[p["place"]] = "perdue"          # pont vivant, mais la Wiimote de l'ami est perdue
            else:
                raw[p["place"]] = "ok"
        for place in v.get("free") or []:
            s = slot_of.get(place)
            if s is not None and s in old and s not in announced:
                continue                            # pont annonce par un ancien lanceur : pas d'etat
            # place sans manette connectee : son pont est encore annonce par un ami present -> Wiimote perdue
            raw[place] = "perdue" if s is not None and (s in announced or reports.get(s) == "perdue") else "aucune"
        return raw

    def states(self):
        """{place (texte): "ok" | "perdue" | "aucune"} avec l'anti-clignotement."""
        v = self._view()
        now = self._now()
        with self._lock:
            raw = self._raw(v, now)
            out = {}
            for place, word in raw.items():
                before = self._shown.get(place)
                if word == "perdue" and before == "ok":
                    start = self._lost_since.setdefault(place, now)
                    if now - start < LOST_AFTER:
                        word = "ok"                  # coupure courte : on garde « connectee »
                    else:
                        self._lost_since.pop(place, None)
                else:
                    self._lost_since.pop(place, None)
                self._shown[place] = word
                out[str(place)] = word
            for place in [p for p in self._shown if p not in raw]:
                self._shown.pop(place)
                self._lost_since.pop(place, None)
            return out
