"""Joueurs : construit la liste des joueurs a partir du status de Cemu, de l'etat du relais et des pseudos.
Ne parle ni a Cemu ni a l'interface.

Numero de joueur = numero de l'emplacement (Joueur 1 = Controller 1 = GamePad, Joueur N = Controller N).
Le pseudo est attache a la personne par une cle stable :
  net:N    Wiimote reseau du pont lance avec --slot N (0..3)
  dsu:N    manette DSU numero N (la manette de l'ami via le relais)
  place:N  autre manette (Wiimote branchee sur ce PC...) : pas d'identite stable, le pseudo suit l'emplacement
Comme swap deplace les manettes, le pseudo d'une Wiimote reseau suit la personne.
"""
import json
import os
import re
import threading

KEY_RE = re.compile(r"^(net:[0-3]|dsu:[0-7]|place:[1-8])$")
NAME_MAX = 24


class NameStore:
    """Pseudos enregistres dans players.json : {"net:0": "Leo", "dsu:1": "Sam"}."""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._names = {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self._names = {k: str(v) for k, v in data.items() if KEY_RE.match(k)}
        except (OSError, ValueError):
            pass

    def all(self):
        with self._lock:
            return dict(self._names)

    def set(self, key, name):
        """Renvoie {"ok", "message"}. Un pseudo vide efface le pseudo (retour a 'Joueur N')."""
        if not KEY_RE.match(key or ""):
            return {"ok": False, "message": "cle de joueur inconnue : %s" % key}
        name = " ".join(str(name or "").split())[:NAME_MAX]
        with self._lock:
            if name:
                self._names[key] = name
            else:
                self._names.pop(key, None)
            data = dict(self._names)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)           # ecrit d'un coup : jamais de fichier a moitie ecrit
        except OSError as e:
            return {"ok": False, "message": "pseudo non enregistre : %s" % e}
        return {"ok": True, "message": ("pseudo enregistre : %s" % name) if name else "pseudo efface"}


def device_key(dev, place):
    if dev.get("api") == "Wiimote" and dev.get("netslot") is not None and 0 <= dev["netslot"] <= 3:
        return "net:%d" % dev["netslot"]
    if dev.get("api") == "DSUController" and dev.get("id") is not None and 0 <= dev["id"] <= 7:
        return "dsu:%d" % dev["id"]
    return "place:%d" % place


def device_label(dev):
    api = dev.get("api")
    if api == "Wiimote":
        if dev.get("netslot") is not None and dev["netslot"] <= 3:
            return "Wiimote reseau (pont %d)" % dev["netslot"]
        return "Wiimote de ce PC"
    if api == "DSUController":
        return "manette DSU %s" % dev.get("id")
    return dev.get("name", "?")


def is_host_pad(dev):
    """Manette branchee sur le PC de l'hote (Pro Controller, manette SDL / XInput, clavier, Wiimote de ce PC) : ni
    Wiimote reseau (pont d'un ami) ni manette DSU (relais des amis, Mes manettes)."""
    api = dev.get("api")
    if api == "Wiimote":
        return dev.get("netslot") is None or not 0 <= dev["netslot"] <= 3
    return api != "DSUController"


def kind_label(ctype):
    return {"Wii U GamePad": "GamePad", "Wiimote": "Wiimote", "Wii U Pro Controller": "Pro Controller",
            "Wii U Classic Controller": "Manette Classique"}.get(ctype, ctype or "?")


XBOX = "Xbox"


