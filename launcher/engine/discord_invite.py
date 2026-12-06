r"""Beta : invitations Discord (« Inviter a rejoindre NetWiimote »). Le client Discord est dans engine/discord_rpc.py.

Hote : le secret de jointure donne a Discord ne contient JAMAIS le code de session. Il contient l'adresse de l'hote et
un jeton d'invitation : « adresse:port|jeton » (128 caracteres au plus). Le jeton (« inv » + 16 chiffres hexa) est
a usage unique, valable 10 minutes, garde en memoire seulement (InviteTokens). Le lanceur de l'ami l'envoie dans le
champ « code » habituel du canal des roles (aucun changement de protocole) : le premier ami qui s'en sert le
« consomme » et le jeton reste ensuite valable pour SA seule adresse (il l'envoie a chaque demande) jusqu'a
« Nouveau code », expulsion ou bannissement. Utilise par une autre adresse, ou expire : refuse comme un mauvais code.

Ami : protocole discord-<ID>:// dans HKCU\Software\Classes (case cochee ; retire quand elle est decochee) ; Discord
lance alors « pythonw app.py --discord ». Une seule fenetre : si un lanceur tourne deja (verrou Windows nomme), la
deuxieme instance se ferme tout de suite (l'evenement ACTIVITY_JOIN arrive au lanceur deja ouvert).
Registre et verrou remplacables : les bancs passent des faux (ou une cle de test)."""
import os
import re
import secrets
import sys
import threading
import time

from .discord_rpc import CLIENT_ID

TOKEN_LIFE = 600.0                    # jeton pas encore utilise : valable 10 minutes
TOKEN_RE = re.compile(r"^inv[0-9a-f]{16}$")
SECRET_MAX = 128
HOST_RE = re.compile(r"^[A-Za-z0-9.\-]{1,100}$")
PROTO_KEY = r"Software\Classes\discord-" + CLIENT_ID
FLAG = "--discord"
MUTEX = "Local\\NetWiimote_lanceur"
LAUNCHER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def is_token(text):
    return isinstance(text, str) and bool(TOKEN_RE.match(text.strip()))


class InviteTokens:
    """Jetons d'invitation de l'hote (memoire seulement)."""

    def __init__(self, clock=time.monotonic, life=TOKEN_LIFE):
        self._clock, self._life = clock, life
        self._lock = threading.Lock()
        self._free = {}               # jeton -> moment de creation (pas encore utilise)
        self._bound = {}              # jeton -> adresse de l'ami qui l'a utilise
        self._current = None

    def current(self):
        """Jeton a mettre dans le statut : le meme tant qu'il n'est ni utilise ni expire, sinon un nouveau."""
        now = self._clock()
        with self._lock:
            for t, born in list(self._free.items()):
                if now - born >= self._life:
                    del self._free[t]
            if self._current not in self._free:
                self._current = "inv" + secrets.token_hex(8)
                self._free[self._current] = now
            return self._current

    def check(self, ip, token):
        token = str(token or "").strip()
        if not is_token(token):
            return False
        now = self._clock()
        with self._lock:
            if token in self._bound:
                return secrets.compare_digest(self._bound[token], str(ip))
            born = self._free.get(token)
            if born is None or now - born >= self._life:
                self._free.pop(token, None)
                return False
            del self._free[token]               # usage unique : lie a cette adresse
            self._bound[token] = str(ip)
            return True

    def forget_ip(self, ip):
        with self._lock:
            for t in [t for t, a in self._bound.items() if a == str(ip)]:
                del self._bound[t]

    def clear(self):
        with self._lock:
            self._free.clear()
            self._bound.clear()
            self._current = None


def build_secret(addr, port, token):
    s = "%s:%d|%s" % (addr, int(port), token)
    return s if len(s) <= SECRET_MAX and HOST_RE.match(str(addr)) and is_token(token) else None


def parse_secret(secret):
    """« adresse:port|jeton » -> (adresse, port, jeton), ou None si mal forme."""
    if not isinstance(secret, str) or not secret or len(secret) > SECRET_MAX or secret.count("|") != 1:
        return None
    where, token = secret.split("|")
    if where.count(":") != 1 or not is_token(token):
        return None
    addr, port = where.split(":")
    if not HOST_RE.match(addr) or not port.isdigit() or not 0 < int(port) < 65536:
        return None
    return addr, int(port), token.strip()


