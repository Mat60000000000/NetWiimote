"""Dialogue avec le port de commandes de Cemu (UDP 127.0.0.1:26791, Cemu lance avec CEMU_NETWIIMOTE).
Specifique a Cemu : seul engine/emulators/cemu/ doit l'importer (l'ancien engine/cemu.py n'est qu'un renvoi)."""
import socket
import threading

CEMU_ADDR = ("127.0.0.1", 26791)
NO_REPLY = "Cemu ne repond pas (pas lance, ou pas lance avec lancer_cemu_net.bat)"
STOP_TIMEOUT = 20.0   # "stop" repond une fois le jeu ferme (Cemu attend au plus 15 s)


class CemuClient:
    def __init__(self, addr=CEMU_ADDR, timeout=1.0):
        self.addr = addr
        self.timeout = timeout
        self._lock = threading.Lock()   # une commande a la fois

    def send(self, line, timeout=None):
        """Envoie une commande. Renvoie (repondu, texte de la reponse)."""
        with self._lock:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(self.timeout if timeout is None else timeout)
            try:
                s.sendto(line.encode("utf-8"), self.addr)
                data, _ = s.recvfrom(65535)
                return True, data.decode("utf-8", "replace")
            except OSError:              # delai depasse, ou ConnectionReset sous Windows si personne n'ecoute
                return False, NO_REPLY
            finally:
                s.close()

    def command(self, line, timeout=None):
        """Commande qui change quelque chose : {"ok", "message", "replied"}."""
        replied, text = self.send(line, timeout)
        return {"ok": replied and text.startswith("ok"), "message": text, "replied": replied}

    def status(self):
        replied, text = self.send("status")
        if not replied:
            return {"ok": False, "error": text, "controllers": [], "game": None}
        if not text.startswith("ok"):
            return {"ok": False, "error": text, "controllers": [], "game": None}
        return {"ok": True, "error": None, "controllers": parse_status(text), "game": parse_game(text),
                "padview": parse_padview(text), "tvview": parse_padview(text, "TVView:"),
                "netwiimotes": parse_netwiimotes(text)}

    def screens(self):
        """Ecrans vus par Cemu (padview screens) : liste de {number, width, height, x, y, primary} ; [] si pas de reponse."""
        replied, text = self.send("padview screens")
        return parse_screens(text) if replied and text.startswith("ok") else []


def parse_padview(text, prefix="PadView:"):
    """Ligne 'PadView: closed' ou 'PadView: open hwnd=0x1a2b 1920x1080 at 3840,480 fullscreen screen 2' de status.
    Fenetre principale (prefix 'TVView:') : en plus 'crop=g,h,d,b image=LxH' (image du jeu dans la fenetre).
    None si la ligne manque (Cemu plus ancien)."""
    for line in text.splitlines()[1:]:
        if not line.startswith(prefix):
            continue
        words = line[len(prefix):].split()
        info = {"open": bool(words) and words[0] == "open", "hwnd": None, "width": 0, "height": 0, "x": 0, "y": 0,
                "fullscreen": "fullscreen" in words, "screen": None}
        for i, w in enumerate(words):
            try:
                if w.startswith("hwnd="):
                    info["hwnd"] = int(w[5:], 16)
                elif w.startswith("crop="):
                    info["crop"] = tuple(int(v) for v in w[5:].split(","))
                elif w.startswith("image="):
                    info["image"] = tuple(int(v) for v in w[6:].split("x"))
                elif "x" in w and w.replace("x", "", 1).isdigit():
                    info["width"], info["height"] = (int(v) for v in w.split("x"))
                elif w == "at" and i + 1 < len(words):
                    info["x"], info["y"] = (int(v) for v in words[i + 1].split(","))
                elif w == "screen" and i + 1 < len(words):
                    info["screen"] = int(words[i + 1])
            except ValueError:
                pass
        return info
    return None


