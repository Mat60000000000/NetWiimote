"""Code de session (cote hote) : un code a 6 chiffres, a donner aux amis (Discord...). Rien de propre a un emulateur.

Le lanceur d'un ami envoie le code a chaque demande du canal des roles (engine/roles.py). Bon code -> l'adresse de son PC
est "admise" tant qu'il continue a demander (tolerance ADMIT_FOR secondes). Seules les adresses admises peuvent :
  - envoyer leur manette au relais DSU (engine/dsu_relay.py) ;
  - regarder la diffusion (MediaMTX demande l'autorisation au lanceur : RolesServer, chemin /mtx-auth).
Ce PC (127.0.0.1) est toujours admis. Le code reste le meme d'un lancement a l'autre (config/session.json) tant que
l'hote ne clique pas sur "Nouveau code" ; un nouveau code renvoie tout le monde (chacun doit retaper le nouveau).
Pas encore protege : les Wiimotes reseau, qui vont directement dans Cemu (port 26790).

Expulser / bannir (beta, boutons de la page hote ; ce module ne fait que tenir les listes) :
  - expulser : l'adresse est refusee KICK_FOR secondes (le temps que le lanceur de l'ami recoive « retire » et s'arrete),
    puis elle peut revenir avec le code. Rien d'enregistre.
  - bannir : l'adresse est refusee jusqu'a « Readmettre » (cet ami) ou « Nouveau code » (tout le monde) ; la liste est
    enregistree avec le code (config/session.json, cle "banned") et survit au redemarrage du lanceur hote.
  - ce PC (127.0.0.1, ::1) ne peut jamais etre expulse ni banni.
Sans expulsion ni bannissement (beta decochee), tout se passe exactement comme avant (fichier session.json compris).

Invitations Discord (beta, engine/discord_invite.py) : a la place du code, un jeton d'invitation valide est accepte
(usage unique, 10 min, lie ensuite a l'adresse qui l'a utilise ; memoire seulement). Oublies a « Nouveau code » ;
l'adresse expulsee ou bannie perd son jeton. Sans invitation, rien ne change."""
import ipaddress
import secrets
import threading
import time

from . import settings
from .discord_invite import InviteTokens, is_token

SETTINGS = "session.json"
ADMIT_FOR = 15.0
REFUSED_FOR = 10.0
KICK_FOR = 8.0                 # expulsion : refus pendant 8 s (l'ami recoit « retire » a sa demande suivante, ~1 s)


def new_code():
    return "%06d" % secrets.randbelow(1000000)


def clean_code(text):
    """'123 456', ' 123-456 ' -> '123456' (l'ami peut copier le code avec des espaces)."""
    return "".join(c for c in str(text or "") if c.isdigit())


def norm_ip(ip):
    """Adresse sans zone IPv6 (fe80::1%12 -> fe80::1) ; IPv4 vue en IPv6 (::ffff:1.2.3.4) -> 1.2.3.4."""
    text = str(ip or "").split("%")[0].strip()
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        return text
    if addr.version == 6 and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return str(addr)


def is_local(ip):
    try:
        addr = ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return False
    if addr.version == 6 and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_loopback


