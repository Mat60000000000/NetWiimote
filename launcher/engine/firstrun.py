"""Premier lancement guide (etape A : choix de la page de depart seulement, pas encore d'ecran).

config/premier_lancement.json :
  {"a_faire": true}  ecrit par le setup unique sur une installation NEUVE (jamais par une mise a jour en un clic :
                     le paquet ami ne contient que launcher.json, ami.json et apropos.json) ;
  {"fait": true}     ecrit quand le guide est termine ou passe : il ne revient plus tout seul.
Le guide (ui/bienvenue.html) ne s'ouvre que si TOUT est vrai :
  - le fichier existe, est lisible et dit exactement "a_faire": true (et pas "fait": true) ;
  - aucun role n'est encore enregistre (config/launcher.json absent ou sans role) : une installation existante,
    meme reinstallee par-dessus, ne le voit jamais ;
  - la page ui/bienvenue.html existe (etape C) : tant qu'elle n'existe pas, rien ne change.
Le reste du temps, et a la moindre erreur : l'ancienne page (start.html, index.html ou friend.html).
beta.json n'est jamais lu ni ecrit ici : la case beta reste comme elle est."""
import json
import os

from . import settings

FILE = "premier_lancement.json"
PAGE = "bienvenue.html"
OLD_PAGES = {"host": "index.html", "friend": "friend.html", None: "start.html"}


def _read(config_dir):
    """Contenu du fichier (dict), ou None s'il manque, est illisible ou n'est pas un objet JSON."""
    try:
        with open(os.path.join(config_dir, FILE), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def to_do(config_dir=settings.CONFIG_DIR):
    """Vrai seulement si le setup a demande le guide et qu'il n'est pas encore fait."""
    data = _read(config_dir)
    return bool(data) and data.get("a_faire") is True and data.get("fait") is not True


def old_page(role):
    return OLD_PAGES.get(role, "start.html")


def start_page(config_dir=settings.CONFIG_DIR, ui_dir=None):
    """Nom de la page a ouvrir au demarrage. Jamais d'exception : en cas de doute, l'ancienne page."""
    try:
        role = settings.get_role(config_dir)
    except Exception:
        return "start.html"
    try:
        if role is None and to_do(config_dir) and ui_dir and os.path.isfile(os.path.join(ui_dir, PAGE)):
            return PAGE
    except Exception:
        pass
    return old_page(role)


def mark_done(config_dir=settings.CONFIG_DIR):
    """Guide termine ou passe (« Passer ») : {"fait": true}. Renvoie {"ok", "message"}."""
    ok = settings.save(FILE, {"fait": True}, config_dir)
    return {"ok": ok, "message": "premier lancement termine" if ok else "non enregistre (dossier config en lecture seule ?)"}
