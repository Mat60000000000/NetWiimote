"""Profils de manettes de Cemu (%APPDATA%\\Cemu\\controllerProfiles). Specifique a Cemu.

ensure_dsu_gamepad_profile : cree, s'il n'existe pas, un profil « GamePad lu en DSU » (boutons de la Steam Controller
servie par sc2dsu, memes boutons que le profil « Ami DSU relais » ; vibration a 100 %). On n'ecrase jamais un profil
existant : l'hote peut le retoucher dans Cemu (y compris le curseur « Rumble », jamais remis a 100 %).

install_net_wiimote_profiles (etape 9A, beta) : ajoute les profils « NetWiimote pont 0 » a « pont 3 » (Wiimote reseau
du pont N, MotionPlus, extension Auto, touches par defaut de Cemu), SEULEMENT ceux qui manquent, apres une sauvegarde
datee de controllerProfiles ; jamais d'ecrasement.
NETWIIMOTE_CEMU_PROFILES (variable d'environnement, pour les bancs) : autre dossier que celui de Cemu dans APPDATA."""
import os
import shutil
import time

PROFILE_DIR = os.environ.get("NETWIIMOTE_CEMU_PROFILES") or os.path.join(os.environ.get("APPDATA", ""), "Cemu",
                                                                           "controllerProfiles")

# (mapping du GamePad, bouton DSU) : copie du profil "Ami DSU relais" valide avec un ami (24 boutons)
MAPPINGS = [(1, 14), (2, 13), (3, 12), (4, 15), (5, 10), (6, 11), (7, 8), (8, 9), (9, 3), (10, 0), (15, 1),
            (17, 39), (18, 45), (19, 44), (20, 38), (16, 2), (21, 41), (22, 47), (23, 46), (24, 40),
            (11, 4), (12, 6), (13, 7), (14, 5)]

# <rumble> : curseur « Rumble » de Cemu, de 0 a 1 (Cemu envoie la force valeur x 255) ; 1 = 100 %
TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<emulated_controller>
\t<type>Wii U GamePad</type>
\t<profile>{name}</profile>
\t<toggle_display>0</toggle_display>
\t<controller>
\t\t<api>DSUController</api>
\t\t<uuid>{pad}</uuid>
\t\t<display_name>Controller {pad1}</display_name>
\t\t<motion>true</motion>
\t\t<rumble>1</rumble>
\t\t<axis>
\t\t\t<deadzone>0.25</deadzone>
\t\t\t<range>1</range>
\t\t</axis>
\t\t<rotation>
\t\t\t<deadzone>0.25</deadzone>
\t\t\t<range>1</range>
\t\t</rotation>
\t\t<trigger>
\t\t\t<deadzone>0.25</deadzone>
\t\t\t<range>1</range>
\t\t</trigger>
\t\t<ip>{ip}</ip>
\t\t<port>{port}</port>
\t\t<mappings>
{entries}\t\t</mappings>
\t</controller>
</emulated_controller>
"""


def ensure_dsu_gamepad_profile(name, ip, port, pad, profile_dir=PROFILE_DIR):
    """{"ok", "message", "created", "path"}."""
    path = os.path.join(profile_dir, name + ".xml")
    if os.path.exists(path):
        return {"ok": True, "message": "profil Cemu « %s » deja present" % name, "created": False, "path": path}
    entries = "".join("\t\t\t<entry>\n\t\t\t\t<mapping>%d</mapping>\n\t\t\t\t<button>%d</button>\n\t\t\t</entry>\n" % m
                      for m in MAPPINGS)
    try:
        os.makedirs(profile_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(TEMPLATE.format(name=name, pad=int(pad), pad1=int(pad) + 1, ip=ip, port=int(port), entries=entries))
    except OSError as e:
        return {"ok": False, "message": "profil Cemu « %s » impossible a creer : %s" % (name, e), "created": False,
                "path": path}
    return {"ok": True, "message": "profil Cemu « %s » cree" % name, "created": True, "path": path}


def read_dsu_address(index, profile_dir=None):
    """Beta, lecture seule : (ip, port) du serveur DSU de la manette de controller<index>.xml (place index + 1), ou None
    (fichier absent ou illisible, pas de manette DSU)."""
    import xml.etree.ElementTree as ET
    path = os.path.join(profile_dir or PROFILE_DIR, "controller%d.xml" % int(index))
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    for ctl in root.findall("controller"):
        if (ctl.findtext("api") or "").strip() != "DSUController":
            continue
        ip, port = (ctl.findtext("ip") or "").strip(), (ctl.findtext("port") or "").strip()
        if ip and port.isdigit():
            return ip, int(port)
    return None


# ---- etape 9A (beta) : profils « NetWiimote pont N » prets a charger dans Cemu ----
NET_PROFILE = "NetWiimote pont %d"
NET_SLOTS = (0, 1, 2, 3)
# touches par defaut de Cemu (WiimoteController::set_default_mapping) : (touche Wiimote du jeu, bouton de la Wiimote).
# Necessaires : un profil charge sans <mappings> n'a AUCUNE touche (Cemu ne met les touches par defaut qu'au choix
# d'une manette dans la fenetre, pas au chargement d'un profil).
WIIMOTE_MAPPINGS = [(1, 11), (2, 10), (3, 9), (4, 8), (5, 17), (6, 16), (7, 4), (8, 12), (9, 3), (10, 2), (11, 0),
                    (12, 1), (13, 39), (14, 45), (15, 44), (16, 38), (17, 15)]
WIIMOTE_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<emulated_controller>
\t<type>Wiimote</type>
\t<profile>{name}</profile>
\t<device_type>5</device_type>
\t<extension_auto>true</extension_auto>
\t<controller>
\t\t<api>Wiimote</api>
\t\t<uuid>{slot}</uuid>
\t\t<display_name>Controller {slot1}</display_name>
\t\t<motion>true</motion>
\t\t<axis>
\t\t\t<deadzone>0.25</deadzone>
\t\t\t<range>1</range>
\t\t</axis>
\t\t<rotation>
\t\t\t<deadzone>0.25</deadzone>
\t\t\t<range>1</range>
\t\t</rotation>
\t\t<trigger>
\t\t\t<deadzone>0.25</deadzone>
\t\t\t<range>1</range>
\t\t</trigger>
\t\t<packet_delay>25</packet_delay>
\t\t<mappings>
{entries}\t\t</mappings>
\t</controller>
</emulated_controller>
"""
USAGE = ("Pour t'en servir : dans Cemu NetWiimote, Options > Réglages des manettes, choisis la place d'un ami "
         "(Controller 2, Controller 3…), choisis le profil « NetWiimote pont N » (N = son numéro de pont) et clique "
         "sur « Charger ». Fais-le pour chaque ami, puis ferme la fenêtre : Cemu enregistre.")
