"""Etape 2 de l'installateur : paquet « ami » avec Python 3.13 embarque (pywebview + hidapi deja dedans).

Resultat : installateur\\sortie\\NetWiimote\\ (+ le meme en .zip) :
  NetWiimote\\            le lanceur en fichiers (comme le zip ami, SANS maquette\\) : « Mettre a jour » continue de marcher
  NetWiimote\\python\\    Python 3.13 embeddable officiel + Lib\\site-packages (pywebview, hidapi et leurs dependances)
  NetWiimote\\lancer_netwiimote.bat   lance python\\pythonw.exe app.py (le raccourci de l'installateur fera pareil)
Le lanceur (launcher\\) est seulement LU (engine/update_pack.build), jamais modifie ; son config\\ n'est pas copie.

Entrees (installateur\\travail\\, telechargees une fois) :
  telechargements\\python-3.13.17-embed-amd64.zip   (python.org, SHA-256 verifie ci-dessous)
  roues\\*.whl                                      (PyPI : pywebview 6.2.1, hidapi 0.15.0 et dependances)
Installation des roues SANS Internet (--no-index) par le pip du Python du systeme, en --target (aucun code execute).

Usage :  py faire_paquet_python.py [--hote ADRESSE]   (defaut : adresse vide, l'ami la tape)"""
import hashlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import time
import zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
LANCEUR = os.path.join(os.path.dirname(ICI), "launcher")
TRAVAIL = os.path.join(ICI, "travail")
SORTIE = os.path.join(ICI, "sortie")
NOM = "NetWiimote"
PY_ZIP = os.path.join(TRAVAIL, "telechargements", "python-3.13.17-embed-amd64.zip")
PY_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"   # page python.org 3.13.17
ROUES = os.path.join(TRAVAIL, "roues")
MODULES = ["pywebview==6.2.1", "hidapi==0.15.0"]
RETIRES = ("maquette/",)                       # inutile a un ami
PTH = "python313.zip\n.\nLib\\site-packages\n..\nimport site\n"   # .. = dossier du lanceur (app.py, engine)
LANCER = ('@echo off\r\nrem NetWiimote avec son Python embarque (dossier python\\).\r\ncd /d "%~dp0"\r\n'
          'start "" "%~dp0python\\pythonw.exe" "%~dp0app.py"\r\n')


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def charger_paquet():
    spec = importlib.util.spec_from_file_location("update_pack", os.path.join(LANCEUR, "engine", "update_pack.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(args):
    hote = args[args.index("--hote") + 1] if "--hote" in args else ""
    if sha256(PY_ZIP) != PY_SHA256:
        sys.exit("python embeddable : empreinte SHA-256 differente de celle de python.org, arret")
    dest = os.path.join(SORTIE, NOM)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    # 1) le lanceur, exactement le contenu du zip ami (sans maquette\)
    data, version, ident, n = charger_paquet().build(LANCEUR, hote)
    retires = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            rel = name.split("/", 1)[1]
            if not rel or rel.endswith("/"):
                continue
            if rel.startswith(RETIRES):
                retires += 1
                continue
            out = os.path.join(dest, *rel.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f:
                f.write(z.read(name))
    # 2) Python embarque + modules
    pydir = os.path.join(dest, "python")
    with zipfile.ZipFile(PY_ZIP) as z:
        z.extractall(pydir)
    with open(os.path.join(pydir, "python313._pth"), "w", newline="\n") as f:
        f.write(PTH)
    site = os.path.join(pydir, "Lib", "site-packages")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-index",
                        "--find-links", ROUES, "--only-binary=:all:", "--platform", "win_amd64", "--python-version", "3.13",
                        "--implementation", "cp", "--abi", "cp313", "--no-compile", "--target", site] + MODULES,
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("pip --target a echoue :\n" + r.stdout[-1500:] + r.stderr[-1500:])
    shutil.rmtree(os.path.join(site, "bin"), ignore_errors=True)   # scripts de pip : chemin du Python de CE PC dedans
    with open(os.path.join(pydir, "NETWIIMOTE_MODULES.txt"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("Python 3.13.17 embeddable (python.org) sha256 %s\n" % PY_SHA256)
        for w in sorted(os.listdir(ROUES)):
            f.write("%s sha256 %s\n" % (w, sha256(os.path.join(ROUES, w))))
    with open(os.path.join(dest, "lancer_netwiimote.bat"), "w", newline="") as f:
        f.write(LANCER)
    # 3) zip de controle
    zpath = os.path.join(SORTIE, "%s_paquet_%s.zip" % (NOM, time.strftime("%Y-%m-%d_%H%M")))
    total = 0
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, names in os.walk(dest):
            for nm in names:
                p = os.path.join(base, nm)
                z.write(p, os.path.join(NOM, os.path.relpath(p, dest)))
                total += os.path.getsize(p)
    print("lanceur : %d fichiers (version %s, id %s), retires : %d (maquette)" % (n, version, ident, retires))
    print("dossier : %s (%.1f Mo)" % (dest, total / 1e6))
    print("zip     : %s (%.1f Mo)" % (zpath, os.path.getsize(zpath) / 1e6))


if __name__ == "__main__":
    main(sys.argv[1:])
