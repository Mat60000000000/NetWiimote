"""« Mon materiel » (beta, etape 6) : detection PASSIVE de ce que ce PC voit, pour pre-cocher des cases.

Passif = on lit seulement la liste des peripheriques de Windows (Get-PnpDevice, comme dolphinbar.find_bars et le
comptage des Wiimote de hostcheck) et on pose UNE question « etat des manettes » au serveur sc2dsu local
(friend.query_dsu_pads, comme local_pads). Jamais : ouvrir un peripherique HID (pas de hidapi, pas de find_wiimotes,
pas de pont), redemarrer/desactiver un peripherique, envoyer un ordre a une manette, recherche en boucle.
Lance une fois a l'ouverture de la page et par le bouton « Detecter a nouveau ».

Ce qui est detecte (seulement si c'est sur, sinon rien) :
  - Dolphin Bar : USB 057E:0306/0330 (dolphinbar.find_bars). Ne dit RIEN sur le Bluetooth du PC.
  - Wiimote Plus appairee en Bluetooth (connectee ou non) : BTHENUM ..._VID&0002057E_PID&0330 (RVL-CNT-01-TR) ET
    057E:0330 dans la liste des appareils appaires de Windows (registre BTHPORT\\Parameters\\Devices, lu seulement).
    Une Wiimote en 0306 (classique, ou copie) : on ne pre-coche pas de modele (classique ? copie de Wiimote Plus ?).
  - Bluetooth du PC = « Oui » : une Wiimote (0306 ou 0330) ou une manette ci-dessous vue EN BLUETOOTH (BTHENUM / BLE).
  - Switch Pro (057E:2009), Switch 2 Pro (057E:2069), DualShock 4 (054C:05C4, 09CC, dongle 0BA0), DualSense
    (054C:0CE6, Edge 0DF2) : branchees en USB maintenant (parent USB reel) ou appairees en Bluetooth. Identifiants confirmes dans
    usb_ids.h de SDL. Une manette VIRTUELLE (DS4Windows/ViGEm : parent hors USB) est ignoree.
  - Steam Controller 2 : sc2dsu tourne sur ce PC ET il annonce une manette connectee (port DSU 26760).
  - Manette Xbox (21/12) : branchee maintenant, vue par XInput (engine/xinput.count_connected : lecture de l'etat
    seulement, aucun ordre a la manette). Attention : Steam ouvert peut presenter une autre manette comme une Xbox.
Jamais detecte : Wiimote classique, MotionPlus, Nunchuk, barre de capteur IR (aucun signe dans Windows), Steam Deck
(identifiant non verifie), Steam Controller 2 sans sc2dsu lance, manette USB debranchee, manette jamais appairee. Chaque mesure est isolee : une erreur = rien detecte."""
import json
import os
import re
import subprocess

NO_WINDOW = 0x08000000 if os.name == "nt" else 0

