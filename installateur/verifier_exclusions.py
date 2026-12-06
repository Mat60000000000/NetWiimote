"""Verifie qu'un paquet NetWiimote (dossier ou .zip) ne contient RIEN de prive ou d'interdit avant publication.

Usage :  py verifier_exclusions.py <dossier ou fichier.zip> [autres...]
Sortie : la liste des problemes (chemin + raison, JAMAIS le contenu des fichiers) ; code 0 = propre, 1 = interdit trouve.

Interdit (bloque la publication) :
  - fichiers de console Wii U : otp.bin, seeprom.bin, keys.txt, dossier mlc01 ;
  - jeux / images de jeux : .wud .wux .wua .rpx .rpl .iso .wbfs .rvz .nsp .xci, title.tik / title.tmd, un dossier
    de jeu (code + content + meta) ;
  - cles et certificats : .key .pem .pfx .p12 .crt, .conf/.ini/.txt contenant une cle WireGuard (ligne « PrivateKey » suivie d'un signe egal) ou
    « BEGIN ... PRIVATE KEY » ;
  - config\\ du lanceur (code de session, reglages hote, noms, profils, pare-feu...), SAUF les 3 fichiers que le
    paquet ami ajoute expres : config/launcher.json, config/ami.json, config/apropos.json ;
  - le code de session actuel de l'hote (lu dans launcher\\config\\session.json, jamais affiche) ecrit dans un fichier ;
  - dossiers de sauvegardes, journaux de Cemu (log.txt), settings.xml de Cemu.
  - (5b) signature des publications : dossier « outils » (installateur\\outils : signature, Inno Setup), signer.py,
    COMMENT_SIGNER.txt, tout fichier « cle_privee* », et tout fichier texte contenant l'entete d'une cle privee
    NetWiimote (meme renomme). SIGNATURE.json (public) reste permis.
  - (5c) dossier « launcher_travail » (copie de travail du lanceur, a cote de launcher\\).
  - (5d-bis) dans un fichier texte : une adresse IP de ce PC, une adresse ecrite dans launcher\\config (amis, hote),
    ou toute adresse des reseaux « en plus » / WireGuard du pare-feu (config\\pare-feu_reseaux.json). Un exemple
    neutre (ex. 192.168.1.20) reste permis.
  - binaires (.exe .dll .pyd .lib .so .sys) contenant le NOM DU COMPTE Windows ou un chemin « \\Downloads\\ »
    (texte simple ou UTF-16 ; ex. chemins de compilation gardes dans Cemu.exe) ; meme regle pour les .pdb.
A surveiller (signale, ne bloque pas) : __pycache__, .bak, chemin « C:\\Users\\<nom> » ecrit dans un fichier texte,
chemins de compilation dans un binaire (buildtrees, vcpkg, CemuSrc, « Cemu Test Claude »...).
Ne modifie rien."""
import fnmatch
import io
import json
import os
import re
import sys
import zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
SESSION = os.path.join(os.path.dirname(ICI), "launcher", "config", "session.json")

NOMS_INTERDITS = {"otp.bin": "fichier de console Wii U", "seeprom.bin": "fichier de console Wii U",
                  "keys.txt": "cles Wii U", "title.tik": "ticket de jeu", "title.tmd": "fichier de jeu",
                  "log.txt": "journal (chemins, adresses)", "settings.xml": "reglages Cemu (chemins personnels)"}
EXT_INTERDITES = {".wud": "image de jeu", ".wux": "image de jeu", ".wua": "archive de jeu", ".rpx": "executable de jeu",
                  ".rpl": "bibliotheque de jeu", ".iso": "image disque", ".wbfs": "image de jeu", ".rvz": "image de jeu",
                  ".nsp": "jeu", ".xci": "jeu", ".key": "cle privee", ".pem": "cle / certificat", ".pfx": "certificat",
                  ".p12": "certificat", ".crt": "certificat (souvent avec sa cle)"}
DOSSIERS_INTERDITS = {"mlc01": "dossier de console Wii U (jeux, sauvegardes, cles)", "sauvegardes": "sauvegardes",
                      "anciens_cemu_exe": "anciens executables",
                      "outils": "outils de l'installateur (signature des publications, Inno Setup)",
                      "launcher_travail": "copie de travail du lanceur (pas encore une version a publier)"}
# 5b : outil de signature et cle privee des publications (jamais dans un paquet, un setup ou une mise a jour)
NOMS_SIGNATURE = {"signer.py": "outil de signature des publications", "comment_signer.txt": "notice de signature (privee)"}
CLE_NW = re.compile(rb"NETWIIMOTE-CLE-" rb"PRIVEE")
CONFIG_PERMIS = {"config/launcher.json", "config/ami.json", "config/apropos.json"}
# maquettes de conception et historiques de discussion (01/12/2026) : INTERDITS a n'importe quel niveau, dossier ou
# fichier (ils peuvent contenir des adresses IP, des noms de PC ou de comptes)
PRIVES_MOTIFS = ("maquette*", "historique_*.txt")


