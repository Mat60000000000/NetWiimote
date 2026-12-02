"""Profils des joueurs sur le reseau (29/11/2026, etape 4 du plan « profils », MODE BETA seulement).

Meme canal que l'echange actuel (engine/roles.py : TCP 26792, reseau local et WireGuard, code de session verifie) :
  POST /profile?code=...            l'ami envoie les TEXTES de son profil (JSON, 16 Ko au plus) :
                                    {"name", "color", "symbol", "photo": empreinte|null, "images": [empreintes]}
                                    reponse : {"ok", "message", "color", "refused": "color"|null, "missing": [empreintes]}
  POST /profile/image?code=...&h=E  l'ami envoie UNE image demandee (octets bruts, 64 Ko au plus)
  GET  /profile/image?code=...&h=E  n'importe quel client admis telecharge une image (une fois : il la garde en cache)
  GET  /roles?...&beta=1            la reponse de chaque seconde porte en plus "profiles" : petits textes seulement
                                    (cle, pseudo, couleur, symbole, empreintes), et "profile_known" (l'hote a ton profil)
Sans beta=1 (ancien lanceur, case beta decochee) : reponse exactement comme avant. Case beta decochee chez l'hote :
ces chemins repondent « chemin inconnu » (404) comme avant, rien n'est recu ni relaye.
Images : PNG, JPEG ou WebP reconnus a leur CONTENU (pas au nom), 64 Ko au plus, jamais de SVG ; une image refusee
donne une reponse d'erreur, jamais un plantage. Seules les images marquees « Partagee » quittent le PC (photo comprise
dans le profil ; symbole prive -> les autres voient « pas de symbole »).
Ne touche ni au pont Wiimote, ni a Cemu, ni a l'attribution des manettes.
"""
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .profile import COLOR_IDS, SYMBOL_IDS, is_host_symbol

MAX_IMAGE = 64 * 1024            # octets par image
MAX_META = 16 * 1024             # octets du JSON de profil
MAX_IMAGES = 24                  # images partagees par joueur (comme engine/profile.py)
MAX_TOTAL = 48 * 1024 * 1024     # toutes les images gardees par l'hote
GONE_AFTER = 60.0                # ami silencieux depuis 60 s : profil oublie, couleur liberee
HASH_LEN = 20
HASH_RE = re.compile(r"^[0-9a-f]{%d}$" % HASH_LEN)
HOST_KEY = "hote"


def image_hash(data):
    return hashlib.sha256(data).hexdigest()[:HASH_LEN]


def sniff(data):
    """Type d'image d'apres le CONTENU : "image/png" | "image/jpeg" | "image/webp" | None."""
    if not data or len(data) < 16:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR" and b"IEND" in data[-16:]:
        return "image/png"
    if data[:3] == b"\xff\xd8\xff" and data.rstrip(b"\x00")[-2:] == b"\xff\xd9":
        return "image/jpeg"
    if (data[:4] == b"RIFF" and data[8:12] == b"WEBP" and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X")
            and int.from_bytes(data[4:8], "little") + 8 <= len(data) + 1):
        return "image/webp"
    return None