def parse_screens(text):
    """Reponse de 'padview screens' : 'Screen 2: 1920x1080 at 3840,480' (+ ' (primary)')."""
    out = []
    for line in text.splitlines()[1:]:
        if not line.startswith("Screen ") or ":" not in line:
            continue
        head, rest = line.split(":", 1)
        try:
            words = rest.split()
            w, h = (int(v) for v in words[0].split("x"))
            x, y = (int(v) for v in words[2].split(","))
            out.append({"number": int(head.split()[1]), "width": w, "height": h, "x": x, "y": y,
                        "primary": "(primary)" in rest})
        except (ValueError, IndexError):
            continue
    return out


def parse_game(text):
    """Ligne 'Game: <nom>' de status : le nom du jeu en cours, ou None ('Game: none', ou Cemu sans cette ligne)."""
    for line in text.splitlines()[1:]:
        if line.startswith("Game:"):
            name = line[len("Game:"):].strip()
            return None if name in ("", "none") else name
    return None


def parse_device(text):
    """'DSUController 1, connected, motion' ou 'Wiimote 0 (netslot 0), not connected'.
    api = 'DSUController', 'Wiimote', 'SDLController'... ; id = numero de la manette (uuid) si c'est un nombre ;
    netslot = numero du pont Wiimote (Wiimote reseau), sinon None."""
    parts = [p.strip() for p in text.split(",")]
    flags = parts[1:]
    name = parts[0]
    netslot = None
    base = name
    if base.endswith(")") and "(netslot " in base:
        base, _, rest = base.partition("(netslot ")
        base = base.strip()
        try:
            netslot = int(rest[:-1])
        except ValueError:
            netslot = None
    api, _, uid = base.partition(" ")
    try:
        dev_id = int(uid)
    except ValueError:
        dev_id = None
    return {
        "name": name,
        "api": api,
        "id": dev_id,
        "netslot": netslot,
        "connected": "connected" in flags,
        "motion": "motion" in flags,
        "rumble": "rumble" in flags,         # vibration du jeu active pour cette manette (Cemu avec « rumble N on|off »)
    }


def parse_netwiimotes(text):
    """Ligne 'NetWiimotes: open | disabled | protected allow=a,b rejected=N [last_rejected=ip]' :
    {"mode": "open" | "disabled" | "protected", "allow": [...], "rejected": N, "last_rejected": ip ou None}.
    None si Cemu ne l'envoie pas (Cemu plus ancien, sans protection)."""
    for line in text.splitlines():
        if not line.startswith("NetWiimotes:"):
            continue
        words = line.split(":", 1)[1].split()
        if not words:
            return None
        out = {"mode": words[0], "allow": [], "rejected": 0, "last_rejected": None}
        for w in words[1:]:
            key, _, value = w.partition("=")
            if key == "allow" and value != "none":
                out["allow"] = [a for a in value.split(",") if a]
            elif key == "rejected":
                try:
                    out["rejected"] = int(value)
                except ValueError:
                    pass
            elif key == "last_rejected":
                out["last_rejected"] = value
        return out
    return None


def parse_status(text):
    """Decoupe la reponse de 'status' en liste de manettes (Controller 1..8)."""
    out = []
    for line in text.splitlines()[1:]:
        if not line.startswith("Controller ") or ":" not in line:
            continue
        head, rest = line.split(":", 1)
        try:
            number = int(head.split()[1])
        except (IndexError, ValueError):
            continue
        rest = rest.strip()
        entry = {"number": number, "type": None, "gamepad_target": False, "devices": [], "ext": None}
        if rest != "disabled":
            pieces = [p.strip() for p in rest.split(" | ")]
            ctype = pieces[0]
            if ctype.endswith("(gamepad target)"):
                entry["gamepad_target"] = True
                ctype = ctype[: -len("(gamepad target)")].strip()
            entry["type"] = ctype
            for p in pieces[1:]:
                if p.startswith("ext auto:") or p.startswith("ext manual:"):
                    entry["ext"] = p          # extension de la Wiimote (pas une manette)
                elif p != "no controller":
                    entry["devices"].append(parse_device(p))
        out.append(entry)
    return out
