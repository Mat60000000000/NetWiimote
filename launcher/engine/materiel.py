"""« Mon matériel » (beta, etapes 4 et 6 de la 1re maquette) : ce que le joueur possede, coche sur ui/mon_materiel.html.

config/materiel.json, sur CE PC seulement :
  {"possede": ["wiiplus", "nunchuk", ...], "bluetooth": "oui" | "non" | "inconnu",
   "manuel": [ids touches a la main], "bt_manuel": bool,           (etape 6 : choix du joueur, jamais touches par la detection)
   "detecte": [ids pre-coches par la derniere detection], "bt_detecte": bool,
   "vu": [tout ce que la derniere detection a vu, meme decoche a la main]}   (etape 7 : le test ne cache jamais une
   ligne d'une manette vue sur ce PC)
   "reglages": [ids pre-coches d'apres les reglages du lanceur, pas vus : la case « Utiliser ma Steam Controller »]
Jamais envoye a l'hote ni aux amis (aucun moteur reseau ne lit ce fichier), jamais dans un paquet ni le setup
(config/ est exclu par engine/update_pack.py, NetWiimote_*.iss et installateur/verifier_exclusions.py).
Detection : engine/materiel_detect.py (passive) ; apply_detection ne fait qu'AJOUTER des cases non touchees a la main
et ne met le Bluetooth sur « Oui » que s'il n'a pas ete choisi a la main. Elle n'enleve jamais rien."""
import threading

from . import settings

FILE = "materiel.json"
# ordre des cartes de la page ; la Wiimote Plus blanche et la noire sont UNE seule carte (cochees ensemble)
ITEMS = ("wii", "wiiplus", "switchpro", "ds4", "dualsense", "switch2", "deck", "steam2", "xbox",
         "nunchuk", "motionplus", "ir", "dolphin")
BLUETOOTH = ("oui", "non", "inconnu")
DEFAULT_BT = "inconnu"                 # « Je ne sais pas » choisi au depart
DEFAULTS = {"possede": [], "bluetooth": DEFAULT_BT, "manuel": [], "bt_manuel": False, "detecte": [], "bt_detecte": False, "vu": [], "reglages": []}
_lock = threading.Lock()               # un clic et une detection en meme temps : l'un apres l'autre


def _ids(value):
    s = set(x for x in value if isinstance(x, str)) if isinstance(value, list) else set()
    return [i for i in ITEMS if i in s]


def get(config_dir=settings.CONFIG_DIR):
    """Etat complet (voir en haut). Jamais d'exception : fichier absent ou abime = rien de coche, « Je ne sais pas »."""
    data = settings.load(FILE, dict(DEFAULTS, manuel=None), config_dir)
    if data.get("manuel") is None:
        # fichier de l'etape 4 (sans « manuel ») : tout ce qui y est coche, et la reponse Bluetooth si ce n'est pas
        # « Je ne sais pas », a ete choisi a la main. Une case decochee a la main a l'etape 4 ne se distingue pas.
        data["manuel"] = data.get("possede") if isinstance(data.get("possede"), list) else []
        data["bt_manuel"] = data.get("bluetooth") in ("oui", "non")
    bt = data.get("bluetooth")
    out = {"possede": _ids(data.get("possede")), "bluetooth": bt if bt in BLUETOOTH else DEFAULT_BT,
           "manuel": _ids(data.get("manuel")), "bt_manuel": data.get("bt_manuel") is True,
           "detecte": _ids(data.get("detecte")), "bt_detecte": data.get("bt_detecte") is True, "vu": _ids(data.get("vu")),
           "reglages": _ids(data.get("reglages"))}
    out["detecte"] = [i for i in out["detecte"] if i in out["possede"] and i not in out["manuel"]]
    out["reglages"] = [i for i in out["reglages"] if i in out["detecte"]]
    out["bt_detecte"] = out["bt_detecte"] and not out["bt_manuel"] and out["bluetooth"] == "oui"
    return out


