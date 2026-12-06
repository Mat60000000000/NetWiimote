"""Mode beta et profil de l'ami (27/11/2026, etapes 1 et 2 du plan « profils »).

- config/beta.json : {"beta": true/false}. Case « beta » des pages hote et ami ; decochee, rien ne change dans le lanceur.
  Sans beta.json (aucun choix enregistre, installation neuve) : beta ACTIVE (etape 8, BETA_DEFAUT).
- config/profil/ : profil de l'ami, garde CHEZ LUI (rien n'est envoye sur le reseau a cette etape) :
    profil.json         {"color": id ou null, "symbol": "none" | "star" | ... | "img:<id>"}
    photo.png           photo de profil, deja recadree en rond par la page, 128 x 128
    symboles/<id>.png   images de l'ami pour son symbole, 96 x 96
  Les images arrivent de la page deja reduites et converties en PNG (canvas) ; ici on n'accepte QUE du PNG de la bonne
  taille (signature et en-tete IHDR verifies) : jamais de SVG ni d'autre format sur le disque.
Le zip ami ne contient pas config/ : le profil n'en sort jamais.
"""
import base64
import binascii
import json
import os
import re
import struct
import threading

from . import settings

BETA_FILE = "beta.json"
PROFILE_DIR = "profil"          # profil de l'ami
HOST_PROFILE_DIR = "profil_hote"  # profil de l'hote (meme PC possible : dossier a part)
PHOTO_SIZE = 128
SYMBOL_SIZE = 96
MAX_PNG = 256 * 1024             # une image reduite fait bien moins ; au-dela, refus
MAX_IMAGES = 24
IMG_ID = re.compile(r"^[0-9a-f]{12}$")

# 16 couleurs, dans l'ordre de la palette (4 par ligne). hex = coque, plate = plaque devant, dpad = croix,
# abtn = bouton A, b12 = boutons 1 et 2 ; sw = pastille (2 couleurs, diagonale 55 % / 45 %) si autre que hex / plate.
# gp = boutons, sticks et croix du GamePad, frame = cadre de l'ecran (pour l'etape 5 ; par defaut gp = plate, frame = gp).
PALETTE = [
    {"id": "mario", "name": "Mario", "hex": "#c91d27", "plate": "#e03640", "dpad": "#14181d", "abtn": "#a8151d", "b12": "#4a2a1f", "gp": "#ffffff"},
    {"id": "luigi", "name": "Luigi", "hex": "#2a9040", "plate": "#3fb058", "dpad": "#14181d", "abtn": "#1f7a33", "b12": "#4a2a1f", "gp": "#ffffff"},
    {"id": "peach", "name": "Peach", "hex": "#ee6fa5", "plate": "#f8bfd6", "dpad": "#f2d33a", "abtn": "#ffffff", "b12": "#d9447f"},
    {"id": "daisy", "name": "Daisy", "hex": "#f4a34a", "plate": "#e6e53c", "dpad": "#ee5b1f", "abtn": "#ffffff", "b12": "#e8651f"},
    {"id": "harmony", "name": "Harmony", "hex": "#8ed6c8", "plate": "#cdf5ef", "dpad": "#f0c26a", "abtn": "#e6faf6", "b12": "#8cc9bb"},
    {"id": "yoshi", "name": "Yoshi", "hex": "#8fcf3f", "plate": "#f4f6f2", "dpad": "#ef8a2f", "abtn": "#ffffff", "b12": "#ef6a2f"},
    {"id": "birdo", "name": "Birdo", "hex": "#ec5fb5", "plate": "#fbd0e8", "dpad": "#ffffff", "abtn": "#ffffff", "b12": "#e8202a",
     "sw": ["#ec5fb5", "#e8202a"], "gp": "#ffffff", "frame": "#e8202a"},
    {"id": "toad", "name": "Toad", "hex": "#e6e3d8", "plate": "#f8f7f3", "dpad": "#c8262e", "abtn": "#c8262e", "b12": "#d94a3a", "gp": "#d42a32"},
    {"id": "wario", "name": "Wario", "hex": "#e9c11a", "plate": "#f7d93a", "dpad": "#14181d", "abtn": "#6b8f2a", "b12": "#6b8f2a", "gp": "#ffffff"},
    {"id": "waluigi", "name": "Waluigi", "hex": "#52298a", "plate": "#6b3aa8", "dpad": "#14181d", "abtn": "#f2c81d", "b12": "#f2c81d", "gp": "#ffffff"},
    {"id": "donkey_kong", "name": "Donkey Kong", "hex": "#7a4a22", "plate": "#e8c47a", "dpad": "#e8c47a", "abtn": "#3b8f3b", "b12": "#c8262e"},
    {"id": "bowser", "name": "Bowser", "hex": "#1f5a2e", "plate": "#f2b61c", "dpad": "#c8262e", "abtn": "#ffd21f", "b12": "#14181d"},
    {"id": "roi_boo", "name": "Roi Boo", "hex": "#cdc7da", "plate": "#f1eef7", "dpad": "#7a3fc0", "abtn": "#c93fd0", "b12": "#7a3fc0",
     "sw": ["#ece8f4", "#7a3fc0"], "gp": "#8a45d0"},
    {"id": "goomba", "name": "Goomba", "hex": "#a35d3d", "plate": "#e9d3b0", "dpad": "#4a2e1c", "abtn": "#f0dcb8", "b12": "#5a3a24",
     "sw": ["#a35d3d", "#e9d3b0"], "gp": "#f0dcb8"},
    {"id": "kamek", "name": "Kamek", "hex": "#2f9fe0", "plate": "#f4f6f8", "dpad": "#f2c81d", "abtn": "#f2c81d", "b12": "#ee6a2a",
     "sw": ["#2f9fe0", "#f2c81d"], "gp": "#f2c81d"},
    {"id": "flora_piranha", "name": "Flora Piranha", "hex": "#35993a", "plate": "#e8452f", "dpad": "#f5d52a", "abtn": "#f5d52a", "b12": "#f5d52a",
     "sw": ["#35993a", "#e8452f"], "gp": "#f5d52a"},
]
for _c in PALETTE:
    _c.setdefault("sw", [_c["hex"], _c["plate"]])
    _c.setdefault("gp", _c["plate"])
    _c.setdefault("frame", _c["gp"])
