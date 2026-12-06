"""Paquet du lanceur ami : ce que contient le zip ami, sa version, son identifiant. Bibliotheque standard seulement
(aussi utilise par update_apply.py, le script de remplacement, et par faire_zip_ami.py hors du lanceur).

- content_id(dossier) : empreinte des fichiers du lanceur (12 caracteres) ; la meme chez l'hote et chez l'ami
  quand ils ont la meme version. On compare les versions avec elle (pas avec la date).
- stamp(dossier)      : date et heure du fichier le plus recent ("2026-11-26 22:05"), affichee comme version.
- build(dossier)      : le zip ami (fichiers du lanceur + config ami par defaut + notice + version.txt).
- UpdatePack          : cote hote, le zip de mise a jour tenu a jour (refait quand un fichier du lanceur change).

Protocole : PROTOCOL = numero du canal des roles de cette version. Un hote refuse les amis dont le protocole est
plus petit que MIN_PROTOCOL (mise a jour "obligatoire") ; sinon la mise a jour est "conseillee".
Pour rendre une mise a jour obligatoire : augmenter PROTOCOL et MIN_PROTOCOL ensemble."""
import fnmatch
import hashlib
import io
import json
import os
import threading
import time
import zipfile

PROTOCOL = 2
MIN_PROTOCOL = 1
DOSSIER = "NetWiimote_ami"                       # dossier racine dans le zip
DEFAULT_HOST = ""        # adresse de l'hote : plus pre-remplie (5d-bis), l'ami tape celle que l'hote lui donne
EXCLUS_DOSSIERS = {"config", "__pycache__", ".git", "ancienne_version", "maj_tmp", "outils"}   # outils : signature (5c)
EXCLUS_EXT = {".pyc", ".pyo", ".log", ".bak"}
EXCLUS_NOMS = {"installation.txt", "version.txt", "LISEZ_MOI.txt",   # journal, et fichiers ecrits par le zip lui-meme
               "SIGNATURE.json"}    # 5c : hors de l'empreinte qu'il protege ; ajoute a part dans le zip (build)
SIGNATURE = "SIGNATURE.json"
# a la RACINE seulement : propre a l'installation par le setup (Python embarque, sc2dsu telecharge, desinstalleur,
# raccourci de secours) ou inutile aux amis (maquette) : jamais dans le paquet, jamais copie, supprime ni compte dans
# l'empreinte (01/12/2026 : une mise a jour supprimait python\ et unins000.* d'une installation par le setup)
EXCLUS_RACINE_DOSSIERS = {"python", "sc2dsu", "maquette", "cemu", "tools"}   # cemu, tools : setup hote (5d)
EXCLUS_RACINE_MOTIFS = ("unins*.exe", "unins*.dat", "lancer_netwiimote.bat")


def excluded_at_root(name):
    """Vrai pour un fichier ou dossier de la racine du lanceur qui n'est pas « du lanceur » (voir ci-dessus)."""
    n = name.lower()
    return n in EXCLUS_RACINE_DOSSIERS or any(fnmatch.fnmatch(n, m) for m in EXCLUS_RACINE_MOTIFS)


# PARTOUT (pas seulement a la racine) : maquettes de conception et historiques de discussion, qui peuvent contenir des
# adresses IP, des noms de PC ou de comptes (01/12/2026 : launcher\maquette 1\ avec historique_*.txt etait compte dans
# le paquet ami). Jamais dans le paquet, le setup ni l'empreinte ; verifier_exclusions.py les refuse aussi.
PRIVES_MOTIFS = ("maquette*", "historique_*.txt")


def private_name(name):
    """Vrai pour un dossier ou fichier de conception (maquette*, historique_*.txt), a n'importe quel niveau."""
    n = name.lower()
    return any(fnmatch.fnmatch(n, m) for m in PRIVES_MOTIFS)
REQUIRED = ("app.py", "engine/friend.py", "engine/update_pack.py", "engine/updater.py", "update_apply.py",
            "lancer_launcher.bat", "INSTALLER_ET_JOUER.bat", "wiimote_bridge.py", "find_wiimotes.py", "ui/friend.html")

