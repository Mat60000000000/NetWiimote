"""Pare-feu Windows de l'hote : regles du lanceur, etat, nettoyage des anciennes regles.

Lecture (scan) : dans le registre de Windows, sans droits administrateur, instantanee.
Modification : un script PowerShell lance avec une seule demande de droits (fenetre Windows "Oui / Non"), qui ecrit son
resultat dans un fichier JSON du dossier config.

Regles du lanceur : groupe "NetWiimote", entrantes, autorisees, limitees aux reseaux autorises (ci-dessous).
Nettoyage : on ne supprime jamais rien sans que l'hote ait vu la liste et coche les regles (cleanup_candidates).

Etapes 5c / 5d-bis (01/12/2026) : plus AUCUN reseau ecrit en dur. Reseaux autorises = les sous-reseaux PRIVES reels des
cartes de ce PC (« reseau local ») + un reseau WireGuard (carte « WireGuard » de ce PC, retenu s'il est vu une fois)
+ les « reseaux en plus » reglables par l'hote (config\\pare-feu_reseaux.json). Au premier passage, les reseaux
prives des regles NetWiimote deja en place sont repris dans « en plus » (resultat identique pour un hote existant).
Jamais « n'importe quelle adresse » : seulement 10/8, 172.16/12, 192.168/16, jamais plus large que /16 ; aucun
reseau -> on refuse de configurer. Ces memes reseaux servent au canal des roles (amis acceptes) et a MediaMTX
(allowed_networks). Calcules beta cochee OU decochee ; la beta ne fait qu'AFFICHER la liste et le champ « Reseaux en
plus ». 15/12/2026 : Tailscale (100.64.0.0/10, plage « CGNAT » aussi utilisee par des operateurs et des partages de
connexion) accepte SEULEMENT par une carte Tailscale (nom ou description contenant « Tailscale ») : regles de pare-feu A
PART, limitees a cette carte (-InterfaceAlias), jamais dans « all » (regles valables sur toutes les cartes) ; canal des
roles : un ami en 100.64.0.0/10 n'est accepte que s'il arrive sur l'adresse Tailscale de ce PC. Une adresse 100.x sur
une autre carte reste refusee ; « Reseaux en
plus ». Pour un hote existant (PC1) : memes reseaux qu'avant (reseau local detecte + ceux des regles deja en place)."""
import ipaddress
import json
import os
import subprocess
import threading
import time

from . import profile as beta_profile
from . import settings

GROUP = "NetWiimote"
RULES = [
    # (nom affiche, protocole, port, a quoi elle sert)
    ("NetWiimote - Wiimotes reseau (UDP 26790)", "UDP", 26790, "Wiimotes des amis vers Cemu"),
    ("NetWiimote - relais DSU (UDP 26770)", "UDP", 26770, "manette DSU des amis (relais du lanceur)"),
    ("NetWiimote - canal des roles (TCP 26792)", "TCP", 26792, "lanceurs des amis (code de session, GamePad)"),
    ("NetWiimote - diffusion (TCP 26793)", "TCP", 26793, "diffusion du GamePad : mise en relation"),
    ("NetWiimote - diffusion image (UDP 26794)", "UDP", 26794, "diffusion du GamePad : image"),
]
OLD_PORTS = {"8889", "8189"}                           # prototype proto_webrtc (MediaMTX lance a la main)
# cemu.exe volontairement absent : les regles de Windows visent souvent le Cemu officiel, auquel on ne touche pas
PROGRAMS = {"mediamtx.exe", "python.exe", "pythonw.exe", "py.exe", "ffmpeg.exe"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

REG_RULES = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
PROTOCOLS = {"6": "TCP", "17": "UDP"}


def parse_rule(rule_id, text):
    """Une regle telle que Windows la range dans le registre :
    'v2.33|Action=Allow|Active=TRUE|Dir=In|Protocol=6|LPort=26792|RA4=192.168.1.0/255.255.255.0|Name=...|EmbedCtxt=...|'
    (lisible sans droits administrateur, et bien plus rapide que Get-NetFirewall* : 163 s pour 700 regles)."""
    fields = {}
    for part in str(text).split("|")[1:]:
        if "=" in part:
            k, v = part.split("=", 1)
            fields.setdefault(k, []).append(v)

    def one(k, default=""):
        return fields.get(k, [default])[0]

    remote = fields.get("RA4", []) + fields.get("RA6", [])
    return {"id": rule_id, "name": one("Name"), "group": one("EmbedCtxt"), "direction": one("Dir"),
            "enabled": "True" if one("Active").upper() == "TRUE" else "False", "action": one("Action"),
            "protocol": PROTOCOLS.get(one("Protocol"), "Any" if not one("Protocol") else one("Protocol")),
            "ports": ",".join(fields.get("LPort", [])), "program": one("App"),
            "remote": ",".join(remote) if remote else "Any"}


def read_rules():
    """Regles entrantes du pare-feu de ce PC (magasin local, celui ou New-NetFirewallRule ecrit)."""
    import winreg
    out = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REG_RULES) as k:
        for i in range(winreg.QueryInfoKey(k)[1]):
            name, value, _ = winreg.EnumValue(k, i)
            r = parse_rule(name, value)
            if r["direction"] == "In":
                out.append(r)
    return out


