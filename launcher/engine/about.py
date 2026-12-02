"""Bloc « A propos » des pages du lanceur : createur et liens, lus dans config/apropos.json.

Le fichier se modifie a la main, sans toucher au code. Exemple :
{
  "createur": "Mat60",
  "liens": [
    {"nom": "YouTube", "url": "https://www.youtube.com/@..."},
    {"nom": "Discord", "url": "https://discord.gg/..."}
  ]
}
Seuls les liens http:// ou https:// sont affiches (et ouverts dans le navigateur).

Liens officiels (LIENS_OFFICIELS) et credits (CREDITS) : ecrits ici, toujours affiches, meme avec un ancien
config/apropos.json ; les liens du fichier s'ajoutent apres (sans doublon). La page ne donne jamais d'adresse : elle
donne un numero, le lanceur ouvre l'adresse de sa propre liste."""
import json
import os
import webbrowser

from . import settings

FILE = "apropos.json"
DEFAULTS = {"createur": "Mat60", "liens": []}
LICENCE = {"nom": "Mozilla Public License 2.0", "url": "https://www.mozilla.org/MPL/2.0/"}
LIENS_OFFICIELS = [
    {"nom": "Discord", "url": "https://discord.gg/tudcxznUbJ"},
    {"nom": "YouTube", "url": "https://www.youtube.com/@Mat60000"},
    {"nom": "Twitch", "url": "https://www.twitch.tv/mat6000000000"},
    {"nom": "TikTok", "url": "https://www.tiktok.com/@mat60000"},
    {"nom": "Kick", "url": "https://kick.com/mat60000000000"},
    {"nom": "Twitter/X", "url": "https://x.com/Mat6000000000"},
]
# meme liste que LICENCES_TIERCES.txt (verifie par un banc) : nom, licence, lien officiel, fourni ou telecharge
CREDITS = [
    {"nom": "Cemu (version modifiée)", "licence": "MPL 2.0", "url": "https://github.com/cemu-project/Cemu", "note": "fourni"},
    {"nom": "Python 3.13", "licence": "PSF", "url": "https://www.python.org/", "note": "fourni"},
    {"nom": "pywebview", "licence": "BSD 3-Clause", "url": "https://github.com/r0x0r/pywebview", "note": "fourni"},
    {"nom": "hidapi (cython-hidapi)", "licence": "BSD", "url": "https://github.com/trezor/cython-hidapi", "note": "fourni"},
    {"nom": "pythonnet", "licence": "MIT", "url": "https://github.com/pythonnet/pythonnet", "note": "fourni"},
    {"nom": "clr_loader", "licence": "MIT", "url": "https://github.com/pythonnet/clr-loader", "note": "fourni"},
    {"nom": "proxy_tools", "licence": "MIT", "url": "https://github.com/jtushman/proxy_tools", "note": "fourni"},
    {"nom": "bottle", "licence": "MIT", "url": "https://bottlepy.org/", "note": "fourni"},
    {"nom": "cffi", "licence": "MIT-0", "url": "https://github.com/python-cffi/cffi", "note": "fourni"},
    {"nom": "pycparser", "licence": "BSD 3-Clause", "url": "https://github.com/eliben/pycparser", "note": "fourni"},
    {"nom": "typing_extensions", "licence": "PSF 2.0", "url": "https://github.com/python/typing_extensions", "note": "fourni"},
    {"nom": "sc2dsu", "licence": "MIT", "url": "https://github.com/KillerPixelCrew/sc2dsu", "note": "téléchargé par le setup"},
    {"nom": "FFmpeg (gyan.dev)", "licence": "GPL v3", "url": "https://ffmpeg.org/", "note": "téléchargé par le setup, non fourni"},
    {"nom": "MediaMTX", "licence": "MIT", "url": "https://github.com/bluenviron/mediamtx", "note": "téléchargé par le setup"},
    {"nom": "Inno Setup", "licence": "licence Inno Setup", "url": "https://jrsoftware.org/isinfo.php", "note": "fabrique le setup"},
]
LAUNCHER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _path(config_dir):
    return os.path.join(config_dir, FILE)


def load(config_dir=settings.CONFIG_DIR):
    """{"createur", "liens": [{"nom", "url"}], "error"} ; cree le fichier par defaut s'il manque."""
    path = _path(config_dir)
    if not os.path.exists(path):
        try:
            os.makedirs(config_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(DEFAULTS, f, ensure_ascii=False, indent=2)
                f.write("\n")
        except OSError:
            pass
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError:
        data, error = {}, None
    except ValueError as e:
        data, error = {}, "config/%s mal ecrit (%s) : liens non affiches" % (FILE, e)
    else:
        error = None
    if not isinstance(data, dict):
        data, error = {}, "config/%s mal ecrit : liens non affiches" % FILE
    links = []
    for item in data.get("liens") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if url.lower().startswith(("http://", "https://")):
            links.append({"nom": str(item.get("nom") or url).strip()[:40], "url": url})
    creator = str(data.get("createur") or DEFAULTS["createur"]).strip()[:40]
    official = [dict(l) for l in LIENS_OFFICIELS]
    seen = {l["url"].rstrip("/").lower() for l in official}
    links = official + [l for l in links if l["url"].rstrip("/").lower() not in seen]
    return {"createur": creator, "liens": links, "error": error, "version": version(config_dir),
            "licence": dict(LICENCE), "credits": [dict(c) for c in CREDITS]}


def version(config_dir=settings.CONFIG_DIR):
    """Date et heure du zip ami (version.txt, ecrit par faire_zip_ami.py, a cote de app.py) ; None hors zip."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(config_dir)), "version.txt"), encoding="utf-8") as f:
            return f.read().strip()[:40] or None
    except OSError:
        return None


def open_link(index, config_dir=settings.CONFIG_DIR):
    """Ouvre dans le navigateur le lien numero index du fichier (jamais une adresse venue de la page)."""
    links = load(config_dir)["liens"]
    try:
        url = links[int(index)]["url"]
    except (IndexError, TypeError, ValueError):
        return {"ok": False, "message": "lien introuvable"}
    webbrowser.open(url)
    return {"ok": True, "message": "lien ouvert dans le navigateur"}


def open_credit(index):
    """Ouvre la page officielle du credit numero index (-1 : la licence du lanceur)."""
    try:
        i = int(index)
        url = LICENCE["url"] if i == -1 else CREDITS[i]["url"]
        if i < -1:
            raise IndexError
    except (IndexError, TypeError, ValueError):
        return {"ok": False, "message": "lien introuvable"}
    webbrowser.open(url)
    return {"ok": True, "message": "lien ouvert dans le navigateur"}


def open_licences(launcher_dir=LAUNCHER_DIR):
    """Ouvre LICENCES_TIERCES.txt (texte complet) avec le programme de Windows pour les .txt."""
    path = os.path.join(launcher_dir, "LICENCES_TIERCES.txt")
    if not os.path.isfile(path):
        return {"ok": False, "message": "LICENCES_TIERCES.txt introuvable dans le dossier du lanceur"}
    try:
        os.startfile(path)
    except OSError as e:
        return {"ok": False, "message": "impossible d'ouvrir LICENCES_TIERCES.txt (%s)" % e}
    return {"ok": True, "message": "LICENCES_TIERCES.txt ouvert"}
