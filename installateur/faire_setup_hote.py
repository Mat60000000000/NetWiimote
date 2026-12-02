"""Fabrique installateur\\sortie\\NetWiimote_Setup.exe : le setup UNIQUE (hote et ami ; etape 5d, unique depuis l'etape E
du premier lancement guide, Inno Setup portable). L'ancien setup ami separe (faire_setup.py) n'est plus construit ; les
anciens NetWiimote_Setup_Hote.exe de sortie\\ sont retires avant la construction.
1) refait le paquet du lanceur (faire_paquet_python.py -> sortie\\NetWiimote) et le paquet Cemu (faire_paquet_cemu.py
   -> sortie\\Cemu_hote, liste blanche, lanceur generique 0.0.0.0:26790, verifie) ;
2) prepare sortie\\NetWiimote_hote\\ = EXACTEMENT ce qui entre dans le setup : le lanceur + python\\ SANS config\\, sans
   les .bat et la notice du paquet ami, + cemu\\ (= Cemu_hote) ;
3) verifier_exclusions.py sur ce dossier : ARRET si quelque chose d'interdit (config\\, otp.bin, seeprom.bin, mlc01,
   cles, jeux, nom du compte Windows...) ; adresses IP : ARRET si l'une est dans un fichier de reglages (.json .bat
   .ini .yml .cfg .xml .txt), sinon signalee (exemples et valeurs par defaut dans le code du lanceur) ;
4) compile NetWiimote_hote.iss avec outils\\InnoSetup6\\ISCC.exe (version = version.txt du paquet).
ffmpeg, MediaMTX et sc2dsu ne sont PAS dans le setup : il les telecharge (version fixe, empreinte verifiee).
Le lanceur, Cemu_2.6_Net, launcher\\config\\ et %APPDATA%\\Cemu sont seulement lus.  Usage :  py faire_setup_hote.py"""
import os
import re
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
SORTIE = os.path.join(ICI, "sortie")
LANCEUR = os.path.join(SORTIE, "NetWiimote")
CEMU = os.path.join(SORTIE, "Cemu_hote")
PREPARE = os.path.join(SORTIE, "NetWiimote_hote")
ISCC = os.path.join(ICI, "outils", "InnoSetup6", "ISCC.exe")
# racine du paquet ami. Les deux .bat (lancer_launcher.bat, INSTALLER_ET_JOUER.bat) SONT installes depuis le correctif
# « Version orange » : ils comptent dans l'empreinte du lanceur (update_pack.content_id) ; sans eux, une installation par
# le setup n'avait jamais la meme empreinte que l'hote. Les deux gerent le Python embarque (python\pythonw.exe).
HORS_SETUP = {"config", "lisez_moi.txt"}
IP = re.compile(rb"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\d.])")
IP_NEUTRES = {b"0.0.0.0", b"127.0.0.1"}
REGLAGES = {".json", ".bat", ".cmd", ".ini", ".yml", ".yaml", ".cfg", ".xml", ".txt"}
CODE = {".py", ".js", ".html", ".css", ".md"}


def run(*args):
    r = subprocess.run([sys.executable] + list(args))
    return r.returncode


def preparer():
    if os.path.exists(PREPARE):
        shutil.rmtree(PREPARE)
    os.makedirs(PREPARE)
    for nm in os.listdir(LANCEUR):
        if nm.lower() in HORS_SETUP or nm.lower() == "cemu":
            continue
        s, d = os.path.join(LANCEUR, nm), os.path.join(PREPARE, nm)
        (shutil.copytree if os.path.isdir(s) else shutil.copy2)(s, d)
    shutil.copytree(CEMU, os.path.join(PREPARE, "cemu"))


def adresses():
    """(bloquantes, signalees) : [(fichier, ip, ligne)] des adresses IPv4 ecrites dans les fichiers texte."""
    bloque, signale = [], []
    for base, dirs, names in os.walk(PREPARE):
        if os.path.relpath(base, PREPARE).split(os.sep)[0] == "python":
            continue                                   # Python embarque officiel (python.org, PyPI)
        for nm in names:
            ext = os.path.splitext(nm)[1].lower()
            if ext not in REGLAGES and ext not in CODE:
                continue
            p = os.path.join(base, nm)
            with open(p, "rb") as f:
                lines = f.read().split(b"\n")
            for i, line in enumerate(lines, 1):
                for m in IP.finditer(line):
                    ip = m.group(0)
                    if ip in IP_NEUTRES or any(int(x) > 255 for x in m.groups()):
                        continue
                    e = (os.path.relpath(p, PREPARE), ip.decode(), i)
                    (bloque if ext in REGLAGES else signale).append(e)
    return bloque, signale


ANCIENS = ("NetWiimote_Setup_Hote.exe", "NetWiimote_Setup_Hote.sha256.txt")   # avant le setup unique


def main():
    for nm in ANCIENS:                                  # plus de setup hote ni de setup ami separes dans sortie
        p = os.path.join(SORTIE, nm)
        if os.path.isfile(p):
            os.remove(p)
            print("ancien fichier retire de sortie : %s" % nm)
    if run(os.path.join(ICI, "faire_paquet_python.py")) != 0:
        sys.exit("paquet du lanceur : echec")
    if run(os.path.join(ICI, "faire_paquet_cemu.py")) != 0:
        sys.exit("paquet Cemu : REFUSE ou echec, installateur NON construit")
    preparer()
    if run(os.path.join(ICI, "verifier_exclusions.py"), PREPARE) != 0:
        sys.exit("verification d'exclusions : INTERDIT trouve, installateur NON construit")
    if os.path.exists(os.path.join(PREPARE, "config")):
        sys.exit("config\\ present dans le dossier prepare : installateur NON construit")
    bloque, signale = adresses()
    if bloque:
        for e in bloque:
            print("   INTERDIT  %s : %s (ligne %d)" % e)
        sys.exit("adresse IP dans un fichier de reglages : installateur NON construit")
    if signale:
        print("adresses IP restantes dans le code (exemples neutres, reseaux prives generiques ; les adresses de ce PC et "
              "de ses amis sont INTERDITES par verifier_exclusions) :")
        for e in signale:
            print("   attention %s : %s (ligne %d)" % e)
    with open(os.path.join(PREPARE, "version.txt"), encoding="utf-8") as f:
        stamp = f.readline().strip()
    d, t = stamp.split()
    ver = "%d.%d.%d.%d" % (int(d[:4]), int(d[5:7]), int(d[8:10]), int(t.replace(":", "")))
    r = subprocess.run([ISCC, "/Q", "/DAppVer=" + ver, "/DSource=" + PREPARE, os.path.join(ICI, "NetWiimote_hote.iss")])
    if r.returncode != 0:
        sys.exit("ISCC : echec (code %d)" % r.returncode)
    exe = os.path.join(SORTIE, "NetWiimote_Setup.exe")
    print("installateur : %s (%.1f Mo, version %s)" % (exe, os.path.getsize(exe) / 1e6, ver))


if __name__ == "__main__":
    main()