def _ps(script, timeout=60):
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=NO_WINDOW)


def _q(text):
    """Chaine PowerShell entre apostrophes."""
    return "'" + str(text).replace("'", "''") + "'"


def _remote_set(remote):
    return {x.strip() for x in (remote or "").split(",") if x.strip()}


def rule_status(rules, expected=None, tailscale=False):
    """Etat de chaque regle du lanceur d'apres le scan : [{label, protocol, port, use, level, text}].
    expected : liste des reseaux attendus (calcules) ; None ou vide = rien d'attendu -> « a mettre a jour ».
    tailscale : une carte Tailscale est la -> les regles « (Tailscale) » (100.64.0.0/10, cette carte) sont attendues
    aussi ; seulement Tailscale (aucun reseau prive) : seules elles sont attendues."""
    out = []
    wanted = []
    if expected or not tailscale:
        wanted += [(name, proto, port, use, expected or []) for name, proto, port, use in RULES]
    if tailscale:
        wanted += [(name + TS_SUFFIX, proto, port, use + " (Tailscale)", [str(TAILNET)]) for name, proto, port, use in RULES]
    for name, proto, port, use, nets in wanted:
        mine = [r for r in rules if r.get("group") == GROUP and r.get("name") == name]
        e = {"label": name, "protocol": proto, "port": port, "use": use}
        if not mine:
            e.update(level="error", text="manquante")
        else:
            r = mine[0]
            ok = (r.get("enabled") == "True" and r.get("action") == "Allow" and r.get("protocol") == proto
                  and r.get("ports") == str(port)
                  and same_networks(r.get("remote"), nets))
            e.update(level="ok" if ok else "error", text="ok" if ok else "a mettre a jour")
        out.append(e)
    return out


# ---- beta : reseaux autorises calcules (etape 5c) ----
NETS_FILE = "pare-feu_reseaux.json"
NETS_DEFAULTS = {"extra": [], "seeded": False, "wireguard_seen": []}
PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
TAILNET = ipaddress.ip_network("100.64.0.0/10")   # Tailscale : seulement sur une carte Tailscale (voir en haut)
TS_SUFFIX = " (Tailscale)"                        # regles a part, limitees a la carte Tailscale
WIDEST = 16                 # jamais plus large qu'un /16
WG_PREFIX = 24              # adresse WireGuard en /32 : on autorise son /24
MAX_EXTRA = 8