WARNING = ("Attention : ces profils ne servent que dans Cemu NetWiimote. Dans le Cemu officiel (même dossier de "
           "profils), « NetWiimote pont N » prendrait la Wiimote n° N+1 branchée sur ce PC, pas celle d'un ami.")


def net_wiimote_profile_xml(slot):
    entries = "".join("\t\t\t<entry>\n\t\t\t\t<mapping>%d</mapping>\n\t\t\t\t<button>%d</button>\n\t\t\t</entry>\n" % m
                      for m in WIIMOTE_MAPPINGS)
    return WIIMOTE_TEMPLATE.format(name=NET_PROFILE % slot, slot=int(slot), slot1=int(slot) + 1, entries=entries)


def _backup(profile_dir, now=None):
    """Copie datee du dossier des profils, a cote (meme nom que la sauvegarde du premier lancement) ; None si rien a
    sauver (dossier absent ou sans profil). OSError si la copie echoue."""
    from ... import cemu_backup
    files = cemu_backup._profiles(profile_dir)
    if not files:
        return None
    t = time.localtime(now) if now is not None else time.localtime()
    dest = cemu_backup._free_name(os.path.dirname(os.path.abspath(profile_dir)), time.strftime("%Y-%m-%d_%Hh%M", t))
    shutil.copytree(profile_dir, dest)                  # dest n'existe pas : jamais d'ecrasement
    if sorted(cemu_backup._profiles(dest)) != sorted(files):
        raise OSError("copie incomplete")
    return dest


def install_net_wiimote_profiles(profile_dir=None, now=None):
    """{"ok", "added": [noms], "kept": [noms], "backup": chemin ou None, "message"}. N'ecrit que les profils absents."""
    profile_dir = profile_dir or PROFILE_DIR
    names = [NET_PROFILE % n for n in NET_SLOTS]
    path = lambda name: os.path.join(profile_dir, name + ".xml")
    kept = [n for n in names if os.path.exists(path(n))]
    todo = [n for n in names if n not in kept]
    res = {"ok": True, "added": [], "kept": kept, "backup": None}
    if not todo:
        res["message"] = ("Rien à ajouter : les 4 profils NetWiimote sont déjà dans Cemu, laissés tels quels.\n\n%s\n\n%s"
                          % (USAGE, WARNING))
        return res
    try:
        res["backup"] = _backup(profile_dir, now)
    except (OSError, shutil.Error) as e:
        res.update(ok=False, message="Sauvegarde de tes profils Cemu impossible (%s) : rien n'a été ajouté." % e)
        return res
    try:
        os.makedirs(profile_dir, exist_ok=True)
        for name in todo:
            slot = int(name.rsplit(" ", 1)[1])
            with open(path(name), "x", encoding="utf-8", newline="\n") as f:   # "x" : jamais d'ecrasement
                f.write(net_wiimote_profile_xml(slot))
            res["added"].append(name)
    except OSError as e:
        res["ok"] = False
        res["error"] = str(e)
    lines = []
    if res["added"]:
        lines.append("Ajoutés : %s." % ", ".join(res["added"]))
    if kept:
        lines.append("Déjà présents, laissés tels quels : %s." % ", ".join(kept))
    if not res["ok"]:
        lines.append("Erreur pendant l'ajout (%s), pas ajoutés : %s."
                     % (res["error"], ", ".join(n for n in todo if n not in res["added"])))
    lines.append("Sauvegarde de tes profils faite avant l'ajout : %s." % res["backup"] if res["backup"] else
                 "Pas de sauvegarde : tu n'avais encore aucun profil Cemu.")
    res["message"] = "\n".join(lines) + "\n\n" + USAGE + "\n\n" + WARNING
    return res
