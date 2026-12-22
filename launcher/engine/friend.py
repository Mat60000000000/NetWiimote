"""Moteur cote AMI : un seul ordre « Rejoindre » qui lance sc2dsu + dsu_agent.py (Steam Controller -> GamePad)
et un wiimote_bridge.py par Wiimote, puis surveille le tout. Aucune dependance a l'interface.

Ordres (classe Friend) :
  get_state()                                  tout l'etat (dict simple)
  search_wiimotes()                            cherche les Wiimotes (en arriere-plan, resultat dans get_state)
  join(host, pseudo, first_slot, use_steam, wiimotes, code)
                                               wiimotes = liste des numeros d'interface choisis (None = sans numero)
  leave()                                      arrete ponts et agent, puis sc2dsu s'il a ete lance par nous
  set_gamepad_display(n)                       fenetre GamePad : 0 = fenetre normale, N = plein ecran sur l'ecran N
  gamepad_window_open() / gamepad_window_close()
Pendant une session, le canal des roles (engine/roles.py) demande a l'hote chaque seconde qui tient le GamePad ;
la fenetre GamePad (engine/stream/watch.py) s'ouvre quand c'est nous et que le flux est pret, se ferme sinon.
  close()                                      comme leave, en attendant la fin (fermeture de la fenetre)
Chaque ordre renvoie {"ok": bool, "message": str}.

Niveaux d'etat (l'interface choisit les couleurs) : "ok" (vert), "wait" (orange), "error" (orange + texte), "off" (gris).

Le moteur lit ce que les scripts ecrivent (sans les modifier) :
  dsu_agent.py       "sc2dsu->hote: N paquets | hote->sc2dsu: M paquets" toutes les 5 s, "Envoi impossible vers l'hote"
  wiimote_bridge.py  (lance avec --verbose) "Wiimote trouvee et ouverte.", "Aucune Wiimote detectee",
                     "Wiimote deconnectee.", "rapports envoyes: N  ordres recus: M" chaque seconde
Un pont dont l'hote ne renvoie aucun ordre (LED, mode de rapport...) peut avoir un numero deja pris chez l'hote :
Cemu ignore alors ses paquets (« slot N already used » dans le journal de l'hote).
"""
import collections
import glob
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import zlib

from . import dolphinbar
from . import procs
from . import updater as upd
from . import nettest
from . import journaux
from . import pyenv
from . import settings
from .roles import RolesClient, PORT as ROLES_PORT
from . import profile as beta_profile
from .profile_net import ProfileSync
from . import discord_rpc, discord_invite
from . import xinput

SLOT_WAIT = 5.0          # beta : attente du numero de pont propose par l'hote, puis ancienne methode (premier numero, +1)
FULL_TEXT = "Partie pleine : plus de place Wiimote"
from .stream.watch import ScreenWindow, TOUCH_PORT
from .stream import sound_state, view_prefs

LAUNCHER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENT_PORT = 26770
BRIDGE_PORT = 26790
DSU_PORT = 26760
XBOX_PORT = xinput.PORT  # 21/12 : manettes Xbox (XInput) servies en DSU par le lanceur, 127.0.0.1 seulement
SC2DSU_WAIT = 6.0
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
NEW_CONSOLE = 0x00000010 if os.name == "nt" else 0
DEFAULTS = {"host": "", "pseudo": "", "first_slot": 2, "use_steam": True, "gamepad_display": 0, "code": "",
            "auto_search": True,          # recherche automatique des Wiimotes (decochable pour un test)
            "gamepad_smooth": True,       # option Fluide de la fenetre (reserve d'une image, ~20 ms)
            "view_mode": "auto",          # fenetre montree : auto (GamePad si je l'ai, sinon TV), tv, gamepad
            "quality": {},                # qualite voulue par ecran, ex. {"tv": "1440p"} ; absent = 1080p (ou normale)
            "discord_on": False}          # beta : « Accepter les invitations Discord »
DISCORD_BAD = "Invitation Discord illisible : demande à ton ami de t'inviter à nouveau."
DISCORD_REFUSED = ("L'hôte a refusé l'invitation Discord (déjà utilisée ou plus de 10 minutes) : demande-lui une "
                   "nouvelle invitation, ou tape son code de session.")
VIEW_MODES = ("auto", "tv", "gamepad")
BRIDGE_RESTART = 3.0     # pont arrete : relance au bout de 3 s
RELEASE_NEXT_FOR = 30.0  # beta « Liberer » : la prochaine Wiimote trouvee pendant 30 s est laissee (numero de barre change)
REPAIR_AFTER = 20.0      # Wiimote perdue depuis 20 s : bouton « Reparer la Dolphin Bar »
REPAIR_BUTTON = False    # 26/11/2026 : bouton retire (la barre n'etait pas en cause : Dolphin seul la reprend)
HELD_FILE = "interfaces_tenues.json"   # interfaces des ponts verts : le pont perdu ne les ecoute pas
LOST_SLOW = 30.0         # perdue depuis 30 s : recherche toutes les 10 s au lieu de 3 (moins d'ecritures vers la barre)
HOST_LOST_AFTER = 3.0      # hote muet depuis 3 s pendant la session : lignes en orange
REFUSED_TEXT = "le code de session a change, entre le nouveau code puis clique sur Rejoindre"
# beta : l'hote m'a retire de la session (boutons Expulser / Bannir de l'hote)
REMOVED_TEXT = {"kicked": "tu as ete retire de la session par l'hote (expulse) : tu peux revenir avec le code, clique sur Rejoindre",
                "banned": "tu as ete retire de la session par l'hote (banni) : l'hote doit te readmettre avant que tu puisses revenir"}
NOT_FOUND_HINT = 20.0    # Wiimote pas trouvee depuis 20 s : conseil "debranche et rebranche la Dolphin Bar"
STOP_POLITE = 0.8        # 14/12 : un pont a qui on demande l'arret a 0,8 s pour remettre sa Wiimote au repos (sinon tue)
CLICK_BUSY = 5.0         # 14/12 : bouton « Chercher les Wiimotes » grise au plus 5 s (sa propre recherche), jamais par l'auto
NO_WIIMOTE_WARN = 20.0   # 14/12 : session sans aucune Wiimote connectee depuis 20 s : message orange
NO_WIIMOTE_TEXT = ("Aucune Wiimote trouvee : appuie sur un bouton de la Wiimote (1 ou 2). Toujours rien ? Retire une "
                   "pile puis remets-la, ou debranche puis rebranche la Dolphin Bar. Puis clique sur « Chercher les Wiimotes ».")
HINT = " — Si ca ne marche pas : debranche et rebranche la Dolphin Bar (ou eteins et rallume la Wiimote)"
AUTO_SEARCH_FAST = 3.0   # session commencee, aucune Wiimote connectee : recherche toutes les 3 s
AUTO_SEARCH_SLOW = 10.0  # toutes les Wiimotes trouvees ont un pont (ou rien trouve depuis 2 min) : toutes les 10 s
AUTO_SEARCH_PATIENCE = 120.0
AUTO_LISTEN = 3.5        # recherche automatique = ECOUTE SEULE pendant 3,5 s (aucune ecriture vers la barre) ...
                         # 15/12 : 6 s -> 3,5 s : une recherche neuve (nouvelle liste des Wiimotes de Windows) toutes les
                         # 4 s environ (avec le demarrage de Python) tant qu'aucune Wiimote n'est prise
AUTO_LISTEN_GAP = 0.1    # ... puis la suivante presque tout de suite (un appui entre deux ecoutes serait perdu)
SLOT_WARNING = ("ce numero de pont est peut-etre deja pris chez l'hote : demande-lui, "
                "ou choisis un autre premier numero")


def clean_host(text):
    """'192.168.1.20', '192.168.1.20:26790' ou ' http://x ' -> 'x' (sans port). None si invalide."""
    h = (text or "").strip()
    for prefix in ("http://", "https://", "udp://"):
        if h.lower().startswith(prefix):
            h = h[len(prefix):]
    h = h.strip("/ ")
    if h.count(":") == 1:
        h = h.split(":", 1)[0]
    if not h or not re.match(r"^[A-Za-z0-9.\-]+$", h):
        return None
    return h


def _iface_name(i):
    return "Wiimote Bluetooth" if i is None else "interface %s" % i


def _ifaces(lst):
    """Journal : [0, 1] -> « interface 0, interface 1 » ; vide -> « aucune »."""
    lst = list(lst or [])
    return ", ".join(_iface_name(i) for i in lst) if lst else "aucune"


