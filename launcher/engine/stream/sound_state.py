"""Son de la fenetre d'un ecran diffuse, cote ami : coupe ou actif (actif par defaut).
Un petit fichier partage par le lanceur ami (case a cocher) et la fenetre (bouton « Son ») : changer l'un change l'autre,
sans rouvrir la fenetre. Ce module ne depend de rien (viewer_app.py le charge aussi tout seul)."""
import json
import os

FILE = "son.json"                 # meme reglage pour la fenetre TV et la fenetre GamePad (une seule ouverte a la fois)


def load(path):
    """Vrai si le son est coupe."""
    try:
        with open(path, encoding="utf-8") as f:
            return bool(json.load(f).get("muted", False))
    except (OSError, ValueError, AttributeError):
        return False


def save(path, muted):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"muted": bool(muted)}, f)
        os.replace(tmp, path)
        return True
    except OSError:
        return False