def private_net(text, min_prefix=WIDEST):
    """'10.6.0.0/24' ou '10.6.0.0/255.255.255.0' ou '10.6.0.5' -> IPv4Network prive, sinon None."""
    try:
        t = str(text).strip()
        net = ipaddress.ip_network(t if "/" in t else t + "/24", strict=False)
    except ValueError:
        return None
    if net.version != 4 or net.prefixlen < min_prefix:
        return None
    if not any(net.subnet_of(p) for p in PRIVATE):
        return None
    return net


def is_tailscale(adapter):
    """Carte Tailscale : « Tailscale » dans son nom ou sa description."""
    return "tailscale" in ((adapter.get("alias") or "") + " " + (adapter.get("desc") or "")).lower()


def detect_adapters(timeout=20):
    """Adresses IPv4 des cartes de ce PC (sans droits admin) : [{"ip", "prefix", "alias", "desc"}]."""
    script = ("$r = @(); Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | ForEach-Object { "
              "$a = Get-NetAdapter -InterfaceIndex $_.InterfaceIndex -ErrorAction SilentlyContinue; "
              "$r += @{ ip = $_.IPAddress; prefix = [int]$_.PrefixLength; alias = [string]$_.InterfaceAlias; "
              "desc = [string]$a.InterfaceDescription } }; ConvertTo-Json -Compress -InputObject $r")
    r = _ps(script, timeout=timeout)
    data = json.loads((r.stdout or "").strip() or "[]")
    return data if isinstance(data, list) else [data]


def compute_networks(adapters, extra=(), wireguard_seen=()):
    """{"lan": [(reseau, carte)], "wireguard": [(reseau, carte)], "extra": [reseau], "all": [reseau texte],
    "tailscale": [(100.64.0.0/10, carte)], "tailscale_ips": [adresse de ce PC], "tailscale_ifaces": [nom de carte]}.
    Tailscale n'est JAMAIS dans « all » (regles et filtres valables sur toutes les cartes)."""
    lan, wg, ts, ts_ips, ts_ifaces = [], [], [], [], []
    for a in adapters or []:
        try:
            ip = ipaddress.ip_address(str(a.get("ip", "")))
            prefix = int(a.get("prefix", 32))
        except (ValueError, TypeError):
            continue
        if ip.version == 4 and ip in TAILNET:          # 100.64.0.0/10 : seulement par une carte Tailscale
            alias = str(a.get("alias") or "").strip()
            if is_tailscale(a) and alias:
                if str(ip) not in ts_ips:
                    ts_ips.append(str(ip))
                if alias not in ts_ifaces:
                    ts_ifaces.append(alias)
                    ts.append((TAILNET, alias + (" (%s)" % a["desc"] if a.get("desc") else "")))
            continue
        if ip.version != 4 or ip.is_loopback or ip.is_link_local or not any(ip in p for p in PRIVATE):
            continue
        label = (a.get("alias") or "") + (" (%s)" % a["desc"] if a.get("desc") else "")
        is_wg = "wireguard" in ((a.get("alias") or "") + " " + (a.get("desc") or "")).lower()
        if is_wg and prefix > WG_PREFIX:
            prefix = WG_PREFIX
        prefix = max(prefix, WIDEST)
        net = ipaddress.ip_network("%s/%d" % (ip, prefix), strict=False)
        (wg if is_wg else lan).append((net, label))
    if not wg:
        wg = [(n, "WireGuard deja vu") for n in (private_net(x) for x in wireguard_seen or []) if n]
    ex = [n for n in (private_net(x) for x in extra or []) if n]
    seen, all_nets = set(), []
    for n in [n for n, _ in lan] + [n for n, _ in wg] + ex:
        if n not in seen:
            seen.add(n)
            all_nets.append(n)
    return {"lan": lan, "wireguard": wg, "extra": ex, "all": [str(n) for n in all_nets],
            "tailscale": ts, "tailscale_ips": ts_ips, "tailscale_ifaces": ts_ifaces}


