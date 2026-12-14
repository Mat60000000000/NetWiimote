"""Bouton « Tester ma connexion et mon PC » (etape 1 : connexion a l'hote, ping, perte UDP, rapport a copier).

Lignes du resultat : {"level": ok|warn|error|info, "title", "text", "action"} (action = « Fais ceci », ou "").
Mesures :
  1. chemin vers l'hote : adresse locale utilisee (celle d'une carte WireGuard = WireGuard), carte WireGuard active ou non
     (nom et etat de la carte seulement : la configuration WireGuard et ses cles ne sont jamais lues) ;
  2. lanceur de l'hote : TCP 26792 joignable, code de session accepte (GET /test/ping?code=) ;
  3. ping : 10 allers-retours sur ce canal ;
  4. perte UDP sur le port du GamePad (26770, relais DSU de l'hote) : 200 paquets de test, renvoyes par le relais
     (perte au retour) et comptes par l'hote (perte a l'aller, GET /test/udp?id=) ;
  5. versions (ce lanceur, l'hote) et ponts Wiimote en cours (port 26790 : compteurs des ponts).
Le rapport ne contient ni le code de session ni aucune cle."""
import ipaddress
import json
import os
import re
import socket
import statistics
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .discord_invite import is_token

ROLES_PORT = 26792
UDP_PORT = 26770
TEST = b"\x02"
N_UDP = 200
UDP_GAP = 0.015
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def line(level, title, text, action=""):
    return {"level": level, "title": title, "text": text, "action": action}


