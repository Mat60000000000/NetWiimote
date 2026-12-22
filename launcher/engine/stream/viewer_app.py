# Copie du lecteur valide dans proto_webrtc\viewer.py (+ option --title), lance par le lanceur ami
# (engine/stream/watch.py) dans un processus a part : si la fenetre plante, le lanceur continue.
"""Prototype : affiche le flux GamePad (WebRTC, MediaMTX) dans une fenetre pywebview plein ecran,
toujours au premier plan, qui ne prend pas le focus (les manettes et Parsec gardent la main).

  py viewer.py 192.168.1.20              (adresse du PC qui envoie)
  py viewer.py 192.168.1.20 --windowed   (fenetre normale, pour essayer)
  py viewer.py 192.168.1.20 --screen 1   (plein ecran sur le 2e ecran ; 0 = ecran principal)
  py viewer.py 192.168.1.20 --path gamepad --port 8889
  py viewer.py 192.168.1.20 --no-window  (seulement le serveur local : ouvrir l'adresse affichee dans Edge)
  py viewer.py 192.168.1.20 --smooth     (garde la petite reserve d'images de WebView2 : image plus reguliere
                                          si le reseau est irregulier, mais environ 15 ms de retard en plus)
Pour fermer : bouton "Fermer" en haut a droite, ou Alt+F4. La fenetre ne prend pas le clavier toute seule : un clic
dans la fenetre le lui donne, puis F3 = mode normal <-> « ecran propre » (rien par-dessus l'image, toute l'image sert
d'ecran tactile), Echap = reduire dans la barre des taches (ne ferme jamais), F11 = plein ecran <-> fenetre.
Statistiques : bouton « i » (masquees par defaut ; choix garde dans --prefs-file).

Pourquoi un serveur local : une page chargee depuis un fichier (ou sans adresse) n'a pas le droit, dans le moteur
d'Edge, d'appeler une adresse du reseau local (protection "Private Network Access"). viewer.py sert donc la page
sur http://127.0.0.1:<port>/ et relaie lui-meme les echanges WHEP vers MediaMTX : /whep -> http://<PC 1>:8889/gamepad/whep.
Seule la mise en relation passe par ce relais ; l'image arrive directement de MediaMTX (UDP)."""
import argparse
import http.server
import os
import socketserver
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PROXY_TIMEOUT = 5.0
# en-tetes WHEP a renvoyer tels quels a la page (Location est reecrit, voir plus bas)
PASS_HEADERS = ("Content-Type", "Link", "ETag", "Accept-Patch")
# Moteur WebView2 : afficher chaque image des qu'elle est decodee, sans reserve (mesure en boucle locale :
# "reserve" 9 -> 0 ms, retard total 41 -> 25 ms). Defaut de ce mode : saccades si le reseau est irregulier.
ZERO_DELAY_ARGS = "--force-fieldtrials=WebRTC-ForcePlayoutDelay/min_ms:0,max_ms:0/"
# le son demarre sans clic (fenetre ouverte par le lanceur, l'ami n'a rien a toucher)
AUTOPLAY_ARGS = "--autoplay-policy=no-user-gesture-required"
# sessions WHEP ouvertes chez MediaMTX (adresse complete) : fermees a la sortie, sinon MediaMTX garde un spectateur
# fantome quelques secondes
SESSIONS = set()
SESSIONS_LOCK = threading.Lock()
# toucher de l'ecran du GamePad (21/12/2026) : message local vers dsu_agent.py (meme format que
# dsu_agent.touch_message) ; seulement avec --touch-port (fenetre GamePad de l'ami), jamais vers le reseau
TOUCH_MAGIC = b"NWT1"


def touch_message(session, seq, down, x, y):
    import struct
    q = lambda v: int(round(max(0.0, min(1.0, float(v))) * 65535))
    return TOUCH_MAGIC + struct.pack("<IIBHH", int(session) & 0xFFFFFFFF, int(seq) & 0xFFFFFFFF, 1 if down else 0,
                                     q(x), q(y))


def close_sessions():
    with SESSIONS_LOCK:
        urls = list(SESSIONS)
        SESSIONS.clear()
    for url in urls:
        try:
            urllib.request.urlopen(urllib.request.Request(url, method="DELETE"), timeout=1.0).close()
        except Exception:
            pass


