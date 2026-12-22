"""Etape 5a : paquet Cemu PROPRE pour l'installateur « hote » -> installateur\\sortie\\Cemu_hote\\ (+ zip de controle).

LISTE BLANCHE (rien d'autre n'est copie) :
  Cemu.exe                       le Cemu modifie (option --exe ; defaut : Cemu_2.6_Net\\Cemu.exe)
  resources\\                     traductions, polices (Cemu officiel 2.6)
  gameProfiles\\default\\          profils de jeux livres avec Cemu
  LICENSE.txt                    licence MPL-2.0 de Cemu (depot Patch\\Cemu)
  SOURCE.txt                     ce qui est modifie et ou trouver le code (obligation de la MPL)
  lancer_cemu_netwiimote.bat     lanceur generique : CEMU_NETWIIMOTE=0.0.0.0:26790 + les reglages actuels de l'hote
JAMAIS : otp.bin, seeprom.bin, keys.txt, mlc01\\, jeux, settings.xml, controllerProfiles\\, log*, shaderCache\\,
graphicPacks\\, Cemu.exe.bak.*, anciens_Cemu_exe\\, le .bat de l'hote (son adresse). Les donnees de l'hote (cles, jeux,
sauvegardes, profils de manettes) restent dans %APPDATA%\\Cemu, partage avec le Cemu officiel (decision du 01/12/2026).
Puis verifier_exclusions.py : code 1 (ARRET) si quelque chose d'interdit, ex. le nom du compte Windows dans Cemu.exe.
Ne modifie rien dans Cemu_2.6_Net ni dans le depot.  Usage :  py faire_paquet_cemu.py [--exe chemin\\Cemu.exe]"""
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
SOURCE_CEMU = os.path.join(RACINE, "Cemu_2.6_Net")
DEPOT = os.path.join(RACINE, "Patch", "Cemu")
SORTIE = os.path.join(ICI, "sortie", "Cemu_hote")

# etape 5b : le lanceur generique reprend les reglages (lignes « set CEMU_... ») du .bat de l'hote, SAUF son adresse :
# CEMU_NETWIIMOTE est toujours remplace par 0.0.0.0:26790 (toutes les cartes reseau)
BAT_HOTE = os.path.join(SOURCE_CEMU, "lancer_cemu_net_normal.bat")
ADRESSE = "0.0.0.0:26790"
LANCER_DEBUT = r"""@echo off
rem Cemu modifie NetWiimote : Wiimotes des amis par le reseau (UDP 26790, toutes les cartes reseau).
rem Les cles, les jeux et les sauvegardes restent dans le dossier habituel de Cemu (%APPDATA%\Cemu),
rem partage avec le Cemu officiel.
"""
LANCER_FIN = r"""cd /d "%~dp0"
start "" "%~dp0Cemu.exe"
"""
IP = re.compile(r"\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b")
IP_PERMISES = {"0.0.0.0", "127.0.0.1"}


def lanceur_generique(bat):
    """Texte du lanceur generique : les « set CEMU_* » du .bat de l'hote, adresse remplacee ; (texte, reglages)."""
    reglages = []
    with open(bat, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r"\s*set\s+(CEMU_[A-Z0-9_]+)=(.*?)\s*$", line, re.I)
            if not m:
                continue
            name, value = m.group(1).upper(), m.group(2)
            if name == "CEMU_NETWIIMOTE":
                value = ADRESSE
            reglages.append((name, value))
    if not any(n == "CEMU_NETWIIMOTE" for n, _ in reglages):
        reglages.insert(0, ("CEMU_NETWIIMOTE", ADRESSE))
    corps = "".join("set %s=%s\n" % (n, v) for n, v in reglages)
    return LANCER_DEBUT + corps + LANCER_FIN, reglages


def adresses_interdites(dossier):
    """[(fichier, ip)] des adresses IP ecrites dans les fichiers texte du paquet, hors 0.0.0.0 et 127.0.0.1."""
    out = []
    for base, _, names in os.walk(dossier):
        for nm in names:
            if os.path.splitext(nm)[1].lower() not in (".bat", ".txt", ".cmd", ".ini", ".xml", ".json"):
                continue
            p = os.path.join(base, nm)
            with open(p, encoding="utf-8", errors="replace") as f:
                for m in IP.finditer(f.read()):
                    if m.group(0) not in IP_PERMISES:
                        out.append((os.path.relpath(p, dossier), m.group(0)))
    return out

