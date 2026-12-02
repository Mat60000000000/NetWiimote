"""Capture + encodage d'un ecran par ffmpeg (carte graphique NVIDIA), envoye a MediaMTX. Rien de propre a un emulateur :
la source (filtre lavfi, ex. gfxcapture=hwnd=...) est donnee par le module emulateur.

Reglages retenus apres mesure (voir PROJET_NOTES.md, section 9) : -delay 0 (l'encodeur ne garde aucune image en attente),
pas d'images B (interdites en WebRTC), une image complete toutes les 0,5 s (reprise rapide apres une perte).
Qualite (taille + debit) demandee par chaque ami, voir qualities()."""
from .proc import Managed

# Qualites proposees aux amis : chaque ami choisit la sienne (jusqu'au maximum regle par l'hote) ; l'hote encode une fois
# chaque qualite demandee. Le debit est lie a la qualite (plus tard peut-etre un mode "avance" a debit libre : il
# suffira d'ajouter des qualites ici, avec un id distinct).
#   id -> (libelle, hauteur ou None = taille d'origine, debit Mbit/s)
SCALED_QUALITIES = [("720p", "720p (5 Mbit/s)", 720, 5), ("1080p", "1080p (10 Mbit/s)", 1080, 10),
                    ("1440p", "1440p (15 Mbit/s)", 1440, 15), ("2160p", "2160p 4K (30 Mbit/s)", 2160, 30)]
FIXED_QUALITIES = [("6M", "economique (6 Mbit/s)", None, 6), ("10M", "normale (10 Mbit/s)", None, 10),
                   ("15M", "haute (15 Mbit/s)", None, 15)]          # ecran a taille fixe (GamePad 854x480)
DEFAULT_SCALED, DEFAULT_FIXED = "1080p", "10M"
DEFAULT_BITRATE = 10


def qualities(desc):
    """Qualites possibles pour un ecran : [(id, libelle, hauteur, debit)], de la plus faible a la plus forte."""
    heights = desc.get("heights")
    if heights:
        return [q for q in SCALED_QUALITIES if q[2] in heights]
    return list(FIXED_QUALITIES)


def default_quality(desc):
    return DEFAULT_SCALED if desc.get("heights") else DEFAULT_FIXED


def nvenc(mbps):
    return ["-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ull", "-zerolatency", "1", "-profile:v", "baseline",
            "-rc", "cbr", "-b:v", "%dM" % mbps, "-g", "30", "-bf", "0", "-delay", "0"] +         (["-level", "5.2"] if mbps > 20 else [])         # 4K 60 i/s : niveau H.264 assez haut


class Encoder:
    def __init__(self, name, ffmpeg, pidfile):
        self.ffmpeg = ffmpeg
        self.proc = Managed(name, pidfile)
        self.source = None
        self.key = None
        self.mbps = None               # debit de la capture en cours

    def command(self, source, url, mbps=DEFAULT_BITRATE):
        return ([self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-nostats", "-f", "lavfi", "-i", source] + nvenc(mbps) +
                ["-f", "rtsp", "-rtsp_transport", "tcp", url])

    def start(self, source, key, url, mbps=DEFAULT_BITRATE):
        self.source, self.key, self.mbps = source, key, mbps
        self.proc.start(self.command(source, url, mbps))

    def stop(self):
        self.proc.stop(quit_key="q")
        self.source = self.key = None

    def alive(self):
        return self.proc.alive()