def _write(data, config_dir):
    ok = settings.save(FILE, data, config_dir)
    out = get(config_dir) if ok else dict(data)
    out.update(ok=ok, message="enregistre sur ce PC" if ok else "non enregistre (dossier config en lecture seule ?)")
    return out


def save(owned, bluetooth, config_dir=settings.CONFIG_DIR, changed=None):
    """Choix du joueur. changed = l'id de la carte cliquee, ou "bluetooth" : seul ce choix est applique, sur l'etat
    du fichier (une detection arrivee entre-temps n'est pas effacee), et il devient « manuel ». Sans changed : toute la
    liste est enregistree et chaque difference devient « manuelle ». Refuse un nom inconnu (rien n'est ecrit)."""
    if not isinstance(owned, (list, tuple)) or not all(isinstance(x, str) for x in owned):
        return {"ok": False, "message": "liste du materiel invalide"}
    unknown = [x for x in owned if x not in ITEMS]
    if unknown:
        return {"ok": False, "message": "materiel inconnu : %s" % ", ".join(unknown[:3])}
    if bluetooth not in BLUETOOTH:
        return {"ok": False, "message": "reponse Bluetooth inconnue"}
    if changed is not None and changed not in ITEMS and changed != "bluetooth":
        return {"ok": False, "message": "choix inconnu"}
    with _lock:
        cur = get(config_dir)
        have, manual, bt, bt_manual = set(cur["possede"]), set(cur["manuel"]), cur["bluetooth"], cur["bt_manuel"]
        if changed is None:
            want = set(owned)
            manual |= have ^ want
            have = want
            if bluetooth != bt:
                bt, bt_manual = bluetooth, True
        elif changed == "bluetooth":
            bt, bt_manual = bluetooth, True
        else:
            (have.add if changed in owned else have.discard)(changed)
            manual.add(changed)
        data = {"possede": [i for i in ITEMS if i in have], "bluetooth": bt, "manuel": [i for i in ITEMS if i in manual],
                "bt_manuel": bt_manual, "detecte": [i for i in cur["detecte"] if i not in manual],
                "bt_detecte": cur["bt_detecte"] and not bt_manual, "vu": cur["vu"],
                "reglages": [i for i in cur["reglages"] if i not in manual]}
        return _write(data, config_dir)


def apply_detection(found, bluetooth=None, config_dir=settings.CONFIG_DIR, from_settings=()):
    """Resultat de materiel_detect.detect : coche les ids trouves que le joueur n'a pas touches a la main ; met le
    Bluetooth sur « oui » si prouve et pas choisi a la main. N'enleve jamais rien.
    from_settings : ids pre-coches d'apres les reglages (« Utiliser ma Steam Controller » -> steam2), meme regle (un choix
    a la main gagne toujours), mention « d'apres tes reglages » ; ils ne comptent PAS comme « vus » sur ce PC."""
    found = [i for i in found if i in ITEMS]
    seen = list(found)
    found = found + [i for i in from_settings if i in ITEMS and i not in found]
    with _lock:
        cur = get(config_dir)
        manual = set(cur["manuel"])
        have = set(cur["possede"])
        new_det = [i for i in found if i not in manual]
        have |= set(new_det)
        bt, bt_det = cur["bluetooth"], False
        if bluetooth == "oui" and not cur["bt_manuel"]:
            bt, bt_det = "oui", True
        data = {"possede": [i for i in ITEMS if i in have], "bluetooth": bt, "manuel": cur["manuel"],
                "bt_manuel": cur["bt_manuel"], "detecte": [i for i in ITEMS if i in new_det], "bt_detecte": bt_det,
                "vu": [i for i in ITEMS if i in seen],
                "reglages": [i for i in ITEMS if i in new_det and i not in seen]}
        return _write(data, config_dir)
