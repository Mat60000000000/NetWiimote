"""Module emulateur pour Cemu (Wii U) : passe par le port de commandes de Cemu (client.py)."""
from ..base import Emulator
from .client import CemuClient, STOP_TIMEOUT

GAMEPAD = "gamepad"
TV = "tv"
TV_HEIGHTS = (720, 1080, 1440, 2160)   # resolutions proposees pour la TV (hauteur ; 60 i/s ; jamais agrandie)


def _even(v):
    return max(2, int(v) // 2 * 2)


class CemuEmulator(Emulator):
    name = "Cemu"

    def __init__(self):
        self.client = CemuClient()

    def features(self):
        return {"players", "swap", "gamepad", "close_game", "screens", "protect"}

    def protect_controllers(self, ips):
        """Wiimotes reseau (port 26790) : Cemu jette les paquets des adresses non admises (aucun delai ajoute)."""
        if ips is None:
            return self.client.command("netwiimote open")
        ipv4 = [ip for ip in ips if ip.count(".") == 3 and all(p.isdigit() for p in ip.split("."))]
        return self.client.command("netwiimote allow " + ",".join(ipv4))

    def set_rumble(self, number, on):
        """Vibration du jeu pour la (les) Wiimote(s) de la manette number (1..8) ; ancien Cemu : « unknown command »."""
        return self.client.command("rumble %d %s" % (int(number), "on" if on else "off"))

    def status(self):
        st = self.client.status()
        pv = st.get("padview")
        tv = st.get("tvview")
        st["screens"] = {GAMEPAD: dict(pv) if pv else {"open": False, "unknown": True},
                         TV: dict(tv) if tv else {"open": False, "unknown": True}}
        return st

    # ---- ecrans ----
    def screens(self):
        # audio_port : Cemu (NetWiimote) y envoie le son du GamePad quand sa sortie audio GamePad est
        # "NetWiimote (diffusion)" (NetAudioAPI). TV plus tard : port 26798, ecran "tv" a part.
        # TV : fenetre principale de Cemu (toujours ouverte pendant un jeu, jamais ouverte/deplacee par le lanceur),
        # pour tous ceux qui n'ont pas le GamePad. Son : sortie TV "NetWiimote (diffusion TV + this PC)", port 26798.
        return [{"id": GAMEPAD, "label": "GamePad", "private": True, "audio_port": 26797,
                 "audio_help": "dans Cemu : Options > General settings > Audio, GamePad = NetWiimote (diffusion)"},
                {"id": TV, "label": "TV", "private": False, "audio_port": 26798, "auto_open": False,
                 "heights": list(TV_HEIGHTS),
                 "audio_help": "dans Cemu : Options > General settings > Audio, TV = NetWiimote (diffusion TV + this PC)"}]

    def monitors(self):
        return self.client.screens()

    def open_screen(self, screen_id, monitor=None):
        if screen_id == TV:
            return {"ok": True, "message": "TV : fenetre principale de Cemu (rien a ouvrir)"}
        if screen_id != GAMEPAD:
            return {"ok": False, "message": "ecran inconnu : %s" % screen_id}
        r = self.client.command("padview open %d" % int(monitor) if monitor else "padview open", timeout=6.0)
        return {"ok": r["ok"], "message": r["message"]}

    def close_screen(self, screen_id):
        if screen_id != GAMEPAD:
            return {"ok": False, "message": "ecran inconnu : %s" % screen_id}
        r = self.client.command("padview close", timeout=6.0)
        return {"ok": r["ok"], "message": r["message"]}

    def capture_source(self, screen_id, status, max_height=None):
        pv = (status.get("screens") or {}).get(screen_id) or {}
        if screen_id == TV:
            return self._tv_source(pv, max_height)
        if screen_id != GAMEPAD or not pv.get("open") or not pv.get("hwnd"):
            return None
        # Windows Graphics Capture de la fenetre GamePad (son titre change : on la vise par son identifiant)
        # width/height=-2 : dimensions paires (exigees par l encodeur), meme si la fenetre a une taille impaire
        return "gfxcapture=hwnd=%d:capture_cursor=0:max_framerate=60:width=-2:height=-2" % pv["hwnd"]

    @staticmethod
    def _tv_source(tv, max_height):
        """Fenetre principale de Cemu, sans la barre de menus ni les bords : seulement l'image du jeu (crop donne par
        Cemu). Jamais un ecran entier : une fenetre posee devant n'est pas diffusee. Reduite (sur la carte graphique)
        a max_height de haut si l'image est plus grande, en gardant ses proportions."""
        if not tv.get("open") or not tv.get("hwnd") or not tv.get("image") or not tv.get("crop"):
            return None
        sizes = CemuEmulator._tv_sizes(tv, max_height)
        if not sizes:
            return None                                # fenetre reduite dans la barre des taches
        (iw, ih), (w, h) = sizes
        left, top, right, bottom = tv["crop"]
        src = ("gfxcapture=hwnd=%d:capture_cursor=0:max_framerate=60:crop_left=%d:crop_top=%d:crop_right=%d:crop_bottom=%d"
               % (tv["hwnd"], left, top, right, bottom))
        if h < ih:
            return src + ":width=%d:height=%d:resize_mode=scale_aspect:scale_mode=bicubic" % (w, h)
        return src + ":width=-2:height=-2"

    @staticmethod
    def _tv_sizes(tv, max_height):
        """Taille de l'image du jeu en pixels reels de l'ecran (depend de l'ecran et de la taille de la fenetre), et
        taille envoyee : reduite a max_height si plus haute, jamais agrandie."""
        if not tv.get("open") or not tv.get("image"):
            return None
        iw, ih = tv["image"]
        if iw < 16 or ih < 16:
            return None
        if max_height and ih > max_height:
            h = _even(max_height)
            return (iw, ih), (_even(iw * h / ih), h)
        return (iw, ih), (_even(iw), _even(ih))

    def capture_size(self, screen_id, status, max_height=None):
        if screen_id != TV:
            return None
        return self._tv_sizes((status.get("screens") or {}).get(TV) or {}, max_height)

    def capture_key(self, screen_id, status):
        pv = (status.get("screens") or {}).get(screen_id) or {}
        if not pv.get("open"):
            return None
        if screen_id == TV:
            return (pv.get("hwnd"), pv.get("crop"), pv.get("image"))
        return (pv.get("hwnd"), pv.get("width"), pv.get("height"))


__all__ = ["CemuEmulator", "CemuClient", "STOP_TIMEOUT", "GAMEPAD", "TV"]