SOURCE_TXT = r"""Cemu modifie pour NetWiimote
============================
Base : Cemu 2.6 (https://github.com/cemu-project/Cemu), licence Mozilla Public License 2.0 (LICENSE.txt).
Modifications : Wiimotes par le reseau (NetWiimote), MotionPlus, pointeur IR, port de commandes du lanceur,
son et image vers le lanceur.
NetWiimote ne fournit ni jeux, ni cles, ni fichiers de console : chaque hote utilise les siens.

Code source
-----------
Depot       : https://github.com/Mat60000000000/Cemu
Branche     : motionplus-netwiimote
Tag         : netwiimote-2026.12.22b
Commit      : 11f7226f5b9c1d1d5c618c8dbf39c6b234bc8ceb
Base        : ac8379ba66e8d149564f003569d9441464e7b228 (Cemu officiel, branche main, 19/11/2026)
Comparer    : https://github.com/Mat60000000000/Cemu/compare/ac8379ba66e8...netwiimote-2026.12.22b

Fichiers modifies ou ajoutes par rapport a la base (51) :
  src/Cafe/CafeSystem.cpp
  src/Cafe/CafeSystem.h
  src/Cafe/HW/Espresso/Interpreter/PPCInterpreterHLE.cpp
  src/Cafe/IOSU/fsa/iosu_fsa.cpp
  src/Cafe/IOSU/fsa/iosu_fsa.h
  src/Cafe/OS/libs/padscore/padscore.cpp
  src/Cafe/OS/libs/padscore/padscore.h
  src/Cafe/OS/libs/vpad/vpad.cpp
  src/Cemu/Logging/CemuLogging.cpp
  src/audio/CMakeLists.txt
  src/audio/IAudioAPI.cpp
  src/audio/NetAudioAPI.cpp
  src/audio/NetAudioAPI.h
  src/gui/interface/WindowSystem.h
  src/gui/wxgui/GeneralSettings2.cpp
  src/gui/wxgui/MainWindow.cpp
  src/gui/wxgui/MainWindow.h
  src/gui/wxgui/input/InputSettings2.cpp
  src/gui/wxgui/input/panels/WiimoteInputPanel.cpp
  src/gui/wxgui/input/panels/WiimoteInputPanel.h
  src/gui/wxgui/wxWindowSystem.cpp
  src/input/CMakeLists.txt
  src/input/InputManager.cpp
  src/input/InputManager.h
  src/input/NetControl.cpp
  src/input/NetControl.h
  src/input/api/Controller.h
  src/input/api/DSU/DSUController.cpp
  src/input/api/DSU/DSUController.h
  src/input/api/DSU/DSUControllerProvider.cpp
  src/input/api/DSU/DSUControllerProvider.h
  src/input/api/DSU/DSUMessages.cpp
  src/input/api/DSU/DSUMessages.h
  src/input/api/Wiimote/NativeWiimoteController.cpp
  src/input/api/Wiimote/NativeWiimoteController.h
  src/input/api/Wiimote/WiimoteControllerProvider.cpp
  src/input/api/Wiimote/WiimoteControllerProvider.h
  src/input/api/Wiimote/WiimoteDevice.h
  src/input/api/Wiimote/WiimoteMessages.h
  src/input/api/Wiimote/net/NetWiimote.cpp
  src/input/api/Wiimote/net/NetWiimote.h
  src/input/emulated/EmulatedController.cpp
  src/input/emulated/EmulatedController.h
  src/input/emulated/VPADController.cpp
  src/input/emulated/VPADController.h
  src/input/emulated/WPADController.cpp
  src/input/emulated/WPADController.h
  src/input/emulated/WiimoteController.cpp
  src/input/emulated/WiimoteController.h
  src/input/motion/MotionSample.h
  src/input/motion/MplsSettings.h

Compilation
-----------
Cemu.exe de ce paquet = ce commit, compile en Release par installateur\compiler_cemu_propre.bat :
copie neutre du depot dans C:\NWBuild\Cemu, Visual Studio (x64), cmake -G Ninja -DCMAKE_BUILD_TYPE=Release,
bibliotheques vcpkg recompilees sans cache (VCPKG_BINARY_SOURCES=clear), puis cmake --build out\build\Release.
"""


def copier_arbre(src, dst):
    n = 0
    for base, _, names in os.walk(src):
        for nm in names:
            s = os.path.join(base, nm)
            d = os.path.join(dst, os.path.relpath(s, src))
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(s, d)
            n += 1
    return n


def main(args):
    exe = os.path.abspath(args[args.index("--exe") + 1]) if "--exe" in args else os.path.join(SOURCE_CEMU, "Cemu.exe")
    if not os.path.isfile(exe):
        sys.exit("Cemu.exe introuvable : %s" % exe)
    if os.path.exists(SORTIE):
        shutil.rmtree(SORTIE)
    os.makedirs(SORTIE)
    shutil.copy2(exe, os.path.join(SORTIE, "Cemu.exe"))
    n_res = copier_arbre(os.path.join(SOURCE_CEMU, "resources"), os.path.join(SORTIE, "resources"))
    n_gp = copier_arbre(os.path.join(SOURCE_CEMU, "gameProfiles", "default"), os.path.join(SORTIE, "gameProfiles", "default"))
    shutil.copy2(os.path.join(DEPOT, "LICENSE.txt"), os.path.join(SORTIE, "LICENSE.txt"))
    with open(os.path.join(SORTIE, "SOURCE.txt"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(SOURCE_TXT)
    bat = args[args.index("--bat") + 1] if "--bat" in args else BAT_HOTE
    texte, reglages = lanceur_generique(bat)
    with open(os.path.join(SORTIE, "lancer_cemu_netwiimote.bat"), "w", encoding="ascii", newline="\r\n") as f:
        f.write(texte)
    print("Cemu.exe : %s (%.1f Mo)" % (exe, os.path.getsize(exe) / 1e6))
    print("resources : %d fichiers ; gameProfiles\\default : %d fichiers" % (n_res, n_gp))
    print("lanceur generique (reglages de %s) : %s" % (os.path.basename(bat), ", ".join("%s=%s" % r for r in reglages)))
    ips = adresses_interdites(SORTIE)
    if ips:
        print("\nPAQUET CEMU REFUSE : adresse(s) IP personnelle(s) : %s" % ips)
        return 1
    r = subprocess.run([sys.executable, os.path.join(ICI, "verifier_exclusions.py"), SORTIE])
    if r.returncode != 0:
        print("\nPAQUET CEMU REFUSE : quelque chose d'interdit (voir ci-dessus). Zip non fabrique.")
        return 1
    zpath = os.path.join(ICI, "sortie", "Cemu_hote_%s.zip" % time.strftime("%Y-%m-%d_%H%M"))
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, names in os.walk(SORTIE):
            for nm in names:
                p = os.path.join(base, nm)
                z.write(p, os.path.join("Cemu_hote", os.path.relpath(p, SORTIE)))
    print("zip : %s (%.1f Mo)" % (zpath, os.path.getsize(zpath) / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
