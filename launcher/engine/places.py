"""Attribution automatique des places, etapes A et B (29/11/2026, MODE BETA seulement). Voir PROJET_NOTES.md, « PLAN ».

Idee : dans Cemu, chaque place Wiimote est liee a un numero de pont (Wiimote 1 = pont 0...). L'hote PROPOSE a un ami le pont de
la premiere place libre, avant que son pont demarre : le joueur arrive a la bonne place sans aucune commande a Cemu.
  A. next_free()          prochaine place libre (affichee chez l'hote, aucun effet)
  B. offer(ip, n)         n numeros de pont pour cet ami, sans doublon (verrou), repondu dans « slot_offer » de /roles
                          quand un ami beta demande « need=n ». Pour l'instant l'ami ne s'en sert pas.
Un pont compte comme pris : branche dans Cemu, annonce par un ami, ou propose/annonce dans les 20 dernieres secondes (KEEP).
Ce module ne parle jamais a Cemu : il lit seulement l'etat deja releve (view_fn).
"""
import threading
import time

from . import journaux

KEEP = 20.0          # un pont annonce ou propose reste pris 20 s apres le dernier signe de son ami (micro-coupure)
MAX_NEED = 4


def place_label(place):
    return "GamePad" if place == 1 else "Wiimote %d" % (place - 1)