def build(controllers, relay, names, dsu_slot, friend_names=None, local_key=None, local_kind=None):
    """Renvoie {"players": [...], "free_places": [...], "waiting": [...]}.
    players     emplacement avec une manette connectee
    free_places emplacement active sans manette connectee (grise ; une place Wiimote libre peut recevoir un joueur)
    waiting     ami DSU connecte au relais mais dont la manette n'est pas encore dans la partie
                (l'ami actif du relais, cle dsu:N, puis les amis en attente, cle dsuwait:<ip>)
    friend_names  {ip: pseudo} des lanceurs des amis (canal des roles)
    local_key     cle de la manette DSU de ce PC (Mes manettes), ex. dsu:0 ; None si aucune
    local_kind    21/12 : "xbox" si cette manette de ce PC est une manette Xbox (sinon None)
    Manette Xbox d'un ami (relay["agent_kind"] / agents[]["kind"] == "xbox") ou de ce PC : appareil « Xbox »."""
    friend_names = friend_names or {}
    agent_xbox = relay.get("agent_kind") == "xbox"
    xbox_ips = {a.get("ip") for a in relay.get("agents") or [] if isinstance(a, dict) and a.get("kind") == "xbox"}
    active = relay.get("agent") if relay.get("running") else None
    active_name = friend_names.get(active.rsplit(":", 1)[0]) if active else None
    players, free, waiting = [], [], []
    used_keys = set()
    for ctl in controllers:
        place, ctype = ctl["number"], ctl["type"]
        if ctype is None:
            continue                               # emplacement desactive : pas montre
        connected = [d for d in ctl["devices"] if d["connected"]]
        base = {"place": place, "kind": kind_label(ctype), "gamepad": ctl["gamepad_target"],
                "swappable": ctype == "Wiimote"}
        if not connected:
            why = "aucune manette" if not ctl["devices"] else "%s pas connectee" % device_label(ctl["devices"][0])
            free.append(dict(base, reason=why))
            continue
        dev = connected[0]
        key = device_key(dev, place)
        used_keys.add(key)
        name = active_name if key == "dsu:%d" % dsu_slot and active_name else names.get(key, "")
        host_pad = is_host_pad(dev)               # manette de l'hote : son pseudo et son profil (core.profile_owners)
        default = "Hote (manette de ce PC)" if key == local_key or host_pad else "Joueur %d" % place
        device = device_label(dev)
        if host_pad and ctype == "Wii U Pro Controller":
            device = "Pro Controller (manette de ce PC)"
        elif key == local_key and local_kind == "xbox":
            device = "Xbox (manette de ce PC)"
        elif key == "dsu:%d" % dsu_slot and key != local_key and agent_xbox:
            device = XBOX                         # la manette Xbox de l'ami actif du relais
        players.append(dict(base, key=key, name=name, default_name=default,
                            device=device, motion=dev["motion"],
                            can_get_gamepad=False, host_pad=host_pad))
    friend_key = "dsu:%d" % dsu_slot
    if relay.get("running") and relay.get("agent_alive") and friend_key not in used_keys:
        waiting.append({"key": friend_key, "name": active_name or names.get(friend_key, ""),
                        "default_name": "Ami (manette Xbox)" if agent_xbox else "Ami (manette DSU)",
                        "device": XBOX if agent_xbox else "manette DSU %d" % dsu_slot, "can_get_gamepad": True})
    if relay.get("running"):
        holder = active_name or "l'ami actif"
        for ip in relay.get("waiting", []):
            waiting.append({"key": "dsuwait:%s" % ip, "name": friend_names.get(ip, ""), "default_name": "Ami %s" % ip,
                            "device": ("Xbox (%s)" if ip in xbox_ips else "manette DSU (%s)") % ip,
                            "can_get_gamepad": True, "fixed_name": True,
                            "note": "en attente : la manette DSU sert a %s" % holder})
    return {"players": players, "free_places": free, "waiting": waiting}


class OwnedNames:
    """Beta : noms donnes a la main, attaches a la manette ET a l'ami qui la tient (noms_beta.json) :
    {"net:2": {"SAP635": "Le champion"}}. Un autre ami sur la meme manette ne recoit pas ce nom."""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._names = {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self._names = {k: {str(o): str(n) for o, n in v.items()} for k, v in data.items()
                               if KEY_RE.match(k) and isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            pass

    def get(self, key, owner):
        with self._lock:
            return (self._names.get(key) or {}).get(owner)

    def set(self, key, owner, name):
        name = " ".join(str(name or "").split())[:NAME_MAX]
        with self._lock:
            d = self._names.setdefault(key, {})
            if name:
                d[owner] = name
            else:
                d.pop(owner, None)
            if not d:
                self._names.pop(key, None)
            data = {k: dict(v) for k, v in self._names.items()}
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except OSError as e:
            return {"ok": False, "message": "nom non enregistre : %s" % e}
        return {"ok": True, "message": ("nom de la manette de %s : %s" % (owner, name)) if name else
                "nom efface : la manette reprend le pseudo de %s" % owner}


def owned_name(key, owner, legacy, owned):
    """Beta : nom a afficher pour la manette `key` tenue par l'ami `owner`.
    1. nom donne a la main pour CET ami sur cette manette (noms_beta.json) ;
    2. sinon un ancien nom de players.json, seulement s'il contient le pseudo de cet ami (« PC de test Wiimote » -> PC de test seulement) ;
    3. sinon rien : la carte montre le pseudo de l'ami (nom par defaut)."""
    if owned:
        return owned
    if legacy and owner and owner.lower() in legacy.lower():
        return legacy
    return ""


def display_name(entry):
    return entry.get("name") or entry.get("default_name") or "?"