def seed_from_rules(rules, known):
    """Reseaux prives des regles NetWiimote deja en place qui ne sont pas dans known (reseaux detectes)."""
    out = []
    for r in rules or []:
        if r.get("group") != GROUP:
            continue
        for x in _remote_set(r.get("remote")):
            n = private_net(x)
            if n and str(n) not in known and str(n) not in out:
                out.append(str(n))
    return out[:MAX_EXTRA]


def same_networks(remote, expected):
    got = set()
    for x in _remote_set(remote):
        try:
            got.add(str(ipaddress.ip_network(x, strict=False)))
        except ValueError:
            return False
    return bool(got) and got == set(expected)


def cleanup_candidates(rules):
    """Regles a proposer a la suppression (jamais celles du groupe du lanceur)."""
    out = []
    for r in rules:
        if r.get("group") == GROUP:
            continue
        program = os.path.basename(r.get("program") or "").lower()
        ports = set((r.get("ports") or "").split(","))
        remote_any = (r.get("remote") or "Any") in ("Any", "")
        why = None
        if ports & OLD_PORTS and r.get("action") == "Allow":
            why = "ancienne regle du prototype (ports 8889 / 8189)"
        elif (r.get("name") or "").lower().startswith("netwiimote") and r.get("action") == "Allow":
            why = "regle faite a la main, remplacee par les regles du lanceur"
        elif program in PROGRAMS and r.get("action") == "Block":
            why = "BLOQUE %s (cree par Windows si on a refuse sa question) : empeche les regles du lanceur de marcher" % program
        elif program in PROGRAMS and r.get("action") == "Allow" and remote_any:
            why = "autorise %s depuis n'importe quelle adresse (cree par Windows quand on clique Autoriser)" % program
        if why:
            out.append({"id": r["id"], "name": r.get("name") or r["id"], "why": why, "program": r.get("program") or "",
                        "protocol": r.get("protocol") or "", "ports": r.get("ports") or "", "remote": r.get("remote") or "",
                        "enabled": r.get("enabled") == "True", "action": r.get("action")})
    return out