class SessionAccess:
    def __init__(self, config_dir=settings.CONFIG_DIR):
        self._config_dir = config_dir
        self._lock = threading.Lock()
        data = settings.load(SETTINGS, {"code": "", "banned": {}}, config_dir)
        self._code = clean_code(data["code"])
        self._banned = {}              # ip -> {"name", "since"} : bannis (enregistres avec le code)
        if isinstance(data["banned"], dict):
            for ip, info in data["banned"].items():
                ip = norm_ip(ip)
                if ip and not is_local(ip):
                    info = info if isinstance(info, dict) else {}
                    self._banned[ip] = {"name": str(info.get("name") or "")[:40], "since": str(info.get("since") or "")}
        self._admitted = {}            # ip -> dernier passage avec le bon code
        self._refused = {}             # ip -> (moment, raison)
        self._kicked = {}              # ip -> (moment, nom) : expulses (refuses KICK_FOR s, rien d'enregistre)
        self.tokens = InviteTokens()   # beta : jetons d'invitation Discord (memoire seulement)
        if len(self._code) != 6:
            self._code = new_code()
            self._banned.clear()       # nouveau code : plus personne de banni (comme « Nouveau code »)
            self._save()

    def _save(self):
        """session.json : le code, et les bannis seulement s'il y en a (sinon le fichier reste comme avant)."""
        with self._lock:
            data = {"code": self._code}
            if self._banned:
                data["banned"] = {ip: dict(info) for ip, info in sorted(self._banned.items())}
        return settings.save(SETTINGS, data, self._config_dir)

    @property
    def code(self):
        with self._lock:
            return self._code

    def renew(self):
        code = new_code()
        with self._lock:
            self._code = code
            self._admitted.clear()
            self._refused.clear()
            self._kicked.clear()
            had_banned = len(self._banned)
            self._banned.clear()          # nouveau code : la liste noire est videe (tout le monde doit retaper le code)
        self.tokens.clear()               # et les invitations Discord ne valent plus rien
        ok = self._save()
        return {"ok": True, "message": "nouveau code de session : %s %s%s%s" % (code[:3], code[3:],
                (" (%d banni%s readmis)" % (had_banned, "s" if had_banned > 1 else "")) if had_banned else "",
                "" if ok else " (non enregistre : dossier config en lecture seule ?)")}

    def removed(self, ip):
        """None, "kicked" (expulse il y a moins de KICK_FOR s) ou "banned" (banni). Lecture seule."""
        ip = norm_ip(ip)
        now = time.monotonic()
        with self._lock:
            if ip in self._banned:
                return "banned"
            k = self._kicked.get(ip)
            return "kicked" if k is not None and now - k[0] < KICK_FOR else None

    def _remove(self, ip, name, ban):
        ip = norm_ip(ip)
        if not ip or is_local(ip):
            return {"ok": False, "message": "ce PC (l'hote) ne peut pas etre %s" % ("banni" if ban else "expulse")}
        name = str(name or "").strip()[:40]
        now = time.monotonic()
        with self._lock:
            self._admitted.pop(ip, None)                  # plus admis tout de suite (relais, flux, mise a jour)
            self._refused.pop(ip, None)
            self._kicked[ip] = (now, name)                # le refus « retire » vaut aussi pour un banni
            if ban:
                self._banned[ip] = {"name": name, "since": time.strftime("%Y-%m-%d %H:%M")}
        self.tokens.forget_ip(ip)                         # son invitation Discord ne vaut plus
        ok = self._save() if ban else True
        who = name or ip
        if ban:
            return {"ok": True, "ip": ip, "message": "%s banni (jusqu'a « Readmettre » ou « Nouveau code »)%s" % (
                    who, "" if ok else " (non enregistre : dossier config en lecture seule ?)")}
        return {"ok": True, "ip": ip, "message": "%s expulse (il peut revenir avec le code)" % who}

    def kick(self, ip, name=""):
        """Expulser : refuse cette adresse KICK_FOR s (reponse « retire »), puis elle peut revenir avec le code."""
        return self._remove(ip, name, False)

    def ban(self, ip, name=""):
        """Bannir : refuse cette adresse jusqu'a readmit() ou renew() ; enregistre dans session.json."""
        return self._remove(ip, name, True)

    def readmit(self, ip):
        """Readmettre : retire l'adresse de la liste noire (et de l'expulsion en cours) ; elle revient avec le code."""
        ip = norm_ip(ip)
        with self._lock:
            info = self._banned.pop(ip, None)
            kicked = self._kicked.pop(ip, None)
        if info is None and kicked is None:
            return {"ok": False, "message": "%s n'est ni banni ni expulse" % ip}
        ok = self._save() if info is not None else True
        who = (info or {}).get("name") or (kicked[1] if kicked else "") or ip
        return {"ok": True, "ip": ip, "message": "%s readmis (il peut revenir avec le code)%s" % (
                who, "" if ok else " (non enregistre : dossier config en lecture seule ?)")}

    def check(self, ip, code):
        """Appele par le canal des roles a chaque demande d'un ami. Vrai si le code est bon (l'adresse est alors admise)."""
        raw = str(code or "").strip()
        invite = is_token(raw)                        # beta : jeton d'invitation Discord a la place du code
        code = clean_code(code)
        now = time.monotonic()
        key = norm_ip(ip)
        with self._lock:
            k = self._kicked.get(key)
            if key in self._banned or (k is not None and now - k[0] < KICK_FOR):
                self._admitted.pop(ip, None)          # retire (expulse ou banni) : refuse meme avec le bon code
                return False
            if k is not None:
                del self._kicked[key]                 # expulsion terminee : il peut revenir avec le code
            if invite:
                ok = self.tokens.check(key, raw)
            else:
                ok = bool(code) and secrets.compare_digest(code, self._code)
            if ok:
                self._admitted[ip] = now
                self._refused.pop(ip, None)
                return True
            self._admitted.pop(ip, None)
            self._refused[ip] = (now, "code faux" if code or invite else "pas de code")
            return False

    def allowed(self, ip):
        """Vrai si cette adresse peut envoyer une manette ou regarder la diffusion."""
        if is_local(ip):
            return True
        with self._lock:
            seen = self._admitted.get(str(ip).split("%")[0])
        return seen is not None and time.monotonic() - seen < ADMIT_FOR

    def state(self):
        now = time.monotonic()
        with self._lock:
            admitted = sorted(ip for ip, t in self._admitted.items() if now - t < ADMIT_FOR)
            refused = [{"addr": ip, "why": why} for ip, (t, why) in sorted(self._refused.items()) if now - t < REFUSED_FOR]
            out = {"code": self._code, "admitted": admitted, "refused": refused}
            banned = [{"addr": ip, "name": i["name"], "since": i["since"]} for ip, i in sorted(self._banned.items())]
            kicked = [{"addr": ip, "name": n, "left": round(KICK_FOR - (now - t), 1)}
                      for ip, (t, n) in sorted(self._kicked.items()) if now - t < KICK_FOR and ip not in self._banned]
            if banned or kicked:                      # cles absentes sans retire : etat identique a avant
                out["banned"], out["kicked"] = banned, kicked
            return out