def make_handler(html, upstreams):
    """upstreams = {"/whep": "http://<PC 1>:8889/gamepad/whep", "/whep-son": ".../gamepad_son/whep"} ;
    la page parle a /whep et /whep/<session> (et de meme pour le son)."""

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):      # pas le journal standard (trop bavard)
            pass

        def _send(self, status, body=b"", headers=()):
            self.send_response(status)
            for k, v in headers:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if body and self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/", "/index.html") or self.path.startswith("/?"):
                self._send(200, html, [("Content-Type", "text/html; charset=utf-8")])
            else:
                self._send(404, b"inconnu", [("Content-Type", "text/plain; charset=utf-8")])

        def _proxy(self):
            prefix = next((k for k in upstreams if self.path == k or self.path.startswith(k + "/")), None)
            if prefix is None:
                return self._send(404, b"inconnu", [("Content-Type", "text/plain; charset=utf-8")])
            upstream_base = upstreams[prefix]
            upstream_path = urllib.request.urlparse(upstream_base).path   # /gamepad/whep
            url = upstream_base + self.path[len(prefix):]
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n > 0 else None
            req = urllib.request.Request(url, data=body, method=self.command)
            for k in ("Content-Type", "If-Match", "Accept"):
                if self.headers.get(k):
                    req.add_header(k, self.headers[k])
            t0 = time.time()
            try:
                with urllib.request.urlopen(req, timeout=PROXY_TIMEOUT) as r:
                    status, rbody, rheaders = r.status, r.read(), r.headers
            except urllib.error.HTTPError as e:              # MediaMTX a repondu, avec une erreur (404...)
                status, rbody, rheaders = e.code, e.read(), e.headers
            except Exception as e:                           # MediaMTX injoignable
                msg = "le relais local n'a pas pu joindre %s : %s" % (url, getattr(e, "reason", e))
                print("%s %s -> ERREUR (%s)" % (self.command, url, msg))
                return self._send(502, msg.encode("utf-8"), [("Content-Type", "text/plain; charset=utf-8")])
            headers = [(k, rheaders[k]) for k in PASS_HEADERS if rheaders.get(k)]
            loc = rheaders.get("Location")
            if loc:                                          # /gamepad/whep/<session> -> /whep/<session>
                p = urllib.request.urlparse(loc).path if "://" in loc else loc
                if p.startswith(upstream_path):
                    p = prefix + p[len(upstream_path):]
                headers.append(("Location", p))
            if self.command == "POST" and status == 201 and loc:
                with SESSIONS_LOCK:
                    SESSIONS.add(urllib.parse.urljoin(url, loc))
            elif self.command == "DELETE":
                with SESSIONS_LOCK:
                    SESSIONS.discard(url)
            if not (prefix != "/whep" and status == 404):      # son pas encore la : redemande toutes les 3 s, sans bruit
                print("%s %s -> %d (%d ms)" % (self.command, url, status, (time.time() - t0) * 1000))
            self._send(status, rbody, headers)

        do_POST = _proxy
        do_PATCH = _proxy
        do_DELETE = _proxy

    return Handler


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def start_server(html, upstreams):
    if isinstance(upstreams, str):
        upstreams = {"/whep": upstreams}
    srv = Server(("127.0.0.1", 0), make_handler(html, upstreams))   # port libre choisi par Windows
    threading.Thread(target=srv.serve_forever, name="viewer-http", daemon=True).start()
    return srv, "http://127.0.0.1:%d/" % srv.server_address[1]


WS_EX_NOACTIVATE = 0x08000000
WS_EX_APPWINDOW = 0x00040000
GWL_EXSTYLE = -20
SW_HIDE, SW_MINIMIZE = 0, 6


