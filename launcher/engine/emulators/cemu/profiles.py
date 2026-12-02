"""Profils de manettes de Cemu (%APPDATA%\\Cemu\\controllerProfiles). Specifique a Cemu.

ensure_dsu_gamepad_profile : cree, s'il n'existe pas, un profil « GamePad lu en DSU » (boutons de la Steam Controller
servie par sc2dsu, memes boutons que le profil « Ami DSU relais »). On n'ecrase jamais un profil existant : l'hote peut
le retoucher dans Cemu."""
import os

PROFILE_DIR = os.path.join(os.environ.get("APPDATA", ""), "Cemu", "controllerProfiles")

# (mapping du GamePad, bouton DSU) : copie du profil "Ami DSU relais" valide avec un ami (24 boutons)
MAPPINGS = [(1, 14), (2, 13), (3, 12), (4, 15), (5, 10), (6, 11), (7, 8), (8, 9), (9, 3), (10, 0), (15, 1),
            (17, 39), (18, 45), (19, 44), (20, 38), (16, 2), (21, 41), (22, 47), (23, 46), (24, 40),
            (11, 4), (12, 6), (13, 7), (14, 5)]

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
