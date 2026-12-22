"""Cote ami : ouvre et ferme toute seule la fenetre d'un ecran diffuse (le GamePad) selon la reponse du canal des
roles. La fenetre est viewer_app.py dans un processus a part (meme Python que le lanceur, qui a deja pywebview).

Regles :
  - l'ecran est pour moi (for_you) et pret -> fenetre ouverte ;
  - il ne l'est plus (GamePad donne a un autre, diffusion arretee, hote injoignable 3 s) -> fenetre fermee ;
  - si je ferme la fenetre moi-meme, elle reste fermee jusqu'au bouton "Ouvrir" ou jusqu'a ce que l'ecran redevienne
    pour moi apres ne plus l'avoir ete ;
  - si la fenetre s'arrete en erreur juste apres son ouverture, pas de nouvel essai automatique (bouton "Ouvrir").
display : 0 = fenetre normale, N = plein ecran sur l'ecran N (1 = principal)."""
import os
import sys
import threading

from .proc import Managed

HERE = os.path.dirname(os.path.abspath(__file__))
SMOOTH_MS = 20                         # option Fluide : environ une image a 60 i/s
TOUCH_PORT = 26771                     # toucher de l'ecran du GamePad -> dsu_agent.py (127.0.0.1 ; meme valeur que lui)


class ScreenWindow:
    def __init__(self, screen_id="gamepad", label="GamePad", python=None):
        self.screen_id, self.label = screen_id, label
        self._python = python or sys.executable
        self._proc = Managed("lecteur-" + screen_id)
        self._lock = threading.Lock()
        self._target = None            # (host, port, path, display, smooth) de la fenetre ouverte
        self._wanted = False           # l'ecran est pour moi et pret
        self._held = False             # l'ecran a ete pour moi (pour savoir s'il "redevient" pour moi)
        self._closed_by_user = False
        self._error = None
        self._last = None              # derniere info d'ecran recue

    def command(self, host, port, path, display, smooth=False, audio_path=None, sound_file=None, prefs_file=None):
        cmd = [self._python, "-u", os.path.join(HERE, "viewer_app.py"), host, "--port", str(port), "--path", path,
               "--title", "%s (NetWiimote)" % self.label, "--quit-on-stdin"]
        if audio_path:                 # son de l'ecran (flux a part) ; coupe/actif d'apres sound_file
            cmd += ["--audio-path", audio_path]
            if sound_file:
                cmd += ["--sound-file", sound_file]
        if smooth:                     # option Fluide : reserve d'une image (lisse les arrivees irregulieres)
            cmd += ["--buffer-ms", str(SMOOTH_MS)]
        if prefs_file:                 # 22/12 : stats affichees ou non (bouton « i »), garde dans la config de l'ami
            cmd += ["--prefs-file", prefs_file]
        if self.screen_id == "gamepad":  # 21/12 : clic / glisser dans l'image = ecran tactile du GamePad
            cmd += ["--touch-port", str(TOUCH_PORT)]
        if display and display > 0:
            cmd += ["--screen", str(display - 1)]
        else:
            cmd += ["--windowed"]
        return cmd

    def update(self, host, screen, display, smooth=False, sound_file=None, prefs_file=None):
        """screen = entree de la reponse du canal (dict avec ready, for_you, port, path) ou None."""
        with self._lock:
            self._last = screen
            wanted = bool(screen and screen.get("for_you") and screen.get("ready"))
            if not wanted:
                self._wanted = False
                if self._held:                 # ce n'est plus pour moi : le prochain "pour moi" rouvrira
                    self._held = False
                    self._closed_by_user = False
                    self._error = None
                self._stop()
                return
            self._wanted = self._held = True
            target = (host, screen["port"], screen["path"], display, bool(smooth), screen.get("audio_path"), sound_file,
                      prefs_file)
            if self._proc.alive():
                if target == self._target:
                    return
                self._stop()                   # hote, chemin ou mode d'affichage change : on rouvre
            elif self._target is not None:     # la fenetre s'est fermee sans nous
                ran = self._proc.ran_for()
                code = self._proc.exit_code
                if code not in (0, None) and ran < 5.0:
                    tail = " | ".join(self._proc.tail(2))
                    self._error = "la fenetre s'est arretee (code %s)%s" % (code, " : " + tail if tail else "")
                else:
                    self._closed_by_user = True
                self._target = None
            if self._closed_by_user or self._error:
                return
            self._target = target
            self._proc.start(self.command(*target))

    def reopen(self):
        with self._lock:
            self._closed_by_user = False
            self._error = None

    def close_by_user(self):
        with self._lock:
            self._closed_by_user = True
            self._stop()

    def _stop(self):
        self._proc.stop(quit_key="q\n", timeout=3.0)    # le lecteur ferme sa session chez MediaMTX puis quitte
        self._target = None

    def stop(self):
        with self._lock:
            self._stop()

    def state(self):
        with self._lock:
            if self._proc.alive():
                return {"level": "ok", "text": "ouverte", "open": True}
            if self._error:
                return {"level": "error", "text": self._error, "open": False}
            if self._wanted and self._closed_by_user:
                return {"level": "wait", "text": "fermee par toi (bouton pour la rouvrir)", "open": False}
            if self._wanted:
                return {"level": "wait", "text": "ouverture...", "open": False}
            return {"level": "off", "text": "fermee", "open": False}