def is_private(part):
    return any(fnmatch.fnmatch(part.lower(), m) for m in PRIVES_MOTIFS)
TEXTE = {".txt", ".json", ".conf", ".ini", ".yml", ".yaml", ".py", ".js", ".html", ".css", ".bat", ".ps1", ".md", ".xml", ".cfg"}
CLE = re.compile(rb"PrivateKey\s*=|BEGIN [A-Z ]*PRIVATE KEY")
BINAIRE = {".exe", ".dll", ".pyd", ".lib", ".so", ".sys", ".pdb"}
COMPTE = (os.environ.get("USERNAME") or os.path.basename(os.environ.get("USERPROFILE", "")) or "").strip()
COMPILATION = (r"\buildtrees" + "\\", r"\vcpkg\packages" + "\\", "vcpkg_installed", r"\Patch\Cemu" + "\\", "CemuSrc",
               "Cemu Test Claude", r"\out\build" + "\\")


def motif(texte):
    """Expression (octets) qui trouve texte sans tenir compte de la casse, en ASCII et en UTF-16LE."""
    def un(c):
        if c.isalpha():
            return b"[" + re.escape(c.lower().encode()) + re.escape(c.upper().encode()) + b"]"
        return re.escape(c.encode())
    return re.compile(b"".join(un(c) for c in texte) + b"|" + b"".join(un(c) + b"\x00" for c in texte))


M_COMPTE = motif(COMPTE) if len(COMPTE) >= 3 else None
M_DOWNLOADS = motif(r"\Downloads" + "\\")
M_COMPIL = [motif(t) for t in COMPILATION]
USER_PATH = re.compile(rb"[A-Za-z]:\\\\?Users\\\\?(?!Public|Default)[^\\\"'\s<>]+", re.I)


CONFIG_LANCEUR = os.path.join(os.path.dirname(ICI), "launcher", "config")
IPV4 = re.compile(rb"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")


def _ip(text):
    import ipaddress
    try:
        a = ipaddress.ip_address(text.decode() if isinstance(text, bytes) else text)
    except ValueError:
        return None
    return a if a.version == 4 and not a.is_loopback and not a.is_unspecified else None


def adresses_perso():
    """(adresses exactes, reseaux) a ne JAMAIS publier (5d-bis) : adresses de ce PC, adresses ecrites dans le config du
    lanceur (amis, hote...), reseaux « en plus » / WireGuard du pare-feu (toute adresse dedans). Lu, jamais affiche."""
    import ipaddress
    import socket
    ips, nets = set(), set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            a = _ip(info[4][0])
            if a and a.is_private:
                ips.add(a)
    except OSError:
        pass
    if os.path.isdir(CONFIG_LANCEUR):
        for nm in os.listdir(CONFIG_LANCEUR):
            p = os.path.join(CONFIG_LANCEUR, nm)
            if not os.path.isfile(p) or os.path.splitext(nm)[1].lower() not in (".json", ".txt", ".yml"):
                continue
            try:
                data = open(p, "rb").read()
            except OSError:
                continue
            for m in IPV4.finditer(data):
                a = _ip(m.group(0))
                if a and a.is_private and not str(a).endswith(".0"):
                    ips.add(a)
        try:
            with open(os.path.join(CONFIG_LANCEUR, "pare-feu_reseaux.json"), encoding="utf-8") as f:
                fw = json.load(f)
            for n in list(fw.get("extra") or []) + list(fw.get("wireguard_seen") or []):
                try:
                    nets.add(ipaddress.ip_network(n, strict=False))
                except ValueError:
                    pass
        except (OSError, ValueError):
            pass
    return ips, nets


IPS_PERSO, NETS_PERSO = adresses_perso()


def adresse_perso(data):
    """Numero de la premiere ligne contenant une adresse personnelle (voir adresses_perso), sinon 0."""
    if not IPS_PERSO and not NETS_PERSO:
        return 0
    for m in IPV4.finditer(data):
        a = _ip(m.group(0))
        if a and (a in IPS_PERSO or any(a in n for n in NETS_PERSO)):
            return data.count(b"\n", 0, m.start()) + 1
    return 0


def session_code():
    try:
        with open(SESSION, encoding="utf-8") as f:
            code = str(json.load(f).get("code") or "")
        return code.encode() if len(code) == 6 and code.isdigit() else None
    except (OSError, ValueError):
        return None


def entries(target):
    """[(chemin relatif avec /, lecteur d'octets)] d'un dossier ou d'un zip."""
    if os.path.isdir(target):
        out = []
        for base, dirs, names in os.walk(target):
            for n in names:
                p = os.path.join(base, n)
                out.append((os.path.relpath(p, target).replace(os.sep, "/"), (lambda p=p: open(p, "rb").read())))
            for d in dirs:
                out.append((os.path.relpath(os.path.join(base, d), target).replace(os.sep, "/") + "/", None))
        return out
    z = zipfile.ZipFile(target)
    out = [(n, (lambda n=n: z.read(n))) for n in z.namelist() if not n.endswith("/")]
    dirs = {"/".join(n.split("/")[:i]) + "/" for n in z.namelist() for i in range(1, n.count("/") + 1)}
    return out + [(d, None) for d in dirs]