COLOR_IDS = [c["id"] for c in PALETTE]

# symboles proposes (dessins faits par la page) ; « none » = pas de symbole (✕)
SYMBOLS = [("none", "Pas de symbole"), ("star", "Étoile"), ("heart", "Cœur"), ("bolt", "Éclair"), ("moon", "Lune"),
           ("drop", "Goutte"), ("diamond", "Losange")]
SYMBOL_IDS = [s[0] for s in SYMBOLS]
# etape 6 (beta) : symbole = image partagee par l'hote, gardee par son empreinte ("host:<20 hexa>"). Garde tel quel meme
# si l'hote la rend privee (les autres voient alors « pas de symbole ») : s'il la repartage, l'ami la retrouve.
HOST_SYM_RE = re.compile(r"^host:[0-9a-f]{20}$")


def is_host_symbol(sym):
    return isinstance(sym, str) and bool(HOST_SYM_RE.match(sym))
DEFAULT_PROFILE = {"color": None, "symbol": "none", "shared": {}, "pseudo": ""}
HOST_PSEUDO = ""                 # pseudo de l'hote par defaut : VIDE (publication), chacun choisit le sien ; sans pseudo, les amis voient « Hôte »   # shared : images de l'hote partagees (id -> True)


def clean_pseudo(name):
    """24 caracteres au plus, espaces ramenes a un seul."""
    return " ".join(str(name or "").split())[:24]


# Etape 8 : la beta est ACTIVE par defaut, seulement quand AUCUN choix n'est enregistre (config/beta.json absent).
# Un choix enregistre (coche ou decoche, fichier ecrit par la case « Mode beta ») est garde tel quel ; ce defaut
# n'est jamais ecrit dans beta.json. Fichier present mais illisible : ancien defaut (decochee), rien n'est change.
BETA_DEFAUT = True


def beta_choice(config_dir=settings.CONFIG_DIR):
    """Choix enregistre : True / False, None si aucun (pas de beta.json), "illisible" si le fichier est abime."""
    path = os.path.join(config_dir, BETA_FILE)
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return bool(data["beta"]) if isinstance(data, dict) and "beta" in data else "illisible"
    except (OSError, ValueError):
        return "illisible"


def get_beta(config_dir=settings.CONFIG_DIR):
    c = beta_choice(config_dir)
    if c is None:
        return BETA_DEFAUT
    return False if c == "illisible" else c


LED_FILE = "voyants_place.txt"   # lu par wiimote_bridge.py (--led-file) : "1" = voyant de la place (beta)


