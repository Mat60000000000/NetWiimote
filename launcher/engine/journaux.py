"""Etape 15 bis : journaux gardes sur le disque, dans config\\journaux\\ (config\\ n'entre dans aucun paquet).

  lanceur.txt   le lanceur lui-meme : sortie d'erreur + plantage Python non rattrape (trace complete)
  pont_N.txt    sortie du pont Wiimote N (ce qu'il ecrit, erreurs comprises) ; agent_dsu.txt pour l'agent DSU
A chaque (re)lancement, l'ancien fichier devient <nom>_precedent.txt (un seul precedent par journal).
Taille limitee (MAX_OCTETS par fichier) : au-dela, seule la fin est gardee.

GARDE-FOUS : rien ici ne leve jamais d'exception. Une erreur d'ecriture (disque plein, fichier verrouille, droits,
dossier introuvable) est ignoree en silence : le journal se coupe, le pont / l'agent / le lanceur continue. La derniere
erreur est seulement gardee dans .error (affichable). Le comportement des ponts ne change pas : seule leur sortie,
deja lue par le lanceur, est AUSSI ecrite ici."""
import os
import sys
import threading
import time
import traceback

DOSSIER = "journaux"
SUFFIXE = "_precedent"
MAX_OCTETS = 1_000_000        # par fichier ; au-dela on garde la derniere moitie
PRECEDENT_LIGNES = 30         # lignes du journal precedent d'un pont ajoutees au rapport (s'il contient une trace)


def dossier(config_dir):
    return os.path.join(config_dir, DOSSIER)


def chemin(config_dir, nom, precedent=False):
    return os.path.join(dossier(config_dir), nom + (SUFFIXE if precedent else "") + ".txt")