PADS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$out = @()
$re = 'VID[_&](0002|02)?(057E|054C)[_&]PID[_&](0306|0330|2009|2069|05C4|09CC|0BA0|0CE6|0DF2)'
foreach ($d in @(Get-PnpDevice | Where-Object { $_.InstanceId -match $re })) {
  $p = [string](Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName 'DEVPKEY_Device_Parent').Data
  $out += [pscustomobject]@{ id = [string]$d.InstanceId; parent = $p; present = [bool]$d.Present }
}
# appareils Bluetooth appaires (liste de Windows) : seulement VID et PID, ni nom ni adresse
$paired = @()
foreach ($k in @(Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices')) {
  $v = Get-ItemProperty -LiteralPath $k.PSPath
  if ($v.VID -ne $null -and $v.PID -ne $null) { $paired += ('{0:X4}:{1:X4}' -f [int]$v.VID, [int]$v.PID) }
}
ConvertTo-Json -Compress -Depth 3 -InputObject @{ devices = @($out); paired = @($paired) }
"""

KINDS = {("057E", "2009"): "switchpro", ("057E", "2069"): "switch2",
         ("054C", "05C4"): "ds4", ("054C", "09CC"): "ds4", ("054C", "0BA0"): "ds4",
         ("054C", "0CE6"): "dualsense", ("054C", "0DF2"): "dualsense"}
DEV = re.compile(r"VID[_&](?:0002|02)?(057E|054C)[_&]PID[_&]([0-9A-F]{4})", re.IGNORECASE)
NAMES = {"wiiplus": "Wiimote Plus (Bluetooth)", "dolphin": "Dolphin Bar", "steam2": "Steam Controller 2 (sc2dsu)",
         "switchpro": "Switch Pro Controller", "switch2": "Switch 2 Pro Controller", "ds4": "DualShock 4",
         "dualsense": "DualSense", "xbox": "Manette Xbox"}


def list_devices(timeout=20):
    """{"devices": [{"id", "parent", "present"}], "paired": ["057E:0330", ...]} : lecture seule de la liste des
    peripheriques de Windows et de la liste des appareils Bluetooth appaires (VID:PID seulement)."""
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", PADS_PS],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
                       timeout=timeout)
    data = json.loads((r.stdout or "").strip() or "{}")
    if not isinstance(data, dict):
        raise ValueError("reponse illisible")
    devs = data.get("devices") or []
    devs = [devs] if isinstance(devs, dict) else devs
    paired = data.get("paired") or []
    paired = [paired] if isinstance(paired, str) else paired
    return {"devices": [d for d in devs if isinstance(d, dict)], "paired": [str(x).upper() for x in paired]}


def _bus(dev):
    """'bt' (connecte en Bluetooth), 'usb' (branche en USB, parent USB reel), ou None (virtuel, doublon HID, inconnu)."""
    i, p = str(dev.get("id") or "").upper(), str(dev.get("parent") or "").upper()
    if i.startswith("BTHENUM\\") or (i.startswith("HID\\") and p.startswith("BTHLEDEVICE\\")):
        return "bt"
    if i.startswith("USB\\") and "&MI_" not in i and p.startswith("USB\\"):
        return "usb"
    return None


def classify(listing):
    """Resultat de list_devices -> (ids detectes, Bluetooth prouve). Fonction pure (testee par le banc).
    USB : compte seulement si branche maintenant. Bluetooth : connecte maintenant, ou appaire (le peripheriques existe
    ET Windows le garde dans sa liste des appareils appaires : un reste d'appareil supprime ne compte pas)."""
    ids, bt = set(), False
    listing = listing or {}
    paired = set(str(x).upper() for x in (listing.get("paired") or []))
    for d in listing.get("devices") or []:
        if not isinstance(d, dict):
            continue
        m = DEV.search(str(d.get("id") or ""))
        bus = _bus(d) if m else None
        if not bus:
            continue
        vid, pid = m.group(1).upper(), m.group(2).upper()
        present = d.get("present") is not False
        if not (present or (bus == "bt" and "%s:%s" % (vid, pid) in paired)):
            continue
        if vid == "057E" and pid in ("0306", "0330"):
            if bus == "bt":                       # en USB, 057E:0306/0330 = Dolphin Bar (vue par find_bars)
                bt = True
                if pid == "0330":
                    ids.add("wiiplus")
            continue
        kind = KINDS.get((vid, pid))
        if kind:
            ids.add(kind)
            bt = bt or bus == "bt"
    return ids, bt


def default_probes():
    from . import dolphinbar
    from .friend import query_dsu_pads
    from .local_pads import sc2dsu_running
    from .xinput import count_connected
    return {"find_bars": dolphinbar.find_bars, "list_devices": list_devices,
            "sc2dsu_running": sc2dsu_running, "dsu_pads": query_dsu_pads, "xbox_count": count_connected}


def detect(probes=None):
    """{"ok", "ids": [...], "bluetooth": "oui" | None, "lines": [texte], "errors": [texte]}. Jamais d'exception."""
    p = default_probes() if probes is None else probes
    ids, bt, errors = set(), False, []
    try:
        bars, err = p["find_bars"]()
        if err:
            errors.append("Dolphin Bar : " + str(err))
        if bars:
            ids.add("dolphin")                    # rien sur le Bluetooth du PC
    except Exception as e:
        errors.append("Dolphin Bar : %s" % type(e).__name__)
    try:
        got, proof = classify(p["list_devices"]())
        ids |= got
        bt = bt or proof
    except Exception as e:
        errors.append("manettes : %s" % type(e).__name__)
    try:
        if p["sc2dsu_running"]() and any(s == 2 for s in (p["dsu_pads"]() or {}).values()):
            ids.add("steam2")
    except Exception as e:
        errors.append("sc2dsu : %s" % type(e).__name__)
    try:
        if "xbox_count" in p and p["xbox_count"]() > 0:      # 21/12 : manette Xbox (XInput)
            ids.add("xbox")
    except Exception as e:
        errors.append("manette Xbox : %s" % type(e).__name__)
    order = ["wiiplus", "switchpro", "ds4", "dualsense", "switch2", "steam2", "xbox", "dolphin"]
    found = [i for i in order if i in ids]
    lines = [NAMES[i] for i in found] + (["Bluetooth du PC (une manette y est appairee)"] if bt else [])
    return {"ok": not errors, "ids": found, "bluetooth": "oui" if bt else None, "lines": lines, "errors": errors}


# ---------------------------------------------------------------- bouton « Chercher les Wiimotes » de la page hote
HOST_HINT = "La Wiimote de l'hôte se règle directement dans Cemu (Options > Paramètres des manettes)."


def host_wiimotes(probes=None):
    """Option A : VERIFICATION seulement (aucune connexion, appairage, ecriture ni appel reseau ; pas de sc2dsu).
    Reutilise find_bars et list_devices ci-dessus. Wiimote = 057E:0306/0330 vue en Bluetooth (connectee, ou appairee
    et gardee par Windows). {"bar": bool, "wiimote": bool, "text": texte en francais, "errors": [...]}. Jamais d'exception."""
    p = default_probes() if probes is None else probes
    bar, wii, errors = False, False, []
    try:
        bars, err = p["find_bars"]()
        bar = bool(bars)
        if err:
            errors.append("Dolphin Bar : " + str(err))
    except Exception as e:
        errors.append("Dolphin Bar : %s" % type(e).__name__)
    try:
        listing = p["list_devices"]() or {}
        paired = set(str(x).upper() for x in (listing.get("paired") or []))
        for d in listing.get("devices") or []:
            m = DEV.search(str(d.get("id") or "")) if isinstance(d, dict) else None
            if not m or _bus(d) != "bt" or m.group(1).upper() != "057E" or m.group(2).upper() not in ("0306", "0330"):
                continue
            if d.get("present") is not False or "057E:%s" % m.group(2).upper() in paired:
                wii = True
    except Exception as e:
        errors.append("Wiimote : %s" % type(e).__name__)
    found = (["Dolphin Bar détectée"] if bar else []) + (["Wiimote détectée"] if wii else [])
    text = (" ; ".join(found) + ".") if found else "Aucune Wiimote trouvée : allume la Dolphin Bar / appuie sur 1+2."
    if errors and not found:
        text += " (liste des périphériques illisible)"
    return {"bar": bar, "wiimote": wii, "text": text + " " + HOST_HINT, "errors": errors}