# ---------------------------------------------------------------- processus surveilles
class Proc:
    """Processus enfant ; sa sortie est lue ligne par ligne et passee a on_line."""

    def __init__(self, cmd, cwd, on_line=None, new_console=False, journal=None):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        capture = not new_console
        self.lines = collections.deque(maxlen=200)
        self._lock = threading.Lock()
        self._on_line = on_line
        # etape 15 bis : la sortie (deja lue ici) est AUSSI ecrite dans config\journaux\ ; une erreur d'ecriture est
        # ignoree (journaux.Journal ne leve jamais) : le programme lance ne voit aucune difference
        self._journal = journal if capture else None
        if self._journal is not None:
            self._journal.write("=== lancement : %s ===" % " ".join(str(c) for c in cmd))
        # 14/12 : pont lance avec --stop-file : arret demande d'abord (fichier), tue seulement s'il ne s'arrete pas
        self.stop_file = str(cmd[list(cmd).index("--stop-file") + 1]) if "--stop-file" in list(cmd)[:-1] else None
        self._asked_t = None
        if self.stop_file:
            try:
                os.remove(self.stop_file)
            except OSError:
                pass
        self.p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                                  stderr=subprocess.STDOUT if capture else subprocess.DEVNULL,
                                  creationflags=NEW_CONSOLE if new_console else NO_WINDOW)
        if capture:
            threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for raw in iter(self.p.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            with self._lock:
                self.lines.append(line)
            if self._journal is not None:
                self._journal.write(line)
            if self._on_line:
                try:
                    self._on_line(line)
                except Exception:
                    pass
        if self._journal is not None:
            try:
                code = self.p.wait(5)
            except Exception:
                code = "?"
            self._journal.write("=== fin du programme (code %s) ===" % code)

    def alive(self):
        return self.p.poll() is None

    def tail(self, n=40):
        with self._lock:
            return list(self.lines)[-n:]

    def last_line(self):
        with self._lock:
            return self.lines[-1] if self.lines else ""

    def ask_stop(self):
        """Demande d'arret propre (fichier --stop-file) : le pont remet sa Wiimote au repos puis s'arrete seul."""
        if not self.stop_file or self._asked_t is not None:
            return
        self._asked_t = time.monotonic()
        try:
            with open(self.stop_file, "w") as f:
                f.write("stop")
        except OSError:
            pass

    def stop(self, timeout=3.0):
        """Arrete le processus ET ses enfants (py.exe -> python.exe) : sinon python.exe peut rester en vie et garder
        la Dolphin Bar ouverte. Pont avec --stop-file : d'abord l'arret propre (au plus STOP_POLITE s depuis la demande)."""
        if self.stop_file:
            if self.alive():
                self.ask_stop()
                try:
                    self.p.wait(max(0.0, STOP_POLITE - (time.monotonic() - self._asked_t)))
                except (OSError, subprocess.SubprocessError):
                    pass
            try:
                os.remove(self.stop_file)
            except OSError:
                pass
            if not self.alive():
                procs.kill_tree(self.p.pid)                # py.exe parti : un python.exe enfant eventuel aussi
                return
        procs.kill_tree(self.p.pid)
        try:
            self.p.wait(timeout)
        except (OSError, subprocess.SubprocessError):
            try:
                self.p.kill()
            except OSError:
                pass


class AgentWatch:
    """Etat de dsu_agent.py, d'apres ce qu'il ecrit."""
    STAT = re.compile(r"sc2dsu->hote: (\d+) paquets \| hote->sc2dsu: (\d+) paquets")

    def __init__(self):
        self.started = time.monotonic()
        self.up = self.down = 0
        self.down_changed = None
        self.send_error = None
        self.send_error_at = 0.0

    def on_line(self, line):
        m = self.STAT.search(line)
        if m:
            up, down = int(m.group(1)), int(m.group(2))
            if down != self.down:
                self.down_changed = time.monotonic()
            self.up, self.down = up, down
        elif line.startswith("Envoi impossible vers l'hote"):
            self.send_error = line.split(":", 1)[-1].strip()
            self.send_error_at = time.monotonic()

    def status(self, proc):
        now = time.monotonic()
        if not proc.alive():
            return {"level": "error", "text": "agent DSU arrete : %s" % (proc.last_line() or "sans message")}
        if self.send_error and now - self.send_error_at < 6:
            return {"level": "error", "text": "hote injoignable (%s) : WireGuard/Hamachi actif ? adresse juste ?" % self.send_error}
        if self.down_changed and now - self.down_changed < 12:
            return {"level": "ok", "text": "connecte a l'hote : Cemu lit ta manette (%d paquets envoyes)" % self.up}
        if self.down:
            return {"level": "wait", "text": "l'hote ne demande plus rien depuis 12 s (Cemu ferme ? relais arrete ?)"}
        if now - self.started > 12:
            return {"level": "wait", "text": "l'hote ne repond pas encore : relais demarre chez l'hote ? Cemu lance ? adresse juste ?"}
        return {"level": "wait", "text": "connexion a l'hote..."}


TIME_PREFIX = re.compile(r"\d\d:\d\d:\d\d ")
BRIDGE_EVENTS = 60          # evenements du pont gardes pour le rapport
LOST_MOVE = 5.0             # pont « Wiimote perdue » depuis 5 s : si elle revient sur une autre interface, le pont l'y suit


class BridgeWatch:
    """Etat d'un wiimote_bridge.py, d'apres ce qu'il ecrit (lance avec --verbose)."""
    STAT = re.compile(r"rapports envoyes: (\d+)\s+ordres recus: (\d+)")

    def __init__(self, slot, interface):
        self.slot, self.interface = slot, interface
        self.slot_file = None                   # 21/12 : --slot-file du pont (deplacement par l'hote)
        self.started = time.monotonic()
        self.opened_at = None
        self.lost_at = None
        self.sent = self.recv = 0
        self.hid_missing = False
        self.dead_since = None                  # pont arrete : redemarre tout seul (moniteur) apres BRIDGE_RESTART s
        self.restarts = 0
        self.events = collections.deque(maxlen=BRIDGE_EVENTS)   # [heure, ligne, repetitions] pour « Copier le rapport »
        self._ev_lock = threading.Lock()

    def _event(self, raw):
        """Garde les evenements utiles (pas le bilan de chaque seconde ni les ordres normaux) ; repetitions regroupees."""
        if self.STAT.search(raw) or raw.startswith("IR"):
            return
        if raw.startswith("  ") and "ECHEC" not in raw:
            return
        text = TIME_PREFIX.sub("", raw, count=1).strip()
        with self._ev_lock:
            if self.events and self.events[-1][1] == text:
                self.events[-1][2] += 1
                self.events[-1][3] = time.strftime("%H:%M:%S")
                return
            self.events.append([time.strftime("%H:%M:%S"), text, 1, None])

    def journal(self):
        with self._ev_lock:
            ev = [list(e) for e in self.events]
        out = []
        for t, text, n, last in ev:
            out.append("%s %s%s" % (t, text, "  (x%d, derniere fois %s)" % (n, last) if n > 1 else ""))
        return out

    def restarted(self):
        self.started = time.monotonic()
        self.opened_at = self.lost_at = self.dead_since = None
        self.restarts += 1

    def on_line(self, line):
        now = time.monotonic()
        self._event(line)
        if TIME_PREFIX.match(line):                      # "22:45:16 Wiimote muette..." : l'heure est ignoree ici
            line = line[9:]
        if line.startswith("Wiimote trouvee et ouverte"):          # (elle repond : verifie par le pont a l'ouverture)
            if self.opened_at is None:
                self.opened_at = now
            self.lost_at = None
        elif (line.startswith("Wiimote deconnectee") or line.startswith("Wiimote muette") or line.startswith("Wiimote perdue")
              or line.startswith("Wiimote revenue remise")):
            self.opened_at = None
            self.lost_at = now
        elif line.startswith("Wiimote retrouvee sur l'interface HID "):
            m = re.match(r"Wiimote retrouvee sur l'interface HID (\d+)", line)
            if m:
                self.interface = int(m.group(1))
        elif line.startswith("Wiimote de retour"):
            self.opened_at = now
            self.lost_at = None
        elif line.startswith("Aucune Wiimote detectee"):
            self.opened_at = None
        elif "module 'hid' manque" in line:
            self.hid_missing = True
        else:
            m = self.STAT.search(line)
            if m:
                self.sent, self.recv = int(m.group(1)), int(m.group(2))

    def status(self, proc):
        now = time.monotonic()
        st = {"slot": self.slot, "interface": self.interface, "warning": None, "sent": self.sent, "recv": self.recv}
        if not proc.alive():
            why = "module hidapi manquant" if self.hid_missing else (proc.last_line() or "sans message")
            again = "" if self.hid_missing else " (redemarrage automatique dans quelques secondes)"
            return dict(st, kind="dead", level="error", text="pont arrete : %s%s" % (why, again))
        if self.opened_at is None:
            hint = HINT if now - (self.lost_at or self.started) > NOT_FOUND_HINT else ""
            if self.lost_at is not None:
                return dict(st, kind="lost", level="wait",
                            repair=REPAIR_BUTTON and now - self.lost_at > REPAIR_AFTER and self.interface is not None,
                            text="Wiimote perdue (debranchee, eteinte ou hors de portee) : le pont ecoute sans rien envoyer ; "
                                 "appuie sur un bouton de la Wiimote pour qu'il la reprenne")
            return dict(st, kind="searching", level="wait",
                        text="Wiimote pas encore trouvee (allumee ? Dolphin Bar branchee ? autre logiciel ferme ?)" + hint)
        if self.recv > 0:
            return dict(st, kind="ok", level="ok", text="connecte a l'hote (%d rapports envoyes)" % self.sent)
        if now - self.opened_at > 6:
            return dict(st, kind="no_host", level="wait", text="Wiimote ouverte, mais l'hote ne repond pas", warning=SLOT_WARNING)
        return dict(st, kind="connecting", level="wait", text="Wiimote ouverte, connexion a l'hote...")


def wiimote_summary(joined, bridges, search):
    """Une ligne claire pour l'ami : ses Wiimotes partent-elles vers l'hote, et sinon pourquoi."""
    found = [w for w in search.get("wiimotes", []) if w.get("responding")]
    if not joined:
        if found:
            return {"level": "wait", "text": "Wiimote : %d trouvee(s), pas encore envoyee(s) : coche-la puis clique "
                                             "sur Rejoindre" % len(found)}
        return None
    if not bridges:
        if found:
            return {"level": "ok", "text": "Wiimote trouvee : demarrage de son pont..."}
        return {"level": "ok", "text": "Cherche ta Wiimote... appuie sur un bouton pour la reveiller "
                                       "(recherche automatique ; sans Wiimote, rien a faire)"}
    parts, levels = [], []
    for b in bridges:
        name = "pont %s" % b["slot"] if b.get("slot") is not None else "Wiimote"
        kind = b.get("kind")
        if kind == "ok":
            parts.append("%s : envoyee a l'hote (%d paquets)" % (name, b.get("sent", 0)))
        elif kind == "no_host":
            parts.append("%s : %d paquets envoyes, mais l'hote ne repond pas (Cemu lance avec les Wiimotes reseau ? "
                         "numero de pont deja pris ? ton adresse admise chez l'hote ?)" % (name, b.get("sent", 0)))
        else:
            parts.append("%s : %s" % (name, b["text"]))
        levels.append(b["level"])
    level = "ok" if all(x == "ok" for x in levels) else "error" if "error" in levels else "wait"
    if level == "ok":
        slots = [str(b["slot"]) for b in bridges]
        return {"level": "ok", "text": ("Ta Wiimote est connectee (pont %s)" % slots[0]) if len(slots) == 1 else
                                       "Tes Wiimotes sont connectees (ponts %s)" % ", ".join(slots)}
    return {"level": level, "text": "Wiimote — " + " ; ".join(parts)}


# ---------------------------------------------------------------- sc2dsu et DSU
def find_sc2dsu():
    # installe par le setup NetWiimote : <lanceur>\sc2dsu\sc2dsu.exe. Cherche d'abord : le PATH mis a jour par le setup
    # n'est vu qu'apres une nouvelle session (le lanceur ouvert a la fin du setup affichait « sc2dsu pas installe »)
    ours = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sc2dsu", "sc2dsu.exe")
    if os.path.isfile(ours):
        return ours
    path = shutil.which("sc2dsu")
    if path:
        return path
    winget = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet")
    links = os.path.join(winget, "Links", "sc2dsu.exe")
    if os.path.exists(links):
        return links
    # winget peut aussi le laisser dans son dossier Packages (et l'ajouter au PATH, relu seulement par les nouvelles
    # fenetres) : juste apres l'installation, on le trouve quand meme
    found = sorted(glob.glob(os.path.join(winget, "Packages", "NightHammer1000.sc2dsu_*", "sc2dsu.exe")))
    return found[0] if found else None


def image_name(path):
    try:
        return os.path.basename(os.path.realpath(path)).lower()
    except OSError:
        return os.path.basename(path).lower()


def running_images():
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10,
                           errors="replace", creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return set()
    names = set()
    for line in (r.stdout or "").splitlines():       # sortie vide ou illisible : aucun processus vu
        if line.startswith('"'):
            names.add(line.split('","', 1)[0].strip('"').lower())
    return names


def write_slot_file(path, slot):
    """21/12 : numero de pont pour --slot-file (ecrit d'un coup). True si ecrit."""
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(str(int(slot)))
        os.replace(tmp, path)
        return True
    except (OSError, ValueError, TypeError):
        return False


def remove_quiet(path):
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


def query_dsu_pads(port=DSU_PORT, timeout=0.4):
    """Demande a sc2dsu l'etat de ses manettes 0..3. Renvoie {numero: etat} (2 = connectee) ; {} si pas de reponse."""
    payload = struct.pack("<I", 0x100001) + struct.pack("<i", 4) + bytes([0, 1, 2, 3])
    pkt = bytearray(b"DSUC" + struct.pack("<HHII", 1001, len(payload), 0, 0x4C4E5741) + payload)
    pkt[8:12] = struct.pack("<I", zlib.crc32(bytes(pkt)) & 0xFFFFFFFF)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    pads = {}
    try:
        s.sendto(bytes(pkt), ("127.0.0.1", port))
        end = time.monotonic() + timeout
        while len(pads) < 4 and time.monotonic() < end:
            data, _ = s.recvfrom(1024)
            if len(data) >= 22 and data[:4] == b"DSUS" and struct.unpack_from("<I", data, 16)[0] == 0x100001:
                pads[data[20]] = data[21]
    except OSError:
        pass
    finally:
        s.close()
    return pads


# ---------------------------------------------------------------- moteur ami
class Friend:
    def __init__(self, launcher_dir=LAUNCHER_DIR, config_dir=settings.CONFIG_DIR,
                 python_cmd=None, sc2dsu_cmd=None, sc2dsu_running=None, sc2dsu_wait=SC2DSU_WAIT, dsu_port=DSU_PORT,
                 discord_reg=None, discord_opener=None, xbox_count=None, xbox_port=XBOX_PORT, xbox_reader=None):
        self._dir = launcher_dir
        self._xbox_count_fn = xbox_count                # tests : fonction () -> nombre de manettes Xbox branchees
        self._xbox_port = xbox_port
        self._xbox_reader = xbox_reader                 # tests : faux lecteur XInput (engine/xinput.Reader)
        self._xbox = None                               # 21/12 : serveur DSU des manettes Xbox (xinput.LocalServer)
        self._config_dir = config_dir
        self._python_forced = python_cmd                # tests : commande Python imposee
        self._sc2dsu_cmd = sc2dsu_cmd                   # tests : commande sc2dsu imposee (liste)
        self._sc2dsu_running_fn = sc2dsu_running        # tests : fonction () -> bool
        self._sc2dsu_wait = sc2dsu_wait
        self._dsu_port = dsu_port
        self._lock = threading.RLock()                  # reentrant : _reply est appele sous le verrou
        self._settings = settings.load("ami.json", DEFAULTS, config_dir)
        self._python = None
        self._phase = "idle"                            # idle, joining, running, stopping
        self._progress = ""
        self._cancel = threading.Event()
        self._last_reply = None
        self._removed = None                            # beta : {"kind", "time"} si l'hote m'a retire (efface au Rejoindre)
        self._search = {"busy": False, "done": False, "message": "", "wiimotes": []}
        self._search_auto = False                       # la recherche en cours est l'ecoute automatique
        self._click_pending = False                     # clic « Chercher les Wiimotes » pendant cette ecoute : lance a sa fin
        self._search_killed = False                     # 14/12 : l'ecoute en cours a ete interrompue par le clic
        self._search_click_t = 0.0                      # 14/12 : debut de la recherche lancee par le bouton
        self._nowii_t = None                            # 14/12 : session sans Wiimote connectee depuis ce moment
        self._steam = None                              # dict : enabled, sc2dsu_state, sc2dsu_error, ...
        self._sc2dsu_proc = None
        self._agent = None                              # (Proc, AgentWatch)
        self._bridges = []                              # [(Proc, BridgeWatch)]
        self._bridge_errors = []
        self._bridge_launch = None                      # (commande python, hote, premier pont) pendant la session
        self._updater = upd.Updater(launcher_dir, config_dir)    # mise a jour en un clic
        self.exit_app = None                            # donne par app.py : ferme le lanceur (apres une mise a jour)
        self._nettest = {"busy": False, "progress": None, "result": None}      # bouton « Tester ma connexion »
        self._excluded = set()                          # Wiimotes decochees avant Rejoindre : jamais de pont auto
        self._excluded_found = []                       # ... mais pretes pendant la session : message + « Envoyer »
        self._slot_info = None                          # beta : derniere demande de place (need, offer, fallback)
        self._search_traced = None                      # derniere ligne « recherche » du journal (pas de doublon)
        # beta « Liberer » (bouton de l'hote) : pont -> {"slot", "interface", "label", "time"} ; interfaces laissees par la
        # recherche auto ; jetons « la prochaine Wiimote trouvee est laissee » (fin, monotonic). Remis a zero : Quitter / Rejoindre
        self._released = {}
        self._moves_done = []                           # 21/12 : ordres « deplacer » deja appliques (id)
        self._move_ack = {}                             # 21/12 : {"moved": id} ou {"move_no": id} : dit a l'hote
        self._released_ifaces = set()
        self._release_next = []
        self._repair = {"busy": False, "level": None, "text": None, "time": None}   # bouton « Reparer la Dolphin Bar »
        self._repairing = False                         # pendant la reparation : ni recherche ni relance de pont
        self._hid_ok = False                            # module hidapi verifie une fois (pas a chaque recherche auto)
        self._pads = None
        self._sc2dsu_up = None
        self._roles = None                              # RolesClient pendant une session
        self.profile_store = None                       # beta : profil de l'ami (donne par app.py)
        self.profile_sync = None                        # beta : envoi du profil / cache des images (pendant une session)
        self._slot_need = 0                             # beta : nombre de numeros de pont demandes a l'hote (need=N)
        self._slot_offer = None                         # beta : derniere proposition de l'hote (slot_offer)
        self._slot_event = threading.Event()
        self._roles_host = None
        self._gp_window = ScreenWindow("gamepad", "GamePad")
        self._tv_window = ScreenWindow("tv", "TV")
        self._view = None                               # ecran que je regarde (ou vais regarder) : "gamepad", "tv" ou None
        self._view_ready = False                        # son flux, dans ma qualite, est deja envoye par l'hote
        self._running = True
        # beta « Invitations Discord » : jeton d'invitation de la session en cours (memoire seulement, jamais enregistre),
        # invitation recue en attente de Oui/Non, registre et tube remplacables (bancs)
        self._invite = None
        self._discord = None
        self._discord_reg, self._discord_opener = discord_reg, discord_opener
        self._discord_pending = None
        self._discord_msg = None
        self._discord_checked = False
        self._discord_sync()
        threading.Thread(target=self._monitor, name="FriendMonitor", daemon=True).start()

    # ---- ordres ----
    def get_state(self):
        beta = self._beta_on()
        with self._lock:
            agent, bridges, steam = self._agent, list(self._bridges), self._steam
            state = {
                "phase": self._phase,
                "joined": self._phase in ("joining", "running"),
                "progress": self._progress,
                "settings": dict(self._settings),
                "python": dict(self._python) if self._python else None,
                "search": dict({"busy": self._search["busy"], "done": self._search["done"],
                                "message": self._search["message"], "wiimotes": list(self._search["wiimotes"])},
                               **self._search_flags(bridges)),
                "last_reply": self._last_reply,
                "beta": beta,
                "slot_info": dict(self._slot_info) if self._slot_info else None,   # beta : place proposee ou non
                "excluded_found": list(self._excluded_found),
            }
            pads, sc2_up = self._pads, self._sc2dsu_up
            bridge_errors = list(self._bridge_errors)
        st = {"enabled": False, "sc2dsu": {"level": "off", "text": "pas utilise"},
              "pad": {"level": "off", "text": "-"}, "agent": {"level": "off", "text": "-"}, "xbox": False}
        if steam is not None and steam.get("enabled"):
            st["enabled"] = True
            st["xbox"] = steam.get("source") == "xbox"
            st["sc2dsu"] = self._sc2dsu_status(steam, sc2_up)
            st["pad"] = self._pad_status(steam, pads, sc2_up)
            st["agent"] = agent[1].status(agent[0]) if agent else (
                {"level": "error", "text": steam["agent_error"]} if steam.get("agent_error") else
                {"level": "wait", "text": "demarre apres sc2dsu..."})
        state["steam"] = st
        state["bridges"] = [w.status(p) for p, w in bridges] + bridge_errors
        with self._lock:
            state["repair"] = dict(self._repair)
        state["wiimote_summary"] = wiimote_summary(state["joined"], state["bridges"], state["search"])
        logs = {}
        if agent:
            logs["agent DSU"] = agent[0].tail()
        for p, w in bridges:
            logs["pont %d" % w.slot] = p.tail()
        state["roles"] = self._roles_state()
        with self._lock:
            released = sorted(self._released.values(), key=lambda r: r["slot"])
        if released:                                 # beta seulement (jamais rempli sinon)
            state["released"] = [dict(r, text="L'hote a libere ta Wiimote (%s) a %s" % (r["label"], r["time"]))
                                 for r in released]
        with self._lock:
            roles = self._roles
        info, required = roles.update_info() if roles is not None else (None, False)
        state["update"] = self._updater.state(info, required)
        u = state["update"]
        lines = ["version de ce lanceur : %s (empreinte %s)" % (u["local"]["version"], u["local"]["id"]),
                 "version de l'hote     : %s" % ("%s (empreinte %s)" % (info["version"], info["id"]) if info else
                                                  "inconnue (pas connecte a l'hote)")]
        if u["last"]:
            lines.append("derniere mise a jour  : %s %s (%s -> %s) : %s" % (
                u["last"].get("time"), "REUSSIE" if u["last"].get("ok") else "ECHEC", u["last"].get("from"),
                u["last"].get("to"), u["last"].get("detail")))
        logs["mise a jour"] = lines + (["-- journal --"] + u["log"] if u["log"] else [])
        state["logs"] = logs
        # code de session refuse (l'hote a fait "Nouveau code") : nos compteurs comptent ce qui est ENVOYE, pas ce que
        # l'hote accepte -> on n'affiche plus "connecte" tant que le nouveau code n'est pas accepte
        refused = bool(state["joined"] and state["roles"]["channel"].get("bad_code"))
        state["refused"] = refused
        if state["joined"] and state["update"]["mandatory"] and not refused:
            if st["enabled"]:
                st["agent"] = {"level": "error", "text": "refuse par l'hote : mise a jour obligatoire (bouton en haut)"}
            state["bridges"] = [dict(b, level="error", kind="refused", warning=None,
                                     text="refuse par l'hote : mise a jour obligatoire (bouton en haut)") for b in state["bridges"]]
        # hote injoignable pendant la session : nos compteurs comptent ce qui PART, rien ne dit que ca arrive
        ch = state["roles"]["channel"]
        lost = ch.get("lost") if state["joined"] and not refused else None
        state["host_lost"] = None
        if lost is not None and lost >= HOST_LOST_AFTER:
            text = ("l'hote ne repond plus depuis %d s (WireGuard coupe ? lanceur de l'hote ferme ?)" % lost) if lost < 3600 \
                else "l'hote ne repond pas (WireGuard coupe ? lanceur de l'hote ferme ?)"
            state["host_lost"] = text
            if st["enabled"]:
                st["agent"] = {"level": "wait", "text": text + " : ta manette n'arrive peut-etre pas"}
            state["bridges"] = [dict(b, level="wait", warning=None, text=text + " : ta Wiimote n'arrive peut-etre pas")
                                for b in state["bridges"]]
            if state["bridges"]:
                state["wiimote_summary"] = {"level": "wait", "text": "Wiimote : " + text}
        with self._lock:
            state["nettest"] = dict(self._nettest)
            removed = dict(self._removed) if self._removed else None
        if state["nettest"].get("result"):                # etape 10 : case « Masquer les adresses » (config local)
            state["nettest"]["result"] = nettest.report_view(state["nettest"]["result"], config_dir=self._config_dir)
        if removed is not None:                      # beta seulement (jamais rempli sinon)
            state["removed"] = dict(removed, text=REMOVED_TEXT.get(removed["kind"], REMOVED_TEXT["kicked"]))
        if refused:
            if st["enabled"]:
                st["agent"] = {"level": "error", "text": "refuse par l'hote : " + REFUSED_TEXT}
            state["bridges"] = [dict(b, level="error", kind="refused", warning=None, text="refuse par l'hote : " + REFUSED_TEXT)
                                for b in state["bridges"]]
            if state["bridges"]:
                state["wiimote_summary"] = {"level": "error", "text": "Wiimote refusee par l'hote : " + REFUSED_TEXT}
        if self._beta_on():                          # beta seulement : sinon reponse identique a avant
            state["discord"] = self.discord_state(refused)
        return state

    # ---- GamePad : canal des roles + fenetre automatique ----
    def set_gamepad_display(self, display):
        try:
            d = max(0, min(4, int(display)))
        except (TypeError, ValueError):
            return self._reply({"ok": False, "message": "choix d'affichage invalide"})
        with self._lock:
            self._settings["gamepad_display"] = d
            data = dict(self._settings)
        settings.save("ami.json", data, self._config_dir)
        self._apply_roles(self._roles.answer() if self._roles else None)
        return self._reply({"ok": True, "message": "fenetre GamePad : " + ("fenetre normale" if d == 0 else
                                                                            "plein ecran sur l'ecran %d" % d)})

    def set_gamepad_smooth(self, on):
        with self._lock:
            self._settings["gamepad_smooth"] = bool(on)
            data = dict(self._settings)
        settings.save("ami.json", data, self._config_dir)
        self._apply_roles(self._roles.answer() if self._roles else None)      # fenetre ouverte : rouverte
        return self._reply({"ok": True, "message": "fenetre GamePad : " + (
            "Fluide (image plus reguliere, environ 20 ms de retard en plus)" if on else "retard minimal")})

    def set_gamepad_sound(self, on):
        """Son de la fenetre GamePad : actif / coupe. Meme fichier que le bouton de la fenetre (pris en compte
        tout de suite, sans rouvrir la fenetre)."""
        sound_state.save(self._sound_file(), not on)
        return self._reply({"ok": True, "message": "son du GamePad : " + ("actif" if on else "coupe")})

    def _sound_file(self):
        return os.path.join(self._config_dir, sound_state.FILE)

    def _view_prefs_file(self):
        """22/12 : stats de la fenetre video affichees ou non (bouton « i »), config\\lecteur.json."""
        return os.path.join(self._config_dir, view_prefs.FILE)

    def set_view_mode(self, mode):
        if mode not in VIEW_MODES:
            return self._reply({"ok": False, "message": "choix inconnu : %s" % mode})
        with self._lock:
            self._settings["view_mode"] = mode
            data = dict(self._settings)
        settings.save("ami.json", data, self._config_dir)
        self._apply_roles(self._roles.answer() if self._roles else None)
        return self._reply({"ok": True, "message": {"auto": "fenetre : GamePad si tu l'as, sinon TV",
                                                    "tv": "fenetre : toujours la TV", "gamepad": "fenetre : GamePad seulement"}[mode]})

    def set_quality(self, screen_id, quality):
        """Ma qualite pour cet ecran (720p... ou economique/normale/haute) : demandee a l'hote a la seconde suivante ;
        la fenetre passe au nouveau flux des qu'il est pret (~1-2 s)."""
        if screen_id not in ("tv", "gamepad") or not isinstance(quality, str) or not quality.isalnum():
            return self._reply({"ok": False, "message": "qualite inconnue"})
        with self._lock:
            q = dict(self._settings.get("quality") or {})
            q[screen_id] = quality
            self._settings["quality"] = q
            data = dict(self._settings)
        settings.save("ami.json", data, self._config_dir)
        return self._reply({"ok": True, "message": "qualite %s : %s (demandee a l'hote)" % (
            "TV" if screen_id == "tv" else "GamePad", quality)})

    def gamepad_window_open(self):
        self._gp_window.reopen()
        self._tv_window.reopen()
        self._apply_roles(self._roles.answer() if self._roles else None)
        st = self._window_state()
        return self._reply({"ok": True, "message": "ouverture de la fenetre" if st["open"] or st["text"].endswith("ouverture...")
                            else "la fenetre s'ouvrira quand l'hote diffusera"})

    def gamepad_window_close(self):
        self._gp_window.close_by_user()
        self._tv_window.close_by_user()
        return self._reply({"ok": True, "message": "fenetre fermee (bouton pour la rouvrir)"})

    def _window_state(self):
        """Etat de la fenetre voulue (TV ou GamePad), avec son nom devant."""
        view = self._view
        if view is None:
            return {"level": "off", "text": "aucune image diffusee pour toi en ce moment", "open": False}
        w = self._tv_window if view == "tv" else self._gp_window
        if not self._view_ready and not w.state()["open"]:
            return {"level": "wait", "text": "%s : l'hote prepare ton flux (ta qualite)..." % w.label, "open": False}
        st = dict(w.state())
        st["text"] = "%s : %s" % (w.label, st["text"])
        return st

    def _roles_info(self):
        with self._lock:
            slots = [w.slot for _, w in self._bridges]
            steam = bool(self._steam and self._steam.get("enabled"))
            view = self._view
            q = (self._settings.get("quality") or {}).get(view, "") if view else ""
            # ce que je regarde et en quelle qualite : l'hote n'encode que les qualites demandees
            want = "%s:%s" % (view, q) if view else ""
            extra = {"beta": "1", "can": "release"} if self._beta_on() else {}   # beta : profils ; « je sais liberer »
            if extra and self._slot_need:
                extra["need"] = str(self._slot_need)            # beta : numeros de pont demandes (places automatiques)
            if extra and self._bridges:                         # beta : etat de chaque Wiimote, un petit mot par pont
                words = []
                for p, w in self._bridges:
                    try:
                        kind = w.status(p).get("kind")
                    except Exception:
                        continue
                    words.append("%d:%s" % (w.slot, "perdue" if kind in ("lost", "searching", "dead") else "ok"))
                if words:
                    extra["wm"] = ",".join(words)
            extra = dict(extra, move="1", **self._move_ack)   # 21/12 : l'hote peut deplacer mes Wiimotes (+ dernier ordre)
            return self._settings.get("pseudo", ""), slots, steam, self._session_code(), want, extra

    def _beta_on(self):
        return beta_profile.get_beta(self._config_dir)

    def _journal(self, nom):
        """Etape 15 bis (beta) : journal sur disque config\\journaux\\<nom>.txt (l'ancien -> <nom>_precedent.txt) ;
        None si la beta est decochee ou en cas de souci (le programme est lance pareil)."""
        try:
            return journaux.Journal(self._config_dir, nom) if self._beta_on() else None
        except Exception:
            return None

    def previous_crashes(self):
        """Lignes ajoutees au rapport : fin du journal precedent d'un pont qui a plante (beta seulement)."""
        try:
            return journaux.plantages_ponts(self._config_dir) if self._beta_on() else ""
        except Exception:
            return ""

    def _on_roles_answer(self, answer):
        """Reponse de chaque seconde : profils (beta, rien a envoyer si rien n'a change), puis fenetres."""
        with self._lock:
            roles = self._roles
        kind = roles.removed() if roles is not None else None
        if kind and self._beta_on():
            self._removed_by_host(kind)              # beta : retire par l'hote -> tout s'arrete
            return
        if answer and isinstance(answer.get("move"), dict):
            try:                                     # 21/12 : l'hote deplace une de mes Wiimotes (avec ou sans beta)
                self._move_by_host(answer["move"])
            except Exception:
                pass
        if answer and isinstance(answer.get("release"), list) and self._beta_on():
            try:                                     # beta : l'hote a clique « Liberer » sous une de mes Wiimotes
                self._release_by_host(answer["release"], answer.get("players"))
            except Exception:
                pass
        if answer and self._slot_need and isinstance(answer.get("slot_offer"), list):
            self._slot_offer = answer["slot_offer"]             # beta : proposition de l'hote (places automatiques)
            self._slot_event.set()
        sync = self.profile_sync
        if sync is not None:
            try:
                sync.on_answer(answer)
            except Exception:
                pass
        self._apply_roles(answer)

    def _apply_roles(self, answer):
        """Une seule fenetre a la fois (donc un seul son) : GamePad si c'est moi qui l'ai, sinon TV (mode auto)."""
        with self._lock:
            host, display = self._roles_host, self._settings.get("gamepad_display", 0)
            smooth = self._settings.get("gamepad_smooth", True)
            mode = self._settings.get("view_mode", "auto")
            active = self._roles is not None
        gp = tv = None
        if active and answer:
            gp = next((s for s in answer.get("screens", []) if s.get("private")), None)
            tv = next((s for s in answer.get("screens", []) if s.get("id") == "tv"), None)
        # ecran choisi (demande a l'hote meme si son flux n'est pas encore pret), puis fenetre ouverte quand il l'est
        target_gp = bool(gp and gp.get("for_you")) and mode in ("auto", "gamepad")
        target_tv = bool(tv and tv.get("for_you")) and (mode == "tv" or (mode == "auto" and not target_gp))
        self._view = "gamepad" if target_gp else "tv" if target_tv else None
        want_gp = target_gp and bool(gp.get("ready"))
        want_tv = target_tv and not target_gp and bool(tv.get("ready"))
        self._view_ready = want_gp or want_tv
        # fermer d'abord celle qui n'est plus voulue
        for w, scr, want in sorted(((self._gp_window, gp, want_gp), (self._tv_window, tv, want_tv)), key=lambda t: t[2]):
            w.update(host, scr if want else None, display, smooth, self._sound_file(), self._view_prefs_file())

    def _roles_state(self):
        with self._lock:
            roles = self._roles
        if roles is None:
            return {"channel": {"level": "off", "text": "pas connecte"}, "answer": None,
                    "window": self._window_state(), "display": self._settings.get("gamepad_display", 0),
                    "view_mode": self._settings.get("view_mode", "auto"),
                    "smooth": self._settings.get("gamepad_smooth", True), "sound": not sound_state.load(self._sound_file())}
        return {"channel": roles.state(), "answer": roles.answer(), "window": self._window_state(),
                "view_mode": self._settings.get("view_mode", "auto"), "quality": dict(self._settings.get("quality") or {}),
                "display": self._settings.get("gamepad_display", 0), "smooth": self._settings.get("gamepad_smooth", True),
                "sound": not sound_state.load(self._sound_file())}

    def _test_joined(self):
        """Test lance apres Rejoindre ? (27/11/2026 : le texte ne dit plus « au Rejoindre » a un ami qui a deja rejoint)"""
        return self._phase in ("joining", "running")

    def _search_hint(self):
        if self._settings.get("auto_search", True):
            return "appuie sur un bouton de la Wiimote : la recherche automatique la prend toute seule"
        return "appuie sur un bouton de la Wiimote, puis clique sur « Chercher les Wiimotes »"

    def _test_python(self, has_bridges):
        """Python des ponts (py -3.13) et module hidapi."""
        out = []
        py = self._get_python()
        if not py["ok"]:
            return [nettest.line("error", "Python", py["error"], "installe Python 3.13 : winget install -e --id Python.Python.3.13")]
        hid = pyenv.has_hid(py["cmd"])
        out.append(nettest.line("warn" if py["warning"] else "ok", "Python", "%s (%s)" % (py["version"], " ".join(py["cmd"])),
                                "installe Python 3.13 : winget install -e --id Python.Python.3.13" if py["warning"] else ""))
        out.append(nettest.line("ok" if hid else "warn", "Module hidapi", "installe" if hid else "absent",
                                "" if hid else
                                "rien a faire : il s'installe tout seul a la prochaine recherche de Wiimote" if self._test_joined()
                                else "rien a faire : il s'installe tout seul au premier « Rejoindre »"))
        if hid:
            self._hid_ok = True
        return out

    def _test_wiimotes(self, has_bridges):
        """Dolphin Bar / Wiimotes. Pendant une session, les lignes des ponts suffisent ; sans pont : une phrase simple
        (jamais de recherche ici : elle toucherait a la Dolphin Bar pendant la partie)."""
        if has_bridges:
            return []
        if self._phase == "running":
            return [nettest.line("info", "Wiimote", "pas de Wiimote branchee pour l'instant (tu as deja rejoint)",
                                 "pour jouer avec une Wiimote : Dolphin Bar en mode 4, " + self._search_hint())]
        if self._phase != "idle":
            return [nettest.line("info", "Wiimote", "Rejoindre en cours : refais le test dans quelques secondes")]
        py = self._get_python()
        if not py["ok"] or not self._hid_ok:
            return [nettest.line("info", "Wiimote", "non verifiee (hidapi pas encore installe)")]
        try:
            r = pyenv.run(py["cmd"] + [os.path.join(self._dir, "find_wiimotes.py")], 30, track=True)
            data = json.loads((r.stdout.strip().splitlines() or ["{}"])[-1])
        except (subprocess.TimeoutExpired, OSError, ValueError):
            return [nettest.line("error", "Wiimote", "la recherche a bloque",
                                 "debranche et rebranche la Dolphin Bar, puis refais le test")]
        found = data.get("wiimotes", [])
        ok = [w for w in found if w.get("responding")]
        bar = any(w.get("interface") is not None for w in found)
        if ok:
            return [nettest.line("ok", "Wiimote", "%d Wiimote(s) prete(s)%s" % (len(ok), " (Dolphin Bar en mode 4)" if bar else
                                                                               " (Bluetooth)"))]
        if found:
            return [nettest.line("warn", "Wiimote", "%s vue(s) par Windows, mais aucune ne repond%s" % (
                len(found), " (Dolphin Bar en mode 4)" if bar else ""),
                "allume la Wiimote (appuie sur un bouton) ; si rien, appuie sur le bouton Sync de la Dolphin Bar puis "
                "sur 1+2 de la Wiimote")]
        return [nettest.line("error", "Wiimote", "aucune Dolphin Bar en mode 4 ni Wiimote vue",
                             "branche la Dolphin Bar et appuie sur son bouton Mode jusqu'a la lumiere du mode 4")]

    def _test_steam(self, has_bridges):
        """sc2dsu installe / ouvert, Steam Controller vue par sc2dsu, Steam ouvert."""
        out = []
        use = bool(self._settings.get("use_steam"))
        exe = self._sc2dsu_cmd[0] if self._sc2dsu_cmd else find_sc2dsu()
        images = running_images()
        steam_open = "steam.exe" in images
        xbox = self._xbox_n()                 # 21/12 : manettes Xbox (XInput) : jamais rouge (ligne ajoutee a la fin)
        if not exe:      # sert seulement avec une Steam Controller : jamais rouge
            out.append(nettest.line("warn" if use and not xbox else "info", "sc2dsu", "pas installe (sert seulement avec une Steam "
                                    "Controller)", "relance le setup NetWiimote et coche « sc2dsu »"))
        else:
            running = self._sc2dsu_running()
            pads = query_dsu_pads() if running else {}
            seen = sorted(n for n, st in pads.items() if st == 2)
            if not running and use and self._phase == "running":
                out.append(nettest.line("warn", "sc2dsu", "installe, mais pas ouvert alors que tu as rejoint",
                                        "clique sur Quitter, puis sur Rejoindre"))
            elif not running:
                out.append(nettest.line("ok" if use else "info", "sc2dsu", "installe, pas ouvert : le lanceur l'ouvre au "
                                        "« Rejoindre »" if use else "installe (Steam Controller non cochee)"))
            elif seen:
                out.append(nettest.line("ok", "Steam Controller", "vue par sc2dsu (manette DSU %s)" % ", ".join(map(str, seen))))
            elif pads:       # sc2dsu marche, la manette est eteinte ou absente : orange seulement pendant la partie
                out.append(nettest.line("warn" if use and self._phase == "running" else "info", "Steam Controller",
                                        "sc2dsu ouvert, mais la Steam Controller est eteinte ou pas branchee",
                                        "si tu veux jouer avec : allume-la (ou branche son dongle)%s" % (
                                            " ; si elle ne vient pas, ferme Steam" if steam_open else "")))
            else:
                out.append(nettest.line("warn", "sc2dsu", "ouvert mais ne repond pas",
                                        "ferme sc2dsu, puis clique sur Quitter et sur Rejoindre" if self._test_joined()
                                        else "ferme sc2dsu, puis clique sur Rejoindre"))
        out.append(nettest.line("ok" if xbox else "info", "Manette Xbox",
                                ("%d branchee(s) : elle sert pour le GamePad si tu n'as pas de Steam Controller" % xbox)
                                if xbox else "aucune manette Xbox branchee (sert seulement si tu en as une)"))
        out.append(nettest.line("info", "Steam", "ouvert" if steam_open else "ferme"))
        return out

    def test_connection(self, host, code, decode=None):
        """Bouton « Tester ma connexion et mon PC » (fil a part ; resultat dans get_state()["nettest"])."""
        h = clean_host(host)
        if h is None and str(host or "").strip():
            return self._reply({"ok": False, "message": "adresse de l'hote invalide : tape par exemple 192.168.1.20"})
        # pas d'adresse : test quand meme (PC, Wiimotes, Steam Controller), sans la partie reseau (nettest.run)
        code = "".join(ch for ch in str(code or "") if ch.isdigit())
        with self._lock:
            invite = self._invite if self._phase in ("joining", "running") else None
        if invite:
            code = invite          # entre par invitation Discord : le jeton (lie a ce PC), pas un ancien code tape
        with self._lock:
            if self._nettest["busy"]:
                return self._reply({"ok": True, "message": "test deja en cours"})
            self._nettest = {"busy": True, "progress": "demarrage du test...", "result": None}

        def progress(t):
            with self._lock:
                self._nettest["progress"] = t

        def work():
            try:
                def bridges():                             # relu a la fin du test (etat a jour, pas celui du debut)
                    return self.get_state()["bridges"] if self._phase == "running" else []
                res = nettest.run(h, code, self._updater.local(), bridges, progress, decode=decode,
                                  extra=[("Python et modules...", self._test_python),
                                         ("Dolphin Bar et Wiimotes...", self._test_wiimotes),
                                         ("sc2dsu et Steam Controller...", self._test_steam)])
            except Exception as e:                       # jamais de bouton bloque
                res = {"lines": [nettest.line("error", "Test", "erreur inattendue : %s" % e)], "report": "erreur : %s\n" % e,
                       "time": time.strftime("%H:%M:%S")}
            res["base_report"] = res["report"]
            res["report"] = res["report"] + self._bridge_journals() + self.previous_crashes()
            nettest.mask_result(res)                     # nom du compte Windows masque (affichage et copie)
            with self._lock:
                self._nettest = {"busy": False, "progress": None, "result": res}
        threading.Thread(target=work, name="nettest", daemon=True).start()
        return self._reply({"ok": True, "message": "test de la connexion et du PC en cours (environ 20 s)..."})

    def repair_dolphinbar(self):
        """Bouton « Reparer la Dolphin Bar » : ponts de la barre arretes, barre redemarree (UAC), ponts relances."""
        with self._lock:
            if self._repair["busy"]:
                return self._reply({"ok": True, "message": "reparation deja en cours"})
            self._repair = {"busy": True, "level": "wait", "text": "reparation de la Dolphin Bar : clique « Oui » si Windows "
                            "le demande...", "time": time.strftime("%H:%M:%S")}
            self._repairing = True
        threading.Thread(target=self._repair_worker, name="DolphinBarRepair", daemon=True).start()
        return self._reply({"ok": True, "message": "reparation de la Dolphin Bar en cours (clique « Oui » si Windows le demande)"})

    def _write_held(self):
        """Interfaces tenues par un pont vert : un pont qui a perdu sa Wiimote ne les ecoute pas (pas de vol de Wiimote)."""
        with self._lock:
            pairs = list(self._bridges)
        held = sorted(w.interface for p, w in pairs if w.interface is not None and w.status(p).get("kind") == "ok")
        if held == getattr(self, "_held_written", None):
            return
        try:
            os.makedirs(self._config_dir, exist_ok=True)
            tmp = os.path.join(self._config_dir, HELD_FILE + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(held, f)
            os.replace(tmp, os.path.join(self._config_dir, HELD_FILE))
            self._held_written = held
        except OSError:
            pass

    def set_auto_search(self, on):
        """Interrupteur de test : recherche automatique des Wiimotes (le pont, lui, ecoute toujours sa Wiimote perdue)."""
        with self._lock:
            self._settings["auto_search"] = bool(on)
            data = dict(self._settings)
        settings.save("ami.json", data, self._config_dir)
        return self._reply({"ok": True, "message": "recherche automatique des Wiimotes : " + (
            "activee" if on else "DESACTIVEE (test : seul le pont cherche sa Wiimote perdue, en ecoutant sans rien envoyer)")})

    def _bar_event(self, text):
        with self._lock:
            watches = [w for _, w in self._bridges]
        for w in watches:
            w._event(text)

    def _repair_worker(self):
        res = {"ok": False, "text": "erreur inattendue : debranche la Dolphin Bar et rebranche-la", "detail": ""}
        try:
            t0 = time.monotonic()
            while time.monotonic() - t0 < 35:                 # recherche en cours : on attend qu'elle lache la barre
                with self._lock:
                    if not self._search["busy"]:
                        break
                time.sleep(0.2)
            with self._lock:
                held = [(i, p, w) for i, (p, w) in enumerate(self._bridges) if w.interface is not None]
            for _, p, _ in held:                              # ponts de la barre arretes : plus rien ne la tient
                p.stop()
            self._bar_event("Reparer la Dolphin Bar : %d pont(s) arrete(s), redemarrage de la barre..." % len(held))
            res = dolphinbar.run_repair(self._config_dir)
            self._bar_event("Reparer la Dolphin Bar : %s (%s)" % ("reussi" if res["ok"] else "ECHEC", res["detail"]))
            time.sleep(2.0)                                   # la barre se re-declare dans Windows
            with self._lock:
                launch = self._bridge_launch if self._phase == "running" else None
            for i, _, w in held:                              # relance au meme numero ; toujours « perdue » jusqu'a sa reponse
                if launch is None:
                    break
                try:
                    proc = Proc(self._bridge_args(launch[0], launch[1], w.slot, w.interface), self._dir, w.on_line,
                                journal=self._journal("pont_%d" % w.slot))
                except OSError:
                    continue
                with self._lock:
                    if i < len(self._bridges) and self._bridges[i][1] is w and self._phase == "running":
                        self._bridges[i] = (proc, w)
                        w.opened_at, w.lost_at, w.dead_since = None, time.monotonic(), None
                        proc = None
                if proc is not None:
                    proc.stop()
        except Exception as e:
            res = {"ok": False, "text": "Reparation impossible (%s) : debranche la Dolphin Bar et rebranche-la." % e, "detail": str(e)}
        finally:
            with self._lock:
                self._repair = {"busy": False, "level": "ok" if res["ok"] else "error", "text": res["text"],
                                "time": time.strftime("%H:%M:%S")}
                self._repairing = False

    def _bridge_journals(self):
        """Evenements de chaque pont (heure, Wiimote perdue / de retour, ecritures ratees...) pour le rapport."""
        with self._lock:
            bridges = [w for _, w in self._bridges]
        out = []
        for w in bridges:
            j = w.journal()
            out.append("")
            out.append("Journal du pont %d (interface HID %s) :" % (w.slot, "?" if w.interface is None else w.interface))
            out.extend("  " + l for l in (j or ["(rien a signaler)"]))
        return "\n".join(out) + ("\n" if out else "")

    def copy_report(self):
        with self._lock:
            res = self._nettest.get("result")
        if not res:
            return self._reply({"ok": False, "message": "lance d'abord le test"})
        text = nettest.mask_user(res.get("base_report", res["report"]) + self._bridge_journals()
                                 + self.previous_crashes())     # etape 15 bis : plantage d'un pont
        text = nettest.mask_text(text, self._config_dir)   # cases IP / MAC / pseudo : meme texte que celui affiche
        ok = nettest.copy_to_clipboard(text)
        return self._reply({"ok": ok, "message": "rapport copie : colle-le (Ctrl+V) dans Discord pour l'hote" if ok else
                            "copie impossible : selectionne le texte du rapport et fais Ctrl+C"})

    def update_anyway(self):
        """« Mettre a jour quand meme » : apres l'avertissement de signature (fausse ou plus ancienne)."""
        return self.update_now(force=True)

    def update_now(self, force=False):
        """Bouton « Mettre a jour » : toujours utilisable (meme si l'hote refuse ce lanceur). Pendant une session, le
        Quitter propre (ponts, recherche, agent DSU, fenetres) est fait juste avant le remplacement des fichiers."""
        with self._lock:
            roles, host, code = self._roles, self._roles_host, self._session_code()
        info = roles.update_info()[0] if roles is not None else None
        if not info:
            return self._reply({"ok": False, "message": "version de l'hote inconnue : clique d'abord sur Rejoindre"})

        def stop():
            if self._phase in ("joining", "running"):
                self.leave()
            end = time.monotonic() + 20
            while self._phase != "idle" and time.monotonic() < end:
                time.sleep(0.2)

        def exit_app():
            if self.exit_app:
                self.exit_app()
            else:
                os._exit(0)
        return self._reply(self._updater.start(host, code, info, stop, exit_app, force=force))

    def set_code(self, code):
        """Nouveau code tape pendant la session (l'hote a fait "Nouveau code") : envoye a l'hote a la seconde
        suivante ; manette DSU et Wiimote repartent seules des qu'il est accepte (ni Quitter ni nouvelle recherche)."""
        code = "".join(c for c in str(code or "") if c.isdigit())
        if len(code) != 6:
            return self._reply({"ok": False, "message": "code de session : tape les 6 chiffres donnes par l'hote"})
        with self._lock:
            self._settings["code"] = code
            self._invite = None                          # le code tape remplace l'invitation Discord
            data = dict(self._settings)
        settings.save("ami.json", data, self._config_dir)
        return self._reply({"ok": True, "message": "nouveau code envoye a l'hote : ta manette repart des qu'il l'accepte"})

    def save_settings(self, host=None, pseudo=None, first_slot=None, use_steam=None, code=None):
        with self._lock:
            if code is not None:
                self._settings["code"] = "".join(c for c in str(code) if c.isdigit())[:6]
            if host is not None:
                self._settings["host"] = str(host).strip()
            if pseudo is not None:
                self._settings["pseudo"] = " ".join(str(pseudo).split())[:24]
            if first_slot is not None:
                try:
                    self._settings["first_slot"] = max(0, min(3, int(first_slot)))
                except (TypeError, ValueError):
                    pass
            if use_steam is not None:
                self._settings["use_steam"] = bool(use_steam)
            data = dict(self._settings)
        ok = settings.save("ami.json", data, self._config_dir)
        return {"ok": ok, "message": "reglages enregistres" if ok else "reglages non enregistres"}

    def _search_flags(self, bridges, now=None):
        """(sous self._lock) 14/12 : btn_busy = bouton grise (seulement sa propre recherche, au plus CLICK_BUSY s ; jamais
        par la recherche automatique) ; warn = message orange si la session n'a aucune Wiimote connectee depuis
        NO_WIIMOTE_WARN s."""
        now = time.monotonic() if now is None else now
        btn_busy = bool(self._search["busy"]) and not self._search_auto and not self._click_pending \
            and now - self._search_click_t < CLICK_BUSY
        if self._phase in ("joining", "running") and not any(w.opened_at is not None for _, w in bridges):
            if self._nowii_t is None:
                self._nowii_t = now
        else:
            self._nowii_t = None
        warn = NO_WIIMOTE_TEXT if self._nowii_t is not None and now - self._nowii_t >= NO_WIIMOTE_WARN else ""
        return {"btn_busy": btn_busy, "warn": warn}

    def search_wiimotes(self):
        """Bouton « Chercher les Wiimotes » : marche A TOUT MOMENT (14/12). Ecoute automatique en cours (ou recherche du
        bouton bloquee plus de CLICK_BUSY s) : elle est interrompue et le test actif part tout de suite."""
        with self._lock:
            if self._search["busy"]:
                if not self._search_auto and not self._click_pending and \
                        time.monotonic() - self._search_click_t < CLICK_BUSY:
                    return {"ok": True, "message": "recherche deja en cours"}
                self._click_pending = True
                self._search["message"] = "recherche des Wiimotes..."
                pids = procs.tracked()
                self._search_killed = self._search_killed or bool(pids)
            else:
                self._search.update(busy=True, message="recherche des Wiimotes...")
                self._search_click_t = time.monotonic()
                pids = None
        if pids is None:
            threading.Thread(target=self._search_worker, daemon=True).start()
        elif pids:                                    # SEULEMENT la recherche en cours (pas celle que le clic va lancer)
            threading.Thread(target=lambda: [procs.kill_tree(pid) for pid in pids], daemon=True).start()
        return {"ok": True, "message": "recherche des Wiimotes..."}

    def _auto_search_loop(self):
        """Pendant la session : recherche toute seule (3 s tant qu'aucune Wiimote n'est connectee, 10 s ensuite) ;
        chaque Wiimote trouvee recoit son pont (_add_found_bridges). S'arrete au Quitter."""
        started = time.monotonic()
        while self._running and not self._cancel.is_set():
            with self._lock:
                phase = self._phase
                busy = self._search["busy"]
                bridges = [w for _, w in self._bridges]
            if phase not in ("joining", "running"):
                return
            if phase == "joining":                   # demarrage en cours : on regarde de nouveau dans 0,5 s
                if self._cancel.wait(0.5):
                    return
                continue
            connected = any(w.opened_at is not None for w in bridges)
            with self._lock:
                pairs = list(self._bridges)
            kinds = [w.status(p).get("kind") for p, w in pairs]
            # un pont vert : on ne touche plus du tout a la Dolphin Bar (ni ouverture HID ni commande) ; la recherche
            # ne reprend que s'il n'y a aucun pont, ou si un pont a perdu sa Wiimote et qu'aucun autre n'est vert
            lost = "lost" in kinds
            if not self._settings.get("auto_search", True) or (kinds and lost):
                # interrupteur de test decoche, ou un pont a perdu sa Wiimote : AUCUNE recherche (elle ecrirait vers les
                # emplacements vides de la barre) ; le pont perdu ecoute en lecture seule et la reprend tout seul
                if self._cancel.wait(1.0):
                    return
                continue
            if self._repairing:                      # reparation de la Dolphin Bar en cours : on n'y touche pas
                if self._cancel.wait(1.0):
                    return
                continue
            now_ = time.monotonic()
            lost_ages = [now_ - w.lost_at for _, w in pairs if w.opened_at is None and w.lost_at is not None]
            long_lost = bool(lost_ages) and min(lost_ages) > LOST_SLOW
            # (un pont perdu : recherche toutes les 3 s, meme si un autre pont est vert ; --skip : les interfaces tenues
            # par un pont ne sont jamais ouvertes par la recherche)
            quiet = bool(kinds) and not lost
            searched = False
            if not busy and not quiet and not any(w.interface is None for w in bridges):
                with self._lock:
                    self._search.update(busy=True)   # pas de message "recherche..." qui clignote
                self._search_worker(auto=True)
                searched = True
            slow = long_lost or (not (kinds and lost) and (connected or time.monotonic() - started > AUTO_SEARCH_PATIENCE))
            # la recherche ecoute elle-meme 10 s sans rien ecrire : courte pause ensuite (rien ne charge la barre)
            if self._cancel.wait(AUTO_LISTEN_GAP if searched else (AUTO_SEARCH_SLOW if slow else AUTO_SEARCH_FAST)):
                return

    def join(self, host, pseudo="", first_slot=2, use_steam=True, wiimotes=(), code="", refused=None):
        with self._lock:
            if self._phase != "idle":
                return self._reply({"ok": False, "message": "deja connecte (ou arret en cours) : clique d'abord sur Quitter"})
        h = clean_host(host)
        if h is None:
            return self._reply({"ok": False, "message": "adresse de l'hote invalide : tape par exemple 192.168.1.20"})
        try:
            first = int(first_slot)
        except (TypeError, ValueError):
            return self._reply({"ok": False, "message": "premier numero de pont invalide (0 a 3)"})
        wiimotes = list(wiimotes or [])
        # sans Steam Controller ni Wiimote cochee : permis, la recherche automatique trouvera la Wiimote
        if wiimotes and not 0 <= first <= 3:
            return self._reply({"ok": False, "message": "premier numero de pont invalide (0 a 3)"})
        if wiimotes and first + len(wiimotes) - 1 > 3:
            return self._reply({"ok": False, "message": "trop de Wiimotes pour ce premier numero : %d Wiimote(s) a partir de %d "
                                "depasse 3 (numeros de pont 0 a 3)" % (len(wiimotes), first)})
        if sum(1 for w in wiimotes if w is None) > 1:
            return self._reply({"ok": False, "message": "plusieurs Wiimotes sans numero d'interface (appairees en Bluetooth) : "
                                "le pont ne sait pas encore les distinguer, coches-en une seule"})
        invite = str(code or "").strip() if discord_invite.is_token(str(code or "")) else None   # beta : jeton Discord
        code = "".join(c for c in str(code or "") if c.isdigit())
        if invite is None and len(code) != 6:
            return self._reply({"ok": False, "message": "code de session : tape les 6 chiffres donnes par l'hote"})
        # jeton d'invitation : garde en memoire seulement (le code enregistre reste l'ancien)
        self.save_settings(host=h, pseudo=pseudo, first_slot=first, use_steam=use_steam, code=None if invite else code)
        with self._lock:
            self._invite = invite
            self._removed = None                       # nouveau Rejoindre : l'ancien message « retire » s'efface
            self._released, self._released_ifaces, self._release_next = {}, set(), []   # « libere par l'hote » oublie
            self._phase = "joining"
            self._progress = "demarrage..."
            self._cancel.clear()
            self._bridge_errors = []
            self._steam = {"enabled": bool(use_steam), "sc2dsu_state": None, "sc2dsu_error": None, "agent_error": None}
            if self._roles is not None:
                self._roles.close()
            self._roles_host = h
            self._roles = RolesClient(h, self._roles_info, self._on_roles_answer)
            if self.profile_sync is not None:
                self.profile_sync.close()
            self.profile_sync = None
            if self.profile_store is not None:          # beta : profil envoye une fois au Rejoindre, puis a chaque changement
                self.profile_sync = ProfileSync(self.profile_store, h, ROLES_PORT,
                                                lambda: (self._settings.get("pseudo", ""), self._session_code()),
                                                self._beta_on)
            # Wiimotes refusees avant Rejoindre : la recherche auto les laisse. Page a jour (refused donne) : SEULES
            # celles que l'ami a decochees lui-meme ; une Wiimote endormie a la recherche puis reveillee n'est plus
            # ecartee (14/12/2026 : Wiimote de Luigi jamais envoyee pendant 8 min). Ancienne page : comme avant.
            if refused is not None:
                self._excluded = {i for i in refused if i is None or isinstance(i, int)}
            else:
                self._excluded = {w["interface"] for w in self._search["wiimotes"]
                                  if w.get("responding") and w["interface"] not in wiimotes}
            self._excluded_found = []
            self._slot_info = None
            excluded = list(self._excluded)
        journaux.trace("ami : Rejoindre : Wiimotes envoyees %s, refusees %s, premier numero de pont %d%s" % (
            _ifaces(wiimotes), _ifaces(excluded), first, " (beta : pont propose par l'hote)" if self._beta_on() else ""))
        threading.Thread(target=self._join_worker, args=(h, first, bool(use_steam), wiimotes), daemon=True).start()
        threading.Thread(target=self._auto_search_loop, name="WiimoteAutoSearch", daemon=True).start()
        return self._reply({"ok": True, "message": "connexion en cours..."})

    # ---- beta : « Liberer » une Wiimote (bouton de l'hote) / « Relancer ma Wiimote » ----
    def _release_by_host(self, slots, players=None):
        """L'hote demande d'arreter ces ponts : chaque pont est arrete et retire (plus annonce a l'hote, plus relance par
        _restart_dead_bridges) ; sa Wiimote est laissee par la recherche auto, et la prochaine Wiimote trouvee pendant
        RELEASE_NEXT_FOR s aussi (la Dolphin Bar peut changer de numero). Jusqu'a « Relancer ma Wiimote »."""
        places = {}
        for p in players or []:                      # « Wiimote reseau (pont N) » -> place -> « Wiimote place-1 »
            m = re.search(r"\(pont (\d)\)", str(p.get("device", "")))
            if m and isinstance(p.get("place"), int) and p.get("you"):
                places[int(m.group(1))] = p["place"]
        stop = []
        with self._lock:
            if self._phase not in ("joining", "running"):
                return
            for slot in slots:
                for i, (proc, w) in enumerate(self._bridges):
                    if w.slot == slot:
                        del self._bridges[i]
                        label = ("Wiimote %d" % (places[slot] - 1)) if places.get(slot, 0) >= 2 else "pont %d" % slot
                        self._released[slot] = {"slot": slot, "interface": w.interface, "label": label,
                                                "time": time.strftime("%H:%M:%S")}
                        self._released_ifaces.add(w.interface)
                        self._release_next.append(time.monotonic() + RELEASE_NEXT_FOR)
                        stop.append((proc, w))
                        break
        for proc, w in stop:
            try:
                w._event("pont %d libere par l'hote (bouton « Liberer ») : arrete" % w.slot)
            except Exception:
                pass
            threading.Thread(target=proc.stop, daemon=True).start()

    def _move_by_host(self, order):
        """21/12 : l'hote deplace mes Wiimotes : {"id": texte, "pairs": [[pont actuel, nouveau pont], ...]}. Chaque pont
        change de numero SANS etre relance (fichier --slot-file : la Wiimote reste ouverte). Applique une seule fois par
        id. Refuse en entier (rien ne change) si un pont n'est pas a moi, si deux ponts finiraient sur le meme numero, ou
        si un pont n'a pas de --slot-file (pont lance autrement). Cemu n'est jamais touche : chaque place garde son
        profil « NetWiimote pont N » ; Cemu laisse une place a son ancien pont 3 s, puis au nouveau (jamais deux)."""
        mid = str(order.get("id", ""))[:40]
        try:
            pairs = [(int(a), int(b)) for a, b in order.get("pairs") or []]
        except (TypeError, ValueError):
            pairs = []
        writes, why = [], None
        with self._lock:
            if self._phase not in ("joining", "running") or not mid or mid in self._moves_done:
                return False
            self._moves_done = (self._moves_done + [mid])[-20:]
            mine = {w.slot: w for _, w in self._bridges}
            src, dst = [a for a, _ in pairs], [b for _, b in pairs]
            if not pairs or len(pairs) > 4:
                why = "ordre vide"
            elif any(a not in mine for a in src) or any(not 0 <= b <= 3 for b in dst):
                why = "pont inconnu"
            elif len(set(src)) != len(src) or len(set(dst)) != len(dst):
                why = "numero en double"
            elif len(({s for s in mine if s not in src}) | set(dst)) != len(mine):
                why = "le nouveau numero est deja pris par une autre de mes Wiimotes"
            elif any(not getattr(mine[a], "slot_file", None) for a in src):
                why = "pont lance sans --slot-file"
            else:
                for a, b in pairs:
                    w = mine[a]
                    w.slot = b                       # annonce a l'hote au prochain echange (1 s)
                    writes.append((w.slot_file, a, b))
        if why:
            with self._lock:
                self._move_ack = {"move_no": mid}
            journaux.trace("ami : deplacement demande par l'hote refuse (%s) : rien n'a change" % why)
            return False
        for path, a, b in writes:
            write_slot_file(path, b)
            journaux.trace("ami : pont %d -> pont %d (deplace par l'hote, Wiimote gardee)" % (a, b))
        with self._lock:
            self._move_ack = {"moved": mid}             # annonce avec les nouveaux numeros (meme echange)
        return True

    def _skip_released(self, new):
        """Recherche auto : enleve les Wiimotes liberees par l'hote, puis (jeton de 30 s) la prochaine Wiimote nouvelle."""
        now = time.monotonic()
        with self._lock:
            new = [i for i in new if i not in self._released_ifaces]
            self._release_next = [t for t in self._release_next if t > now]
            while new and self._release_next:
                self._release_next.pop(0)
                self._released_ifaces.add(new.pop(0))  # sans doute la meme Wiimote, sous un autre numero de barre
        return new

    def relaunch_wiimote(self, slot):
        """« Relancer ma Wiimote » : la Wiimote liberee repart, a la premiere place libre (proposee par l'hote)."""
        try:
            slot = int(slot)
        except (TypeError, ValueError):
            return self._reply({"ok": False, "message": "numero de pont invalide"})
        with self._lock:
            r = self._released.pop(slot, None)
            if r is None:
                return self._reply({"ok": False, "message": "cette Wiimote n'a pas ete liberee par l'hote"})
            if self._phase != "running":
                self._released[slot] = r
                return self._reply({"ok": False, "message": "pas connecte a l'hote : clique d'abord sur Rejoindre"})
            # cette Wiimote peut revenir (meme sous un autre numero) ; les autres Wiimotes liberees restent laissees
            self._released_ifaces = {x["interface"] for x in self._released.values()}
            self._release_next = []
        found = [{"interface": r["interface"], "responding": True}]
        threading.Thread(target=self._add_found_bridges, args=(found,), daemon=True).start()
        return self._reply({"ok": True, "message": "%s : relance en cours (premiere place libre)" % r["label"]})

    def _removed_by_host(self, kind):
        """Beta : l'hote m'a expulse / banni. Ponts Wiimote, manette DSU et fenetres arretes (comme Quitter), plus de
        demandes a l'hote (pas de reconnexion automatique) ; le message reste affiche jusqu'au prochain Rejoindre."""
        with self._lock:
            if self._phase not in ("joining", "running"):
                return
            self._removed = {"kind": kind, "time": time.strftime("%H:%M:%S")}
            self._phase = "stopping"
            self._progress = "retire par l'hote : arret en cours..."
        self._cancel.set()
        threading.Thread(target=self._stop_all, daemon=True).start()

    def include_wiimote(self, iface):
        """Bouton « Envoyer cette Wiimote » : Wiimote decochee avant Rejoindre, prete pendant la session -> elle n'est
        plus ecartee ; une recherche est lancee et elle recoit un pont comme les autres."""
        try:
            iface = None if iface is None else int(iface)
        except (TypeError, ValueError):
            return self._reply({"ok": False, "message": "Wiimote inconnue"})
        with self._lock:
            if iface not in self._excluded:
                return self._reply({"ok": True, "message": "cette Wiimote n'etait pas ecartee"})
            self._excluded.discard(iface)
            self._excluded_found = [i for i in self._excluded_found if i != iface]
            joined = self._phase in ("joining", "running")
        journaux.trace("ami : %s : reprise par l'ami (plus ecartee)" % _iface_name(iface))
        if joined:
            self.search_wiimotes()
        return self._reply({"ok": True, "message": "Wiimote reprise : elle part dans quelques secondes"})

    def leave(self):
        with self._lock:
            if self._phase in ("idle", "stopping"):
                return self._reply({"ok": True, "message": "deja arrete"})
            self._phase = "stopping"
            self._progress = "arret en cours..."
        self._cancel.set()
        threading.Thread(target=self._stop_all, daemon=True).start()
        return self._reply({"ok": True, "message": "arret en cours..."})

    def close(self):
        self._running = False
        self._cancel.set()
        if self._discord is not None:
            self._discord.close()
        self._stop_all()

    # ---- beta : « Accepter les invitations Discord » ----
    def _session_code(self):
        """Ce qui part dans le champ « code » vers l'hote : le jeton d'invitation Discord s'il y en a un, sinon le code."""
        with self._lock:
            return self._invite or self._settings.get("code", "")

    def set_discord_on(self, on):
        """Case cochee : protocole discord-<ID>:// (HKCU) vers CE lanceur + ecoute des invitations ; decochee : cle
        supprimee, plus de connexion au tube de Discord."""
        if not self._beta_on():
            return self._reply({"ok": False, "message": "Invitations Discord : mode bêta seulement"})
        on = bool(on)
        with self._lock:
            self._settings["discord_on"] = on
            data = dict(self._settings)
            if not on:
                self._discord_pending = None
            self._discord_msg = None
        settings.save("ami.json", data, self._config_dir)
        r = discord_invite.protocol_set(on, reg=self._discord_reg, launcher_dir=self._dir)
        self._discord_checked = on
        self._discord_sync()
        return self._reply(r)

    def _discord_sync(self):
        try:
            want = self._running and bool(self._settings.get("discord_on")) and self._beta_on()
            if not want:
                if self._discord is not None:
                    self._discord.update(False)
                return
            if not self._discord_checked:            # au lancement : la cle doit ouvrir CE lanceur (dossier deplace ?)
                self._discord_checked = True
                st = discord_invite.protocol_state(self._discord_reg, self._dir)
                if not st["on"] or st["stale"]:
                    discord_invite.protocol_set(True, reg=self._discord_reg, launcher_dir=self._dir)
            if self._discord is None:
                self._discord = discord_rpc.DiscordRpc(on_join=self._on_discord_join, opener=self._discord_opener)
            self._discord.update(True, None, join=True)
        except Exception:
            pass

    def _on_discord_join(self, secret):
        """Evenement ACTIVITY_JOIN (fil de Discord) : rien n'est fait sans le Oui de l'ami. Secret jamais journalise."""
        parsed = discord_invite.parse_secret(secret)
        with self._lock:
            if parsed is None:
                self._discord_pending, self._discord_msg = None, DISCORD_BAD
            else:
                self._discord_pending = {"host": parsed[0], "port": parsed[1], "token": parsed[2]}
                self._discord_msg = None

    def discord_state(self, refused=False):
        self._discord_sync()
        st = self._discord.state() if self._discord is not None else {"connected": False, "ready": False}
        with self._lock:
            pend = self._discord_pending
            msg = self._discord_msg
            if refused and self._invite:
                msg = DISCORD_REFUSED
            return {"on": bool(self._settings.get("discord_on")), "connected": st["connected"], "ready": st["ready"],
                    "pending": {"host": pend["host"]} if pend else None, "message": msg}

    def discord_answer(self, yes):
        """Reponse a « Rejoindre la partie de <hote> ? ». Oui : {"ok", "host", "code"} (la page remplit les champs et
        clique sur Rejoindre). Le jeton va seulement a la page, jamais dans un message."""
        with self._lock:
            pend, self._discord_pending = self._discord_pending, None
            if pend is not None and not yes:
                self._discord_msg = "Invitation Discord refusée."
        if pend is None:
            return {"ok": False, "message": "aucune invitation Discord en attente"}
        if not yes:
            return {"ok": True, "message": "Invitation Discord refusée."}
        if self._phase != "idle":
            with self._lock:
                self._discord_msg = "Invitation Discord : quitte d'abord la partie en cours, puis demande une nouvelle invitation."
            return {"ok": False, "message": self._discord_msg}
        return {"ok": True, "host": pend["host"], "code": pend["token"], "message": "connexion à %s..." % pend["host"]}

    # ---- interne ----
    def _reply(self, r):
        with self._lock:
            self._last_reply = dict(r, time=time.strftime("%H:%M:%S"))
        return r

    def _get_python(self):
        if self._python_forced:
            py = {"ok": True, "cmd": list(self._python_forced), "version": "?", "warning": None, "error": None}
        else:
            py = pyenv.find_python()
        with self._lock:
            self._python = py
        return py

    def _search_worker(self, auto=False):
        with self._lock:
            self._search_auto = auto
        msg, found = "", []
        try:
            py = self._get_python()
            if not py["ok"]:
                msg = py["error"]
                return
            if not self._python_forced and not self._hid_ok:
                hid = pyenv.ensure_hid(py["cmd"])
                if not hid["ok"]:
                    msg = hid["message"]
                    return
                self._hid_ok = True
            with self._lock:
                held = sorted(w.interface for _, w in self._bridges if w.interface is not None)
            extra = ["--skip", ",".join(str(i) for i in held)] if held else []
            if auto:                                 # recherche automatique : ecoute seule (le bouton garde le test actif)
                extra += ["--listen", "%g" % AUTO_LISTEN]
            try:
                r = pyenv.run(py["cmd"] + [os.path.join(self._dir, "find_wiimotes.py")] + extra, 30, track=True)
            except subprocess.TimeoutExpired:
                msg = "la recherche a bloque plus de 30 s : arretee (debranche et rebranche la Dolphin Bar)"
                return
            data = json.loads((r.stdout.strip().splitlines() or ["{}"])[-1])
            if data.get("error") == "hid":
                msg = "module hidapi manquant"
                return
            found = data.get("wiimotes", [])
            ok = [w for w in found if w["responding"]]
            if not found:
                msg = "aucune Wiimote detectee : appaire-la dans Bluetooth (bouton rouge SYNC), ou branche la Dolphin Bar, puis recommence"
            elif not ok:
                msg = "%d emplacement(s) trouve(s), mais aucune Wiimote ne repond : allume-la (appuie sur un bouton) et recommence" % len(found)
            else:
                msg = "%d Wiimote(s) prete(s)" % len(ok)
        except Exception as e:                     # sortie illisible, delai depasse...
            msg = "recherche impossible : %s" % e
        finally:
            with self._lock:
                click = self._click_pending          # clic pendant cette recherche : la recherche du bouton suit
                killed, self._search_killed = self._search_killed and click, False
                self._click_pending = False
                self._search_auto = False
                if click:
                    self._search_click_t = time.monotonic()
                if killed:                           # ecoute interrompue par le clic : son resultat (vide) ne compte pas
                    self._search.update(busy=True, message="recherche des Wiimotes...")
                else:
                    self._search.update(busy=click, done=True, message="recherche des Wiimotes..." if click else msg,
                                        wiimotes=found)
            if not killed:                           # ecoute interrompue par le clic : ni journal ni pont (resultat vide)
                self._trace_search(found, auto, msg)
                try:
                    self._add_found_bridges(found)      # session deja commencee : la Wiimote part tout de suite
                    if found or msg.startswith("aucune Wiimote"):
                        self._joined_search_message()   # sinon (Python, hidapi, recherche impossible) : le vrai message reste
                except Exception as e:
                    with self._lock:
                        self._search["message"] = "%s (pont non lance : %s)" % (msg, e)
            if click:                                # meme apres une sortie anticipee (sinon le bouton resterait grise)
                threading.Thread(target=self._search_worker, daemon=True).start()   # le clic : test actif

    def _trace_search(self, found, auto, msg):
        """Journal ami (beta) : une ligne par recherche, seulement quand le resultat change (pas toutes les 3 s)."""
        try:
            parts = []
            for w in found:
                i = w.get("interface")
                st = "tenue par un pont" if w.get("busy") else ("prete" if w.get("responding") else "ne repond pas")
                if i in self._excluded:
                    st += ", refusee (decochee avant Rejoindre)"
                parts.append("%s %s" % (_iface_name(i), st))
            line = "ami : recherche (%s) : %s" % ("auto" if auto else "bouton", "; ".join(parts) if parts else (msg or "rien vu"))
            if line != self._search_traced:
                self._search_traced = line
                journaux.trace(line)
        except Exception:
            pass

    def _note_fallback(self, slots):
        """Beta : l'hote n'a rien propose en SLOT_WAIT s -> ponts lances au premier numero (ancienne methode) :
        message orange sur la page et ligne de journal. Rien si aucune demande n'a ete faite (beta decochee)."""
        if not slots:
            return
        with self._lock:
            info = self._slot_info
            if info is None or info.get("offer") is not None:
                return
            info["fallback"] = sorted(set((info.get("fallback") or []) + list(slots)))
        journaux.trace("ami : sans proposition de l'hote : pont %s (premier numero de pont)" % ", ".join(str(s) for s in slots))

    def _joined_search_message(self):
        """Pendant la session : message vert et clair au lieu de "aucune Wiimote ne repond" (celle qui joue est tenue
        par son pont, ce n'est pas une panne)."""
        with self._lock:
            if self._phase not in ("joining", "running"):
                return
            slots = sorted(w.slot for _, w in self._bridges)
            if slots:
                msg = ("Ta Wiimote est deja connectee (pont %d)" % slots[0]) if len(slots) == 1 else \
                      "Tes Wiimotes sont deja connectees (ponts %s)" % ", ".join(str(s) for s in slots)
            else:
                msg = "Cherche ta Wiimote... appuie sur un bouton pour la reveiller"
            self._search["message"] = msg

    def _bridge_args(self, cmd, host, slot, iface, slot_file=None):
        args = cmd + ["-u", os.path.join(self._dir, "wiimote_bridge.py"), "--host", "%s:%d" % (host, BRIDGE_PORT),
                      "--slot", str(slot), "--verbose", "--held-file", os.path.join(self._config_dir, HELD_FILE),
                      "--led-file", beta_profile.write_led_file(self._config_dir),   # beta : voyant de la place
                      # 14/12 : arret propre (Wiimote remise au repos) ; fichier dans %TEMP%, efface apres l'arret
                      "--stop-file", os.path.join(tempfile.gettempdir(), "netwiimote_pont_arret_%d_%s.flag" % (
                          slot, os.urandom(4).hex()))]
        if iface is not None:
            args += ["--interface", str(iface)]
        if slot_file and write_slot_file(slot_file, slot):   # 21/12 : l'hote peut deplacer la Wiimote (numero de pont)
            args += ["--slot-file", slot_file]
        return args

    def _host_slots(self, n):
        """Beta (hote ET ami) : n numeros de pont proposes par l'hote (premiere place libre ; son ancien pont s'il revient
        dans les 20 s). Renvoie la liste (vide ou plus courte = partie pleine), ou None : pas de beta, ou pas de
        proposition en SLOT_WAIT s (hote sans beta, ancien lanceur hote) -> ancienne methode. Ne change aucun pont en marche."""
        if n <= 0 or not self._beta_on() or self._roles is None:
            return None
        self._slot_offer = None
        self._slot_event.clear()
        self._slot_need = n
        try:
            end = time.monotonic() + SLOT_WAIT
            while not self._slot_event.is_set() and time.monotonic() < end and not self._cancel.is_set():
                self._slot_event.wait(0.2)
            offer = self._slot_offer if self._slot_event.is_set() else None
        finally:
            self._slot_need = 0
        now = time.strftime("%H:%M:%S")
        if offer is None:
            if not self._cancel.is_set():
                with self._lock:
                    self._slot_info = {"need": n, "offer": None, "fallback": [], "time": now}
                journaux.trace("ami : demande de place need=%d : pas de reponse de l'hote en %g s" % (n, SLOT_WAIT))
            return None
        slots = [o.get("slot") for o in offer if isinstance(o, dict)]
        slots = list(dict.fromkeys(s for s in slots if isinstance(s, int) and 0 <= s <= 3))[:n]   # un pont une fois
        with self._lock:
            self._slot_info = {"need": n, "offer": list(slots), "fallback": [], "time": now}
        journaux.trace("ami : demande de place need=%d : l'hote propose %s" % (
            n, ("pont " + ", ".join(str(s) for s in slots)) if slots else "aucune place (partie pleine)"))
        return slots

    def _full(self, iface):
        """Plus de place Wiimote chez l'hote : le pont ne demarre pas (message clair, une seule fois par Wiimote)."""
        with self._lock:
            self._bridge_errors = [e for e in self._bridge_errors if not (e.get("kind") == "full" and e.get("interface") == iface)]
            self._bridge_errors.append({"slot": None, "interface": iface, "level": "error", "kind": "full",
                                            "text": FULL_TEXT, "warning": None, "sent": 0, "recv": 0})
        journaux.trace("ami : %s : pas de place chez l'hote (partie pleine), pont non lance" % _iface_name(iface))

    def _start_bridge(self, cmd, host, slot, iface):
        watch = BridgeWatch(slot, iface)
        watch.slot_file = os.path.join(tempfile.gettempdir(), "netwiimote_pont_numero_%s.txt" % os.urandom(4).hex())
        try:
            proc = Proc(self._bridge_args(cmd, host, slot, iface, watch.slot_file), self._dir, watch.on_line,
                        journal=self._journal("pont_%d" % slot))     # etape 15 bis
        except OSError as e:
            with self._lock:
                self._bridge_errors.append({"slot": slot, "interface": iface, "level": "error", "kind": "dead",
                                            "text": "pont impossible a lancer : %s" % e, "warning": None, "sent": 0, "recv": 0})
            return False
        with self._lock:
            self._bridges.append((proc, watch))
        journaux.trace("ami : pont %d lance (%s)" % (slot, _iface_name(iface)))
        return True

    def _add_found_bridges(self, found):
        """Recherche faite apres Rejoindre : chaque Wiimote trouvee qui n'a pas encore de pont en recoit un, au numero
        suivant (meme regle qu'au Rejoindre : premier numero, puis +1)."""
        with self._lock:
            if self._phase != "running" or self._bridge_launch is None or self._cancel.is_set():
                return
            cmd, host, first = self._bridge_launch
            used_ifaces = {w.interface for _, w in self._bridges}
            used_slots = {w.slot for _, w in self._bridges}
        if None in used_ifaces:
            return                     # pont "premiere Wiimote qui repond" deja lance : on ne sait pas laquelle il tient
        # une interface une seule fois (Windows peut la donner deux fois : jamais deux ponts sur la meme Wiimote)
        new = list(dict.fromkeys(w["interface"] for w in found
                                 if w.get("responding") and w["interface"] not in used_ifaces))
        with self._lock:
            self._excluded_found = [i for i in new if i in self._excluded]   # message orange + « Envoyer »
        new = [i for i in new if i not in self._excluded]   # decochee avant Rejoindre : l'ami n'en veut pas
        new = self._skip_released(new)                      # beta : liberee par l'hote, jusqu'a « Relancer ma Wiimote »
        if None in new and (used_ifaces or len(new) > 1):
            new = [i for i in new if i is not None]   # Wiimote Bluetooth sans numero : seulement si elle est seule
        now = time.monotonic()
        with self._lock:
            lost = [(i, p, w) for i, (p, w) in enumerate(self._bridges)
                    if w.opened_at is None and w.lost_at is not None and now - w.lost_at >= LOST_MOVE and p.alive()]
        for iface in list(new):
            if not lost or iface is None:
                break
            i, p, w = lost.pop(0)
            p.stop()
            nw = BridgeWatch(w.slot, iface)
            nw.events.extend(w.events)
            nw._event("Wiimote retrouvee sur l'interface HID %s (avant : %s) : pont %d deplace" % (iface, w.interface, w.slot))
            try:
                proc = Proc(self._bridge_args(cmd, host, w.slot, iface), self._dir, nw.on_line,
                            journal=self._journal("pont_%d" % w.slot))
            except OSError:
                continue
            with self._lock:
                if i < len(self._bridges) and self._bridges[i][1] is w and self._phase == "running":
                    self._bridges[i] = (proc, nw)
                    proc = None
            if proc is not None:
                proc.stop()
            new.remove(iface)
        offered = self._host_slots(len(new)) if new else None       # beta : numeros proposes par l'hote
        if offered is not None:
            for k, iface in enumerate(new):
                if k < len(offered) and offered[k] not in used_slots:
                    if self._start_bridge(cmd, host, offered[k], iface):
                        used_slots.add(offered[k])
                        with self._lock:
                            self._bridge_errors = [e for e in self._bridge_errors
                                                   if not (e.get("kind") == "full" and e.get("interface") == iface)]
                else:
                    self._full(iface)
            return
        slot = first
        fallback = []
        for iface in new:
            while slot in used_slots:
                slot += 1
            if slot > 3:
                with self._lock:
                    self._bridge_errors.append({"slot": None, "interface": iface, "level": "error", "kind": "dead",
                                                "text": "plus de numero de pont libre (0 a 3) pour cette Wiimote",
                                                "warning": None, "sent": 0, "recv": 0})
                break
            if self._start_bridge(cmd, host, slot, iface):
                used_slots.add(slot)
                fallback.append(slot)
        self._note_fallback(fallback)

    def _restart_dead_bridges(self):
        """Pont arrete (plantage, Python ferme...) : relance au meme numero, BRIDGE_RESTART s apres l'arret.
        (Wiimote perdue : le pont lui-meme la recherche chaque seconde, sans redemarrer.)"""
        now = time.monotonic()
        with self._lock:
            if self._phase != "running" or self._bridge_launch is None or self._repairing:
                return
            cmd, host, _ = self._bridge_launch
            todo = []
            for i, (p, w) in enumerate(self._bridges):
                if p.alive() or w.hid_missing:
                    continue
                if w.dead_since is None:
                    w.dead_since = now
                elif now - w.dead_since >= BRIDGE_RESTART:
                    todo.append((i, w))
        with self._lock:
            live = [p.p.pid for p, _ in self._bridges if p.alive()]
        for i, w in todo:
            procs.cleanup(self._dir, keep=live + list(procs._running), slot=w.slot)   # orphelin de ce pont
            try:
                proc = Proc(self._bridge_args(cmd, host, w.slot, w.interface, w.slot_file), self._dir, w.on_line,
                                journal=self._journal("pont_%d" % w.slot))
            except OSError:
                with self._lock:
                    w.dead_since = now           # nouvel essai plus tard
                continue
            with self._lock:
                if i < len(self._bridges) and self._bridges[i][1] is w and self._phase == "running":
                    w.restarted()
                    self._bridges[i] = (proc, w)
                    proc = None
            if proc is not None:                 # session terminee entre-temps
                proc.stop()

    def _progress_set(self, text):
        with self._lock:
            self._progress = text

    def _join_worker(self, host, first, use_steam, wiimotes):
        # ponts / recherches d'une session precedente encore en vie (lanceur ferme brutalement...) : ils gardent la
        # Dolphin Bar ; arretes avant tout (pas la recherche lancee a l'instant par ce lanceur)
        self._progress_set("nettoyage des anciens ponts Wiimote...")
        with self._lock:
            keep = [p.p.pid for p, _ in self._bridges]
        n = procs.cleanup(self._dir, keep=keep + list(procs._running))
        if n:
            self._reply({"ok": True, "message": "%d ancien(s) processus Wiimote arrete(s)" % n})
        py = self._get_python()
        if not py["ok"]:
            self._reply({"ok": False, "message": py["error"]})
            with self._lock:
                self._steam = None
                self._phase = "idle"
                self._progress = ""
            return
        cmd = py["cmd"]
        if wiimotes and not self._python_forced:
            self._progress_set("verification du module hidapi (installation si besoin)...")
            hid = pyenv.ensure_hid(cmd)
            if not hid["ok"]:
                with self._lock:
                    self._bridge_errors = [{"slot": None, "interface": None, "level": "error", "text": hid["message"],
                                            "warning": None, "sent": 0, "recv": 0}]
                wiimotes = []
        # ---- Steam Controller : sc2dsu, 6 s, puis dsu_agent.py (21/12 : ou manette Xbox, voir _start_pad_source)
        if use_steam and not self._cancel.is_set():
            self._start_pad_source()
            if not self._cancel.is_set():
                self._start_agent(cmd, host)
        # ---- Wiimotes : un pont par Wiimote
        with self._lock:
            self._bridge_launch = (cmd, host, first)
        offered = self._host_slots(len(wiimotes)) if wiimotes and not self._cancel.is_set() else None   # beta
        for k, iface in enumerate(wiimotes):
            if self._cancel.is_set():
                break
            if offered is None:
                if self._start_bridge(cmd, host, first + k, iface):        # comme avant
                    self._note_fallback([first + k])
            elif k < len(offered):
                self._start_bridge(cmd, host, offered[k], iface)          # numero propose par l'hote
            else:
                self._full(iface)
        with self._lock:
            if self._phase == "joining":
                self._phase = "running"
                self._progress = ""
            started = bool(self._agent) or bool(self._bridges)
            errors = bool(self._bridge_errors) or (self._steam or {}).get("sc2dsu_state") == "missing"
        if not self._cancel.is_set():
            if not started and (use_steam or wiimotes):
                self._reply({"ok": False, "message": "rien n'a pu etre lance : lis les messages en orange, puis clique sur Quitter"})
            elif not started:
                self._reply({"ok": True, "message": "connecte : je cherche ta Wiimote (appuie sur un bouton pour la reveiller)"})
            elif errors:
                self._reply({"ok": False, "message": "lance en partie : lis les messages en orange"})
            else:
                self._reply({"ok": True, "message": "tout est lance : regarde les voyants"})

    def _xbox_n(self):
        """Nombre de manettes Xbox branchees (XInput). Jamais d'exception."""
        try:
            return int(self._xbox_count_fn() if self._xbox_count_fn else xinput.count_connected())
        except Exception:
            return 0

    def _start_pad_source(self):
        """21/12 : manette du GamePad = Steam Controller (sc2dsu, EXACTEMENT comme avant) ou manette Xbox (XInput).
        La Xbox n'est prise que si une manette Xbox est branchee ET que sc2dsu ne sert aucune manette :
          - sc2dsu deja ouvert avant le lanceur (ou un autre serveur DSU sur 26760) : toujours comme avant ;
          - sc2dsu lance par le lanceur : apres ses 6 s, s'il voit une manette -> comme avant ; sinon et Xbox -> Xbox ;
          - sc2dsu pas installe : Xbox tout de suite si elle est branchee (sinon le message d'avant)."""
        steam = self._steam
        installed = bool(self._sc2dsu_cmd or find_sc2dsu())
        if not installed and not self._sc2dsu_running() and self._xbox_n() > 0:
            return self._start_xbox()
        self._start_sc2dsu()
        if self._cancel.is_set():
            return
        state = steam.get("sc2dsu_state")
        if state not in ("ours", "missing"):
            return                                      # sc2dsu ouvert par l'ami lui-meme : rien ne change
        if state == "ours" and any(s == 2 for s in query_dsu_pads(self._dsu_port).values()):
            return                                      # Steam Controller vue : comme avant
        if self._xbox_n() <= 0:
            return                                      # pas de Xbox : comme avant (message sc2dsu, agent sur 26760)
        if state == "ours":
            self._stop_our_sc2dsu()                     # lance pour rien : arrete (il ne sert aucune manette)
        self._start_xbox()

    def _start_xbox(self):
        steam = self._steam
        srv = xinput.LocalServer(self._xbox_port, reader=self._xbox_reader,
                                 log=lambda t: journaux.trace("ami : %s" % t))
        r = srv.start()
        with self._lock:
            if r["ok"]:
                self._xbox = srv
            steam.update({"source": "xbox", "sc2dsu_state": "xbox", "sc2dsu_error": None, "agent_error": None,
                          "xbox_shared": not r["ok"]})   # port pris : un autre lanceur de ce PC sert deja les Xbox
        self._progress_set("manette Xbox : lue par le lanceur (XInput)")
        journaux.trace("ami : manette du GamePad = manette Xbox (%s)" % r["message"])

    def _stop_our_sc2dsu(self):
        """Arrete sc2dsu seulement s'il a ete lance par le lanceur."""
        with self._lock:
            sc2, self._sc2dsu_proc = self._sc2dsu_proc, None
        if sc2 is None:
            return
        sc2.stop()
        if self._sc2dsu_cmd is None:                       # au cas ou sc2dsu aurait relance un autre processus
            exe = find_sc2dsu()
            if exe and self._sc2dsu_running():
                try:
                    subprocess.run(["taskkill", "/IM", image_name(exe), "/T", "/F"], capture_output=True,
                                   creationflags=NO_WINDOW, timeout=5)
                except (OSError, subprocess.SubprocessError):
                    pass

    def _start_sc2dsu(self):
        steam = self._steam
        if self._sc2dsu_running():
            steam["sc2dsu_state"] = "external"
            self._progress_set("sc2dsu tourne deja : je l'utilise tel quel")
            return
        if self._sc2dsu_cmd:
            cmd = list(self._sc2dsu_cmd)
        else:
            exe = find_sc2dsu()
            if exe is None:
                steam["sc2dsu_state"] = "missing"
                steam["sc2dsu_error"] = ("sc2dsu introuvable : relance le setup NetWiimote et coche « sc2dsu », "
                                         "puis relance le lanceur")
                steam["agent_error"] = "pas lance (sc2dsu manquant)"
                return
            cmd = [exe]
        try:
            proc = Proc(cmd, self._dir, new_console=True)        # fenetre separee, comme le .bat
        except OSError as e:
            steam["sc2dsu_state"] = "missing"
            steam["sc2dsu_error"] = "sc2dsu n'a pas pu etre lance : %s" % e
            steam["agent_error"] = "pas lance (sc2dsu manquant)"
            return
        with self._lock:
            self._sc2dsu_proc = proc
        steam["sc2dsu_state"] = "ours"
        end = time.monotonic() + self._sc2dsu_wait
        while time.monotonic() < end and not self._cancel.is_set():
            self._progress_set("sc2dsu demarre, attente %d s..." % max(1, int(end - time.monotonic() + 0.99)))
            time.sleep(0.2)

    def _start_agent(self, cmd, host):
        steam = self._steam
        if steam.get("sc2dsu_state") == "missing":
            return
        self._progress_set("lancement de l'agent DSU...")
        watch = AgentWatch()
        try:
            # manette Xbox : agent vers son serveur DSU ; 22/12 : la vibration du jeu lui est transmise (XInput)
            target = (["--target", "127.0.0.1:%d" % self._xbox_port, "--rumble-to-target"]
                      if steam.get("source") == "xbox" else [])
            proc = Proc(cmd + ["-u", os.path.join(self._dir, "dsu_agent.py"), "--host", "%s:%d" % (host, AGENT_PORT),
                               "--touch-port", str(TOUCH_PORT)] + target,   # 21/12 : ecran tactile ; manette Xbox
                        self._dir, watch.on_line, journal=self._journal("agent_dsu"))
        except OSError as e:
            steam["agent_error"] = "agent DSU impossible a lancer : %s" % e
            return
        with self._lock:
            self._agent = (proc, watch)

    def _sc2dsu_running(self):
        if self._sc2dsu_running_fn:
            return self._sc2dsu_running_fn()
        names = running_images()
        exe = find_sc2dsu()
        wanted = {"sc2dsu.exe"} | ({image_name(exe)} if exe else set())
        return bool(names & wanted)

    def _sc2dsu_status(self, steam, up):
        state = steam.get("sc2dsu_state")
        if state == "missing":
            return {"level": "error", "text": steam.get("sc2dsu_error")}
        if state is None:
            return {"level": "wait", "text": "demarrage..."}
        if state == "xbox":
            return {"level": "ok", "text": "pas utilise : manette Xbox, lue par le lanceur (XInput)"}
        who = "lance par le lanceur" if state == "ours" else "deja lance avant (je ne le fermerai pas)"
        if up is False:
            return {"level": "error", "text": "sc2dsu ne tourne plus (%s)" % who}
        return {"level": "ok", "text": "lance, %s" % who}

    def _pad_status(self, steam, pads, up):
        if steam.get("source") == "xbox":                   # 21/12 : manette Xbox (debranchee / rebranchee : suivi)
            if pads is None:
                return {"level": "wait", "text": "verification..."}
            connected = sorted(n for n, s in pads.items() if s == 2)
            if connected:
                return {"level": "ok", "text": "manette Xbox branchee (DSU %s)" % ", ".join(str(n) for n in connected)}
            return {"level": "wait", "text": "aucune manette Xbox branchee : rebranche-la (USB) ou rallume-la (Bluetooth)"}
        if steam.get("sc2dsu_state") in (None, "missing") or up is False:
            return {"level": "off", "text": "-"}
        if pads is None:
            return {"level": "wait", "text": "verification..."}
        if not pads:
            return {"level": "wait", "text": "sc2dsu ne repond pas encore"}
        connected = sorted(n for n, s in pads.items() if s == 2)
        if connected:
            return {"level": "ok", "text": "manette detectee (DSU %s)" % ", ".join(str(n) for n in connected)}
        return {"level": "wait", "text": "aucune manette detectee : Steam Controller allumee ? un seul sc2dsu ouvert ?"}

    def _stop_all(self):
        with self._lock:
            roles, self._roles = self._roles, None
            sync, self.profile_sync = self.profile_sync, None
        if roles is not None:
            roles.close()
        if sync is not None:
            sync.close()
        self._gp_window.stop()
        self._tv_window.stop()
        self._view = None
        with self._lock:
            bridges, self._bridges = self._bridges, []
            self._released, self._released_ifaces, self._release_next = {}, set(), []   # Quitter : tout a zero
            self._bridge_launch = None
            agent, self._agent = self._agent, None
            xbox, self._xbox = self._xbox, None
        for p, _ in bridges:                               # 14/12 : tous les ponts remettent leur Wiimote au repos
            ask = getattr(p, "ask_stop", None)            # en meme temps (au plus STOP_POLITE s en tout)
            if ask:
                ask()
        for p, _ in bridges:
            p.stop()
        for _, w in bridges:                               # 21/12 : fichiers --slot-file (dans %TEMP%)
            remove_quiet(getattr(w, "slot_file", None))
        procs.kill_tracked()                               # recherche des Wiimotes en cours
        try:
            procs.cleanup(self._dir)                       # et tout pont / recherche de ce lanceur encore en vie
        except Exception:
            pass
        if agent:
            agent[0].stop()
        if xbox is not None:                               # 21/12 : serveur des manettes Xbox (fil du lanceur)
            xbox.stop()
        self._stop_our_sc2dsu()                            # seulement s'il a ete lance par nous
        with self._lock:
            self._phase = "idle"
            self._progress = ""
            self._steam = None
            self._pads = None
            self._sc2dsu_up = None
            self._bridge_errors = []
        if self._running:
            with self._lock:
                removed = self._removed
            self._reply({"ok": not removed, "message": ("retire de la session par l'hote : tout est arrete" if removed
                                                        else "deconnecte : tout est arrete")})

    def _monitor(self):
        """Toutes les 2 s, pendant une session : sc2dsu tourne-t-il ? quelles manettes voit-il ?"""
        while self._running:
            with self._lock:
                steam = self._steam
                active = self._phase in ("joining", "running")
            if active and steam and steam.get("enabled") and steam.get("sc2dsu_state") in ("ours", "external"):
                up = self._sc2dsu_running()
                pads = query_dsu_pads(self._dsu_port) if up else {}
                with self._lock:
                    self._sc2dsu_up, self._pads = up, pads
            elif active and steam and steam.get("enabled") and steam.get("sc2dsu_state") == "xbox":
                pads = query_dsu_pads(self._xbox_port)     # 21/12 : manettes Xbox (meme question que pour sc2dsu)
                with self._lock:
                    self._sc2dsu_up, self._pads = True, pads
            if active:
                self._restart_dead_bridges()
                self._write_held()
            time.sleep(2.0)