class Journal:
    """Un fichier de journal. write() n'echoue jamais (au pire le journal est coupe et .error est rempli)."""

    def __init__(self, config_dir, nom, max_octets=None, rotate=True):
        self.path = chemin(config_dir, nom)
        self.prev = chemin(config_dir, nom, True)
        self.max = max_octets or MAX_OCTETS
        self.error = None
        self.dead = False
        self._lock = threading.Lock()
        self._size = 0
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            if rotate and os.path.exists(self.path):
                os.replace(self.path, self.prev)          # un seul precedent : l'ancien precedent est remplace
            self._size = os.path.getsize(self.path) if os.path.exists(self.path) else 0
        except Exception as e:                            # disque, droits, fichier verrouille : on continue sans
            self._fail(e)

    def _fail(self, e):
        self.error = "journal %s : %s" % (os.path.basename(self.path), e)
        self.dead = True

    def write(self, text, stamp=True):
        if self.dead or not text:
            return
        if stamp:
            text = "".join("%s %s\n" % (time.strftime("%H:%M:%S"), l) for l in text.rstrip("\n").split("\n"))
        try:
            data = text.encode("utf-8", "replace")
            with self._lock:
                with open(self.path, "ab") as f:
                    f.write(data)
                self._size += len(data)
                if self._size > self.max:
                    self._trim()
        except Exception as e:
            self._fail(e)

    def _trim(self):
        """Garde la derniere moitie du fichier (coupe a une fin de ligne)."""
        with open(self.path, "rb") as f:
            data = f.read()
        keep = data[-(self.max // 2):]
        nl = keep.find(b"\n")
        if 0 <= nl < len(keep) - 1:
            keep = keep[nl + 1:]
        keep = ("%s ... debut du journal coupe (plus de %d octets)\n" % (time.strftime("%H:%M:%S"), self.max)).encode() + keep
        with open(self.path, "wb") as f:
            f.write(keep)
        self._size = len(keep)


class _Tee:
    """Flux de sortie : vers le flux d'origine (s'il existe) ET vers le journal. N'echoue jamais."""

    def __init__(self, orig, journal):
        self._orig, self._j, self._buf = orig, journal, ""

    def write(self, s):
        if self._orig is not None:
            try:
                self._orig.write(s)
            except Exception:
                pass
        try:
            self._buf += s
            if "\n" in self._buf:
                lines, self._buf = self._buf.rsplit("\n", 1)
                self._j.write(lines)
        except Exception:
            pass
        return len(s) if isinstance(s, str) else 0

    def flush(self):
        if self._orig is not None:
            try:
                self._orig.flush()
            except Exception:
                pass

    def isatty(self):
        return False


def trace(texte):
    """Beta : une ligne dans config\\journaux\\lanceur.txt, seulement si installer_lanceur() a tourne (beta cochee au
    demarrage du lanceur). Sinon rien. N'echoue jamais."""
    try:
        tee = sys.stderr
        if isinstance(tee, _Tee):
            tee._j.write(str(texte))
    except Exception:
        pass


def installer_lanceur(config_dir):
    """Appele au demarrage du lanceur : lanceur.txt (ancien -> lanceur_precedent.txt), sys.stderr et sys.stdout
    recopies dedans, plantages Python non rattrapes (fil principal et autres fils) ecrits avec la trace complete.
    Rend le Journal (ou None si tout a echoue) ; n'echoue jamais."""
    try:
        j = Journal(config_dir, "lanceur")
        j.write("=== lanceur demarre (pid %d, %s) ===" % (os.getpid(), time.strftime("%Y-%m-%d")))
        sys.stderr = _Tee(sys.stderr, j)
        sys.stdout = _Tee(sys.stdout, j)
        old_hook = sys.excepthook

        def hook(t, v, tb):
            j.write("PLANTAGE du lanceur :\n" + "".join(traceback.format_exception(t, v, tb)))
            try:
                old_hook(t, v, tb)
            except Exception:
                pass
        sys.excepthook = hook
        old_thook = threading.excepthook

        def thook(args):
            if args.exc_type is SystemExit:
                return
            j.write("PLANTAGE dans le fil %s :\n%s" % (getattr(args.thread, "name", "?"), "".join(
                traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))))
            try:
                old_thook(args)
            except Exception:
                pass
        threading.excepthook = thook
        return j
    except Exception:
        return None


def lire(path, max_octets=None):
    """Texte d'un journal ('' s'il n'existe pas ou est illisible)."""
    try:
        with open(path, "rb") as f:
            data = f.read()
        if max_octets and len(data) > max_octets:
            data = data[-max_octets:]
        return data.decode("utf-8", "replace")
    except Exception:
        return ""


def precedents(config_dir):
    """[(nom, texte)] des journaux precedents (lanceur d'abord, puis ponts, agent...), tries."""
    out = []
    try:
        names = sorted(os.listdir(dossier(config_dir)))
    except Exception:
        return out
    for n in names:
        if n.endswith(SUFFIXE + ".txt"):
            nom = n[:-len(SUFFIXE + ".txt")]
            out.append((nom, lire(os.path.join(dossier(config_dir), n))))
    out.sort(key=lambda x: (x[0] != "lanceur", x[0]))
    return out


def texte_precedents(config_dir):
    parts = ["== %s (lancement precedent) ==\n%s" % (nom, t.rstrip("\n") or "(vide)") for nom, t in precedents(config_dir)]
    return "\n\n".join(parts)


def plantages_ponts(config_dir, n=PRECEDENT_LIGNES):
    """Pour « Copier le rapport » : les n dernieres lignes du journal precedent de chaque pont, SEULEMENT s'il
    contient une trace de plantage (« Traceback »). '' sinon."""
    out = []
    for nom, t in precedents(config_dir):
        if nom.startswith("pont_") and "Traceback" in t:
            lines = t.rstrip("\n").split("\n")[-n:]
            out.append("")
            out.append("Journal precedent du %s (plantage, %d dernieres lignes) :" % (nom.replace("_", " "), len(lines)))
            out.extend("  " + l for l in lines)
    return "\n".join(out) + ("\n" if out else "")
