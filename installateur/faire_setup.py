"""Etape 3 : fabrique installateur\\sortie\\NetWiimote_Setup.exe (installateur « ami », Inno Setup portable).
1) refait le paquet (faire_paquet_python.py : lanceur en fichiers + Python embarque, sans maquette\\) ;
2) verifier_exclusions.py sur le paquet : ARRET si quelque chose d'interdit (config\\, otp.bin, seeprom.bin, mlc01, cle...) ;
3) compile NetWiimote_ami.iss avec outils\\InnoSetup6\\ISCC.exe (version = version.txt du paquet).
Le lanceur, Cemu et launcher\\config\\ sont seulement lus.  Usage :  py faire_setup.py"""
import os
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
PAQUET = os.path.join(ICI, "sortie", "NetWiimote")
ISCC = os.path.join(ICI, "outils", "InnoSetup6", "ISCC.exe")


def main():
    # Etape E du premier lancement guide (01/12/2026) : il n'y a plus qu'UN setup (NetWiimote_Setup.exe, fait par
    # faire_setup_hote.py). Ce script ecraserait ce setup unique par l'ancien setup ami : il s'arrete.
    sys.exit("faire_setup.py n'est plus utilise : lance  py faire_setup_hote.py  (setup unique NetWiimote_Setup.exe)")
    r = subprocess.run([sys.executable, os.path.join(ICI, "faire_paquet_python.py")])
    if r.returncode != 0:
        sys.exit("paquet : echec")
    r = subprocess.run([sys.executable, os.path.join(ICI, "verifier_exclusions.py"), PAQUET])
    if r.returncode != 0:
        sys.exit("verification d'exclusions : INTERDIT trouve, installateur NON construit")
    with open(os.path.join(PAQUET, "version.txt"), encoding="utf-8") as f:
        stamp = f.readline().strip()                      # « 2026-12-01 12:58 »
    d, t = stamp.split()
    ver = "%d.%d.%d.%d" % (int(d[:4]), int(d[5:7]), int(d[8:10]), int(t.replace(":", "")))
    r = subprocess.run([ISCC, "/Q", "/DAppVer=" + ver, "/DSource=" + PAQUET, os.path.join(ICI, "NetWiimote_ami.iss")])
    if r.returncode != 0:
        sys.exit("ISCC : echec (code %d)" % r.returncode)
    exe = os.path.join(ICI, "sortie", "NetWiimote_Setup.exe")
    print("installateur : %s (%.1f Mo, version %s)" % (exe, os.path.getsize(exe) / 1e6, ver))


if __name__ == "__main__":
    main()