class Firewall:
    def __init__(self, config_dir):
        self._config_dir = config_dir
        self._lock = threading.Lock()
        self._busy = None              # "scan", "configure", "cleanup" ou None
        self._rules = None
        self._scan_time = None
        self._scan_error = None
        self._message = None           # {"ok", "message", "time"}
        self._nets = None              # reseaux calcules (dernier scan ou allowed_networks)
        self._nets_time = 0.0          # moment du calcul (time.monotonic)
        self._nets_lock = threading.Lock()
        self._nets_refreshing = False
        self._adapters = None          # banc : cartes simulees (sinon detect_adapters)
        self.scan()

    # ---- lecture ----
    def scan(self):
        with self._lock:
            if self._busy:
                return {"ok": False, "message": "pare-feu : operation deja en cours"}
            self._busy = "scan"
        threading.Thread(target=self._scan_worker, name="firewall-scan", daemon=True).start()
        return {"ok": True, "message": "lecture du pare-feu..."}

    def _scan_worker(self):
        rules, error = None, None
        try:
            rules = read_rules()
        except (OSError, ImportError) as e:
            error = "lecture du pare-feu impossible : %s" % e
        try:
            nets = self.networks(rules)
        except Exception:
            nets = None
        with self._lock:
            if rules is not None:
                self._rules, self._scan_time = rules, time.strftime("%H:%M:%S")
            self._scan_error = error
            if nets is not None:
                self._nets, self._nets_time = nets, time.monotonic()
            self._busy = None

    # ---- reseaux autorises pour le canal des roles et MediaMTX (5d-bis) ----
    NETS_TTL = 60.0                # recalcul en arriere-plan au plus une fois par minute (tunnel WireGuard allume...)

    def _refresh_nets(self):
        try:
            try:
                rules = read_rules()
            except (OSError, ImportError):
                rules = None
            nets = self.networks(rules)
            with self._lock:
                self._nets, self._nets_time = nets, time.monotonic()
        except Exception:
            pass
        finally:
            self._nets_refreshing = False

    def allowed_networks(self):
        """Reseaux autorises (liste de textes '192.168.1.0/24'...). Premier appel : calcule tout de suite ; ensuite
        recalcule en arriere-plan s'il date de plus de NETS_TTL. Jamais d'exception ; rien de calcule -> []."""
        with self._lock:
            nets, age = self._nets, time.monotonic() - self._nets_time
        if nets is None:
            with self._nets_lock:
                with self._lock:
                    nets = self._nets
                if nets is None:
                    self._nets_refreshing = True
                    self._refresh_nets()
                    with self._lock:
                        nets = self._nets
        elif age > self.NETS_TTL and not self._nets_refreshing:
            self._nets_refreshing = True
            threading.Thread(target=self._refresh_nets, name="firewall-nets", daemon=True).start()
        return list(nets["all"]) if nets else []

    # ---- beta : reseaux autorises (etape 5c) ----
    def _beta(self):
        try:
            return beta_profile.get_beta(self._config_dir)
        except Exception:
            return False

    def networks(self, rules=None):
        """Beta : reseaux autorises calcules maintenant. {"lan", "wireguard", "extra", "all", "error"}."""
        data = settings.load(NETS_FILE, NETS_DEFAULTS, self._config_dir)
        error = None
        try:
            adapters = self._adapters if self._adapters is not None else detect_adapters()
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            adapters, error = [], "cartes reseau illisibles : %s" % e
        nets = compute_networks(adapters, data["extra"], data["wireguard_seen"])
        changed = False
        wg_now = [str(n) for n, label in nets["wireguard"] if label != "WireGuard deja vu"]
        if wg_now and wg_now != data["wireguard_seen"]:
            data["wireguard_seen"] = wg_now                 # retenu : la regle reste juste si le tunnel est coupe
            changed = True
        if not data["seeded"] and rules is not None:
            known = set(nets["all"])
            data["extra"] = list(data["extra"]) + [x for x in seed_from_rules(rules, known) if x not in data["extra"]]
            data["seeded"] = True
            changed = True
            nets = compute_networks(adapters, data["extra"], data["wireguard_seen"])
        if changed:
            settings.save(NETS_FILE, data, self._config_dir)
        out = {"lan": [{"net": str(n), "from": l} for n, l in nets["lan"]],
               "wireguard": [{"net": str(n), "from": l} for n, l in nets["wireguard"]],
               "extra": [str(n) for n in nets["extra"]], "all": nets["all"], "error": error,
               "tailscale": [{"net": str(n), "from": l} for n, l in nets["tailscale"]],
               "tailscale_ips": list(nets["tailscale_ips"]), "tailscale_ifaces": list(nets["tailscale_ifaces"])}
        return out

    def tailscale_ips(self):
        """Adresses Tailscale de CE PC (canal des roles : un ami en 100.64.0.0/10 n'est accepte que s'il arrive sur
        l'une d'elles). Meme cache que allowed_networks ; jamais d'exception."""
        try:
            self.allowed_networks()
            with self._lock:
                nets = self._nets
            return list(nets.get("tailscale_ips") or []) if nets else []
        except Exception:
            return []

    def stream_networks(self):
        """Reseaux autorises a regarder la diffusion (MediaMTX) : allowed_networks + 100.64.0.0/10 si une carte
        Tailscale est la. MediaMTX ne voit pas la carte : c'est le pare-feu (regles « (Tailscale) » limitees a la carte
        Tailscale) qui refuse une adresse 100.x venue d'une autre carte."""
        nets = self.allowed_networks()
        return nets + ([str(TAILNET)] if self.tailscale_ips() else [])

    def set_extra(self, text):
        """Beta : « reseaux en plus » tapes par l'hote ('10.6.0.0/24, 172.20.0.0/16'). Prives seulement."""
        items = [x for x in str(text or "").replace(";", ",").replace(" ", ",").split(",") if x.strip()]
        nets, bad = [], []
        for x in items:
            n = private_net(x)
            if n is None:
                bad.append(x.strip())
            elif str(n) not in nets:
                nets.append(str(n))
        if bad:
            return {"ok": False, "message": "pare-feu : refuse (reseau prive seulement, ex. 10.6.0.0/24) : %s"
                    % ", ".join(bad)}
        if len(nets) > MAX_EXTRA:
            return {"ok": False, "message": "pare-feu : %d reseaux en plus au maximum" % MAX_EXTRA}
        data = settings.load(NETS_FILE, NETS_DEFAULTS, self._config_dir)
        data["extra"], data["seeded"] = nets, True
        if not settings.save(NETS_FILE, data, self._config_dir):
            return {"ok": False, "message": "pare-feu : reglage non enregistre (config)"}
        self.scan()
        return {"ok": True, "message": "pare-feu : reseaux en plus enregistres (%s). Clique « Configurer le pare-feu » "
                "pour les appliquer." % (", ".join(nets) or "aucun")}

    # ---- modification (droits administrateur) ----
    def configure(self):
        return self._run_admin("configure", None, None)

    def configure_lines(self, subnets, tailscale_ifaces=()):
        """Commandes PowerShell des regles du lanceur pour ces reseaux (ne les applique pas). tailscale_ifaces : cartes
        Tailscale de ce PC -> regles « (Tailscale) » a part : 100.64.0.0/10 SEULEMENT par ces cartes."""
        if not subnets and not tailscale_ifaces:
            raise ValueError("aucun reseau")
        lines = ["Remove-NetFirewallRule -Group %s -ErrorAction SilentlyContinue" % _q(GROUP)]
        remote = ",".join(_q(s) for s in subnets)
        ifaces = ",".join(_q(s) for s in tailscale_ifaces)
        for name, proto, port, use in RULES:
            if subnets:
                lines.append("New-NetFirewallRule -DisplayName %s -Group %s -Description %s -Direction Inbound -Action Allow "
                             "-Protocol %s -LocalPort %d -RemoteAddress %s -Profile Any | Out-Null"
                             % (_q(name), _q(GROUP), _q("Lanceur NetWiimote : " + use), proto, port, remote))
            if tailscale_ifaces:
                lines.append("New-NetFirewallRule -DisplayName %s -Group %s -Description %s -Direction Inbound -Action Allow "
                             "-Protocol %s -LocalPort %d -RemoteAddress %s -InterfaceAlias %s -Profile Any | Out-Null"
                             % (_q(name + TS_SUFFIX), _q(GROUP), _q("Lanceur NetWiimote : " + use + " (Tailscale)"),
                                proto, port, _q(str(TAILNET)), ifaces))
        return lines

    def _configure_plan(self):
        """(lignes, texte de fin) : reseaux calcules (beta cochee ou non). Leve ValueError si aucun reseau."""
        beta = self._beta()
        try:
            rules = read_rules()
        except (OSError, ImportError):
            rules = None
        nets = self.networks(rules)
        ts = nets.get("tailscale_ifaces") or []
        if not nets["all"] and not ts:
            raise ValueError("aucun reseau local prive detecte (rien n'est ouvert a Internet)" +
                             (" : ajoute un reseau dans « Reseaux en plus »" if beta else ""))
        with self._lock:
            self._nets, self._nets_time = nets, time.monotonic()
        lines = self.configure_lines(nets["all"], ts)
        if not beta:                                       # texte d'avant
            return lines, "regles du lanceur creees ou mises a jour"
        return lines, "regles du lanceur creees ou mises a jour (%s)" % ", ".join(
            nets["all"] + (["Tailscale %s par %s" % (TAILNET, ", ".join(ts))] if ts else []))

    def cleanup(self, ids):
        with self._lock:
            known = {c["id"]: c for c in cleanup_candidates(self._rules or [])}
        ids = [i for i in (ids or []) if i in known]       # seulement des regles montrees a l'hote
        if not ids:
            return {"ok": False, "message": "aucune regle cochee"}
        lines = ["Remove-NetFirewallRule -Name %s" % _q(i) for i in ids]
        return self._run_admin("cleanup", lines, "%d ancienne(s) regle(s) supprimee(s)" % len(ids))

    def _run_admin(self, kind, lines, done_text):
        with self._lock:
            if self._busy:
                return {"ok": False, "message": "pare-feu : operation deja en cours"}
            self._busy = kind
        threading.Thread(target=self._admin_worker, args=(kind, lines, done_text), name="firewall-" + kind, daemon=True).start()
        return {"ok": True, "message": "Windows va demander l'autorisation (fenetre Oui / Non)..."}

    def _admin_worker(self, kind, lines, done_text):
        if lines is None:                                  # configure : reseaux calcules ici (hors fil de l'interface)
            try:
                lines, done_text = self._configure_plan()
            except ValueError as e:
                with self._lock:
                    self._message = {"ok": False, "message": "pare-feu : %s" % e, "time": time.strftime("%H:%M:%S")}
                    self._busy = None
                return
        os.makedirs(self._config_dir, exist_ok=True)
        script = os.path.join(self._config_dir, "pare-feu_%s.ps1" % kind)
        result = os.path.join(self._config_dir, "pare-feu_%s.json" % kind)
        body = ["$ErrorActionPreference = 'Stop'", "$errs = @()"]
        for line in lines:
            body.append("try { %s } catch { $errs += $_.Exception.Message }" % line)
        body.append("@{ ok = ($errs.Count -eq 0); errors = $errs } | ConvertTo-Json -Compress | "
                    "Out-File -Encoding utf8 -FilePath %s" % _q(result))
        try:
            if os.path.exists(result):
                os.remove(result)
            with open(script, "w", encoding="utf-8-sig") as f:
                f.write("\n".join(body) + "\n")      # mode texte : Windows ajoute lui-meme les \r
            launch = ("try { Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList "
                      "'-NoProfile','-ExecutionPolicy','Bypass','-File',%s; 'started' } catch { 'refused' }" % _q('"%s"' % script))
            r = _ps(launch, timeout=300)
            if "refused" in (r.stdout or ""):
                msg = {"ok": False, "message": "pare-feu : autorisation refusee par Windows (rien n'a change)"}
            else:
                try:
                    with open(result, "r", encoding="utf-8-sig") as f:
                        data = json.load(f)
                except (OSError, ValueError):
                    data = None
                if data is None:
                    msg = {"ok": False, "message": "pare-feu : pas de resultat (script interrompu ?)"}
                elif data.get("ok"):
                    msg = {"ok": True, "message": "pare-feu : " + done_text}
                else:
                    errs = data.get("errors") or []
                    errs = errs if isinstance(errs, list) else [errs]
                    msg = {"ok": False, "message": "pare-feu : %d erreur(s) : %s" % (len(errs), " | ".join(map(str, errs[:3])))}
        except (OSError, subprocess.SubprocessError) as e:
            msg = {"ok": False, "message": "pare-feu : impossible de lancer PowerShell : %s" % e}
        with self._lock:
            self._message = dict(msg, time=time.strftime("%H:%M:%S"))
            self._busy = None
        self.scan()                                        # etat a jour apres la modification

    # ---- etat ----
    def state(self):
        with self._lock:
            rules, busy, nets = self._rules, self._busy, self._nets
            out = {"busy": busy, "scan_time": self._scan_time, "error": self._scan_error, "message": self._message}
        beta = self._beta()
        if beta and nets is not None:
            out["networks"] = nets                         # beta seulement : reponse identique a avant sinon
        if rules is None:
            out.update(rules=[], candidates=[], all_ok=False)
        else:
            st = rule_status(rules, nets["all"] if nets else None, bool(nets and nets.get("tailscale_ifaces")))
            out.update(rules=st, candidates=cleanup_candidates(rules), all_ok=all(e["level"] == "ok" for e in st))
        return out