def check(target):
    code = session_code()
    bad, warn = [], []
    items = entries(target)
    # racine commune d'un zip (« NetWiimote_ami/... ») : les regles s'appliquent sous ce dossier
    names = [n for n, _ in items]
    tops = {n.split("/")[0] for n in names}
    root = (tops.pop() + "/") if len(tops) == 1 and all("/" in n for n in names) else ""
    game_dirs = {}
    for name, read in items:
        rel = name[len(root):] if root and name.startswith(root) else name
        parts = [p for p in rel.lower().split("/") if p]
        if not parts:
            continue
        if any(is_private(x) for x in parts[:-1]):
            continue                                      # deja signale par son dossier
        if is_private(parts[-1]):
            bad.append((name, "maquette ou historique de conception (adresses, noms de PC possibles)"))
            continue
        if read is None:                                  # dossier
            if parts[-1] in DOSSIERS_INTERDITS and not any(p in DOSSIERS_INTERDITS for p in parts[:-1]):
                bad.append((name, DOSSIERS_INTERDITS[parts[-1]]))   # le dossier interdit seul (pas chaque sous-dossier)
            if parts[-1] in ("code", "content", "meta"):
                game_dirs.setdefault("/".join(parts[:-1]), set()).add(parts[-1])
            continue
        base, ext = parts[-1], os.path.splitext(parts[-1])[1]
        if any(p in DOSSIERS_INTERDITS for p in parts[:-1]):
            continue                                      # deja signale par son dossier
        if base in NOMS_SIGNATURE:
            bad.append((name, NOMS_SIGNATURE[base]))
        elif base.startswith("cle_privee"):
            bad.append((name, "cle privee de signature des publications"))
        if base in NOMS_INTERDITS:
            bad.append((name, NOMS_INTERDITS[base]))
        elif ext in EXT_INTERDITES:
            bad.append((name, EXT_INTERDITES[ext]))
        elif parts[0] == "config" and "/".join(parts) not in CONFIG_PERMIS:
            bad.append((name, "config du lanceur (code de session, reglages...)"))
        if base == "__pycache__" or "__pycache__" in parts or ".bak" in base:
            warn.append((name, "fichier inutile (cache / ancienne copie)"))
        if ext in BINAIRE:
            try:
                data = read()
            except OSError:
                continue
            n = len(M_COMPTE.findall(data)) if M_COMPTE else 0
            if n:
                bad.append((name, "binaire contenant le nom du compte Windows (%d fois)" % n))
            n = len(M_DOWNLOADS.findall(data))
            if n:
                bad.append((name, "binaire contenant un chemin \\Downloads\\ (%d fois)" % n))
            n = sum(len(m.findall(data)) for m in M_COMPIL)
            if n:
                warn.append((name, "binaire contenant des chemins de compilation (%d)" % n))
            if ext == ".pdb":
                warn.append((name, "symboles de debogage (inutiles pour jouer)"))
            continue
        if ext in TEXTE or base in ("wg0.conf",):
            try:
                data = read()
            except OSError:
                continue
            if CLE.search(data):
                bad.append((name, "contient une cle privee (WireGuard ou TLS)"))
            if CLE_NW.search(data):
                bad.append((name, "contient une cle privee de signature NetWiimote"))
            if code and code in data and "/".join(parts) not in CONFIG_PERMIS:
                bad.append((name, "contient le code de session actuel"))
            if USER_PATH.search(data):
                warn.append((name, "contient un chemin C:\\Users\\<nom> (nom de compte Windows)"))
            n = adresse_perso(data)
            if n:
                bad.append((name, "adresse IP de ce PC, d'un ami ou du reseau WireGuard / en plus (ligne %d)" % n))
    for d, kids in game_dirs.items():
        if {"code", "content", "meta"} <= kids:
            bad.append((root + d + "/", "dossier de jeu (code + content + meta)"))
    return sorted(set(bad)), sorted(set(warn))


def main(args):
    if not args:
        print(__doc__)
        return 2
    worst = 0
    for t in args:
        if not os.path.exists(t):
            print("== %s : introuvable" % t)
            worst = max(worst, 2)
            continue
        bad, warn = check(t)
        print("== %s : %s" % (t, "INTERDIT (%d)" % len(bad) if bad else "propre"))
        for n, why in bad:
            print("   INTERDIT  %s  -> %s" % (n, why))
        for n, why in warn:
            print("   attention %s  -> %s" % (n, why))
        worst = max(worst, 1 if bad else 0)
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