NOTICE = r"""NetWiimote - jouer a distance sur le Cemu de l'hote
====================================================
Cree par Mat60.

Tu joues avec ta manette (Steam Controller et/ou Wiimote) sur le Cemu de l'hote. Une fenetre te montre
l'image et le son : celle du GamePad si l'hote te le donne, sinon celle de la TV.

1) Une seule fois
   a. WireGuard : "Importer un tunnel depuis un fichier" avec le fichier .conf que L'HOTE T'A DONNE.
      Ne le partage avec personne.
   b. Dezippe ce dossier ou tu veux (par exemple sur le Bureau).

2) A chaque partie
   a. Active le tunnel WireGuard ("Activer").
   b. Branche ta manette (Steam Controller, et/ou Wiimote appairee en Bluetooth).
   c. Double-clique sur  INSTALLER_ET_JOUER.bat
      Si Windows affiche "Windows a protege votre ordinateur" : "Informations complementaires",
      puis "Executer quand meme".
      La PREMIERE fois, il installe tout seul ce qui manque (Python 3.13, sc2dsu, pywebview, hidapi) :
      patiente quelques minutes, et reponds "Oui" si Windows le demande. Les fois suivantes, le
      lanceur s'ouvre tout de suite.
   d. Dans la fenetre du lanceur :
        - Adresse de l'hote : celle que l'hote te donne (ex. 192.168.1.20)
        - Ton pseudo
        - Code de session : les 6 chiffres que l'hote te donne sur Discord (il change parfois)
      puis clique sur "Rejoindre".
   e. La fenetre s'ouvre toute seule : la TV, ou le GamePad quand l'hote te le donne (elle change toute seule).
      Choix "Je regarde" dans le lanceur : Auto (conseille), Toujours la TV, Seulement le GamePad.
      Pour la passer en fenetre normale : clique une fois dans l'image, puis touche F11
      (F11 de nouveau = plein ecran ; Echap = sortir du plein ecran).
      Case "Fluide" (cochee au depart) : image plus reguliere, environ 20 ms de retard en plus.
      Decoche-la si tu preferes le moins de retard possible.
      Le son se joue tout seul dans cette fenetre. Pour le couper : bouton "Son" en haut a droite
      de la fenetre, ou case "Son" dans le lanceur (le choix est garde).

Mises a jour
------------
 Quand l'hote a une version plus recente, le lanceur affiche "Mise a jour disponible" : clique sur
 "Mettre a jour". Il telecharge la nouvelle version chez l'hote, ferme tes manettes proprement, remplace
 ses fichiers (tes reglages sont gardes) et se relance tout seul. En cas de souci, l'ancienne version est
 remise automatiquement (copie dans le dossier "ancienne_version").

Si ca ne marche pas
-------------------
 - L'installation affiche "ECHEC" : envoie a l'hote le fichier installation.txt (dans ce dossier).
 - "code de session faux" : redemande le code a l'hote (il a peut-etre fait "Nouveau code").
 - "hote injoignable" : verifie que le tunnel WireGuard est active, et que l'hote a lance son lanceur.
 - "sc2dsu introuvable" juste apres l'installation : ferme le lanceur et relance INSTALLER_ET_JOUER.bat.
 - Windows demande d'"Autoriser" Python sur le reseau : tu peux cliquer "Annuler", ce n'est pas necessaire.
 - Pour savoir ce qui manque sans rien installer : "INSTALLER_ET_JOUER.bat --verifier" dans une invite de commandes.
 - Nouvelle version : FERME d'abord l'ancien lanceur (et sa fenetre noire), puis dezippe par-dessus ou dans un
   nouveau dossier et lance INSTALLER_ET_JOUER.bat DE CE DOSSIER. La version (date et heure) est ecrite en bas
   de la fenetre du lanceur : donne-la a l'hote si ca ne marche pas.
 - Sinon : fais une capture de la fenetre du lanceur et envoie-la a l'hote.
"""


