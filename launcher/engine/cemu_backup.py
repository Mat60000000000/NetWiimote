"""Beta (installateur hote, etape 5b, 01/12/2026) : sauvegarde des profils de manettes de Cemu de l'hote.

Le Cemu modifie partage %APPDATA%\\Cemu avec le Cemu officiel ; le lanceur y reecrit des profils (« echanger »,
« vibrations »...). Au PREMIER lancement du lanceur hote (beta), on copie donc controllerProfiles\\ dans un dossier
date A COTE (%APPDATA%\\Cemu\\controllerProfiles_sauvegarde_NetWiimote_<date>), une seule fois :
  - jamais d'ecrasement : si le dossier existe deja, suffixe _2, _3... ; le dossier d'origine n'est que LU ;
  - fait une fois : marque dans config\\sauvegarde_profils_cemu.json (hote.json inchange) ; sans profil (Cemu jamais configure) :
    rien n'est fait ni marque, on reessaie au lancement suivant ;
  - erreur de copie : rien n'est marque (nouvel essai au lancement suivant), message d'erreur.
Bibliotheque standard seulement."""
import os
import shutil
import time

from . import settings

KEY = "cemu_profiles_backup"
MARK_FILE = "sauvegarde_profils_cemu.json"
PREFIX = "controllerProfiles_sauvegarde_NetWiimote_"


def _profiles(src):
    try:
        return [n for n in os.listdir(src) if n.lower().endswith(".xml") and os.path.isfile(os.path.join(src, n))]
    except OSError:
        return []


def _free_name(parent, stamp):
    base = os.path.join(parent, PREFIX + stamp)
    path, n = base, 1
    while os.path.exists(path):
        n += 1
        path = "%s_%d" % (base, n)
    return path


def backup_profiles(src, config_dir, mark_file=MARK_FILE, now=None):
    """{"done": bool, "path", "count", "message", "error", "already": bool}. src = dossier controllerProfiles."""
    data = settings.load(mark_file, {KEY: None}, config_dir)
    prev = data.get(KEY)
    if prev:
        return {"done": False, "already": True, "path": prev.get("path"), "count": prev.get("count", 0),
                "message": None, "error": None}
    files = _profiles(src)
    if not files:
        return {"done": False, "already": False, "path": None, "count": 0, "message": None, "error": None}
    t = time.localtime(now) if now is not None else time.localtime()
    dest = _free_name(os.path.dirname(os.path.abspath(src)), time.strftime("%Y-%m-%d_%Hh%M", t))
    try:
        shutil.copytree(src, dest)                      # dest n'existe pas : jamais d'ecrasement
        copied = _profiles(dest)
        if sorted(copied) != sorted(files):
            raise OSError("copie incomplete (%d sur %d profils)" % (len(copied), len(files)))
    except (OSError, shutil.Error) as e:
        return {"done": False, "already": False, "path": dest, "count": 0, "message": None,
                "error": "Sauvegarde des profils de manettes Cemu impossible : %s" % e}
    data[KEY] = {"path": dest, "count": len(files), "time": time.strftime("%Y-%m-%d %H:%M", t)}
    if not settings.save(mark_file, data, config_dir):
        return {"done": False, "already": False, "path": dest, "count": len(files), "message": None,
                "error": "Profils copiés dans %s, mais impossible de le noter (config)" % dest}
    return {"done": True, "already": False, "path": dest, "count": len(files), "error": None,
            "message": "Tes profils de manettes Cemu ont été sauvegardés dans %s" % dest}