class Api:
    def __init__(self):
        self._window = None     # prive (souligne) : pywebview ne doit pas explorer la fenetre .NET
        self._title = None
        self._full = False      # plein ecran en ce moment (pywebview ne le dit pas)
        self._keyboard = False  # la fenetre accepte le clavier (apres un clic dans l'image)
        self._stats_file = None # tests : fichier ou ecrire les stats (--stats-file)
        self._sound_file = None # son coupe/actif, partage avec le lanceur ami (--sound-file)
        self._muted = False     # sans fichier : en memoire seulement
        self._lock = threading.Lock()
        self._touch_port = None # --touch-port : toucher de l'ecran du GamePad vers l'agent DSU (127.0.0.1)
        self._touch_sock = None
        self._prefs_file = None # --prefs-file : reglages gardes (stats affichees ou non), config de l'ami

    def get_view_prefs(self):
        """Reglages gardes de la fenetre ({"stats": bool}) ; sans fichier : par defaut (stats masquees)."""
        import view_prefs
        return view_prefs.load(self._prefs_file) if self._prefs_file else dict(view_prefs.DEFAULTS)

    def set_stats(self, on):
        """Bouton « i » : garde le choix pour la prochaine ouverture (TV et GamePad)."""
        if self._prefs_file:
            import view_prefs
            view_prefs.save(self._prefs_file, stats=bool(on))
        return bool(on)

    def page_event(self, name):
        """La page dit qu'elle est cachee (fenetre reduite) ou de nouveau visible : une ligne dans le journal."""
        if name in ("cachee", "visible"):
            print("fenetre : page %s" % name, flush=True)
        return True

    def minimize(self):
        """Touche Echap : reduit la fenetre dans la barre des taches ; elle ne se ferme JAMAIS ici. La fenetre plein
        ecran est creee sans bouton dans la barre des taches (WS_EX_NOACTIVATE) : elle en recoit un avant d'etre reduite,
        sinon on ne pourrait plus la rouvrir d'un clic."""
        with self._lock:
            if self._window is None:
                return False
            if os.name == "nt":
                try:
                    import ctypes
                    user32 = ctypes.windll.user32
                    hwnd = user32.FindWindowW(None, self._title)
                    if hwnd:
                        ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                        want = (ex | WS_EX_APPWINDOW) & ~WS_EX_NOACTIVATE
                        if want != ex:                   # la barre des taches relit le style quand la fenetre reapparait
                            user32.ShowWindow(hwnd, SW_HIDE)
                            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, want)
                        user32.ShowWindow(hwnd, SW_MINIMIZE)
                        print("fenetre reduite (Echap) : clic dans la barre des taches pour la rouvrir", flush=True)
                        return True
                except Exception:
                    pass
            try:
                self._window.minimize()
                return True
            except Exception:
                return False

    def touch(self, session, seq, down, x, y):
        """Appui / glisser / relache dans l'image (x, y = proportion de l'image du jeu, 0 a 1) : vers l'agent DSU
        local, qui le met dans les paquets de la manette. Rien sans --touch-port ; jamais d'exception."""
        if not self._touch_port:
            return False
        try:
            if self._touch_sock is None:
                import socket
                self._touch_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._touch_sock.sendto(touch_message(session, seq, down, x, y), ("127.0.0.1", self._touch_port))
            return True
        except Exception:
            return False

    def report(self, stats):
        """Stats de la page, chaque seconde ; ecrites seulement avec --stats-file (tests)."""
        if self._stats_file and isinstance(stats, dict):
            import json
            with open(self._stats_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(stats) + "\n")

    def get_muted(self):
        """La page le demande chaque seconde (la case du lanceur ami change le meme fichier)."""
        if self._sound_file:
            import sound_state
            self._muted = sound_state.load(self._sound_file)
        return self._muted

    def set_muted(self, muted):
        """Bouton « Son » de la fenetre."""
        self._muted = bool(muted)
        if self._sound_file:
            import sound_state
            sound_state.save(self._sound_file, self._muted)
        return self._muted

    def close(self):
        if self._window is not None:
            self._window.destroy()

    def take_keyboard(self):
        """Clic dans l'image : la fenetre, ouverte sans prendre le clavier (pour ne pas voler la main aux autres
        fenetres), accepte maintenant le clavier, pour F11 et Echap."""
        with self._lock:
            if self._keyboard or self._window is None or os.name != "nt":
                return self._keyboard
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.FindWindowW(None, self._title)
            if not hwnd:
                return False
            self._window.focus = True        # pywebview ne remet plus « sans clavier » quand la fenetre s'active
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & ~WS_EX_NOACTIVATE)
            user32.SetForegroundWindow(hwnd)
            self._keyboard = True
            return True

    def toggle_fullscreen(self):
        """Touche F11 : plein ecran <-> fenetre normale. En fenetre normale, plus « toujours au premier plan »."""
        with self._lock:
            if self._window is None:
                return False
            self._full = not self._full
            self._window.toggle_fullscreen()
            try:
                self._window.on_top = self._full
            except Exception:
                pass
            return self._full

    def exit_fullscreen(self):
        """Touche Echap : sort du plein ecran (ne fait rien en fenetre normale)."""
        if self._full:
            return self.toggle_fullscreen()
        return False