def files(root):
    """[(chemin, nom relatif avec /)] des fichiers du lanceur (sans config, caches, sauvegardes), tries."""
    out = []
    top = os.path.normcase(os.path.abspath(root))
    for base, dirs, names in os.walk(root):
        at_root = os.path.normcase(os.path.abspath(base)) == top
        dirs[:] = sorted(d for d in dirs if d not in EXCLUS_DOSSIERS and not private_name(d)
                         and not (at_root and excluded_at_root(d)))
        for name in sorted(names):
            if os.path.splitext(name)[1].lower() in EXCLUS_EXT or ".bak" in name or ".avant" in name or name in EXCLUS_NOMS:
                continue
            if private_name(name) or (at_root and excluded_at_root(name)):
                continue
            path = os.path.join(base, name)
            out.append((path, os.path.relpath(path, root).replace(os.sep, "/")))
    return sorted(out, key=lambda x: x[1])


def content_id(root):
    h = hashlib.sha256()
    for path, rel in files(root):
        with open(path, "rb") as f:
            h.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(f.read()).digest())
    return h.hexdigest()[:12]


def stamp(root):
    newest = max((os.path.getmtime(p) for p, _ in files(root)), default=time.time())
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(newest))


def read_version(root):
    """Version affichee d'une installation (version.txt) ; None hors zip (dossier de l'hote)."""
    try:
        with open(os.path.join(root, "version.txt"), encoding="utf-8") as f:
            return f.read().strip().splitlines()[0][:40] or None
    except (OSError, IndexError):
        return None


def build(root, host=DEFAULT_HOST):
    """(octets du zip, version, identifiant, nombre de fichiers)."""
    version, ident = stamp(root), content_id(root)
    buf = io.BytesIO()
    n = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, rel in files(root):
            z.write(path, DOSSIER + "/" + rel)
            n += 1
        z.writestr(DOSSIER + "/config/launcher.json", json.dumps({"role": "friend"}, indent=2) + "\n")
        z.writestr(DOSSIER + "/config/ami.json", json.dumps({"host": host}, indent=2) + "\n")
        apropos = os.path.join(root, "config", "apropos.json")      # createur et liens (modifiable a la main)
        if os.path.isfile(apropos):
            z.write(apropos, DOSSIER + "/config/apropos.json")
        else:
            z.writestr(DOSSIER + "/config/apropos.json", json.dumps({"createur": "Mat60", "liens": []}, indent=2) + "\n")
        z.writestr(DOSSIER + "/LISEZ_MOI.txt", NOTICE.replace("\n", "\r\n").encode("utf-8-sig"))
        z.writestr(DOSSIER + "/version.txt", "%s\n%s\n" % (version, ident))
        sig = os.path.join(root, SIGNATURE)          # 5c : signature de cette version (verifiee par l'ami)
        if os.path.isfile(sig):
            z.write(sig, DOSSIER + "/" + SIGNATURE)
    data = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
    missing = [r for r in REQUIRED if DOSSIER + "/" + r not in names]
    if missing:
        raise ValueError("fichiers manquants dans le lanceur : %s" % ", ".join(missing))
    return data, version, ident, n


class UpdatePack:
    """Cote hote : zip de mise a jour du lanceur ami, refait quand un fichier change (verifie au plus toutes les 10 s)."""
    CHECK = 10.0

    def __init__(self, root):
        self.root = root
        self._lock = threading.Lock()
        self._checked = 0.0
        self._ident = None
        self._data = None
        self._info = None
        self.error = None

    def _refresh(self):
        now = time.monotonic()
        if self._data is not None and now - self._checked < self.CHECK:
            return
        self._checked = now
        try:
            ident = content_id(self.root)
            try:                                       # SIGNATURE.json hors de l'empreinte : suivi a part
                with open(os.path.join(self.root, SIGNATURE), "rb") as f:
                    sig = hashlib.sha256(f.read()).hexdigest()
            except OSError:
                sig = None
            if ident != self._ident or self._data is None or sig != getattr(self, "_sig", None):
                self._sig = sig
                data, version, ident, n = build(self.root)
                self._data, self._ident = data, ident
                self._info = {"version": version, "id": ident, "size": len(data),
                              "sha256": hashlib.sha256(data).hexdigest(), "protocol": PROTOCOL, "min_protocol": MIN_PROTOCOL,
                              # indication seulement (l'ami verifie lui-meme la signature apres le telechargement)
                              "signee": sig is not None}
            self.error = None
        except (OSError, ValueError) as e:
            self.error = str(e)

    def info(self):
        with self._lock:
            self._refresh()
            return dict(self._info) if self._info else None

    def data(self):
        with self._lock:
            self._refresh()
            return self._data
