"""Serveur de diffusion MediaMTX, lance et configure par le lanceur (rien de propre a un emulateur).

Ports :
  127.0.0.1:26795 TCP  entree RTSP (ffmpeg -> MediaMTX), locale seulement
  127.0.0.1:26796 TCP  API de MediaMTX (etat, spectateurs), locale seulement
  26793 TCP            WebRTC : mise en relation (WHEP) avec les lecteurs des amis
  26794 UDP            WebRTC : image
Seul ce PC peut publier. Pour regarder : MediaMTX demande au lanceur (canal des roles, POST /mtx-auth sur
127.0.0.1:26792), qui n'accepte que les adresses admises par le code de session (engine/access.py)."""
import ipaddress
import json
import os
import time
import urllib.request

from .proc import Managed
from .. import procs

RTSP_PORT = 26795
API_PORT = 26796
WEBRTC_PORT = 26793
WEBRTC_UDP_PORT = 26794
LOCAL_READ = ["127.0.0.1", "::1"]     # ancien mode (sans code) : ce PC + les reseaux autorises calcules (5d-bis)

CONFIG = """# Fichier ecrit par le lanceur NetWiimote a chaque demarrage de la diffusion : ne pas le modifier a la main.
logLevel: warn
{auth}api: true
apiAddress: 127.0.0.1:{api}
metrics: false
pprof: false
playback: false
rtsp: true
rtspTransports: [tcp]
rtspAddress: 127.0.0.1:{rtsp}
rtmp: false
hls: false
srt: false
{extra}webrtc: true
webrtcAddress: :{webrtc}
webrtcLocalUDPAddress: :{webrtc_udp}
webrtcLocalTCPAddress: ""
paths:
  all_others:
"""

# lecture accordee par le lanceur (code de session)
AUTH_HTTP = """authMethod: http
authHTTPAddress: {url}
authHTTPExclude:
  - action: api
  - action: metrics
  - action: pprof
"""
# sans lanceur pour repondre (tests) : lecture par ce PC et les reseaux autorises (prives, calcules), envoi par ce PC
AUTH_INTERNAL = """authMethod: internal
authInternalUsers:
  - user: any
    pass:
    ips: ["127.0.0.1", "::1"]
    permissions:
      - action: publish
      - action: api
  - user: any
    pass:
    ips: {read_networks}
    permissions:
      - action: read
"""


