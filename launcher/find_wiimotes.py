"""find_wiimotes.py - liste les Wiimotes vues par Windows, comme wiimote_bridge.py les cherche.

Lance par le lanceur avec le meme Python que les ponts (py -3.13). Ecrit une ligne JSON :
  {"wiimotes": [{"interface": 0, "product": "...", "responding": true}, ...]}
  {"error": "hid"}   si le module hid (hidapi) manque
interface = numero d'interface HID (Dolphin Bar / Mayflash : une par Wiimote) ; null si Windows n'en donne pas
(Wiimote appairee directement en Bluetooth).
responding = une Wiimote REPOND a une demande d'etat (meme test que le pont) ; "writable" = l'ecriture seule passe
(une interface vide de la Dolphin Bar peut l'accepter : ce n'est pas une Wiimote presente).
--skip 0,2 : interfaces deja tenues par un pont : ni ouvertes ni testees (on ne coupe pas leur vibration en pleine
partie) ; listees avec responding true et busy true.
--listen S : ECOUTE SEULE pendant S secondes (recherche automatique, 30/11/2026) : AUCUNE ecriture vers la barre tant
qu'une Wiimote ne s'est pas manifestee. Les emplacements libres sont ouverts en lecture ; au premier signe (rapport 0x20
etat ou 0x30 bouton) sur un emplacement : connexion neuve sur CET emplacement et UNE demande d'etat ; si elle repond,
fin tout de suite (responding true). Sans --listen (bouton « Chercher les Wiimotes ») : test actif comme avant.
"""
import json
import sys
import time

VENDOR_NINTENDO = 0x057E
PRODUCTS = (0x0306, 0x0330)          # Wiimote / Wiimote Plus
PRO_CONTROLLER_NAME = "Nintendo RVL-CNT-01-UC"

try:
    import hid
except ImportError:
    print(json.dumps({"error": "hid"}))
    sys.exit(0)

skip = set()
if "--skip" in sys.argv[1:-1]:
    skip = {int(x) for x in sys.argv[sys.argv.index("--skip") + 1].split(",") if x.strip().isdigit()}

listen = 0.0
if "--listen" in sys.argv[1:-1]:
    try:
        listen = max(0.0, float(sys.argv[sys.argv.index("--listen") + 1]))
    except ValueError:
        listen = 0.0
SIGNS = (0x20, 0x30)                 # memes signes de retour que l'ecoute passive du pont
CONFIRM_PAUSE = 2.0                  # verification sans reponse : pas de nouvelle verification de cet emplacement avant 2 s


def _close(dev):
    try:
        dev.close()
    except Exception:
        pass


def _status_fresh(path):
    """Connexion NEUVE sur l'emplacement qui s'est manifeste, UNE demande d'etat : (ecriture passee, reponse)."""
    dev = hid.device()
    try:
        dev.open_path(path)
        dev.set_nonblocking(1)
        if dev.write(bytes([0x15, 0x00])) < 0:
            return False, False
        t0 = time.monotonic()
        while time.monotonic() - t0 < 0.8:
            if dev.read(22):
                return True, True
            time.sleep(0.005)
        return True, False
    except OSError:
        return False, False
    finally:
        _close(dev)


def listen_only(seconds):
    infos, out = [], []
    for info in hid.enumerate(VENDOR_NINTENDO, 0):
        if info.get("product_id") not in PRODUCTS or info.get("product_string") == PRO_CONTROLLER_NAME:
            continue
        iface = info.get("interface_number")
        if iface is not None and iface < 0:
            iface = None
        name = info.get("product_string") or "Wiimote"
        if iface is not None and iface in skip:
            out.append({"interface": iface, "product": name, "responding": True, "busy": True})
            continue
        infos.append((iface, name, info["path"]))
    devs = {}
    for iface, name, path in infos:
        dev = hid.device()
        try:
            dev.open_path(path)                          # lecture seulement : rien n'est ecrit
            dev.set_nonblocking(1)
            devs[iface] = dev
        except OSError:
            _close(dev)
    result = {iface: {"interface": iface, "product": name, "responding": False, "writable": False, "listened": True}
              for iface, name, _ in infos}
    paths = {iface: path for iface, _, path in infos}
    pause = {}
    end = time.monotonic() + seconds
    while devs and time.monotonic() < end:
        for iface, dev in list(devs.items()):
            try:
                data = dev.read(22)
            except OSError:
                _close(devs.pop(iface))
                continue
            if not data or data[0] not in SIGNS or time.monotonic() < pause.get(iface, 0.0):
                continue
            _close(devs.pop(iface))                      # la Wiimote s'est manifestee : verification sur une connexion neuve
            writable, responding = _status_fresh(paths[iface])
            result[iface].update(writable=writable, responding=responding, heard=True)
            if responding:                               # trouvee : encore 1 s (une 2e Wiimote reveillee en meme temps)
                end = min(end, time.monotonic() + 1.0)
                continue
            pause[iface] = time.monotonic() + CONFIRM_PAUSE
            dev = hid.device()                           # pas de reponse : on reecoute cet emplacement
            try:
                dev.open_path(paths[iface])
                dev.set_nonblocking(1)
                devs[iface] = dev
            except OSError:
                _close(dev)
        time.sleep(0.005)
    for dev in devs.values():
        _close(dev)
    return out + list(result.values())


out = []
if listen > 0:
    out = listen_only(listen)
for info in ([] if listen > 0 else hid.enumerate(VENDOR_NINTENDO, 0)):
    if info.get("product_id") not in PRODUCTS or info.get("product_string") == PRO_CONTROLLER_NAME:
        continue
    iface = info.get("interface_number")
    if iface is not None and iface < 0:
        iface = None
    if iface is not None and iface in skip:
        out.append({"interface": iface, "product": info.get("product_string") or "Wiimote", "responding": True, "busy": True})
        continue
    responding = writable = False
    dev = hid.device()
    try:
        dev.open_path(info["path"])
        dev.set_nonblocking(1)
        writable = dev.write(bytes([0x10, 0x00])) >= 0
        if writable and dev.write(bytes([0x15, 0x00])) >= 0:      # demande d'etat : une Wiimote presente repond
            t0 = time.monotonic()
            while time.monotonic() - t0 < 0.8 and not responding:
                responding = bool(dev.read(22))
                time.sleep(0.005)
    except OSError:
        pass
    finally:
        try:
            dev.close()
        except Exception:
            pass
    out.append({"interface": iface, "product": info.get("product_string") or "Wiimote", "responding": responding,
                "writable": writable})
out.sort(key=lambda w: (w["interface"] is None, w["interface"] if w["interface"] is not None else 0))
print(json.dumps({"wiimotes": out}))
