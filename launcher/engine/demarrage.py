"""Beta (etape 11) : « Lancer NetWiimote au demarrage de Windows ».

Une seule entree, pour l'utilisateur courant seulement : HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run,
valeur « NetWiimote » (pas de droits administrateur, rien pour tous les utilisateurs). Ecrite ou retiree SEULEMENT
par la case de l'onglet Avance (set). state() relit toujours le registre : une entree retiree a la main dans Windows
decoche la case ; une entree qui ne pointe plus vers CE lanceur (dossier deplace, autre installation) est signalee
« perimee » et la page propose de la reecrire.
Commande : "<pythonw.exe>" "<dossier du lanceur>\\app.py" --demarrage-windows. L'option dit au lanceur qu'il a ete
ouvert par Windows : il s'ouvre seulement (pas de relais DSU ni de sc2dsu relances tout seuls ; il ne lance jamais
Cemu, ni un pont Wiimote, ni une session : ceux-la demandent toujours un clic).
Registre remplacable (parametre reg) : les bancs passent un faux, jamais le vrai registre."""
import os
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "NetWiimote"
FLAG = "--demarrage-windows"
LAUNCHER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class WinReg:
    """Le vrai registre (HKCU seulement)."""
    def __init__(self, key=RUN_KEY):
        self.key = key

    def get(self, name):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key) as k:
                v, _ = winreg.QueryValueEx(k, name)
                return v if isinstance(v, str) else None
        except OSError:
            return None

    def set(self, name, value):
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, self.key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)

    def delete(self, name):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, name)
        except FileNotFoundError:
            pass


def pythonw(exe=None):
    """pythonw.exe a cote de l'interpreteur qui fait tourner le lanceur (pas de fenetre noire), sinon celui-ci."""
    exe = exe or sys.executable
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return w if os.path.isfile(w) else exe


def command(launcher_dir=None, exe=None):
    app = os.path.join(launcher_dir or LAUNCHER_DIR, "app.py")
    return '"%s" "%s" %s' % (pythonw(exe), app, FLAG)


def state(reg=None, launcher_dir=None, exe=None):
    """{"on": entree presente, "stale": presente mais pas pour CE lanceur, "command": valeur lue, "expected"}."""
    reg = reg or WinReg()
    cur = reg.get(VALUE)
    exp = command(launcher_dir, exe)
    norm = lambda s: " ".join((s or "").replace("/", "\\").lower().split())
    return {"on": cur is not None, "stale": cur is not None and norm(cur) != norm(exp), "command": cur, "expected": exp}


def set_on(on, reg=None, launcher_dir=None, exe=None):
    """Case cochee : ecrit (ou reecrit) l'entree de CE lanceur ; decochee : la retire. {"ok", "message", + state}."""
    reg = reg or WinReg()
    try:
        if on:
            reg.set(VALUE, command(launcher_dir, exe))
        else:
            reg.delete(VALUE)
    except OSError as e:
        st = state(reg, launcher_dir, exe)
        return dict(st, ok=False, message="Démarrage avec Windows : impossible de modifier le réglage (%s)" % e)
    st = state(reg, launcher_dir, exe)
    ok = st["on"] == bool(on) and not st["stale"]
    msg = ("NetWiimote s'ouvrira au démarrage de Windows (pour ton compte seulement). Il s'ouvre seulement : "
           "il ne lance ni Cemu, ni une partie." if on else "NetWiimote ne s'ouvrira plus au démarrage de Windows.")
    return dict(st, ok=ok, message=msg if ok else "Démarrage avec Windows : le réglage n'a pas pris")
