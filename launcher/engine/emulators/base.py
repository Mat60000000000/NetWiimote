"""Interface commune des modules emulateur.

Tout ce qui est propre a un emulateur (Cemu, plus tard Dolphin, melonDS...) vit dans engine/emulators/<nom>/ et
n'est utilise par le reste du lanceur qu'a travers cette interface. L'interface du lanceur n'affiche que ce que
le module annonce dans features().

Fonctions possibles (features) :
  "players"     liste des manettes / joueurs (status()["controllers"])
  "swap"        echanger deux joueurs
  "gamepad"     donner l'ecran prive (GamePad) a une manette
  "close_game"  fermer le jeu sans fermer l'emulateur
  "screens"     ecrans a diffuser (screens(), open_screen(), capture_source())
  "protect"     n'accepter les manettes reseau de l'emulateur que des amis admis (protect_controllers())
"""


class Emulator:
    name = "?"

    def features(self):
        """Ensemble des fonctions disponibles (voir plus haut)."""
        return set()

    def status(self):
        """Etat courant, dict simple :
        ok (bool), error (texte ou None), game (nom du jeu ou None), controllers (liste),
        screens ({id: {"open": bool, ...}}) pour chaque ecran de screens()."""
        raise NotImplementedError

    # ---- ecrans a diffuser ----
    def screens(self):
        """Ecrans que l'emulateur sait montrer a part : [{"id", "label", "private"}].
        private = True : un seul joueur doit le voir (ex. GamePad de la Wii U)."""
        return []

    def monitors(self):
        """Ecrans du PC vus par l'emulateur : [{"number", "width", "height", "x", "y", "primary"}]."""
        return []

    def open_screen(self, screen_id, monitor=None):
        """Ouvre la fenetre de cet ecran (en plein ecran sur le moniteur 'monitor' si donne). {"ok", "message"}."""
        return {"ok": False, "message": "non disponible"}

    def close_screen(self, screen_id):
        return {"ok": False, "message": "non disponible"}

    def capture_source(self, screen_id, status):
        """Source ffmpeg (filtre lavfi) qui capture cet ecran, d'apres un status() recent ;
        None si l'ecran n'est pas visible. Ex. 'gfxcapture=hwnd=1234:capture_cursor=0:max_framerate=60'."""
        return None

    def capture_size(self, screen_id, status, max_height=None):
        """((largeur, hauteur) capturee, (largeur, hauteur) envoyee) ou None si inconnu."""
        return None

    # ---- manettes reseau envoyees directement a l'emulateur (Wiimotes reseau de Cemu) ----
    def protect_controllers(self, ips):
        """ips = adresses admises (le reste est refuse ; ce PC est toujours admis) ; None = ouvert a tous.
        {"ok", "message"}. L'emulateur garde la derniere liste si le lanceur se ferme."""
        return {"ok": False, "message": "non disponible"}

    def capture_key(self, screen_id, status):
        """Ce qui, s'il change, impose de relancer la capture (fenetre recreee, taille changee...)."""
        return None