def check_image(data):
    """(type, None) si l'image est acceptable, sinon (None, raison)."""
    if not data:
        return None, "image vide"
    if len(data) > MAX_IMAGE:
        return None, "image trop lourde (%d Ko, 64 Ko au plus)" % (len(data) // 1024)
    if data.lstrip()[:5].lower() in (b"<?xml", b"<svg ", b"<svg>") or b"<svg" in data[:256].lower():
        return None, "SVG refuse"
    kind = sniff(data)
    if kind is None:
        return None, "pas une vraie image PNG, JPEG ou WebP"
    return kind, None


def _clean_hash(h):
    return h if isinstance(h, str) and HASH_RE.match(h) else None


# ================================================================ hote
class ProfileHub:
    """Profils recus des amis + profil de l'hote ; images gardees par empreinte ; relais en petits textes."""

    def __init__(self, registry, host_store=None, beta_fn=lambda: True, host_name="l'hote", owners_fn=None):
        self._registry = registry          # engine/profiles.PlayerProfiles : regle « une couleur par joueur »
        self._host_store = host_store      # engine/profile.ProfileStore de l'hote (None : pas de profil hote)
        self._beta = beta_fn
        self._host_name = host_name
        self._lock = threading.Lock()
        self._images = {}                  # empreinte -> (octets, type)
        self._friends = {}                 # ip -> {"name", "photo", "images", "symbol", "seen"}
        self._host = {"photo": None, "images": [], "symbol": "none", "t": 0.0}
        self.stats = {"refused_images": 0, "images_in": 0, "images_out": 0}
        # etape 5 : places occupees par chaque joueur (engine/core.Engine.profile_owners) ; cles relayees anonymes
        # (les amis ne recoivent pas les adresses des autres amis)
        self._owners = owners_fn
        self._salt = os.urandom(8)
        self.conflicts = []

    def enabled(self):
        try:
            return bool(self._beta())
        except Exception:
            return False

    # ---- profil de l'hote (fichiers de config/profil_hote, relus au plus toutes les 2 s)
    def _host_refresh(self):
        if self._host_store is None or time.monotonic() - self._host["t"] < 2.0:
            return
        v = self._host_store.net_view()
        photo = None
        with self._lock:
            if v["photo"] and check_image(v["photo"])[0]:
                photo = image_hash(v["photo"])
                self._images[photo] = (v["photo"], sniff(v["photo"]))
            shared = {}
            for im in v["images"]:
                if im["shared"] and check_image(im["data"])[0]:
                    h = image_hash(im["data"])
                    self._images[h] = (im["data"], sniff(im["data"]))
                    shared[im["id"]] = h
            sym = v["symbol"]
            if sym.startswith("img:"):
                sym = "img:" + shared[sym[4:]] if sym[4:] in shared else "none"      # symbole prive : pas relaye
            self._host = {"photo": photo, "images": list(shared.values())[:MAX_IMAGES], "symbol": sym,
                          "t": time.monotonic(), "chosen": bool(v["color"])}
        name = self._host_name() if callable(self._host_name) else self._host_name     # pseudo de l'hote
        self._registry.join(HOST_KEY, name, {"color": v["color"], "photo": photo, "symbol": sym})

    def host_changed(self):
        self._host["t"] = 0.0

    # ---- reception
    def receive(self, ip, raw):
        """Textes du profil d'un ami (octets JSON). Ne leve jamais d'exception."""
        try:
            meta = json.loads(raw.decode("utf-8"))
            if not isinstance(meta, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return {"ok": False, "message": "profil illisible"}
        name = " ".join(str(meta.get("name") or ip).split())[:24] or ip
        color = meta.get("color") if meta.get("color") in COLOR_IDS else None
        photo = _clean_hash(meta.get("photo"))
        images = []
        for h in (meta.get("images") or [])[:MAX_IMAGES] if isinstance(meta.get("images"), list) else []:
            if _clean_hash(h) and h not in images:
                images.append(h)
        sym = meta.get("symbol")
        if not (sym in SYMBOL_IDS or is_host_symbol(sym) or (isinstance(sym, str) and sym.startswith("img:") and sym[4:] in images)):
            sym = "none"                                     # inconnu ou image privee : pas de symbole
        with self._lock:
            old = self._friends.get(ip)
            self._friends[ip] = {"name": name, "photo": photo, "images": images, "symbol": sym, "seen": time.monotonic()}
            missing = [h for h in ([photo] if photo else []) + images if h not in self._images]
        r = self._registry.join(ip, name, {"color": color, "photo": photo, "symbol": "none" if is_host_symbol(sym) else sym})
        prof = r["profile"]
        refused = None
        if not r["ok"] and color:
            refused = "color"                    # le registre lui a laisse sa couleur d'avant (ou une par defaut)
        if old is None or refused:
            self._gc()
        return {"ok": refused is None, "message": r["message"], "color": (self._registry.get(ip) or {}).get("color"),
                "color_default": prof["color_default"], "refused": refused, "missing": missing}

    def receive_image(self, ip, h, data):
        """Une image demandee a cet ami (dans « missing »). Ne leve jamais d'exception."""
        h = _clean_hash(h)
        with self._lock:
            f = self._friends.get(ip)
            wanted = f is not None and h is not None and (h == f["photo"] or h in f["images"])
        if not wanted:
            self.stats["refused_images"] += 1
            return {"ok": False, "message": "image non demandee"}
        kind, why = check_image(data)
        if kind is None:
            self.stats["refused_images"] += 1
            return {"ok": False, "message": why}
        if image_hash(data) != h:
            self.stats["refused_images"] += 1
            return {"ok": False, "message": "empreinte fausse"}
        with self._lock:
            if sum(len(b) for b, _ in self._images.values()) + len(data) > MAX_TOTAL:
                self.stats["refused_images"] += 1
                return {"ok": False, "message": "plus de place chez l'hote"}
            self._images[h] = (data, kind)
            self.stats["images_in"] += 1
        return {"ok": True, "message": "image recue"}

    def touch(self, ip):
        with self._lock:
            if ip in self._friends:
                self._friends[ip]["seen"] = time.monotonic()

    def known(self, ip):
        with self._lock:
            return ip in self._friends

    # ---- relais
    def _gc(self):
        """Oublie les amis partis (couleur liberee) et les images que plus personne n'utilise."""
        now = time.monotonic()
        with self._lock:
            gone = [ip for ip, f in self._friends.items() if now - f["seen"] > GONE_AFTER]
            for ip in gone:
                self._friends.pop(ip)
            used = set(self._host["images"]) | ({self._host["photo"]} if self._host["photo"] else set())
            for f in self._friends.values():
                used |= set(f["images"]) | ({f["photo"]} if f["photo"] else set())
            for h in [h for h in self._images if h not in used]:
                self._images.pop(h)
        for ip in gone:
            self._registry.leave(ip)

    def public_key(self, key):
        return key if key == HOST_KEY else "j" + hashlib.sha256(self._salt + key.encode()).hexdigest()[:8]

    def _shown_symbol(self, sym):
        """Etape 6 : « host:<empreinte> » -> l'image de l'hote si elle est ENCORE partagee, sinon « pas de symbole »."""
        if is_host_symbol(sym):
            h = sym[5:]
            return "img:" + h if h in self._host["images"] and h in self._images else "none"
        return sym

    def relay(self):
        """Liste de petits textes pour la reponse de chaque seconde (aucune image dedans)."""
        self._host_refresh()
        self._gc()
        owners = {}
        if self._owners is not None:
            try:
                got = self._owners()
                owners, self.conflicts = got.get("owners") or {}, got.get("conflicts") or []
            except Exception:
                owners = {}
        out = []
        with self._lock:
            entries = [(HOST_KEY, self._host)] + sorted(self._friends.items())
            for key, f in entries:
                p = self._registry.get(key)
                if p is None:
                    continue
                out.append({"key": self.public_key(key), "name": p["name"], "color": p["color"],
                            "places": owners.get(key, []),
                            "symbol": self._shown_symbol(f["symbol"]), "photo": f["photo"] if f["photo"] in self._images else None,
                            "images": [h for h in f["images"] if h in self._images]})
        return out

    def local_image(self, h):
        """Pour la page de l'hote (pas de reseau, pas compte dans les envois)."""
        h = _clean_hash(h)
        with self._lock:
            return self._images.get(h) if h else None

    def image(self, h):
        """(octets, type) d'une image relayee, ou None."""
        h = _clean_hash(h)
        with self._lock:
            got = self._images.get(h) if h else None
            if got:
                self.stats["images_out"] += 1
            return got


# ================================================================ ami
class ProfileSync:
    """Cote ami : envoie son profil une fois au Rejoindre puis a chaque changement (jamais chaque seconde) ;
    telecharge chaque image relayee UNE fois et la garde en cache."""

    def __init__(self, store, host, port, info_fn, beta_fn):
        """info_fn() -> (pseudo, code de session) ; beta_fn() -> case beta cochee ?"""
        self._store, self._host, self._port = store, host, port
        self._info, self._beta = info_fn, beta_fn
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._sent = None                # textes envoyes la derniere fois (et acceptes par l'hote)
        self._wake = threading.Event()
        self._running = True
        self.cache = {}                  # empreinte -> octets (images des autres)
        self._failed = {}                # empreinte -> moment du dernier echec (pas de nouvel essai avant 30 s)
        self.downloads = 0
        self.pushes = 0
        self._last_push = -1e9
        self.status = {"level": "wait", "text": "profil pas encore envoye"}
        self._urlopen = urllib.request.urlopen   # remplacable au banc (une adresse par faux ami)
        self._wake.set()                 # premier envoi tout de suite (Rejoindre)
        threading.Thread(target=self._loop, name="profile-sync", daemon=True).start()

    def _url(self, path, **q):
        q["code"] = self._info()[1] or ""
        return "http://%s:%d%s?%s" % (self._host, self._port, path, urllib.parse.urlencode(q))

    def _post(self, path, body, ctype, **q):
        req = urllib.request.Request(self._url(path, **q), data=body, headers={"Content-Type": ctype}, method="POST")
        try:
            with self._urlopen(req, timeout=3.0) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode("utf-8"))
            except (ValueError, OSError):
                return {"ok": False, "message": "l'hote refuse (%d)" % e.code}
        except (OSError, ValueError) as e:
            return {"ok": False, "message": "pas de reponse de l'hote (%s)" % e, "offline": True}

    def _meta(self):
        """(textes du profil, {empreinte: octets}) : seulement la photo et les images PARTAGEES."""
        v = self._store.net_view()
        files = {}
        photo = None
        if v["photo"] and check_image(v["photo"])[0]:
            photo = image_hash(v["photo"])
            files[photo] = v["photo"]
        shared = {}
        for im in v["images"]:
            if im["shared"] and check_image(im["data"])[0]:
                h = image_hash(im["data"])
                files[h] = im["data"]
                shared[im["id"]] = h
        sym = v["symbol"]
        if sym.startswith("img:"):
            sym = "img:" + shared[sym[4:]] if sym[4:] in shared else "private"
        meta = {"name": self._info()[0] or "", "color": v["color"], "symbol": sym, "photo": photo,
                "images": list(shared.values())[:MAX_IMAGES]}
        return meta, files

    def push(self):
        """Envoie le profil (et les images que l'hote n'a pas). Renvoie la reponse de l'hote."""
        if not self._beta():
            return {"ok": False, "message": "mode beta decoche : rien n'est envoye"}
        with self._send_lock:
            meta, files = self._meta()
            r = self._post("/profile", json.dumps(meta).encode("utf-8"), "application/json")
            self.pushes += 1
            for h in (r.get("missing") or []) if isinstance(r.get("missing"), list) else []:
                if h in files:
                    ri = self._post("/profile/image", files[h], "application/octet-stream", h=h)
                    if not ri.get("ok"):
                        r.setdefault("image_errors", []).append(ri.get("message"))
            self._last_push = time.monotonic()
            if not r.get("offline") and "color" in r:
                self._sent = meta            # recu par l'hote (meme si la couleur est refusee) : pas de renvoi en boucle
            level = "ok" if r.get("ok") else "error"
            text = r.get("message") or "-"
            if r.get("ok"):
                text = "profil envoye a l'hote"
            self.status = {"level": level, "text": text}
            return r

    def changed(self):
        """Le profil a change (page profil) : envoi au prochain tour (tout de suite)."""
        self._wake.set()

    def on_answer(self, answer):
        """Appele apres chaque reponse de l'hote (chaque seconde) : rien n'est envoye si rien n'a change."""
        if not answer or not self._beta() or "profiles" not in answer:
            return
        if not answer.get("profile_known") and time.monotonic() - self._last_push > 10.0:
            self._sent = None                     # hote relance, ou premier passage : il faut renvoyer
            self._wake.set()
        want = []
        now = time.monotonic()
        for p in answer.get("profiles") or []:
            for h in ([p.get("photo")] if p.get("photo") else []) + list(p.get("images") or []):
                h = _clean_hash(h)
                if h and h not in self.cache and now - self._failed.get(h, -1e9) > 30.0 and h not in want:
                    want.append(h)
        if want:
            threading.Thread(target=self._download, args=(want,), daemon=True).start()

    def _download(self, hashes):
        for h in hashes:
            with self._lock:
                if h in self.cache:
                    continue
            try:
                with self._urlopen(self._url("/profile/image", h=h), timeout=3.0) as r:
                    data = r.read(MAX_IMAGE + 1)
            except (OSError, ValueError):
                self._failed[h] = time.monotonic()
                continue
            if check_image(data)[0] and image_hash(data) == h:
                with self._lock:
                    if h not in self.cache:
                        self.cache[h] = data
                        self.downloads += 1
            else:
                self._failed[h] = time.monotonic()

    def _loop(self):
        while self._running:
            self._wake.wait(5.0)
            self._wake.clear()
            if not self._running or not self._beta():
                continue
            try:
                meta, _ = self._meta()
            except Exception:
                continue
            if meta != self._sent:                # rien n'a change : rien n'est envoye
                self.push()

    def close(self):
        self._running = False
        self._wake.set()