PARTY_MAX = 5


def new_party_id():
    return "nw-" + secrets.token_hex(8)


def guess_address():
    """Adresse privee IPv4 de ce PC (si aucun ami n'est encore venu), sinon None."""
    import ipaddress
    import socket
    try:
        ips = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return None
    for ip in ips:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if a.version == 4 and a.is_private and not a.is_loopback and not a.is_link_local:
            return ip
    return None


def pick_address(seen=None, guess=guess_address):
    """(adresse, source) : celle par laquelle un ami est deja arrive (« vue »), sinon une adresse de ce PC (« devinee »)."""
    if seen and HOST_RE.match(str(seen)):
        return str(seen), "vue"
    g = guess()
    return (g, "devinee") if g else (None, None)


def host_activity(addr, port, tokens, players, party_id):
    """Statut Discord de l'hote. Le secret = « adresse:port|jeton » : jamais le code de session."""
    n = max(1, min(int(players), PARTY_MAX))
    act = {"details": "En partie", "state": "%d sur %d" % (n, PARTY_MAX),
           "party": {"id": party_id, "size": [n, PARTY_MAX]}, "instance": True}
    secret = build_secret(addr, port, tokens.current()) if addr else None
    if secret:
        act["secrets"] = {"join": secret}
    return act


# ---------------------------------------------------------------- protocole discord-<ID>:// (ami)
class WinReg:
    """Le vrai registre, HKCU seulement."""

    def get(self, key):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                v, _ = winreg.QueryValueEx(k, None)
                return v if isinstance(v, str) else None
        except OSError:
            return None

    def set(self, key, name, value):
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)

    def delete_tree(self, key):
        import winreg
        for sub in (r"\shell\open\command", r"\shell\open", r"\shell", ""):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key + sub)
            except FileNotFoundError:
                pass


def command(launcher_dir=None, exe=None):
    from .demarrage import pythonw
    return '"%s" "%s" %s' % (pythonw(exe), os.path.join(launcher_dir or LAUNCHER_DIR, "app.py"), FLAG)


def protocol_state(reg=None, launcher_dir=None, exe=None, key=PROTO_KEY):
    reg = reg or WinReg()
    cur = reg.get(key + r"\shell\open\command")
    exp = command(launcher_dir, exe)
    norm = lambda s: " ".join((s or "").replace("/", "\\").lower().split())
    return {"on": cur is not None, "stale": cur is not None and norm(cur) != norm(exp)}


def protocol_set(on, reg=None, launcher_dir=None, exe=None, key=PROTO_KEY):
    """Case cochee : ecrit la cle (commande = CE lanceur) ; decochee : la supprime. {"ok", "message"}."""
    reg = reg or WinReg()
    try:
        if on:
            reg.set(key, None, "URL:Run game %s protocol" % CLIENT_ID)
            reg.set(key, "URL Protocol", "")
            reg.set(key + r"\shell\open\command", None, command(launcher_dir, exe))
        else:
            reg.delete_tree(key)
    except OSError as e:
        return {"ok": False, "message": "Invitations Discord : réglage Windows impossible (%s)" % type(e).__name__}
    st = protocol_state(reg, launcher_dir, exe, key)
    ok = st["on"] == bool(on) and not st["stale"]
    return {"ok": ok, "message": ("Invitations Discord acceptées : Discord pourra ouvrir ce lanceur." if on else
                                  "Invitations Discord désactivées.") if ok else "Invitations Discord : le réglage n'a pas pris"}


# ---------------------------------------------------------------- une seule fenetre
_held = []


def claim_instance(name=MUTEX):
    """Prend le verrou nomme. True si personne ne l'avait (premiere instance), False si un lanceur tourne deja.
    Erreur (pas Windows...) : True (on ne bloque jamais l'ouverture normale)."""
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        h = k32.CreateMutexW(None, False, name)
        already = ctypes.get_last_error() == 183          # ERROR_ALREADY_EXISTS
        if h:
            _held.append(h)                               # garde jusqu'a la fin du processus
        return not already
    except Exception:
        return True


def launched_by_discord(argv=None):
    return FLAG in (sys.argv[1:] if argv is None else argv)