def local_addr_to(host):
    """Adresse de ce PC utilisee pour joindre l'hote (sans rien envoyer)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((host, ROLES_PORT))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return None


def wireguard_adapters():
    """[(nom, etat)] des cartes reseau WireGuard ; None si illisible. Seulement le nom et l'etat."""
    if os.name != "nt":
        return None
    ps = ("Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceDescription -like "
          "'*WireGuard*' } | Select-Object Name,Status | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           text=True, creationflags=NO_WINDOW, timeout=15)
        data = json.loads(r.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    data = [data] if isinstance(data, dict) else data
    return [(d.get("Name") or "?", d.get("Status") or "?") for d in data]


def wireguard_addresses():
    """Adresses IPv4 des cartes WireGuard de ce PC (5d-bis : plus de reseau WireGuard ecrit en dur) ; None si illisible.
    Seulement les adresses des cartes : la configuration WireGuard et ses cles ne sont jamais lues."""
    if os.name != "nt":
        return None
    ps = ("Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceDescription -like "
          "'*WireGuard*' } | ForEach-Object { Get-NetIPAddress -InterfaceIndex $_.ifIndex -AddressFamily IPv4 "
          "-ErrorAction SilentlyContinue } | ForEach-Object { $_.IPAddress }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           text=True, creationflags=NO_WINDOW, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return {x.strip() for x in (r.stdout or "").split() if x.strip()}


TAILNET = ipaddress.ip_network("100.64.0.0/10")


def tailscale_addresses():
    """15/12 : adresses IPv4 des cartes Tailscale de ce PC ; None si illisible (seulement les adresses)."""
    if os.name != "nt":
        return None
    ps = ("Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceDescription -like "
          "'*Tailscale*' -or $_.Name -like '*Tailscale*' } | ForEach-Object { Get-NetIPAddress -InterfaceIndex $_.ifIndex "
          "-AddressFamily IPv4 -ErrorAction SilentlyContinue } | ForEach-Object { $_.IPAddress }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           text=True, creationflags=NO_WINDOW, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return {x.strip() for x in (r.stdout or "").split() if x.strip()}


def _in_tailnet(ip):
    try:
        return ipaddress.ip_address(str(ip)) in TAILNET
    except ValueError:
        return False


def http_get(url, timeout=3.0):
    """(code HTTP, donnees JSON ou {}) ; (None, message) si pas de reponse."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")
        except (ValueError, OSError):
            return e.code, {}
    except (OSError, ValueError) as e:
        return None, str(e)


def tcp_check(host, port, timeout=3.0):
    """"ok", "refused" (PC joint, rien sur le port) ou "timeout"."""
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return "ok"
    except ConnectionRefusedError:
        return "refused"
    except OSError:
        return "timeout"


def udp_test(host, port, test_id, n=N_UDP, gap=UDP_GAP):
    """Envoie n paquets de test ; renvoie (envoyes, retours recus, [temps aller-retour en ms])."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.2)
    rtts, got = [], set()
    stop = threading.Event()

    def recv():
        while not stop.is_set():
            try:
                data, _ = s.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                continue                       # ConnectionReset sous Windows (port ferme en face)
            if len(data) >= 19 and data[:1] == TEST and data[1:9] == test_id:
                seq, t0 = struct.unpack_from("<Hd", data, 9)
                if seq not in got:
                    got.add(seq)
                    rtts.append((time.perf_counter() - t0) * 1000.0)

    th = threading.Thread(target=recv, daemon=True)
    th.start()
    sent = 0
    try:
        for seq in range(n):
            try:
                s.sendto(TEST + test_id + struct.pack("<Hd", seq, time.perf_counter()), (host, port))
                sent += 1
            except OSError:
                pass
            time.sleep(gap)
        time.sleep(1.0)                        # derniers retours
    finally:
        stop.set()
        th.join(1.0)
        s.close()
    return sent, len(got), rtts


def ms(v):
    return "%.0f ms" % v if v >= 1 else "<1 ms"


BRIDGE_WAIT = 6.0          # un pont pas encore vert (connexion en cours) : on relit son etat jusqu'a 6 s


def run(host, code, version_local, bridges=(), progress=lambda t: None, roles_port=ROLES_PORT, udp_port=UDP_PORT,
        decode=None, extra=()):
    """Lance tout le test. Renvoie {"lines": [...], "report": texte a copier}. host vide ou None : pas de partie
    reseau (une ligne dit quoi faire), le reste (version, PC, Wiimotes, manettes) est teste.
    bridges : liste des etats des ponts, ou fonction qui la renvoie (relue a la fin du test, pas au debut).
    decode : decodage H.264 annonce par WebView2 (mesure par la page) ; extra : [(texte, fonction -> lignes)] (manettes)."""
    out = []
    base = "http://%s:%d" % (host, roles_port)
    q = urllib.parse.urlencode({"code": code or ""})

    # 1. chemin vers l'hote
    progress("chemin vers l'hote...")
    local = local_addr_to(host) if host else None
    wg = wireguard_adapters()
    wg_ips = wireguard_addresses() if wg else set()
    wg_up = [n for n, st in (wg or []) if st.lower() == "up"]
    try:
        host_ip = ipaddress.ip_address(host)
    except ValueError:
        host_ip = None
    same_lan = bool(local and host_ip and ipaddress.ip_network(local + "/24", strict=False) == ipaddress.ip_network(str(host_ip) + "/24", strict=False))
    # 15/12 : Tailscale (100.64.0.0/10) : seulement si la carte qui parle a l'hote est bien celle de Tailscale
    ts_ips = tailscale_addresses() if host and (_in_tailnet(local) or _in_tailnet(host_ip)) else None
    via_ts = bool(local and ts_ips and local in ts_ips)
    if not host:
        out.append(line("info", "Hote", "pas d'adresse d'hote : la connexion a l'hote n'est pas testee (le reste l'est)",
                        "tape l'adresse de l'hote (par exemple 192.168.1.20, donnee par l'hote) et son code, puis refais "
                        "le test pour verifier aussi la connexion"))
    elif local and local in (wg_ips or ()):
        out.append(line("ok", "WireGuard", "le trafic vers l'hote passe par WireGuard (adresse de ce PC : %s)" % local))
    elif via_ts:
        out.append(line("ok", "Tailscale", "le trafic vers l'hote passe par Tailscale (adresse de ce PC : %s)" % local))
    elif host_ip is not None and _in_tailnet(host_ip):
        out.append(line("error", "Tailscale", "l'adresse de l'hote est une adresse Tailscale, mais ce PC n'y va pas par "
                        "Tailscale (adresse de ce PC : %s)" % (local or "?"),
                        "installe Tailscale sur ce PC, connecte-le au meme reseau (tailnet) que l'hote, puis refais le test"))
    elif same_lan:
        out.append(line("ok", "Reseau", "meme reseau local que l'hote (adresse de ce PC : %s) : pas besoin de WireGuard" % local))
    elif wg_up:
        out.append(line("warn", "WireGuard", "WireGuard est allume (%s) mais le trafic vers l'hote ne passe pas par lui "
                        "(adresse de ce PC : %s)" % (", ".join(wg_up), local or "?"),
                        "dans WireGuard, verifie que le tunnel de l'hote est bien celui qui est active"))
    elif wg:
        out.append(line("error", "WireGuard", "WireGuard est installe mais eteint (%s)" % ", ".join("%s : %s" % x for x in wg),
                        "ouvre WireGuard et clique sur « Activer » sur le tunnel de l'hote"))
    elif wg is None:
        out.append(line("info", "WireGuard", "etat de WireGuard illisible sur ce PC (adresse de ce PC : %s)" % (local or "?")))
    else:
        out.append(line("error", "WireGuard", "WireGuard n'est pas installe (adresse de ce PC : %s)" % (local or "?"),
                        "installe WireGuard et importe le fichier de tunnel donne par l'hote"))

    # 2. lanceur de l'hote
    progress("lanceur de l'hote...")
    tcp = tcp_check(host, roles_port) if host else None
    host_info, test_ok = None, False
    if tcp is None:
        pass                                   # pas d'adresse : deja dit a l'etape 1
    elif tcp == "timeout":
        out.append(line("error", "Hote", "aucune reponse de %s (port TCP %d)" % (host, roles_port),
                        "verifie que WireGuard est actif et que l'hote a ouvert son lanceur ; verifie l'adresse de l'hote"))
    elif tcp == "refused":
        out.append(line("error", "Hote", "le PC de l'hote repond, mais son lanceur n'ecoute pas (port TCP %d)" % roles_port,
                        "demande a l'hote d'ouvrir son lanceur (role hote)"))
    else:
        code_http, data = http_get("%s/test/ping?%s" % (base, q))
        if code_http == 200:
            test_ok, host_info = True, data
            out.append(line("ok", "Hote", "lanceur de l'hote joint, " + ("connecte par invitation Discord"
                                                                       if is_token(code) else "code de session accepte")))
        elif code_http == 403 and is_token(code):
            out.append(line("info", "Invitation", "connecte par invitation Discord : l'hote ne reconnait plus cette "
                            "invitation pour le test", "si la partie ne marche pas, demande le code de session a l'hote"))
        elif code_http == 403:
            out.append(line("error", "Code de session", "l'hote refuse le code de session",
                            "demande le code actuel a l'hote (il change a chaque « Nouveau code »)"))
        elif code_http == 404:                 # hote d'avant ce bouton : le code se verifie par le canal des roles
            c2, d2 = http_get("%s/roles?%s&name=test" % (base, q))
            if c2 == 200:
                host_info = {"update": d2.get("update")}
                out.append(line("warn", "Hote", "lanceur de l'hote joint, code accepte, mais l'hote a une version trop "
                                "ancienne pour le test reseau", "demande a l'hote de relancer son lanceur a jour"))
            elif c2 == 403:
                out.append(line("error", "Code de session", "l'hote refuse le code de session",
                                "demande le code actuel a l'hote (il change a chaque « Nouveau code »)"))
            else:
                out.append(line("error", "Hote", "reponse inattendue du lanceur de l'hote (%s)" % c2))
        else:
            out.append(line("error", "Hote", "reponse inattendue du lanceur de l'hote (%s)" % code_http))

    # 3. ping (canal des roles)
    if test_ok:
        progress("ping...")
        times = []
        for _ in range(10):
            t0 = time.perf_counter()
            c, _ = http_get("%s/test/ping?%s" % (base, q), timeout=2.0)
            if c == 200:
                times.append((time.perf_counter() - t0) * 1000.0)
            time.sleep(0.1)
        if not times:
            out.append(line("error", "Ping", "aucune reponse sur 10 essais", "connexion instable : verifie le Wi-Fi / WireGuard"))
        else:
            avg = statistics.mean(times)
            lvl = "ok" if avg < 60 and len(times) == 10 else ("warn" if avg < 150 else "error")
            out.append(line(lvl, "Ping", "moyenne %s (min %s, max %s), %d/10 reponses" % (ms(avg), ms(min(times)), ms(max(times)), len(times)),
                            "" if lvl == "ok" else "prefere un cable Ethernet au Wi-Fi, et ferme les telechargements en cours"))

    # 4. perte UDP sur le port du GamePad
    if test_ok and not host_info.get("udp_test"):
        out.append(line("warn", "UDP %d" % udp_port, "relais DSU de l'hote arrete : test UDP impossible",
                        "demande a l'hote de demarrer le relais DSU (section GamePad de son lanceur)"))
    elif test_ok:
        progress("perte UDP (port %d, 3 s)..." % udp_port)
        test_id = os.urandom(8)
        sent, back, rtts = udp_test(host, udp_port, test_id)
        c, d = http_get("%s/test/udp?%s&id=%s" % (base, q, test_id.hex()))
        arrived = d.get("received") if c == 200 and isinstance(d, dict) else None
        if sent == 0:
            out.append(line("error", "UDP %d" % udp_port, "envoi impossible", "un antivirus ou le pare-feu bloque-t-il Python ?"))
        elif arrived is None:
            out.append(line("warn", "UDP %d" % udp_port, "%d/%d retours (comptage de l'hote illisible)" % (back, sent)))
        elif arrived == 0:
            out.append(line("error", "UDP %d" % udp_port, "aucun paquet n'arrive chez l'hote (0/%d)" % sent,
                            "le pare-feu de l'hote bloque l'UDP %d, ou WireGuard ne laisse passer que le TCP : previens l'hote" % udp_port))
        else:
            up = 100.0 * (sent - arrived) / sent
            down = 100.0 * max(0, arrived - back) / arrived
            worst = max(up, down)
            rt = ""
            if rtts:
                rtts.sort()
                rt = ", aller-retour %s (95 %% sous %s)" % (ms(statistics.median(rtts)), ms(rtts[int(len(rtts) * 0.95) - 1]))
            lvl = "ok" if worst < 1 else ("warn" if worst < 5 else "error")
            out.append(line(lvl, "UDP %d" % udp_port, "perte %.1f %% a l'aller, %.1f %% au retour (%d envoyes, %d arrives, %d revenus)%s"
                            % (up, down, sent, arrived, back, rt),
                            "" if lvl == "ok" else "connexion qui perd des paquets : cable Ethernet, ferme les telechargements, "
                            "evite le Wi-Fi charge ; la manette peut sauter"))

    # 5. debit hote -> ami et qualite TV conseillee (jamais si quelqu'un regarde : l'hote refuse)
    if test_ok:
        progress("debit depuis l'hote (3 s)...")
        out.extend(throughput_lines(host, code, decode, roles_port))

    # 6. versions, PC, ponts Wiimote et manettes
    upd = (host_info or {}).get("update") if host_info else None
    if upd:
        if upd.get("id") == version_local["id"]:
            out.append(line("ok", "Version", "meme version que l'hote (%s)" % version_local["version"]))
        else:
            out.append(line("warn", "Version", "ta version %s, celle de l'hote %s" % (version_local["version"], upd.get("version")),
                            "clique sur « Mettre a jour » en haut de la fenetre"))
    else:
        out.append(line("info", "Version", "ta version : %s (version de l'hote inconnue)" % version_local["version"]))
    read = bridges if callable(bridges) else (lambda: bridges)
    now_bridges = list(read() or [])
    end = time.monotonic() + BRIDGE_WAIT
    while now_bridges and any(b.get("level") != "ok" for b in now_bridges) and time.monotonic() < end:
        progress("etat des Wiimotes (un pont se connecte encore)...")
        time.sleep(0.5)
        now_bridges = list(read() or [])
    progress("carte graphique, ecrans, WebView2...")
    out.extend(pc_lines(decode))
    if now_bridges:
        for b in now_bridges:
            ok = b.get("level") == "ok"
            out.append(line("ok" if ok else "warn", "Wiimote (UDP 26790)", (b.get("text") or "-") +
                            ("" if ok else " (toujours pas vert apres %d s)" % BRIDGE_WAIT),
                            "" if ok else "regarde la ligne de ce pont plus haut ; si elle reste orange, previens l'hote"))
    for text, fn in extra:
        progress(text)
        try:
            out.extend(fn(bool(now_bridges)))
        except Exception as e:                      # une verification ratee ne bloque pas le rapport
            out.append(line("info", text.rstrip(". "), "verification impossible : %s" % e))

    report = make_report(host, version_local, local, out)
    return {"lines": out, "report": report, "time": time.strftime("%H:%M:%S")}


# Nom du compte Windows dans les chemins (C:/Users/<nom>/... -> C:/Users/xxx/..., \ ou /) : rapports ami et hote, texte
# affiche ET texte copie. Le nom va jusqu'au separateur suivant (il peut contenir des espaces) ; en fin de chemin,
# jusqu'au premier blanc ou signe de ponctuation. Les adresses IP ne sont PAS masquees.
_USER_PATH = re.compile(r"""(?i)\b([a-z]:(?:\\|/)+(?:users|utilisateurs|documents and settings)(?:\\|/)+)"""
                        r"""((?:[^\\/\r\n"'<>|:*?]+(?=[\\/]))|[^\\/\s"'<>|:*?(),;\]]+)""")
MASK = "xxx"


def mask_user(text):
    """Texte avec le nom du compte Windows remplace par xxx dans tous les chemins C:/Users/<nom> (ou \\)."""
    if not isinstance(text, str) or not text:
        return text
    return _USER_PATH.sub(lambda m: m.group(1) + MASK, text)


def mask_user_deep(obj, skip=("id",)):
    """Etape 15 : copie de l'etat envoye aux pages (journal des programmes, mise a jour, messages...) avec le nom du
    compte Windows masque dans TOUTES les chaines (C:/Users/xxx/...). Les cles de `skip` (identifiants renvoyes
    au lanceur, ex. regles du pare-feu) restent telles quelles. Les adresses IP ne sont pas touchees (case a part)."""
    if isinstance(obj, str):
        return mask_user(obj)
    if isinstance(obj, dict):
        return {k: (v if k in skip else mask_user_deep(v, skip)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [mask_user_deep(v, skip) for v in obj]
    return obj


def mask_result(res):
    """Meme chose pour un resultat de test complet (lignes affichees + rapports) ; renvoie res (modifie)."""
    if not isinstance(res, dict):
        return res
    for k in ("report", "base_report"):
        if k in res:
            res[k] = mask_user(res[k])
    for l in res.get("lines") or []:
        for k in ("title", "text", "action"):
            if isinstance(l, dict) and k in l:
                l[k] = mask_user(l[k])
    return res


def make_report(host, version_local, local, lines):
    mark = {"ok": "OK  ", "warn": "ATTENTION", "error": "PROBLEME", "info": "info"}
    rows = ["Rapport NetWiimote - %s" % time.strftime("%Y-%m-%d %H:%M"),
            "lanceur ami version %s (empreinte %s)" % (version_local["version"], version_local["id"]),
            "hote %s, ce PC %s" % (host or "(pas d'adresse)", local or "?"), ""]
    for l in lines:
        rows.append("[%s] %s : %s" % (mark.get(l["level"], l["level"]), l["title"], l["text"]))
        if l["action"]:
            rows.append("        -> Fais ceci : %s" % l["action"])
    return "\n".join(rows) + "\n"


def copy_to_clipboard(text):
    """Presse-papiers Windows (texte Unicode). Vrai si c'est fait."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k32.GlobalLock.restype = wintypes.LPVOID
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    u32.SetClipboardData.restype = wintypes.HANDLE
    data = (text.replace("\r\n", "\n").replace("\n", "\r\n") + "\0").encode("utf-16-le")
    for _ in range(5):
        if u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        u32.EmptyClipboard()
        h = k32.GlobalAlloc(0x0002, len(data))          # GMEM_MOVEABLE
        if not h:
            return False
        p = k32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        k32.GlobalUnlock(h)
        return bool(u32.SetClipboardData(13, h))         # CF_UNICODETEXT
    finally:
        u32.CloseClipboard()


# ================================================================ etape 2 : debit, PC, manettes
QUALITIES = [("720p", 720, 5), ("1080p", 1080, 10), ("1440p", 1440, 15), ("2160p", 2160, 30)]   # comme stream/encoder.py
MARGIN = 1.5               # debit mesure (TCP) >= 1,5 x debit de la qualite (+ son) pour la conseiller
AUDIO_MBPS = 0.2
THROUGHPUT_SECS = 3.0


def throughput(host, code, roles_port=ROLES_PORT, secs=THROUGHPUT_SECS):
    """Debit hote -> ami : ("ok", Mbit/s) ; ("busy", raison) si l'hote refuse (quelqu'un regarde) ; ("old"|"error", texte)."""
    url = "http://%s:%d/test/data?%s" % (host, roles_port, urllib.parse.urlencode({"code": code or "", "secs": secs}))
    try:
        r = urllib.request.urlopen(url, timeout=5)
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read().decode("utf-8") or "{}")
        except (ValueError, OSError):
            data = {}
        if e.code == 404:
            return "old", "hote trop ancien pour le test de debit"
        if e.code in (409, 429):
            return "busy", data.get("error") or "l'hote est occupe"
        return "error", "l'hote refuse (%d)" % e.code
    except OSError as e:
        return "error", "pas de reponse (%s)" % e
    total, t0, t_first = 0, time.perf_counter(), None
    try:
        with r:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                if t_first is None:
                    t_first = time.perf_counter()
                total += len(chunk)
                if time.perf_counter() - t0 > secs + 3:
                    break
    except OSError:
        pass
    if not t_first or total < 65536:
        return "error", "trop peu de donnees recues (%d octets)" % total
    elapsed = max(0.05, time.perf_counter() - t_first)
    return "ok", total * 8 / elapsed / 1e6


def advise(mbps, screen_h=None, decode=None):
    """Qualite TV conseillee : (id, raison)."""
    best = None
    for qid, h, rate in QUALITIES:
        if mbps >= MARGIN * (rate + AUDIO_MBPS):
            best = (qid, h, rate)
    if best is None:
        return "720p", "debit faible : meme le 720p peut saccader"
    qid, h, rate = best
    why = "debit suffisant"
    if screen_h and h > max(screen_h, 720):            # inutile au-dessus de la taille de l'ecran
        for q2, h2, r2 in reversed(QUALITIES):
            if h2 <= max(screen_h, 720):
                qid, h, why = q2, h2, "ton ecran fait %d pixels de haut : plus ne se verrait pas" % screen_h
                break
    if decode and h >= 2160 and not (decode.get("2160p") or {}).get("powerEfficient"):
        qid, why = "1440p", "decodage 4K materiel non annonce par WebView2"
    elif h >= 2160:      # 27/11/2026 : la 4K a saccade chez un ami malgre un bon debit ; jamais conseillee d'office
        qid, why = "1440p", "debit suffisant pour la 4K, mais elle peut saccader selon la connexion : 1440p d'abord"
    return qid, why


def _devmode():
    import ctypes
    from ctypes import wintypes

    class DEVMODEW(ctypes.Structure):
        _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD),
                    ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
                    ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG), ("dmDisplayOrientation", wintypes.DWORD),
                    ("dmDisplayFixedOutput", wintypes.DWORD), ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
                    ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
                    ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD),
                    ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                    ("dmDisplayFrequency", wintypes.DWORD), ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD),
                    ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD), ("dmReserved1", wintypes.DWORD),
                    ("dmReserved2", wintypes.DWORD), ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD)]

    class DISPLAY_DEVICEW(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32), ("DeviceString", wintypes.WCHAR * 128),
                    ("StateFlags", wintypes.DWORD), ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]
    return ctypes, DEVMODEW, DISPLAY_DEVICEW


def screens():
    """[{"name", "width", "height", "hz", "primary"}] des ecrans allumes (taille reelle, pas la mise a l'echelle)."""
    if os.name != "nt":
        return []
    ctypes, DEVMODEW, DISPLAY_DEVICEW = _devmode()
    u32 = ctypes.windll.user32
    out, i = [], 0
    while i < 16:
        dd = DISPLAY_DEVICEW()
        dd.cb = ctypes.sizeof(dd)
        if not u32.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
            break
        i += 1
        if not dd.StateFlags & 0x1:                       # DISPLAY_DEVICE_ATTACHED_TO_DESKTOP
            continue
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(dm)
        if u32.EnumDisplaySettingsW(dd.DeviceName, -1, ctypes.byref(dm)):     # ENUM_CURRENT_SETTINGS
            out.append({"name": dd.DeviceString, "width": dm.dmPelsWidth, "height": dm.dmPelsHeight,
                        "hz": dm.dmDisplayFrequency, "primary": bool(dd.StateFlags & 0x4)})
    return out


def primary_height():
    sc = screens()
    p = [s for s in sc if s["primary"]] or sc
    return max((s["height"] for s in p), default=None)


def gpus():
    """[(nom, version du pilote)] des cartes graphiques ; [] si illisible."""
    if os.name != "nt":
        return []
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            "Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion | ConvertTo-Json -Compress"],
                           capture_output=True, text=True, creationflags=NO_WINDOW, timeout=15)
        data = json.loads(r.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    data = [data] if isinstance(data, dict) else data
    return [(d.get("Name") or "?", d.get("DriverVersion") or "?") for d in data]


WEBVIEW2_KEY = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def webview2_version():
    if os.name != "nt":
        return None
    import winreg
    paths = [(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\Microsoft\\EdgeUpdate\\Clients\\" + WEBVIEW2_KEY),
             (winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\EdgeUpdate\\Clients\\" + WEBVIEW2_KEY),
             (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\Microsoft\\EdgeUpdate\\Clients\\" + WEBVIEW2_KEY)]
    for root, path in paths:
        try:
            with winreg.OpenKey(root, path) as k:
                v = winreg.QueryValueEx(k, "pv")[0]
                if v and v != "0.0.0.0":
                    return v
        except OSError:
            continue
    return None


def pc_lines(decode=None):
    """Lignes « PC » : carte graphique, ecrans, WebView2 et decodage H.264 materiel annonce."""
    out = []
    g = gpus()
    if g:
        names = ", ".join("%s (pilote %s)" % x for x in g)
        weak = all(any(k in n.lower() for k in ("basic", "microsoft", "virtual")) for n, _ in g)
        out.append(line("warn" if weak else "ok", "Carte graphique", names,
                        "installe le pilote de ta carte graphique (site NVIDIA / AMD / Intel)" if weak else ""))
    else:
        out.append(line("info", "Carte graphique", "illisible sur ce PC"))
    sc = screens()
    for s in sc:
        lvl = "ok" if s["hz"] >= 59 else "warn"
        out.append(line(lvl, "Ecran" + (" principal" if s["primary"] else ""),
                        "%dx%d a %d Hz (%s)" % (s["width"], s["height"], s["hz"], s["name"]),
                        "" if lvl == "ok" else "regle l'ecran sur 60 Hz ou plus (Parametres > Affichage > Affichage avance)"))
    if not sc:
        out.append(line("info", "Ecran", "taille et frequence illisibles"))
    wv = webview2_version()
    ua = (decode or {}).get("ua") or ""
    if not wv and not ua:
        out.append(line("error", "WebView2", "WebView2 introuvable", "installe « Microsoft Edge WebView2 Runtime » (site de Microsoft)"))
    else:
        out.append(line("ok", "WebView2", "version %s" % (wv or ua)))
    if decode and not decode.get("error") and decode.get("1080p"):
        def word(d):
            if not d or not d.get("supported"):
                return "non"
            return "oui, materiel" if d.get("powerEfficient") else "oui, mais logiciel (processeur)"
        d1, d4 = decode.get("1080p"), decode.get("2160p")
        lvl = "ok" if d1.get("powerEfficient") else "warn"
        out.append(line(lvl, "Decodage H.264", "1080p : %s ; 4K : %s (annonce par WebView2)" % (word(d1), word(d4)),
                        "" if lvl == "ok" else "mets a jour le pilote de la carte graphique ; sinon reste en 720p / 1080p"))
    else:
        out.append(line("info", "Decodage H.264", "non annonce par WebView2 (%s)" % ((decode or {}).get("error") or "pas de reponse")))
    return out


def throughput_lines(host, code, decode=None, roles_port=ROLES_PORT):
    kind, v = throughput(host, code, roles_port)
    if kind == "busy":
        return [line("warn", "Debit", "test saute : %s" % v,
                     "refais le test quand personne ne regarde la diffusion (sinon elle saccaderait pendant 3 s)")]
    if kind == "old":
        return [line("warn", "Debit", v, "demande a l'hote de relancer son lanceur a jour")]
    if kind == "error":
        return [line("error", "Debit", "mesure impossible : %s" % v, "refais le test ; si ca recommence, previens l'hote")]
    h = primary_height()
    qid, why = advise(v, h, decode)
    label = {"720p": "720p", "1080p": "1080p", "1440p": "1440p", "2160p": "4K (2160p)"}[qid]
    lvl = "ok" if v >= MARGIN * (5 + AUDIO_MBPS) else ("warn" if v >= 5 else "error")
    return [line(lvl, "Debit", "%.0f Mbit/s de l'hote vers toi" % v),
            line("ok" if lvl == "ok" else lvl, "Qualite TV conseillee", "%s (%s)" % (label, why),
                 "choisis « %s » dans « Ma qualite TV »" % label if lvl == "ok" else
                 "choisis 720p dans « Ma qualite TV » ; cable Ethernet et pas de telechargement pendant la partie")]


# ---- etape 10 : case « Masquer les adresses » (rapport affiche ET copie ; choix garde dans config\rapport.json) ----
# Jamais envoye a l'hote ni aux amis (fichier local, lu seulement pour l'affichage et la copie du rapport).
REPORT_FILE = "rapport.json"
HIDE_KEY = "masquer_adresses"
IPV4_MASK = "xxx.xxx.xxx.xxx"
IPV6_MASK = "xxxx:xxxx::xxxx"
MAC_MASK = "xx:xx:xx:xx:xx:xx"
# etape 10 bis : adresse MAC = 6 paires hexadecimales, le MEME separateur (« : » ou « - ») partout, rien de colle
# avant ni apres (ni lettre, ni chiffre, ni separateur) : une heure (3 groupes), une date (2026-12-02), un GUID ou
# une adresse a 5 ou 7 groupes ne sont pas pris.
_MAC = re.compile(r"(?<![\w:-])([0-9A-Fa-f]{2}([:-])[0-9A-Fa-f]{2}(?:\2[0-9A-Fa-f]{2}){4})(?![\w:-])")
PC_MASK = "PC-xxx"
_IPV4 = re.compile(r"(?<![\w.])((?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3})(?![\w.])")
# IPv6 : forme complete (8 groupes) ou abregee avec « :: » ; jamais une heure (12:34:56) ni une adresse MAC (6 groupes)
_H = r"[0-9A-Fa-f]{1,4}"
_IPV6 = re.compile(r"(?<![\w:.])((?:%s:){7}%s|(?:%s(?::%s)*)?::(?:%s(?::%s)*)?)(%%\w+)?(?![\w:])" % (_H, _H, _H, _H, _H, _H))
KEEP = {"127.0.0.1", "::1"}                     # ce PC lui-meme : rien de personnel
# etape 15 (rapport de Luigi) : « pilote 0.45.0.0 » etait masque. Pas masques : un nombre dont le 1er groupe est 0
# (0.x.x.x n'est jamais l'adresse d'un PC ; 0.0.0.0 = « toutes les cartes », rien de personnel) et un nombre juste
# apres « pilote », « driver », « version », « ver. », « v » (eventuellement « : », « = » ou « ( »).
_VERSION_BEFORE = re.compile(r"(?i)(?:\bpilotes?|\bdrivers?|\bversions?|\bver\.?|\bv)\s*[:=]?\s*\(?\s*$")


# Trois cases (beta, 07/12/2026) : « Masquer les IP », « Masquer les MAC », « Masquer mon pseudo » (independantes).
# Ancienne case unique {"masquer_adresses": true} : relue comme IP + MAC cochees (fichier reecrit au premier clic).
# Fichier illisible : tout decoche. Le nom du compte Windows est TOUJOURS masque (mask_user), sans case.
MASK_KINDS = ("ip", "mac", "pseudo")
MASK_KEYS = {"ip": "masquer_ip", "mac": "masquer_mac", "pseudo": "masquer_pseudo"}
PSEUDO_MASK = "(pseudo masque)"


def masks_saved(config_dir=None):
    """Choix enregistres (sans regarder la beta) : {"ip", "mac", "pseudo"} ; migration de l'ancienne case."""
    from . import settings
    path = os.path.join(config_dir or settings.CONFIG_DIR, REPORT_FILE)
    off = {k: False for k in MASK_KINDS}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return off
    if not isinstance(data, dict):
        return off
    if any(v in data for v in MASK_KEYS.values()):
        return {k: data.get(MASK_KEYS[k]) is True for k in MASK_KINDS}
    old = data.get(HIDE_KEY) is True
    return {"ip": old, "mac": old, "pseudo": False}


def masks_get(config_dir=None):
    """Cases cochees ET mode beta (beta decochee : rien de masque, a part le compte Windows)."""
    from . import settings, profile
    cfg = config_dir or settings.CONFIG_DIR
    saved = masks_saved(cfg)
    beta = profile.get_beta(cfg)
    return {k: bool(saved[k] and beta) for k in MASK_KINDS}


def masks_set(kind, on, config_dir=None):
    from . import settings
    if kind not in MASK_KINDS:
        return False
    cfg = config_dir or settings.CONFIG_DIR
    cur = masks_saved(cfg)
    cur[kind] = bool(on)
    return bool(settings.save(REPORT_FILE, {MASK_KEYS[k]: cur[k] for k in MASK_KINDS}, cfg))


def hide_addresses_get(config_dir=None):
    """Compatibilite : vrai si les IP ou les MAC sont masquees (beta)."""
    m = masks_get(config_dir)
    return m["ip"] or m["mac"]


def hide_addresses_set(on, config_dir=None):
    """Compatibilite (ancienne case unique) : IP et MAC ensemble."""
    return masks_set("ip", on, config_dir) and masks_set("mac", on, config_dir)


def user_pseudos(config_dir=None):
    """Pseudos choisis par l'utilisateur sur ce PC (ami : ami.json et profil ; hote : profil hote), du plus long au
    plus court. Jamais le texte par defaut « Hote »."""
    from . import settings, profile
    cfg = config_dir or settings.CONFIG_DIR
    names = set()
    try:
        names.add(str(settings.load("ami.json", {"pseudo": ""}, cfg).get("pseudo") or ""))
    except Exception:
        pass
    for sub in (None, profile.HOST_PROFILE_DIR):
        try:
            store = profile.ProfileStore(cfg) if sub is None else profile.ProfileStore(cfg, sub)
            names.add(store.pseudo(""))
        except Exception:
            pass
    return sorted((" ".join(n.split()) for n in names if len(" ".join(n.split())) >= 2), key=len, reverse=True)


def mask_pseudo(text, pseudos):
    if not isinstance(text, str) or not text:
        return text
    for p in pseudos or ():
        text = re.sub(r"(?i)(?<!\w)%s(?!\w)" % re.escape(p), PSEUDO_MASK, text)
    return text


def apply_masks(text, masks, pseudos=(), computer_names=None):
    """Texte avec ce que les cases demandent (masks = {"ip", "mac", "pseudo"} ou bool = IP + MAC)."""
    if isinstance(masks, bool):
        masks = {"ip": masks, "mac": masks, "pseudo": False}
    masks = masks or {}
    if masks.get("ip") or masks.get("mac"):
        text = mask_addresses(text, computer_names, ip=bool(masks.get("ip")), mac=bool(masks.get("mac")))
    if masks.get("pseudo"):
        text = mask_pseudo(text, pseudos)
    return text


def mask_text(text, config_dir=None):
    """Rapport copie / journal affiche : les cases cochees sur ce PC (le compte Windows est masque a part)."""
    m = masks_get(config_dir)
    return apply_masks(text, m, user_pseudos(config_dir) if m["pseudo"] else ())


def _computer_names():
    names = {os.environ.get("COMPUTERNAME", "")}
    try:
        names.add(socket.gethostname())
    except OSError:
        pass
    return sorted((n for n in names if len(n) >= 2), key=len, reverse=True)


def mask_addresses(text, computer_names=None, ip=True, mac=True):
    """Adresses IP (IPv4, IPv6 ; avec le nom du PC -> PC-xxx) et/ou MAC -> forme masquee, sauf 127.0.0.1 et ::1.
    Le reste ne change pas."""
    if not isinstance(text, str) or not text:
        return text
    if ip:
        def v4(m):
            a = m.group(1)
            if a in KEEP or a.startswith("0.") or _VERSION_BEFORE.search(m.string, max(0, m.start() - 20), m.start()):
                return a
            return IPV4_MASK
        text = _IPV4.sub(v4, text)

        def v6(m):
            a = m.group(1)
            if a in KEEP or a == "::" or a.count(":") < 2:
                return m.group(0)
            return IPV6_MASK
        text = _IPV6.sub(v6, text)
    if mac:
        text = _MAC.sub(MAC_MASK, text)                   # etape 10 bis
    if ip:
        for n in (_computer_names() if computer_names is None else computer_names):
            text = re.sub(r"(?i)(?<![\w-])%s(?![\w-])" % re.escape(n), PC_MASK, text)
    return text


def report_view(res, hide=None, config_dir=None, computer_names=None, pseudos=None):
    """Copie du resultat d'un test telle qu'elle doit etre affichee / copiee : ce que les cases demandent
    (hide None = lire config\\rapport.json ; True/False = IP + MAC ; ou {"ip", "mac", "pseudo"}).
    Le resultat d'origine n'est jamais modifie."""
    if not isinstance(res, dict):
        return res
    if hide is None:
        hide = masks_get(config_dir)
    if isinstance(hide, bool):
        hide = {"ip": hide, "mac": hide, "pseudo": False}
    out = dict(res)
    out["lines"] = [dict(l) if isinstance(l, dict) else l for l in res.get("lines") or []]
    if not any(hide.get(k) for k in MASK_KINDS):
        return out
    if hide.get("pseudo") and pseudos is None:
        pseudos = user_pseudos(config_dir)
    for k in ("report", "base_report"):
        if k in out:
            out[k] = apply_masks(out[k], hide, pseudos, computer_names)
    for l in out["lines"]:
        if isinstance(l, dict):
            for k in ("title", "text", "action"):
                if k in l:
                    l[k] = apply_masks(l[k], hide, pseudos, computer_names)
    return out
    for k in ("report", "base_report"):
        if k in out:
            out[k] = mask_addresses(out[k], computer_names)
    for l in out["lines"]:
        if isinstance(l, dict):
            for k in ("title", "text", "action"):
                if k in l:
                    l[k] = mask_addresses(l[k], computer_names)
    return out