class SlotOffers:
    def __init__(self, view_fn, beta_fn=lambda: True, clock=time.monotonic):
        """view_fn() -> {"places": [(place, pont)], "connected": {ponts branches}, "friends": {ip: [ponts annonces]}}"""
        self._view = view_fn
        self._beta = beta_fn
        self._now = clock
        self._lock = threading.Lock()
        self._held = {}              # pont -> {"ip", "t", "offered"} (offered : propose, pas encore annonce par l'ami)
        self._released = {}          # beta « Liberer » : pont -> ip ; tant que cet ami l'annonce encore, il ne le garde plus
        self.offers = 0              # numeros proposes (banc)
        self._shared_logged = None   # derniere situation « deux places sur le meme pont » ecrite dans le journal

    def enabled(self):
        try:
            return bool(self._beta())
        except Exception:
            return False

    def _refresh(self, v, now):
        """Les ponts annonces par les amis sont pris (et le restent KEEP s) ; les vieilles prises sont oubliees."""
        announced = {(ip, s) for ip, slots in (v.get("friends") or {}).items() for s in slots or []}
        for s in [s for s, ip in self._released.items() if (ip, s) not in announced]:
            del self._released[s]    # l'ami ne l'annonce plus : liberation terminee (il pourra le reprendre plus tard)
        for ip, slots in (v.get("friends") or {}).items():
            for s in slots or []:
                if s in range(4) and self._released.get(s) != ip:
                    self._held[s] = {"ip": ip, "t": now, "offered": False}
        for s in [s for s, h in self._held.items() if now - h["t"] > KEEP]:
            del self._held[s]

    def _free(self, v, ip=None):
        """Places Wiimote libres, dans l'ordre (Wiimote 1 d'abord) : [(place, pont)]."""
        busy = set(v.get("connected") or ())
        busy |= {s for s, h in self._held.items() if h["ip"] != ip}
        return [(p, s) for p, s in sorted(v.get("places") or []) if p >= 2 and s not in busy]

    def next_free(self):
        """A : {"place", "label", "slot"} de la prochaine place libre, ou None (toutes prises ou pas de place Wiimote)."""
        v = self._view()
        with self._lock:
            now = self._now()
            self._refresh(v, now)
            free = self._free(v)
        if not free:
            return None
        p, s = free[0]
        return {"place": p, "label": place_label(p), "slot": s}

    def offer(self, ip, n):
        """B : n numeros de pont pour cet ami (ceux qu'on lui a deja proposes d'abord : une demande repetee chaque seconde
        ne prend pas d'autre place). Jamais un pont branche, annonce ou propose a un autre."""
        n = max(0, min(MAX_NEED, int(n)))
        v = self._view()
        if not v.get("places"):
            return None          # Cemu ferme ou muet : aucune place connue -> pas de proposition (l'ami fait comme avant)
        with self._lock:
            now = self._now()
            self._refresh(v, now)
            running = set((v.get("friends") or {}).get(ip) or [])
            # etape C : ses ponts gardes (proposes, ou annonces dans les 20 s : il revient apres une coupure ou un Quitter)
            # lui sont rendus d'abord, meme si Cemu voit encore son ancien pont (le meme ami, moins de 3 s)
            mine = [s for s, h in sorted(self._held.items()) if h["ip"] == ip and s not in running]
            out = mine[:n]
            for p, s in self._free(v, ip):
                if len(out) >= n:
                    break
                if s not in out and s not in running:
                    out.append(s)
            for s in out:
                self._held[s] = {"ip": ip, "t": now, "offered": True}
            self.offers += len([s for s in out if s not in mine])
        # une seule proposition par pont : si deux places de Cemu partagent un pont (deux manettes reglees sur le meme
        # numero), la premiere place seulement (14/12/2026 : le pont 0 etait propose deux fois, places 2 et 5)
        first = {}
        for p, s in sorted(v.get("places") or []):
            first.setdefault(s, p)
        self._warn_shared(v)
        return [{"slot": s, "place": first[s], "label": place_label(first[s])} for s in out if s in first]

    def _warn_shared(self, v):
        """Journal de l'hote (beta) : une ligne quand des places de Cemu partagent un pont (a chaque changement)."""
        by = {}
        for p, s in sorted(v.get("places") or []):
            by.setdefault(s, []).append(p)
        shared = sorted((s, ps) for s, ps in by.items() if len(ps) > 1)
        key = repr(shared)
        if key == self._shared_logged:
            return
        self._shared_logged = key
        if shared:
            journaux.trace("places : " + " ; ".join(
                "le pont %d sert a %d places de Cemu (%s) : propose une seule fois (%s)" % (
                    s, len(ps), ", ".join(place_label(p) for p in ps), place_label(ps[0])) for s, ps in shared)
                + " ; verifie les manettes dans Cemu")

    def release_slot(self, slot, ip=None):
        """Beta (« Liberer » une Wiimote) : le pont N n'est plus garde (garde de 20 s comprise), tout de suite ; tant que
        l'ami ip l'annonce encore (arret de son pont en cours), il ne le reprend pas. Vrai si le pont etait garde."""
        with self._lock:
            had = self._held.pop(slot, None) is not None
            if ip is not None:
                self._released[slot] = ip
        return had

    def forget_release(self, slot):
        """Beta : fin du suivi d'une liberation (pas de reponse de l'ami) : le pont redevient normal."""
        with self._lock:
            self._released.pop(slot, None)

    def release(self, ip):
        """Beta (Expulser / Bannir) : les ponts gardes pour cet ami (annonces, proposes, garde de KEEP s) sont liberes tout
        de suite. Renvoie les ponts liberes."""
        with self._lock:
            mine = sorted(s for s, h in self._held.items() if h["ip"] == ip)
            for s in mine:
                del self._held[s]
        return mine

    def held_places(self):
        """Etape 8 (apercu du glisser-deposer) : places Wiimote SANS manette connectee dont le pont est garde pour un ami
        (annonce par lui, ou parti il y a moins de KEEP s, ou propose). Lecture seule : [{"place", "slot", "ip", "left",
        "present"}] ; present = l'ami annonce encore ce pont (sa Wiimote est perdue)."""
        v = self._view()
        with self._lock:
            now = self._now()
            self._refresh(v, now)
            connected = set(v.get("connected") or ())
            announced = {s for slots in (v.get("friends") or {}).values() for s in slots or []}
            out = []
            for p, s in sorted(v.get("places") or []):
                h = self._held.get(s)
                if p >= 2 and h and s not in connected:
                    out.append({"place": p, "slot": s, "ip": h["ip"], "present": s in announced,
                                "left": max(0, int(round(KEEP - (now - h["t"]))))})
            return out

    def state(self):
        with self._lock:
            return {s: dict(h) for s, h in self._held.items()}