def write_led_file(config_dir=settings.CONFIG_DIR):
    """Beta : "1" si la beta est cochee, "0" sinon. Le pont le relit a chaque ordre voyants de Cemu. Renvoie le chemin."""
    path = os.path.join(config_dir, LED_FILE)
    try:
        os.makedirs(config_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("1" if get_beta(config_dir) else "0")
    except OSError:
        pass
    return path


def set_beta(on, config_dir=settings.CONFIG_DIR):
    ok = settings.save(BETA_FILE, {"beta": bool(on)}, config_dir)
    if not ok:
        return {"ok": False, "message": "reglage beta non enregistre (dossier config en lecture seule ?)"}
    write_led_file(config_dir)                     # ponts en marche : pris en compte au prochain ordre voyants de Cemu
    return {"ok": True, "message": "mode beta active" if on else "mode beta desactive"}


def png_from_data_url(data, size):
    """data:image/png;base64,... -> octets PNG, si c'est bien un PNG de size x size ; sinon (None, raison)."""
    if not isinstance(data, str) or not data.startswith("data:image/png;base64,"):
        return None, "image refusee (format inattendu)"
    try:
        raw = base64.b64decode(data.split(",", 1)[1], validate=True)
    except (binascii.Error, ValueError):
        return None, "image illisible"
    if len(raw) > MAX_PNG:
        return None, "image trop lourde"
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        return None, "image refusee (pas un PNG)"
    w, h = struct.unpack(">II", raw[16:24])
    if (w, h) != (size, size):
        return None, "image refusee (taille %dx%d au lieu de %dx%d)" % (w, h, size, size)
    return raw, None


def _data_url(path):
    try:
        with open(path, "rb") as f:
            return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
    except OSError:
        return None


def _write(path, raw):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "wb") as f:
        f.write(raw)
    os.replace(path + ".tmp", path)


