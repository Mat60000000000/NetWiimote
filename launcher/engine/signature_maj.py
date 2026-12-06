"""Signature des mises a jour NetWiimote : format de SIGNATURE.json et verification (etape 5 de la publication).

Copie de installateur\\outils\\signature (5a/5b) dans engine\\ (etape 5c), avec ed25519.py. Ce fichier ne contient AUCUNE cle privee ; seulement les cles PUBLIQUES officielles et la liste noire.

SIGNATURE.json (a la racine du lanceur, EXCLU de l'empreinte qu'il protege) :
  {"format": 1, "version": "AAAA-MM-JJ HH:MM", "contenu_sha256": <64 hex>, "cle": <cle publique, 64 hex>,
   "signature": <128 hex>}
Message signe = DOMAINE + JSON trie et compact de {format, version, contenu_sha256} (la cle signe aussi son nom
via Ed25519). contenu_sha256 = meme calcul que update_pack.content_id, mais en entier (64 caracteres au lieu de 12) :
sha256 de (nom relatif + \\0 + sha256 du fichier) pour chaque fichier de update_pack.files(), sauf SIGNATURE.json.
Sans SIGNATURE.json dans le lanceur, content_hash(...)[:12] == update_pack.content_id(...).

check() rend un etat, JAMAIS un blocage (decision : simple avertissement) :
  "officielle" : signee par une cle officielle non revoquee, contenu identique ;
  "test"       : pas de SIGNATURE.json (versions de developpement de l'hote) -> message discret ;
  "fausse"     : SIGNATURE.json present mais illisible, cle inconnue ou revoquee, contenu modifie, signature fausse
                 -> avertissement avec « Mettre a jour quand meme ».
  + "plus_ancienne" : la version signee est plus ancienne que la version signee installee -> avertissement."""
import hashlib
import json
import os
import re

try:
    from . import ed25519                     # dans launcher\engine (5c/5d)
except ImportError:
    import ed25519                            # dans installateur\outils\signature (outil de signature, bancs)

FORMAT = 1
NOM = "SIGNATURE.json"
DOMAINE = b"NetWiimote mise a jour signee v1\n"
# cle publique officielle de NetWiimote (hex, 64 caracteres ; la cle privee reste sur la cle USB de l'auteur)
CLES_OFFICIELLES = ["4412ae1d85ee4b454588e5549afb6db04da0d7cc7c141cce035a9f3dea97e761"]
# liste noire : cles publiques perdues ou volees (hex). Vide au depart. Une cle ici est refusee meme si officielle.
CLES_REVOQUEES = []
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HEX128 = re.compile(r"^[0-9a-f]{128}$")
_VERSION = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}):(\d{2}))?$")


def content_hash(root, files_fn):
    """Empreinte complete du lanceur (files_fn = update_pack.files), SIGNATURE.json exclu."""
    h = hashlib.sha256()
    for path, rel in files_fn(root):
        if rel == NOM:
            continue
        with open(path, "rb") as f:
            h.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def version_key(v):
    """« AAAA-MM-JJ[ HH:MM] » -> tuple comparable ; None si autre chose."""
    m = _VERSION.match(v) if isinstance(v, str) else None
    if not m:
        return None
    return tuple(int(x or 0) for x in m.groups())


def message(version, contenu):
    data = json.dumps({"format": FORMAT, "version": version, "contenu_sha256": contenu}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=True)
    return DOMAINE + data.encode("ascii")


def make(seed, root, version, files_fn):
    """Dictionnaire SIGNATURE.json pour le dossier root (utilise par l'outil de signature seulement)."""
    if version_key(version) is None:
        raise ValueError("version attendue : AAAA-MM-JJ HH:MM")
    contenu = content_hash(root, files_fn)
    pub = ed25519.public_key(seed)
    sig = ed25519.sign(seed, message(version, contenu))
    return {"format": FORMAT, "version": version, "contenu_sha256": contenu, "cle": pub.hex(), "signature": sig.hex()}


def read(root):
    """SIGNATURE.json du dossier : (dict, None), (None, "absent") ou (None, "illisible")."""
    path = os.path.join(root, NOM)
    if not os.path.isfile(path):
        return None, "absent"
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return (data, None) if isinstance(data, dict) else (None, "illisible")
    except (OSError, ValueError):
        return None, "illisible"


def check(root, files_fn, installed=None, trusted=None, revoked=None):
    """Etat de la version du dossier root. installed = SIGNATURE.json (dict) de la version installee, ou None."""
    trusted = CLES_OFFICIELLES if trusted is None else trusted
    revoked = CLES_REVOQUEES if revoked is None else revoked
    out = {"etat": "fausse", "raison": "", "version": None, "plus_ancienne": False}
    sig, err = read(root)
    if err == "absent":
        out.update(etat="test", raison="version de test de l'hote (non signee)")
        return out
    if sig is None:
        out["raison"] = "fichier de signature illisible"
        return out
    version, contenu, cle, signature = (sig.get(k) for k in ("version", "contenu_sha256", "cle", "signature"))
    if (sig.get("format") != FORMAT or version_key(version) is None or not isinstance(contenu, str)
            or not isinstance(cle, str) or not isinstance(signature, str) or not _HEX64.match(contenu)
            or not _HEX64.match(cle) or not _HEX128.match(signature)):
        out["raison"] = "fichier de signature mal forme"
        return out
    out["version"] = version
    if cle in revoked:
        out["raison"] = "signee avec une cle retiree (perdue ou volee)"
        return out
    if cle not in trusted:
        out["raison"] = "signee avec une cle inconnue (pas celle de NetWiimote)"
        return out
    if not ed25519.verify(bytes.fromhex(cle), message(version, contenu), bytes.fromhex(signature)):
        out["raison"] = "signature fausse"
        return out
    try:
        actual = content_hash(root, files_fn)
    except OSError:
        out["raison"] = "fichiers illisibles"
        return out
    if actual != contenu:
        out["raison"] = "fichiers modifies apres la signature"
        return out
    out.update(etat="officielle", raison="version officielle signee")
    if isinstance(installed, dict):
        a, b = version_key(version), version_key(installed.get("version"))
        if a is not None and b is not None and a < b:
            out["plus_ancienne"] = True
            out["raison"] = "version officielle, mais plus ancienne que la tienne (%s)" % installed.get("version")
    return out
