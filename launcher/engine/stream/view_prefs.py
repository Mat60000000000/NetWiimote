"""Reglages de la fenetre video de l'ami (TV et GamePad) gardes d'une ouverture a l'autre (22/12/2026).
Pour l'instant : afficher ou non les statistiques (bouton « i » ; masquees par defaut). Le mode « ecran propre » (F3)
n'est PAS garde : chaque ouverture repart en mode normal. Fichier dans la config de l'ami (config\\lecteur.json),
ecrit d'un coup. Ce module ne depend de rien (viewer_app.py le charge aussi tout seul)."""
import json
import os

FILE = "lecteur.json"
DEFAULTS = {"stats": False}


def load(path):
    """{"stats": bool} ; fichier absent ou illisible : reglages par defaut."""
    out = dict(DEFAULTS)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("stats"), bool):
            out["stats"] = data["stats"]
    except (OSError, ValueError, TypeError):
        pass
    return out


def save(path, **values):
    """Change seulement les cles connues ; garde les autres. True si ecrit."""
    data = load(path)
    for k, v in values.items():
        if k in DEFAULTS:
            data[k] = bool(v)
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
        return True
    except OSError:
        return False