class ProfileStore:
    """Profil de l'ami dans config/profil/ (rien sur le reseau)."""

    def __init__(self, config_dir=settings.CONFIG_DIR, subdir=PROFILE_DIR):
        self.dir = os.path.join(config_dir, subdir)
        self.sym_dir = os.path.join(self.dir, "symboles")
        self.photo = os.path.join(self.dir, "photo.png")
        self._lock = threading.Lock()

    def _load(self):
        p = settings.load("profil.json", DEFAULT_PROFILE, self.dir)
        if p["color"] not in COLOR_IDS:
            p["color"] = None
        sym = p["symbol"]
        if not (sym in SYMBOL_IDS or is_host_symbol(sym) or (isinstance(sym, str) and sym.startswith("img:") and
                                      os.path.exists(os.path.join(self.sym_dir, sym[4:] + ".png")))):
            p["symbol"] = "none"
        if not isinstance(p["shared"], dict):
            p["shared"] = {}
        p["pseudo"] = clean_pseudo(p["pseudo"])
        return p

    def _save(self, p):
        return settings.save("profil.json", p, self.dir)

    def _images(self):
        try:
            names = sorted((n for n in os.listdir(self.sym_dir) if n.endswith(".png") and IMG_ID.match(n[:-4])),
                           key=lambda n: os.path.getmtime(os.path.join(self.sym_dir, n)))
        except OSError:
            return []
        return [n[:-4] for n in names]

    def get(self):
        with self._lock:
            p = self._load()
            images = [{"id": i, "data": _data_url(os.path.join(self.sym_dir, i + ".png")), "shared": bool(p["shared"].get(i))}
                      for i in self._images()]
            photo = _data_url(self.photo) if os.path.exists(self.photo) else None
        return {"color": p["color"], "symbol": p["symbol"], "photo": photo, "images": [i for i in images if i["data"]],
                "pseudo": p["pseudo"],
                "palette": PALETTE, "symbols": [{"id": i, "name": n} for i, n in SYMBOLS],
                "photo_size": PHOTO_SIZE, "symbol_size": SYMBOL_SIZE}

    def set_color(self, color):
        if color not in COLOR_IDS:
            return {"ok": False, "message": "couleur inconnue"}
        with self._lock:
            p = self._load()
            p["color"] = color
            ok = self._save(p)
        name = next(c["name"] for c in PALETTE if c["id"] == color)
        return {"ok": ok, "message": ("couleur enregistree : %s" % name) if ok else "couleur non enregistree"}

    def clear_color(self):
        """Couleur oubliee (refus de l'hote alors qu'aucune couleur n'etait choisie avant)."""
        with self._lock:
            p = self._load()
            p["color"] = None
            self._save(p)

    def set_symbol(self, symbol):
        with self._lock:
            ok_id = symbol in SYMBOL_IDS or is_host_symbol(symbol) or (isinstance(symbol, str) and symbol.startswith("img:")
                                             and symbol[4:] in self._images())
            if not ok_id:
                return {"ok": False, "message": "symbole inconnu"}
            p = self._load()
            p["symbol"] = symbol
            ok = self._save(p)
        return {"ok": ok, "message": "symbole enregistre" if ok else "symbole non enregistre"}

    def set_photo(self, data):
        """data : PNG 128 x 128 (deja recadre en rond par la page) ; None = photo enlevee."""
        if data is None:
            with self._lock:
                try:
                    os.remove(self.photo)
                except OSError:
                    pass
            return {"ok": True, "message": "photo enlevee"}
        raw, why = png_from_data_url(data, PHOTO_SIZE)
        if raw is None:
            return {"ok": False, "message": why}
        try:
            with self._lock:
                _write(self.photo, raw)
        except OSError as e:
            return {"ok": False, "message": "photo non enregistree : %s" % e}
        return {"ok": True, "message": "photo enregistree"}

    def add_image(self, data):
        """Nouvelle image de symbole (PNG 96 x 96) ; elle devient le symbole choisi."""
        raw, why = png_from_data_url(data, SYMBOL_SIZE)
        if raw is None:
            return {"ok": False, "message": why}
        with self._lock:
            if len(self._images()) >= MAX_IMAGES:
                return {"ok": False, "message": "deja %d images : supprime-en une (clic droit)" % MAX_IMAGES}
            iid = binascii.hexlify(os.urandom(6)).decode("ascii")
            try:
                _write(os.path.join(self.sym_dir, iid + ".png"), raw)
            except OSError as e:
                return {"ok": False, "message": "image non enregistree : %s" % e}
            p = self._load()
            p["symbol"] = "img:" + iid
            self._save(p)
        return {"ok": True, "message": "image ajoutee et choisie comme symbole", "id": iid}

    def remove_image(self, iid):
        if not isinstance(iid, str) or not IMG_ID.match(iid):
            return {"ok": False, "message": "image inconnue"}
        with self._lock:
            try:
                os.remove(os.path.join(self.sym_dir, iid + ".png"))
            except OSError:
                return {"ok": False, "message": "image deja supprimee"}
            p = self._load()                  # le symbole choisi n'existe plus -> « pas de symbole »
            if p["symbol"] == "img:" + iid:
                p["symbol"] = "none"
            p["shared"].pop(iid, None)
            self._save(p)
        return {"ok": True, "message": "image supprimee"}

    def set_shared(self, iid, on):
        """Image de l'hote « Partagee » ou « Privee » (privee par defaut). Etat seulement enregistre : il ne sert
        encore a rien cote amis (etape 6)."""
        with self._lock:
            if not isinstance(iid, str) or iid not in self._images():
                return {"ok": False, "message": "image inconnue"}
            p = self._load()
            if on:
                p["shared"][iid] = True
            else:
                p["shared"].pop(iid, None)
            ok = self._save(p)
        if not ok:
            return {"ok": False, "message": "etat non enregistre"}
        return {"ok": True, "message": "image partagee" if on else "image privee"}

    def net_view(self):
        """Pour l'envoi reseau (engine/profile_net.py) : octets de la photo et des images, avec l'etat Partagee."""
        with self._lock:
            p = self._load()
            photo = None
            try:
                with open(self.photo, "rb") as f:
                    photo = f.read()
            except OSError:
                pass
            images = []
            for i in self._images():
                try:
                    with open(os.path.join(self.sym_dir, i + ".png"), "rb") as f:
                        images.append({"id": i, "data": f.read(), "shared": bool(p["shared"].get(i))})
                except OSError:
                    pass
        return {"color": p["color"], "symbol": p["symbol"], "photo": photo, "images": images}

    def pseudo(self, default=""):
        with self._lock:
            return self._load()["pseudo"] or default

    def set_pseudo(self, name):
        name = clean_pseudo(name)
        with self._lock:
            p = self._load()
            p["pseudo"] = name
            ok = self._save(p)
        if not ok:
            return {"ok": False, "message": "pseudo non enregistre (dossier config en lecture seule ?)"}
        return {"ok": True, "message": "pseudo enregistre : %s" % name if name else "pseudo efface (les amis verront « Hote »)"}

    def summary(self):
        """{"color", "photo", "symbol"} pour le registre des joueurs (engine/profiles.py)."""
        with self._lock:
            p = self._load()
            photo = _data_url(self.photo) if os.path.exists(self.photo) else None
        return {"color": p["color"], "photo": photo, "symbol": p["symbol"]}
