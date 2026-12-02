"""Trouver les outils externes de la diffusion (ffmpeg, MediaMTX) et l'adresse de ce PC. Rien de propre a un emulateur."""
import glob
import os
import shutil
import socket
import subprocess

LAUNCHER_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_filters_cache = {}


def find_ffmpeg():
    """ffmpeg du PATH, sinon celui du setup hote (tools\ffmpeg\bin : le PATH mis a jour par le setup n'est vu
    qu'apres une nouvelle session), sinon celui installe par winget (Gyan.FFmpeg). None si absent."""
    path = shutil.which("ffmpeg")
    if path:
        return path
    ours = os.path.join(LAUNCHER_DIR, "tools", "ffmpeg", "bin", "ffmpeg.exe")
    if os.path.isfile(ours):
        return ours
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages")
    found = sorted(glob.glob(os.path.join(base, "Gyan.FFmpeg*", "ffmpeg-*", "bin", "ffmpeg.exe")), reverse=True)
    return found[0] if found else None


def find_mediamtx():
    """mediamtx.exe : launcher\\tools\\mediamtx\\, puis le dossier MediaMTX a cote du lanceur, puis le PATH."""
    for path in (os.path.join(LAUNCHER_DIR, "tools", "mediamtx", "mediamtx.exe"),
                 os.path.join(os.path.dirname(LAUNCHER_DIR), "MediaMTX", "mediamtx.exe")):
        if os.path.isfile(path):
            return path
    return shutil.which("mediamtx")


def ffmpeg_has_filter(ffmpeg, name):
    """Vrai si ce ffmpeg connait le filtre (ex. gfxcapture, ajoute dans ffmpeg 8). Resultat garde en memoire."""
    if ffmpeg not in _filters_cache:
        try:
            out = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=10,
                                 creationflags=NO_WINDOW).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        _filters_cache[ffmpeg] = {line.split()[1] for line in out.splitlines() if len(line.split()) > 2}
    return name in _filters_cache[ffmpeg]


def local_ip():
    """Adresse de ce PC sur le reseau local (aucun paquet n'est envoye)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.1.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()
