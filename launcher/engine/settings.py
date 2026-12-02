"""Petits fichiers de reglages du lanceur dans le dossier config (ecrits d'un coup)."""
import json
import os

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")


def load(name, defaults, config_dir=CONFIG_DIR):
    data = dict(defaults)
    try:
        with open(os.path.join(config_dir, name), "r", encoding="utf-8") as f:
            stored = json.load(f)
        if isinstance(stored, dict):
            data.update({k: v for k, v in stored.items() if k in defaults})
    except (OSError, ValueError):
        pass
    return data


def save(name, data, config_dir=CONFIG_DIR):
    try:
        os.makedirs(config_dir, exist_ok=True)
        path = os.path.join(config_dir, name)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(path + ".tmp", path)
        return True
    except OSError:
        return False


def get_role(config_dir=CONFIG_DIR):
    role = load("launcher.json", {"role": None}, config_dir)["role"]
    return role if role in ("host", "friend") else None


def set_role(role, config_dir=CONFIG_DIR):
    if role not in ("host", "friend"):
        return {"ok": False, "message": "role inconnu : %s" % role}
    ok = save("launcher.json", {"role": role}, config_dir)
    return {"ok": ok, "message": "role enregistre" if ok else "role non enregistre (dossier config en lecture seule ?)"}