class MediaMtx:
    def __init__(self, exe, config_dir, pidfile, auth_url=None, read_networks=None):
        """auth_url : adresse ou MediaMTX demande les autorisations (lanceur) ; None = ancien mode par reseaux :
        read_networks = reseaux autorises a regarder (liste, ou fonction qui la renvoie ; ex. Firewall.allowed_networks).
        Seuls des reseaux PRIVES (au plus /16) sont repris ; rien -> ce PC seulement. Jamais Internet."""
        self.exe = exe
        self.auth_url = auth_url
        self.read_networks = read_networks
        self.config_path = os.path.join(config_dir, "mediamtx.yml")
        self.proc = Managed("mediamtx", pidfile)
        self._last_bytes = {}
        self.error = None              # pourquoi le dernier demarrage a echoue (phrase claire)

    def ports_taken(self):
        """Phrase claire si un de nos ports est deja pris par un autre programme, sinon None."""
        return procs.port_message(procs.port_owners(tcp=(RTSP_PORT, API_PORT, WEBRTC_PORT), udp=(WEBRTC_UDP_PORT,)))

    def start(self):
        """Vrai quand NOTRE MediaMTX tourne et repond. Sinon faux, et self.error dit pourquoi."""
        self.error = None
        taken = self.ports_taken()
        if taken:
            self.error = taken
            return False
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write(self.config_text())
        self.proc.start([self.exe, self.config_path], cwd=os.path.dirname(self.exe))
        for _ in range(25):                        # pret quand l'API repond (au plus 5 s)
            if not self.proc.alive():              # mort tout de suite (port pris entre-temps, reglage refuse...)
                break
            if self.api("/v3/paths/list") is not None:
                if self.proc.alive():              # c'est bien le notre qui repond
                    return True
                break
            time.sleep(0.2)
        alive = self.proc.alive()
        tail = " | ".join(self.proc.tail(3))
        self.proc.stop()
        taken = self.ports_taken()
        self.error = taken or ("MediaMTX %s%s" % ("ne repond pas en 5 s" if alive else "s'arrete tout de suite",
                                                  " : " + tail if tail else ""))
        return False

    def readers(self):
        """Ancien mode : adresses autorisees a regarder = ce PC + reseaux prives autorises (jamais Internet)."""
        try:
            nets = self.read_networks() if callable(self.read_networks) else (self.read_networks or [])
        except Exception:
            nets = []
        out = list(LOCAL_READ)
        for n in nets:
            try:
                net = ipaddress.ip_network(str(n), strict=False)
            except ValueError:
                continue
            if net.version == 4 and net.is_private and not net.is_loopback and net.prefixlen >= 16 and str(net) not in out:
                out.append(str(net))
        return out

    def config_text(self):
        auth = AUTH_HTTP.format(url=self.auth_url) if self.auth_url else \
            AUTH_INTERNAL.format(read_networks=json.dumps(self.readers()))
        return CONFIG.format(auth=auth, api=API_PORT, rtsp=RTSP_PORT,
                             webrtc=WEBRTC_PORT, webrtc_udp=WEBRTC_UDP_PORT, extra=self._extra_off())

    def _extra_off(self):
        """Services recents actives par defaut (ex. MoQ sur le port 8892 depuis MediaMTX 1.21) : coupes seulement si
        cette version les connait (une version plus ancienne refuse un reglage inconnu). On regarde le mediamtx.yml
        livre avec l'exe."""
        try:
            with open(os.path.join(os.path.dirname(self.exe), "mediamtx.yml"), encoding="utf-8") as f:
                sample = f.read()
        except OSError:
            return ""
        return "".join("%s: false\n" % key for key in ("moq",) if ("\n%s:" % key) in sample)

    def stop(self):
        self.proc.stop()

    def alive(self):
        return self.proc.alive()

    def publish_url(self, path):
        return "rtsp://127.0.0.1:%d/%s" % (RTSP_PORT, path)

    def api(self, path):
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d%s" % (API_PORT, path), timeout=1.0) as r:
                return json.loads(r.read().decode("utf-8"))
        except (OSError, ValueError):
            return None

    def path_ready(self, path):
        """Vrai si ffmpeg publie bien sur ce chemin."""
        info = self.api("/v3/paths/get/%s" % path)
        return bool(info and info.get("ready"))

    def viewers(self, path):
        """Lecteurs WebRTC de ce chemin : [{"addr", "mbps"}] (debit envoye depuis l'appel precedent)."""
        data = self.api("/v3/webrtcsessions/list") or {}
        now = time.time()
        out = []
        # memoire de TOUS les chemins (gamepad, tv...) : appele une fois par chemin, il ne faut pas effacer les autres
        # (sinon le debit de la TV n'etait jamais calcule) ; on oublie seulement les sessions fermees
        alive = {s.get("id") for s in data.get("items", [])}
        seen = {k: v for k, v in self._last_bytes.items() if k in alive}
        for s in data.get("items", []):
            if s.get("path") != path or s.get("state") != "read":
                continue
            sid, sent = s.get("id"), s.get("bytesSent", 0)
            prev = self._last_bytes.get(sid)
            mbps = (sent - prev[0]) * 8 / 1e6 / max(0.001, now - prev[1]) if prev else None
            seen[sid] = (sent, now)
            out.append({"addr": (s.get("remoteAddr") or "?").rsplit(":", 1)[0], "mbps": mbps,
                        "connected": bool(s.get("peerConnectionEstablished"))})
        self._last_bytes = seen
        return out