def main():
    ap = argparse.ArgumentParser(description="lecteur WebRTC du flux GamePad (prototype)")
    ap.add_argument("host", help="adresse IP du PC qui envoie (MediaMTX)")
    ap.add_argument("--port", type=int, default=8889, help="port WebRTC de MediaMTX (8889 par defaut)")
    ap.add_argument("--path", default="gamepad", help="nom du flux (gamepad par defaut)")
    ap.add_argument("--screen", type=int, default=None, help="numero de l'ecran (0 = principal)")
    ap.add_argument("--windowed", action="store_true", help="fenetre normale au lieu du plein ecran au premier plan")
    ap.add_argument("--no-window", action="store_true", help="seulement le serveur local (test dans Edge)")
    ap.add_argument("--smooth", action="store_true", help="garder la reserve d'images de WebView2 (plus regulier, plus lent)")
    ap.add_argument("--buffer-ms", type=int, default=0,
                    help="option Fluide : petite reserve fixe d'images, en ms (ex. 20 = une image a 60 i/s) ; 0 = aucune")
    ap.add_argument("--stats-file", default=None, help="tests : ecrit les stats du lecteur (une ligne JSON par seconde)")
    ap.add_argument("--audio-path", default=None, help="flux du son (ex. gamepad_son) ; sans : image seule")
    ap.add_argument("--sound-file", default=None, help="fichier son coupe/actif partage avec le lanceur ami")
    ap.add_argument("--title", default=None, help="titre de la fenetre")
    ap.add_argument("--prefs-file", default=None, help="reglages gardes de la fenetre (stats affichees ou non)")
    ap.add_argument("--touch-port", type=int, default=0,
                    help="toucher de l'ecran du GamePad : port local de dsu_agent.py (0 = sans toucher)")
    ap.add_argument("--quit-on-stdin", action="store_true",
                    help="se fermer proprement quand le programme qui nous a lance ecrit 'q' ou se ferme (lanceur)")
    a = ap.parse_args()
    buffer_ms = max(0, min(200, a.buffer_ms))
    if a.audio_path:
        prev = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
        if "autoplay-policy" not in prev:
            os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (prev + " " + AUTOPLAY_ARGS).strip()
    if not a.smooth:                       # avant le demarrage de WebView2 ; garde d'eventuels arguments deja definis
        prev = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
        if "ForcePlayoutDelay" not in prev:
            # reserve fixe : 0 (affichage immediat) ou buffer_ms (option Fluide)
            args = ZERO_DELAY_ARGS.replace("min_ms:0,max_ms:0", "min_ms:%d,max_ms:%d" % (buffer_ms, buffer_ms))
            os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (prev + " " + args).strip()

    upstream = "http://%s:%d/%s/whep" % (a.host, a.port, a.path)
    upstreams = {"/whep": upstream}
    if a.audio_path:
        upstreams["/whep-son"] = "http://%s:%d/%s/whep" % (a.host, a.port, a.audio_path)
    with open(os.path.join(HERE, "viewer.html"), encoding="utf-8") as f:
        html = (f.read().replace("__WHEP_URL__", "/whep").replace("__TARGET__", upstream)
                .replace("__AUDIO_URL__", "/whep-son" if a.audio_path else "")
                .replace("__TOUCH__", "1" if a.touch_port else "")
                .replace("__STATSFILE__", "1" if a.stats_file else "").encode("utf-8"))
    srv, local = start_server(html, upstreams)
    print("serveur local :", local, " (relais WHEP /whep ->", upstream + ")")
    if buffer_ms and not a.smooth:
        local += "?jbt=%d&pdh=%s" % (buffer_ms, buffer_ms / 1000.0)      # la meme reserve, demandee par la page
    print("mode :", "avec reserve de WebView2 (--smooth)" if a.smooth else
          ("Fluide : reserve de %d ms" % buffer_ms if buffer_ms else "sans reserve (affichage immediat)"))

    if a.no_window:
        print("ouvre cette adresse dans Edge ; Ctrl+C pour arreter")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0

    import webview                         # seulement si on ouvre une fenetre
    api = Api()
    api._stats_file = a.stats_file
    api._sound_file = a.sound_file
    api._touch_port = a.touch_port or None
    api._prefs_file = a.prefs_file
    kw = dict(title=a.title or ("Flux GamePad - " + upstream), url=local, js_api=api, background_color="#000000")
    api._title = kw["title"]
    if not a.windowed:
        kw.update(fullscreen=True, on_top=True, focus=False)
        api._full = True
    else:
        kw.update(width=1100, height=680)
    if a.screen is not None:
        screens = webview.screens
        if 0 <= a.screen < len(screens):
            kw["screen"] = screens[a.screen]
        else:
            print("ecran %d inconnu (ecrans trouves : %d), ecran principal utilise" % (a.screen, len(screens)))
    try:
        api._window = webview.create_window(**kw)
    except TypeError:                      # pywebview trop ancien pour focus= / screen=
        kw.pop("focus", None)
        kw.pop("screen", None)
        print("attention : pywebview ancien, la fenetre prendra le focus (py -m pip install -U pywebview)")
        api._window = webview.create_window(**kw)
    if a.quit_on_stdin:
        def watch_stdin():
            while True:
                line = sys.stdin.readline()
                if not line or line.strip() == "q":       # 'q' ou lanceur ferme (fin de l'entree)
                    break
            close_sessions()
            try:
                api.close()
            except Exception:
                pass
            time.sleep(2.0)
            os._exit(0)                                   # au cas ou la fenetre ne se fermerait pas
        threading.Thread(target=watch_stdin, name="stdin", daemon=True).start()
    webview.start()
    close_sessions()                                      # fenetre fermee par le bouton Fermer
    srv.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
