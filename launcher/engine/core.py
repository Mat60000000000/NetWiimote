"""Chef d'orchestre du moteur : relais DSU + interrogation de Cemu toutes les 2 s + joueurs + ordres."""
import os
import threading
import time

from . import players as pl
from . import profile as beta_profile
from . import settings
from . import cemu_backup
from .dsu_relay import DsuRelay
from .emulators import CemuEmulator
from .emulators.cemu import STOP_TIMEOUT           # a deplacer dans l'interface Emulator (close_game) plus tard
from .access import SessionAccess, is_local, norm_ip
from .firewall import Firewall
from .local_pads import LocalPads
from .emulators.cemu.profiles import ensure_dsu_gamepad_profile, read_dsu_address
from .emulators.cemu import profiles as cemu_profiles
from .local_pads import LOCAL_ADDR
from .roles import PORT as ROLES_PORT, RolesServer
from .stream import StreamManager
from .update_pack import UpdatePack, files as launcher_files, content_id as launcher_id, SIGNATURE
from . import signature_maj
from . import discord_rpc, discord_invite

POLL = 2.0
HOST_SETTINGS = "hote.json"
# gamepad_profile : profil Cemu (controllerProfiles\<nom>.xml, seulement lu) dont Cemu reprend les touches de la manette
# DSU quand la place GamePad n'en a pas a garder (apres "Reprendre le GamePad" par exemple)
HOST_DEFAULTS = {"relay_on": False, "gamepad_profile": "Ami DSU relais",
                 "local_pad_on": False, "local_profile": "Hote DSU local",     # Mes manettes (sc2dsu sur ce PC)
                 "protect_wiimotes": True,       # Wiimotes reseau : seulement les amis admis par le code de session
                 "rumble_on": True,              # beta : vibration du jeu sur chaque place Wiimote (commande rumble de Cemu)
                 "discord_on": False}            # beta : « Invitations Discord » (statut avec « Rejoindre »)
RUMBLE_EVERY = 2.0         # beta : au plus un envoi « rumble N on|off » par place toutes les 2 s
GP_RETURN_AFTER = 20.0     # beta : l'ami qui a le GamePad est parti depuis 20 s -> le GamePad revient a la manette de l'hote
GP_DONE_SHOWN = 60.0       # beta : message « GamePad rendu a l'hote » affiche 60 s
RELEASE_WAIT = 10.0        # beta « Liberer » une Wiimote : l'ami a 10 s pour arreter son pont
RELEASE_SHOWN = 30.0       # beta : resultat (fait / pas de reponse) affiche 30 s
MOVE_WAIT = 10.0           # 21/12 : deplacer une Wiimote par le lanceur : l'ami a 10 s pour annoncer ses nouveaux ponts
MOVE_SHOWN = 30.0          # 21/12 : resultat garde 30 s (etat « moves »)
RELAY_PORT = 26761         # beta : port ou Cemu lit la manette de l'ami (relais DSU), si le relais ne le dit pas
PROTECT_REPEAT = 5.0
PROTECT_KEEP = 600.0       # un ami admis reste autorise pour ses Wiimotes 10 min apres sa derniere demande (sauf Nouveau code)     # liste des amis admis renvoyee a Cemu au moins toutes les 5 s (Cemu relance entre-temps)
CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")


def close_result(r, name):
    """Traduit la reponse de Cemu a 'stop' : {"level": "ok" | "warn", "message", "need_force"}."""
    text = r["message"]
    if r["ok"]:
        closed = name
        if "game closed:" in text:
            closed = text.split("game closed:", 1)[1].rstrip(")").strip() or name
        return {"level": "ok", "message": "jeu ferme" + (" : %s" % closed if closed else ""), "need_force": False}
    if not r.get("replied", True):
        return {"level": "warn", "message": text, "need_force": False}           # message habituel "Cemu ne repond pas"
    if "writing a file" in text:
        return {"level": "warn", "need_force": True, "message":
                "le jeu vient peut-etre de sauvegarder (il ecrivait un fichier il y a moins de 3 s) : "
                "attends quelques secondes et reessaie, ou ferme quand meme"}
    if "input settings window is open" in text:
        return {"level": "warn", "message": "ferme la fenetre des reglages de manettes de Cemu, puis reessaie", "need_force": False}
    if "no game running" in text:
        return {"level": "warn", "message": "aucun jeu en cours", "need_force": False}
    if "did not close" in text:
        return {"level": "warn", "message": "le jeu ne s'est pas ferme en 15 s (regarde la fenetre de Cemu)", "need_force": False}
    return {"level": "warn", "message": "Cemu : %s" % text, "need_force": False}


class Engine:
    def __init__(self, config_dir=CONFIG_DIR, restore=True):
        self._emu = CemuEmulator()                 # seul endroit qui choisit l'emulateur
        self._cemu = self._emu.client              # ordres pas encore passes par l'interface Emulator
        self._firewall = Firewall(config_dir)       # lu tout de suite (registre), modifie seulement sur ordre
        self._access = SessionAccess(config_dir)   # code de session : seuls les amis qui l'ont tape sont admis
        self._stream = StreamManager(self._emu, config_dir, auth_url="http://127.0.0.1:%d/mtx-auth" % ROLES_PORT,
                                     networks=self._firewall.stream_networks)   # 5d-bis ; 15/12 : + Tailscale si carte
        self._names = pl.NameStore(os.path.join(config_dir, "players.json"))
        self._owned_names = pl.OwnedNames(os.path.join(config_dir, "noms_beta.json"))   # beta : nom par ami
        self._relay = None
        self._local = LocalPads()                  # Mes manettes : sc2dsu sur ce PC
        self._lock = threading.Lock()
        self._cemu_state = {"ok": False, "error": "pas encore interroge", "controllers": [], "time": None}
        self._last_reply = None
        self._closing = False        # "stop" envoye a Cemu, reponse attendue (jusqu'a 20 s)
        self._close_msg = None       # resultat de la derniere fermeture : {"level": ok|warn, "message", "need_force"}
        self._running = True
        self._wake = threading.Event()
        # mise a jour en un clic des lanceurs amis : zip fait depuis ce dossier de lanceur, refait quand il change
        self._update_pack = UpdatePack(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self._sig = {"checked": 0.0, "key": None, "state": None}   # 5c : signature de CE lanceur (ligne discrete)
        self._roles = RolesServer(self.roles_answer, access=self._access,      # canal des roles (code de session verifie)
                                  networks=self._firewall.allowed_networks,   # 5d-bis : reseaux calcules, jamais en dur
                                  tailnet=self._firewall.tailscale_ips,       # 15/12 : Tailscale, par sa carte seulement
                                  update=self._update_pack, udp_count=self._udp_test_count,
                                  stream_busy=self._stream.watching)
        self._releases = {}                        # beta « Liberer » une Wiimote : pont -> suivi
        self._roles.release_fn = self._release_requests
        self._moves = {}                           # 21/12 : deplacer des Wiimotes par le lanceur : ip -> suivi
        self._move_seq = 0
        self._roles.move_fn = self._move_order
        self._stream.namer = lambda ip: self._friend_names().get(ip) or ip    # pseudos dans la liste des encodages
        self._config_dir = config_dir
        self._protect_on = settings.load(HOST_SETTINGS, HOST_DEFAULTS, config_dir)["protect_wiimotes"]
        self._protect_sent = (False, None, 0.0)   # (envoye ?, liste envoyee ou None = ouvert, moment)
        # beta « Vibrations » : place -> moment du dernier envoi ; ancien Cemu (commande inconnue) ; derniere erreur
        self._rumble_sent = {}
        self._rumble_old_cemu = False
        self._rumble_error = None
        # beta « Invitations Discord » : client cree a la premiere case cochee ; groupe tire au hasard par lancement
        self._discord = None
        self._discord_party = discord_invite.new_party_id()
        self._discord_info = {}
        # amis autorises pour leurs Wiimotes : ip -> derniere admission. Une admission qui expire (15 s sans demande :
        # lanceur ami fige, mise a jour en cours) ou un redemarrage du lanceur hote ne coupe plus leurs Wiimotes
        # (Cemu les lachait, puis refaisait le reglage du MotionPlus : message dans le jeu). Vide au Nouveau code.
        self._protect_keep = {}
        self._protect_seeded = False
        self._protect_error = None
        # beta : retour automatique du GamePad a l'hote (une seule fois par depart de l'ami)
        self._now = time.monotonic                 # remplacable au banc (horloge simulee)
        self._gp_gone_since = None                 # l'ami du relais ne repond plus depuis ce moment
        self._gp_fired = False                     # retour deja fait (ou tente) pour ce depart
        self._gp_friend = None                     # pseudo du dernier ami vu sur le relais (pour « PC de test (parti) »)
        self._gp_done = None                       # {"ok", "message", "at"} : dernier retour automatique
        self._gp_profile_dir = None                # banc : dossier des profils Cemu (sinon celui de Cemu)
        # beta : premier lancement du lanceur hote -> copie datee des profils de manettes Cemu (une seule fois)
        self._cemu_backup = None
        self._backup_cemu_profiles()
        self._poller = threading.Thread(target=self._poll_loop, name="CemuPoll", daemon=True)
        self._poller.start()
        # etape 11 : ouvert par Windows (restore=False) -> rien n'est relance tout seul (le reglage reste enregistre)
        if not restore:
            if settings.load(HOST_SETTINGS, HOST_DEFAULTS, config_dir)["relay_on"]:
                self._reply({"ok": True, "message": "ouvert au démarrage de Windows : relais DSU pas relancé "
                                                    "(clique sur Démarrer quand tu joues)"})
        # relais DSU : redemarre tout seul s'il tournait quand le lanceur a ete ferme
        elif settings.load(HOST_SETTINGS, HOST_DEFAULTS, config_dir)["relay_on"]:
            r = self.start_relay()
            self._reply({"ok": r["ok"], "message": "relais DSU redemarre automatiquement : " + r["message"]
                         if r["ok"] else "relais DSU non redemarre : " + r["message"]})
        # Mes manettes : sc2dsu relance s'il avait ete lance par le lanceur (pas quand Windows a ouvert le lanceur)
        if restore and settings.load(HOST_SETTINGS, HOST_DEFAULTS, config_dir)["local_pad_on"]:
            self._local.start()

    # ---- ordres ----
    def _udp_test_count(self, test_id):
        """Paquets de test recus par le relais DSU (None : relais arrete). test_id None : le relais tourne-t-il ?"""
        with self._lock:
            relay = self._relay
        if relay is None or not relay.state().get("running"):
            return None
        return 0 if test_id is None else relay.test_count(test_id)

    def start_relay(self, listen="0.0.0.0:26770", cemu="127.0.0.1:26761", slot=1, friend_slot=0):
        with self._lock:
            if self._relay is not None and self._relay.state()["running"]:
                return {"ok": True, "message": "relais deja demarre"}
            try:
                relay = DsuRelay(listen, cemu, slot, friend_slot, allow=self._access.allowed)
            except ValueError as e:
                return self._reply({"ok": False, "message": "adresse invalide : %s" % e})
            self._relay = relay
        r = relay.start()
        if r.get("ok"):
            self._save_relay_on(True)
        return self._reply(r)

    def stop_relay(self, remember=True):
        """remember=False : arret a la fermeture du lanceur (le relais redemarrera au prochain lancement)."""
        with self._lock:
            relay, self._relay = self._relay, None
        if relay is not None:
            relay.stop()
        if remember:
            self._save_relay_on(False)
        return self._reply({"ok": True, "message": "relais arrete"})

    def _save_relay_on(self, on):
        data = settings.load(HOST_SETTINGS, HOST_DEFAULTS, self._config_dir)
        if data["relay_on"] != on:
            data["relay_on"] = on
            settings.save(HOST_SETTINGS, data, self._config_dir)

    def signature_state(self):
        """Signature de ce lanceur (SIGNATURE.json) : {"etat": officielle|test|fausse, "version", "raison"}.
        Relue au plus toutes les 10 s, recalculee seulement si l'empreinte ou SIGNATURE.json changent. Aucun blocage."""
        s = self._sig
        now = time.monotonic()
        if s["state"] is not None and now - s["checked"] < 10:
            return s["state"]
        s["checked"] = now
        root = self._update_pack.root
        try:
            try:
                with open(os.path.join(root, SIGNATURE), "rb") as f:
                    raw = f.read()
            except OSError:
                raw = None
            key = (launcher_id(root), raw)
            if key != s["key"] or s["state"] is None:
                r = signature_maj.check(root, launcher_files)
                s["key"], s["state"] = key, {"etat": r["etat"], "version": r["version"], "raison": r["raison"]}
        except OSError as e:
            s["state"] = {"etat": "test", "version": None, "raison": "illisible (%s)" % e}
        return s["state"]

    def get_state(self):
        with self._lock:
            relay = self._relay
            cemu = dict(self._cemu_state)
            last = self._last_reply
            game = {"name": cemu.get("game"), "closing": self._closing, "result": self._close_msg}
        rstate = relay.state() if relay is not None else {"running": False, "error": None}
        return dict({"cemu": cemu, "relay": rstate, "last_reply": last, "game": game, "emulator": self._emu.name,
                     "features": sorted(self._emu.features()), "stream": self._stream.state(),
                     "signature": self.signature_state(),
                     "roles": self._roles.state(), "session": self._access.state(),
                     "firewall": self._firewall.state(), "local": self._local.state(),
                     "protect": self._protection_state(cemu)},
                    **self._players(cemu, rstate), **self._gp_state(cemu, rstate), **self._kick_state(),
                    **self._rumble_state(cemu), **self._cemu_backup_state(),
                    **self._release_state(), **self._discord_state(), **self._move_state())

    def _gp_state(self, cemu, rstate):
        if not self._beta_on():
            return {}                                # beta decochee : reponse identique a avant
        try:
            return {"gp": self.gamepad_view(cemu, rstate)}
        except Exception:
            return {}

    def _kick_state(self):
        """Beta (boutons Expulser / Bannir de la page hote) : {"kick": {"friends": [{"ip", "name", "places", "waiting"}]}}
        = chaque ami (jamais ce PC) avec ses places (memes regles que les profils) et ses manettes DSU en attente.
        Beta decochee : rien (reponse identique a avant)."""
        if not self._beta_on():
            return {}
        try:
            names = self._friend_names()
            friends = {}
            def add(ip):
                return friends.setdefault(ip, {"ip": ip, "name": names.get(ip) or ip, "places": [], "waiting": []})
            for f in self._roles.state()["friends"]:
                add(f["addr"])["can_release"] = bool(f.get("can_release"))   # « Liberer » une Wiimote possible
            for ip, places in self.profile_owners()["owners"].items():
                if ip != "hote":
                    add(ip)["places"] = sorted(places)
            for ip, keys in self.waiting_owners().items():
                add(ip)["waiting"] = list(keys)
            out = [f for ip, f in friends.items() if ip and not is_local(ip) and not self._access.removed(ip)]   # retires : liste Retires
            return {"kick": {"friends": sorted(out, key=lambda f: (f["name"].lower(), f["ip"]))}}
        except Exception:
            return {}

    # ---- canal des roles ----
    def set_profile_hub(self, hub):
        """Beta : profils des joueurs relayes par le canal des roles (engine/profile_net.py)."""
        self._roles.profiles = hub

    def slot_view(self):
        """Beta (engine/places.py) : places Wiimote et leur pont lus dans l'etat de Cemu deja releve, ponts branches,
        ponts annonces par les amis. Lecture seule, aucune commande a Cemu."""
        with self._lock:
            cemu = dict(self._cemu_state)
        places, connected = [], set()
        for ctl in cemu.get("controllers", []) or []:
            if ctl.get("type") != "Wiimote" or ctl.get("gamepad_target"):
                continue
            nets = [d for d in ctl.get("devices", []) if d.get("api") == "Wiimote" and d.get("netslot") is not None
                    and 0 <= d["netslot"] <= 3]
            if nets:
                places.append((ctl["number"], nets[0]["netslot"]))
            connected |= {d["netslot"] for d in nets if d.get("connected")}
        friends = {f["addr"]: list(f.get("slots") or []) for f in self._roles.state()["friends"]}
        return {"places": places, "connected": connected, "friends": friends}

    def pad_view(self):
        """Beta (engine/pad_states.py) : joueurs connectes, places libres, places -> pont, ponts annonces. Lecture seule."""
        with self._lock:
            cemu = dict(self._cemu_state)
        if not cemu.get("ok", True) and not cemu.get("controllers"):
            return {"players": [], "free": [], "places": [], "friends": {}}
        view = self._players(cemu, self._relay_state())
        sv = self.slot_view()
        return {"players": [{"place": p["place"], "key": p["key"]} for p in view["players"]],
                "free": [f["place"] for f in view["free_places"]], "places": sv["places"], "friends": sv["friends"]}

    def set_pad_states(self, pads):
        self._roles.pad_states = pads

    def set_slot_offers(self, offers):
        self._roles.places = offers

    def profile_owners(self):
        """Beta (affichage des profils) : {ip de l'ami ou "hote": [places]} avec les memes regles que « you » de
        roles_answer (pont N -> l'ami qui l'envoie, manette DSU du relais -> l'ami du relais, Mes manettes -> l'hote).
        Lecture seule : ne change ni les joueurs ni l'attribution. "conflicts" : une place reclamee par deux amis."""
        with self._lock:
            cemu = dict(self._cemu_state)
        rstate = self._relay_state()
        players = self._players(cemu, rstate)["players"]
        agent_ip = (rstate.get("agent") or "").rsplit(":", 1)[0] if rstate.get("agent_alive") else None
        dsu_key = "dsu:%d" % rstate.get("slot", 1) if rstate.get("running") else None
        local = self._local.state()
        local_key = "dsu:%d" % local["pads"][0] if local["running"] and local["pads"] else None
        friends = self._roles.state()["friends"]
        owners, conflicts = {}, []
        for p in players:
            key, who = p["key"], []
            if key.startswith("net:"):
                who = [f["addr"] for f in friends if int(key[4:]) in (f.get("slots") or [])]
            elif key == local_key or p.get("host_pad"):      # Mes manettes, ou manette branchee sur ce PC (Pro Controller)
                who = ["hote"]
            elif dsu_key and key == dsu_key:
                rf = self._relay_friend(rstate)                  # vivant, ou le dernier vu (parti) : sa photo reste
                who = [rf[0]] if rf else []
            if len(who) > 1:
                conflicts.append({"place": p["place"], "who": who})
            for w in who[:1]:
                owners.setdefault(w, []).append(p["place"])
        return {"owners": owners, "conflicts": conflicts}

    def waiting_owners(self):
        """Beta (page de l'hote, affichage) : {ip de l'ami: [cles des manettes DSU en attente]} : la manette DSU du relais
        (son agent) ou une manette DSU en attente (dsuwait:ip). Lecture seule : ne change ni les joueurs ni l'attribution."""
        with self._lock:
            cemu = dict(self._cemu_state)
        rstate = self._relay_state()
        view = self._players(cemu, rstate)
        agent_ip = (rstate.get("agent") or "").rsplit(":", 1)[0] if rstate.get("agent_alive") else None
        dsu_key = "dsu:%d" % rstate.get("slot", 1) if rstate.get("running") else None
        friends = self._roles.state()["friends"]
        out = {}
        for w in view["waiting"]:
            key, ip = w["key"], None
            if key.startswith("dsuwait:"):
                ip = key[len("dsuwait:"):]
            elif dsu_key and key == dsu_key and agent_ip and any(f["addr"] == agent_ip and f.get("dsu") for f in friends):
                ip = agent_ip
            if ip:
                out.setdefault(ip, []).append(key)
        return out

    def roles_answer(self, ip, name, slots, dsu, want=None):
        """Reponse a un lanceur ami (adresse ip, ponts Wiimote 'slots', manette DSU ou non).
        L'ami est reconnu a ses ponts (cle net:N) ou, pour la manette DSU, a son adresse (celle de l'agent du relais)."""
        with self._lock:
            cemu = dict(self._cemu_state)
        rstate = self._relay_state()
        view = self._players(cemu, rstate)
        players = view["players"]
        agent_ip = (rstate.get("agent") or "").rsplit(":", 1)[0] if rstate.get("agent_alive") else None
        dsu_key = "dsu:%d" % rstate.get("slot", 1) if rstate.get("running") else None

        def mine(key):
            if key.startswith("net:"):
                return int(key[4:]) in slots
            return bool(dsu and key == dsu_key and agent_ip == ip)

        holder = next((p for p in players if p.get("gamepad")), None)
        you_gamepad = bool(holder and mine(holder["key"]))
        dsu_state = None                         # ta manette DSU : active (va a Cemu) ou en attente
        if dsu and rstate.get("running"):
            if agent_ip == ip:
                dsu_state = {"state": "active"}
            elif ip in rstate.get("waiting", []):
                active = next((p for p in players if p["key"] == dsu_key), None) or \
                    next((w for w in view["waiting"] if w["key"] == dsu_key), None)
                dsu_state = {"state": "waiting", "holder": pl.display_name(active) if active else None}
        # ce que l'ami regarde et en quelle qualite (l'hote n'encode que les qualites demandees)
        descs = {s["id"]: s for s in self._emu.screens()}
        if want is None:                          # ancien lanceur ami : il ne sait montrer que le GamePad
            want = ("%s:" % next((i for i, s in descs.items() if s.get("private")), "")) if you_gamepad else ""
        sid, _, qid = (want or "").partition(":")
        if sid in descs and (you_gamepad or not descs[sid].get("private")):
            self._stream.set_demand(ip, sid, qid)
        else:
            self._stream.set_demand(ip, None, None)
        screens = []
        for s in self._stream.public_info(ip):
            # for_you : cet ecran est pour lui (ready dit en plus si son flux est deja envoye)
            screens.append(dict(s, for_you=bool(you_gamepad if s["private"] else True)))
        return {
            "ok": True,
            "emulator": self._emu.name,
            "game": cemu.get("game") if cemu.get("ok") else None,
            "players": [{"place": p["place"], "name": pl.display_name(p), "device": p["device"],
                         "gamepad": bool(p.get("gamepad")), "you": mine(p["key"])} for p in players],
            "gamepad": {"holder": pl.display_name(holder) if holder else None,
                        "place": holder["place"] if holder else None, "you": you_gamepad},
            "screens": screens,
            "dsu": dsu_state,
        }

    # ---- diffusion des ecrans (GamePad) ----
    def stream_enable(self, enabled):
        r = self._stream.set_enabled(bool(enabled))
        self._wake.set()                          # agir tout de suite
        return self._reply(r)

    # ---- pare-feu ----
    def firewall_scan(self):
        return self._reply(self._firewall.scan())

    def firewall_configure(self):
        return self._reply(self._firewall.configure())

    def firewall_cleanup(self, ids):
        return self._reply(self._firewall.cleanup(list(ids or [])))

    def firewall_set_extra(self, text):            # beta : « Reseaux en plus » du pare-feu (etape 5c)
        if not self._beta_on():
            return self._reply({"ok": False, "message": "pare-feu : reglage reserve a la beta"})
        return self._reply(self._firewall.set_extra(text))

    def new_session_code(self):
        """Nouveau code : les amis deja admis doivent taper le nouveau (Wiimotes reseau coupees au passage suivant)."""
        r = self._reply(self._access.renew())
        with self._lock:
            self._protect_keep.clear()                  # les anciens amis doivent taper le nouveau code
            self._protect_seeded = True                 # (pas de reprise de la liste de Cemu)
        self._wake.set()
        return r

    # ---- beta : sauvegarde des profils de manettes Cemu au premier lancement (installateur hote, etape 5b) ----
    def _backup_cemu_profiles(self, src=None):
        """%APPDATA%/Cemu/controllerProfiles copie UNE fois dans un dossier date a cote (engine/cemu_backup.py).
        Beta decochee : rien. Ne leve jamais d'exception (le lanceur demarre quoi qu'il arrive)."""
        try:
            if not self._beta_on():
                return
            r = cemu_backup.backup_profiles(src or cemu_profiles.PROFILE_DIR, self._config_dir)
        except Exception as e:
            r = {"message": None, "error": "Sauvegarde des profils de manettes Cemu impossible : %s" % e}
        if r.get("message") or r.get("error"):
            with self._lock:
                self._cemu_backup = {"ok": not r.get("error"), "message": r.get("message") or r.get("error"),
                                     "time": time.strftime("%H:%M:%S")}

    def _cemu_backup_state(self):
        """Beta : {"cemu_backup": {"ok", "message", "time"}} si une sauvegarde (ou une erreur) a eu lieu a ce lancement."""
        if not self._beta_on():
            return {}
        with self._lock:
            b = getattr(self, "_cemu_backup", None)
        return {"cemu_backup": dict(b)} if b else {}

    # ---- beta : « Vibrations » (case de la page hote, cochee par defaut) ----
    def set_rumble_on(self, on):
        """Reglage enregistre (config/hote.json) ; applique par _sync_rumble au prochain releve de Cemu (~1 s)."""
        if not self._beta_on():
            return self._reply({"ok": False, "message": "Vibrations : mode beta seulement"})
        on = bool(on)
        data = settings.load(HOST_SETTINGS, HOST_DEFAULTS, self._config_dir)
        data["rumble_on"] = on
        settings.save(HOST_SETTINGS, data, self._config_dir)
        with self._lock:
            self._rumble_sent = {}                     # envoye tout de suite
        self._wake.set()
        return self._reply({"ok": True, "message": "Vibrations des Wiimotes : %s" % ("activees" if on else "coupees")})

    # ---- beta : « Invitations Discord » (case de l'onglet Avance, decochee par defaut) ----
    def set_discord_on(self, on):
        """Reglage enregistre (config/hote.json) ; presence mise a jour par _sync_discord (~1 s)."""
        if not self._beta_on():
            return self._reply({"ok": False, "message": "Invitations Discord : mode bêta seulement"})
        on = bool(on)
        data = settings.load(HOST_SETTINGS, HOST_DEFAULTS, self._config_dir)
        data["discord_on"] = on
        settings.save(HOST_SETTINGS, data, self._config_dir)
        if not on and self._discord is not None:
            self._discord.update(False)
        self._wake.set()
        return self._reply({"ok": True, "message": "Invitations Discord : %s" % (
            "statut « En partie » avec « Rejoindre » (si Discord est ouvert)" if on else "statut retiré")})

    def _discord_on(self):
        return bool(settings.load(HOST_SETTINGS, HOST_DEFAULTS, self._config_dir).get("discord_on", False))

    def _sync_discord(self):
        """Case cochee (beta) et lanceur hote ouvert : statut Discord avec le nombre de joueurs et un secret SANS le
        code de session (adresse:port|jeton d'invitation). Sinon : statut retire. Ne bloque jamais."""
        want = self._running and self._beta_on() and self._discord_on()
        if not want:
            if self._discord is not None:
                self._discord.update(False)
            return
        if self._discord is None:
            self._discord = discord_rpc.DiscordRpc()
        addr, source = discord_invite.pick_address(self._roles.last_local_addr)
        players = 1 + len([ip for ip in self._access.state()["admitted"] if not is_local(ip)])
        activity = discord_invite.host_activity(addr, ROLES_PORT, self._access.tokens, players, self._discord_party)
        self._discord.update(True, activity)
        with self._lock:
            self._discord_info = {"addr": addr, "source": source, "players": min(players, discord_invite.PARTY_MAX)}

    def discord_state(self):                         # page hote : case « Invitations Discord » (lecture legere)
        return self._discord_state()

    def _discord_state(self):
        if not self._beta_on():
            return {}                                # beta decochee : reponse identique a avant
        st = self._discord.state() if self._discord is not None else {"connected": False, "ready": False, "error": None}
        with self._lock:
            info = dict(self._discord_info)
        return {"discord": dict(info, on=self._discord_on(), connected=st["connected"], ready=st["ready"],
                                error=st["error"])}

    def _rumble_on(self):
        return bool(settings.load(HOST_SETTINGS, HOST_DEFAULTS, self._config_dir).get("rumble_on", True))

    def _sync_rumble(self, st):
        """Beta : chaque place Wiimote (amis et Wiimote de ce PC) dont la vibration lue dans le status differe du reglage
        recoit « rumble N on|off » (au plus une fois toutes les RUMBLE_EVERY s par place). Cemu ferme : rien ; ancien Cemu
        (commande inconnue) : rien jusqu'a sa fermeture ; beta decochee : rien n'est lu ni envoye."""
        if not self._beta_on():
            return
        if not st.get("ok"):
            with self._lock:                            # Cemu ferme / relance : on reessaie tout a son retour
                self._rumble_sent, self._rumble_old_cemu = {}, False
            return
        set_rumble = getattr(self._emu, "set_rumble", None)
        if set_rumble is None:
            return
        with self._lock:
            if self._rumble_old_cemu:
                return
        want = self._rumble_on()
        now = time.monotonic()
        for ctl in st.get("controllers") or []:
            if ctl.get("type") != "Wiimote":
                continue
            devs = [d for d in ctl.get("devices") or [] if d.get("api") == "Wiimote"]
            if not devs or all(bool(d.get("rumble")) == want for d in devs):
                continue
            n = ctl["number"]
            with self._lock:
                if now - self._rumble_sent.get(n, -1e9) < RUMBLE_EVERY:
                    continue
                self._rumble_sent[n] = now
            r = set_rumble(n, want)
            msg = (r or {}).get("message") or ""
            with self._lock:
                if r and r.get("ok"):
                    self._rumble_error = None
                elif "unknown command" in msg:
                    self._rumble_old_cemu = True        # ancien Cemu : on n'insiste pas
                    return
                elif r and r.get("replied"):
                    self._rumble_error = "Wiimote %d : %s" % (n - 1, msg)   # ex. reglages d'entree ouverts : reessaye

    def _rumble_state(self, cemu):
        """Beta : {"rumble": {"on", "old_cemu", "text", "error", "places": {place: bool}}} ; rien sinon."""
        if not self._beta_on():
            return {}
        try:
            on = self._rumble_on()
            with self._lock:
                old, err = self._rumble_old_cemu, self._rumble_error
            places = {}
            if cemu.get("ok"):
                for ctl in cemu.get("controllers") or []:
                    devs = [d for d in ctl.get("devices") or [] if d.get("api") == "Wiimote"]
                    if ctl.get("type") == "Wiimote" and devs:
                        places[ctl["number"]] = all(d.get("rumble") for d in devs)
            text = ("Vibrations : Cemu a mettre a jour" if old else
                    "Vibrations : Cemu ne repond pas" if not cemu.get("ok") else
                    "Vibrations : %s" % ("activees" if on else "coupees"))
            return {"rumble": {"on": on, "old_cemu": old, "text": text, "error": err, "places": places}}
        except Exception:
            return {}

    def protect_wiimotes(self, on):
        on = bool(on)
        data = settings.load(HOST_SETTINGS, HOST_DEFAULTS, self._config_dir)
        data["protect_wiimotes"] = on
        settings.save(HOST_SETTINGS, data, self._config_dir)
        with self._lock:
            self._protect_on = on
            self._protect_sent = (False, None, 0.0)      # envoye tout de suite
        self._wake.set()
        return self._reply({"ok": True, "message": "Wiimotes reseau : seulement les amis admis" if on else
                            "Wiimotes reseau : ouvertes a tous (comme avant)"})

    def _sync_protection(self, st):
        """Envoie a Cemu la liste des amis admis (ou 'ouvert') quand elle change, et toutes les 5 s."""
        if "protect" not in self._emu.features() or not st.get("ok"):
            return
        with self._lock:
            on = self._protect_on
            sent, last, t = self._protect_sent
        cemu = st.get("netwiimotes") or {}
        now = time.monotonic()
        with self._lock:
            if not self._protect_seeded:                # lanceur hote relance : on garde ceux que Cemu autorisait
                self._protect_seeded = True
                for ip in cemu.get("allow") or []:
                    if not self._access.removed(ip):    # sauf un ami expulse / banni (beta)
                        self._protect_keep.setdefault(ip, now)
            for ip in self._access.state()["admitted"]:
                self._protect_keep[ip] = now
            for ip in [ip for ip, t in self._protect_keep.items() if now - t > PROTECT_KEEP]:
                del self._protect_keep[ip]
            keep = tuple(sorted(self._protect_keep))
        want = keep if on else None
        mismatch = (cemu.get("mode") == "open") != (want is None) and cemu.get("mode") in ("open", "protected")
        if sent and want == last and now - t < PROTECT_REPEAT and not mismatch:
            return
        r = self._emu.protect_controllers(list(want) if want is not None else None)
        with self._lock:
            self._protect_sent = (True, want, now)
            self._protect_error = None if r["ok"] else r["message"]
        if mismatch or want != last:
            self._wake.set()              # etat de Cemu relu tout de suite

    # ---- beta : Expulser / Bannir un ami (boutons de la page hote, etape 3) ----
    PROTECT_OFF_QUESTION = ("La protection des Wiimotes est desactivee : sa Wiimote resterait active. "
                            "Reactiver la protection et %s ?")

    def kick_friend(self, ip, protect_ok=False):
        """Expulser : l'ami est retire (refuse 8 s, le temps que son lanceur s'arrete), sa Wiimote lachee par Cemu, ses
        places liberees, le GamePad rendu a ma manette s'il le tenait, sa manette en attente oubliee. Il peut revenir
        avec le code. protect_ok : l'hote a confirme « reactiver la protection des Wiimotes »."""
        return self._remove_friend(ip, False, protect_ok)

    def ban_friend(self, ip, protect_ok=False):
        """Bannir : comme Expulser, et son adresse reste refusee jusqu'a « Readmettre » ou « Nouveau code »."""
        return self._remove_friend(ip, True, protect_ok)

    def readmit_friend(self, ip):
        """Readmettre un ami banni (ou expulse il y a moins de 8 s) : il peut revenir avec le code."""
        if not self._beta_on():
            return self._reply({"ok": False, "message": "Readmettre : mode beta seulement"})
        return self._reply(self._access.readmit(ip))

    def _remove_friend(self, ip, ban, protect_ok):
        verb = "bannir" if ban else "expulser"
        if not self._beta_on():                          # beta decochee : rien ne change
            return self._reply({"ok": False, "message": "%s : mode beta seulement" % verb.capitalize()})
        ip = norm_ip(ip)
        if not ip or is_local(ip):
            return self._reply({"ok": False, "message": "ce PC (l'hote) ne peut pas etre %s" % ("banni" if ban else "expulse")})
        with self._lock:
            cemu = dict(self._cemu_state)
            protect_on = self._protect_on
        # 1. protection des Wiimotes decochee : sa Wiimote resterait active -> question (rien n'est fait sans « oui »)
        supported = "protect" in self._emu.features()
        if supported and not protect_on and not protect_ok:
            return {"ok": False, "need_protect": True, "message": self.PROTECT_OFF_QUESTION % verb}
        # 2. il tient le GamePad : rendu a ma manette ; sans manette sur ce PC, GamePad au repos (il est retire quand meme)
        rstate = self._relay_state()
        holds_gp = False
        if cemu.get("ok"):
            try:
                owner = self._gamepad_owner(cemu, rstate)
                agent_ip = (rstate.get("agent") or "").rsplit(":", 1)[0] if rstate.get("agent") else None
                holds_gp = owner["kind"] == "relay" and (owner.get("ip") == ip or agent_ip == ip)
            except Exception:
                holds_gp = False
        name = self._friend_names().get(ip) or ""
        done = []
        if supported and not protect_on:                 # 3. confirme : protection reactivee d'abord
            self.protect_wiimotes(True)
            done.append("protection des Wiimotes reactivee")
        # 4. refuse par le code de session (relais, flux, mise a jour, profils, Wiimotes)
        r = self._access.ban(ip, name) if ban else self._access.kick(ip, name)
        if not r["ok"]:
            return self._reply(r)
        # 5. GamePad rendu a ma manette (avant d'oublier sa manette : jamais de GamePad sans manette)
        gp_msg = None
        if holds_gp:
            if self._local.first_pad() is None:
                self._relay_neutral("%s retire par l'hote : GamePad au repos" % (name or ip))
                gp_msg = "GamePad au repos : aucune manette sur ce PC"
            else:
                g = self.take_gamepad_local()
                if g["ok"]:
                    gp_msg = "GamePad rendu a ta manette"
                else:
                    self._relay_neutral("%s retire par l'hote : GamePad au repos" % (name or ip))
                    gp_msg = "GamePad au repos : %s" % g["message"]
            done.append(gp_msg)
            with self._lock:
                self._gp_fired = True                    # pas de second retour automatique pour ce depart
        # 6. sa manette (active ou en attente) oubliee par le relais
        with self._lock:
            relay = self._relay
        if relay is not None:
            f = relay.forget(ip)
            if f["forgotten"] and not holds_gp:
                done.append("sa manette retiree du relais")
        # 7. Wiimotes : retire de la liste des amis autorises, liste renvoyee a Cemu tout de suite
        with self._lock:
            had = self._protect_keep.pop(ip, None) is not None
            self._protect_sent = (False, None, 0.0)
        try:
            self._sync_protection(cemu)
        except Exception as e:
            with self._lock:
                self._protect_error = "erreur interne %s: %s" % (type(e).__name__, e)
        self._wake.set()
        if had:
            done.append("sa Wiimote n'est plus autorisee dans Cemu")
        # 8. places liberees (garde de 20 s comprise), plus dans la liste des amis
        freed = []
        offers = self._roles.places
        if offers is not None:
            try:
                freed = offers.release(ip)
            except Exception:
                freed = []
        if self._roles.pad_states is not None:
            try:
                self._roles.pad_states.forget(ip)
            except Exception:
                pass
        self._roles.forget(ip)
        if freed:
            done.append("place%s liberee%s (pont %s)" % ("s" if len(freed) > 1 else "", "s" if len(freed) > 1 else "",
                                                       ", ".join(str(s) for s in freed)))
        msg = r["message"] + (" ; " + " ; ".join(done) if done else "")
        return self._reply({"ok": True, "ip": ip, "banned": ban, "gamepad": gp_msg, "freed": freed, "message": msg})

    # ---- beta : « Liberer » une Wiimote d'ami (bouton sous la Wiimote, etape 2 = ecran) ----
    def release_wiimote(self, place):
        """La Wiimote reseau de cette place est rendue : l'ami (lanceur a jour, beta) recoit « libere le pont N » dans
        la reponse du canal et arrete ce pont ; sa place est libre tout de suite (pas de garde de 20 s). Suivi :
        en cours -> fait (l'ami n'annonce plus ce pont) ou pas de reponse (RELEASE_WAIT s)."""
        if not self._beta_on():
            return self._reply({"ok": False, "message": "Liberer une Wiimote : mode beta seulement"})
        try:
            place = int(place)
        except (TypeError, ValueError):
            return self._reply({"ok": False, "message": "place invalide"})
        if place == 1:
            return self._reply({"ok": False, "message": "le GamePad se libere avec son propre bouton (il revient a ta manette)"})
        with self._lock:
            cemu = dict(self._cemu_state)
        if not cemu.get("ok"):
            return self._reply({"ok": False, "message": "impossible : Cemu ne repond pas"})
        p = next((x for x in self._players(cemu, self._relay_state())["players"] if x["place"] == place), None)
        label = "Wiimote %d" % (place - 1)
        if p is None:
            return self._reply({"ok": False, "message": "%s est deja libre" % label})
        if not str(p.get("key", "")).startswith("net:"):
            return self._reply({"ok": False, "message": "%s n'est pas une Wiimote d'ami (Wiimote de ce PC ou manette) : "
                                "rien a liberer" % label})
        slot = int(p["key"][4:])
        friends = [f for f in self._roles.state()["friends"] if slot in (f.get("slots") or [])]
        if not friends:
            return self._reply({"ok": False, "message": "%s : aucun lanceur ami n'annonce ce pont (ami parti ? ancien "
                                "lanceur ?) : rien n'a ete fait" % label})
        if len(friends) > 1:
            return self._reply({"ok": False, "message": "%s : deux amis annoncent le pont %d, rien n'a ete fait" % (label, slot)})
        f = friends[0]
        ip, name = f["addr"], f.get("name") or f["addr"]
        if is_local(ip):
            return self._reply({"ok": False, "message": "%s est une Wiimote de ce PC : rien a liberer" % label})
        if not f.get("can_release"):
            return self._reply({"ok": False, "message": "impossible de liberer %s (%s) : son lanceur doit etre mis a jour "
                                "(« Mettre a jour », beta cochee) ; sinon utilise « Expulser »" % (label, name)})
        now = self._now()
        with self._lock:
            cur = self._releases.get(slot)
            again = bool(cur and cur["state"] == "pending" and cur["ip"] == ip)
            if not again:
                self._releases[slot] = {"slot": slot, "place": place, "ip": ip, "name": name, "t0": now, "state": "pending",
                                    "at": None}
        if again:                                       # (reponse hors du verrou : _reply le prend aussi)
            return self._reply({"ok": True, "message": "%s (%s) : liberation deja en cours" % (label, name)})
        offers = self._roles.places
        if offers is not None:
            try:
                offers.release_slot(slot, ip)
            except Exception:
                pass
        self._wake.set()
        return self._reply({"ok": True, "slot": slot, "message": "%s (%s) : liberation demandee a son lanceur" % (label, name)})

    def _release_tick(self):
        """Suivi des liberations : fait si l'ami n'annonce plus le pont, pas de reponse apres RELEASE_WAIT s."""
        now = self._now()
        announced = {(f["addr"], s) for f in self._roles.state()["friends"] for s in (f.get("slots") or [])}
        gone = []
        with self._lock:
            for slot, r in list(self._releases.items()):
                if r["state"] == "pending":
                    if (r["ip"], slot) not in announced:
                        r["state"], r["at"] = "done", now
                    elif now - r["t0"] >= RELEASE_WAIT:
                        r["state"], r["at"] = "no_answer", now
                        gone.append(slot)
                elif now - r["at"] >= RELEASE_SHOWN:
                    del self._releases[slot]
        offers = self._roles.places
        for slot in gone:                               # plus de demande : le pont redevient normal pour cet ami
            if offers is not None:
                try:
                    offers.forget_release(slot)
                except Exception:
                    pass
        return now

    def _release_requests(self, ip):
        """Canal des roles : ponts que cet ami doit liberer (demandes en cours seulement)."""
        if not self._beta_on():
            return []
        self._release_tick()
        with self._lock:
            return [s for s, r in self._releases.items() if r["ip"] == ip and r["state"] == "pending"]

    def _release_state(self):
        """Beta : {"releases": [{slot, place, name, state (pending|done|no_answer), left}]} ; rien sans liberation."""
        if not self._beta_on():
            return {}
        try:
            now = self._release_tick()
            with self._lock:
                out = [{"slot": s, "place": r["place"], "name": r["name"], "state": r["state"],
                        "left": max(0, int(round(RELEASE_WAIT - (now - r["t0"])))) if r["state"] == "pending" else 0}
                       for s, r in sorted(self._releases.items())]
            return {"releases": out} if out else {}
        except Exception:
            return {}

    def _protection_state(self, cemu):
        with self._lock:
            return {"on": self._protect_on, "cemu": cemu.get("netwiimotes"), "error": self._protect_error,
                    "supported": "protect" in self._emu.features()}

    def stream_max_quality(self, screen_id, quality):
        return self._reply(self._stream.set_max_quality(screen_id, quality))

    def stream_monitor(self, monitor):
        return self._reply(self._stream.set_monitor(int(monitor)))

    def stream_reopen(self, screen_id):
        r = self._stream.reopen(screen_id)
        self._wake.set()
        return self._reply(r)

    def close_game(self, force=False):
        """Ferme le jeu en cours (Cemu reste ouvert). Rend la main tout de suite : la reponse de Cemu peut prendre
        jusqu'a 20 s, elle arrive dans get_state()["game"]["result"] (et dans last_reply)."""
        with self._lock:
            if self._closing:
                return {"ok": False, "message": "fermeture deja en cours"}
            self._closing = True
            self._close_msg = None
            name = self._cemu_state.get("game")
        threading.Thread(target=self._close_game_thread, args=(bool(force), name), name="CloseGame", daemon=True).start()
        return {"ok": True, "message": "fermeture du jeu en cours..."}

    def set_name(self, key, name):
        owner = self._beta_owner(key)
        if owner:                                    # beta : le nom reste attache a cet ami ; players.json n'est pas touche
            return self._reply(self._owned_names.set(key, owner, name))      # (ses anciens noms sont gardes)
        return self._reply(self._names.set(key, name))

    # ---- beta : nom des manettes = pseudo de l'ami qui la tient (un nom donne a la main ne suit que cet ami)
    def _beta_on(self):
        now = time.monotonic()
        cached = getattr(self, "_beta_cache", None)
        if cached is None or now - cached[1] > 1.0:
            cached = (beta_profile.get_beta(self._config_dir), now)
            self._beta_cache = cached
        return cached[0]

    def _relay_friend(self, rstate):
        """Beta : (ip, pseudo) de l'ami qui tient la manette DSU du relais : l'agent vivant s'il a annonce une manette DSU,
        sinon le DERNIER ami vu ainsi (parti : le relais envoie encore l'etat neutre, Cemu garde la manette « branchee »).
        Sans relais ou si l'agent vivant n'est pas un ami connu : None (rien d'invente)."""
        if not rstate.get("running"):
            return None
        if rstate.get("agent_alive"):
            agent_ip = (rstate.get("agent") or "").rsplit(":", 1)[0]
            f = next((f for f in self._roles.state()["friends"]
                      if f["addr"] == agent_ip and f.get("dsu") and f.get("name")), None)
            if f is None:
                return None
            self._relay_last = (f["addr"], f["name"])
            return self._relay_last
        return getattr(self, "_relay_last", None)

    def _key_owners(self, rstate=None):
        """{cle de manette: pseudo de l'ami qui la tient} (memes regles que « you » : pont N, manette DSU du relais)."""
        rstate = rstate if rstate is not None else self._relay_state()
        agent_ip = (rstate.get("agent") or "").rsplit(":", 1)[0] if rstate.get("agent_alive") else None
        dsu_key = "dsu:%d" % rstate.get("slot", 1) if rstate.get("running") else None
        out = {}
        friends = self._roles.state()["friends"]
        for n in range(4):
            who = [f["name"] for f in friends if n in (f.get("slots") or []) and f.get("name")]
            if len(who) == 1:
                out["net:%d" % n] = who[0]
        rf = self._relay_friend(rstate) if dsu_key else None    # vivant, ou le dernier vu (parti)
        if rf:
            out[dsu_key] = rf[1]
        return out

    def _beta_owner(self, key):
        if not self._beta_on():
            return None
        return self._key_owners().get(key)

    def _beta_names(self, view, rstate):
        owners = self._key_owners(rstate)
        legacy = self._names.all()
        for p in view["players"] + view["waiting"]:
            owner = owners.get(p.get("key"))
            if not owner or p.get("fixed_name"):
                continue
            p["name"] = pl.owned_name(p["key"], owner, legacy.get(p["key"]), self._owned_names.get(p["key"], owner))
            kind = p.get("kind") or ("Wiimote" if p["key"].startswith("net:") else "manette")
            p["default_name"] = "%s %s" % (owner, kind)
            p["owner"] = owner
        return view

    def swap_players(self, a, b):
        """Echange le joueur de la place a avec celui (ou la place libre) de la place b."""
        a, b = int(a), int(b)
        st = self._cemu.status()                 # etat frais : le tableau affiche peut avoir 2 s de retard
        if not st["ok"]:
            return self._reply({"ok": False, "message": st["error"]})
        rstate = self._relay_state()
        view = self._players(st, rstate)
        who = {p["place"]: p for p in view["players"]}
        places = {p["place"]: p for p in view["players"] + view["free_places"]}
        if a not in who:
            return self._reply({"ok": False, "message": "il n'y a pas de joueur %d" % a})
        if b not in places:
            return self._reply({"ok": False, "message": "il n'y a pas de place %d" % b})
        if not places[a]["swappable"] or not places[b]["swappable"]:
            return self._reply({"ok": False, "message": "seuls les joueurs Wiimote peuvent changer de numero (le joueur GamePad garde le 1)"})
        na = who[a].get("name") or "Joueur %d" % a      # sans pseudo : "Joueur N" (son numero avant l'echange)
        if b in who:
            if who[b].get("name"):
                text = "%s est maintenant joueur %d, %s joueur %d" % (na, b, who[b]["name"], a)
            else:                                        # evite "Joueur 3 joueur 2"
                text = "%s est maintenant joueur %d, Joueur %d est maintenant joueur %d" % (na, b, b, a)
        else:
            text = "%s est maintenant joueur %d (la place %d est libre)" % (na, b, a)
        plan = self._move_plan(st, a, b, who)
        if plan.get("orders"):                   # 21/12 : par le lanceur, Cemu n'est pas touche
            return self._move_send(plan, text)
        if plan.get("busy"):                     # jamais un echange Cemu pendant un deplacement par le lanceur
            return self._reply({"ok": False, "message": "un deplacement est deja en cours : attends quelques secondes, "
                                                        "puis recommence (rien n'a ete change)"})
        # 22/12 : echange par Cemu en memoire seulement (« swap A B session ») : ses reglages des Entrees enregistres ne
        # changent pas, le prochain lancement de Cemu retrouve tout comme avant. Cemu plus ancien (« usage ») : comme avant.
        r = self._cemu.command("swap %d %d session" % (a, b))
        session = r["ok"]
        if not r["ok"] and "usage" in r["message"]:
            r = self._cemu.command("swap %d %d" % (a, b))
        if r["ok"] and plan.get("why"):
            how = ("fait par Cemu pour cette partie seulement (reglages des Entrees de Cemu inchanges)" if session else
                   "fait par Cemu (reglages des Entrees modifies : Cemu trop ancien pour un echange sans enregistrer)")
            r = dict(r, message="%s ; %s : %s" % (r["message"], how, plan["why"]))
        return self._done(r, text)

    # ---- 21/12 : deplacer des Wiimotes reseau SANS toucher a Cemu ----
    @staticmethod
    def _netslot(st, place):
        """Numero de pont de la place (profil « NetWiimote pont N » de Cemu), connectee ou non ; None sinon."""
        for ctl in st.get("controllers", []):
            if ctl.get("number") == place:
                for d in ctl.get("devices") or []:
                    n = d.get("netslot")
                    if d.get("api") == "Wiimote" and isinstance(n, int) and 0 <= n <= 3:
                        return n
        return None

    def _move_plan(self, st, a, b, who):
        """{"orders": {ip: [[de, vers]]}, "slots": {...}} si le deplacement peut se faire par les lanceurs (chaque pont
        concerne annonce par UN lanceur qui sait deplacer), sinon {"why": raison} (Cemu fera l'echange, comme avant)."""
        sa, sb = self._netslot(st, a), self._netslot(st, b)
        if sa is None or sb is None or sa == sb:
            return {"why": "manette de ce PC ou place sans profil « NetWiimote pont »"}
        friends = self._roles.state()["friends"]

        def owner(slot):
            fs = [f for f in friends if slot in (f.get("slots") or [])]
            return fs[0] if len(fs) == 1 else (False if fs else None)

        if who[a].get("key") != "net:%d" % sa:
            return {"why": "la manette n'est pas une Wiimote reseau (manette de ce PC)"}
        oa = owner(sa)
        if not oa:
            return {"why": "aucun lanceur n'annonce le pont %d" % sa if oa is None else "deux lanceurs annoncent le pont %d" % sa}
        ob = None
        if b in who:
            if who[b].get("key") != "net:%d" % sb:
                return {"why": "l'autre manette n'est pas une Wiimote reseau (manette de ce PC)"}
            ob = owner(sb)
            if not ob:
                return {"why": "aucun lanceur n'annonce le pont %d" % sb if ob is None else "deux lanceurs annoncent le pont %d" % sb}
        elif owner(sb) is not None:
            return {"why": "le pont %d est encore annonce par un lanceur" % sb}
        for f in [oa] + ([ob] if ob else []):
            if not f.get("can_move"):
                return {"why": "le lanceur de %s doit etre mis a jour" % (f.get("name") or f["addr"])}
        orders = {oa["addr"]: [[sa, sb]]}
        if ob:
            orders.setdefault(ob["addr"], []).append([sb, sa])
        with self._lock:
            busy = [ip for ip in orders if (self._moves.get(ip) or {}).get("state") == "pending"]
        if busy:
            return {"busy": True, "why": "un deplacement est deja en cours"}
        return {"orders": orders, "slots": {sa: sb, **({sb: sa} if ob else {})},
                "names": {oa["addr"]: oa.get("name") or oa["addr"], **({ob["addr"]: ob.get("name") or ob["addr"]} if ob else {})}}

    def _move_send(self, plan, text):
        now = self._now()
        with self._lock:
            self._move_seq += 1
            group = "%d-%s" % (self._move_seq, os.urandom(3).hex())
            for ip, pairs in plan["orders"].items():
                self._moves[ip] = {"id": "%s-%s" % (group, ip), "group": group, "pairs": pairs, "t0": now,
                                   "state": "pending", "at": None, "name": plan["names"].get(ip, ip),
                                   "slots": dict(plan["slots"]), "text": text}
        self._wake.set()
        return self._reply({"ok": True, "via": "launcher", "message": "%s (par le lanceur : la Wiimote change de place "
                            "en 2 a 4 s, sans toucher aux reglages de Cemu)" % text})

    def _move_order(self, ip):
        """Canal des roles : ordre « deplace tes ponts » pour cet ami (en cours seulement)."""
        self._move_tick()
        with self._lock:
            m = self._moves.get(ip)
            if m and m["state"] == "pending":
                return {"id": m["id"], "pairs": [list(p) for p in m["pairs"]]}
        return None

    def _move_tick(self):
        """Fait : l'ami annonce ses nouveaux ponts (et plus les anciens) ; pas de reponse apres MOVE_WAIT s.
        Groupe fini (tous les amis concernes) : les pseudos enregistres suivent les personnes (cles net:N)."""
        now = self._now()
        acks = {f["addr"]: f for f in self._roles.state()["friends"]}
        finished, failed = [], []
        with self._lock:
            for ip, m in list(self._moves.items()):
                if m["state"] == "pending":
                    ack = acks.get(ip) or {}
                    if ack.get("moved") == m["id"]:         # l'ami a change ses ponts (et les annonce)
                        m["state"], m["at"] = "done", now
                        finished.append(m["group"])
                    elif ack.get("move_no") == m["id"]:     # l'ami a refuse : rien n'a change chez lui
                        m["state"], m["at"] = "refused", now
                        failed.append(m)
                    elif now - m["t0"] >= MOVE_WAIT:
                        m["state"], m["at"] = "no_answer", now
                        failed.append(m)
                elif now - m["at"] >= MOVE_SHOWN:
                    del self._moves[ip]
            groups = []
            for g in set(finished):
                ms = [m for m in self._moves.values() if m["group"] == g]
                if ms and all(m["state"] == "done" for m in ms) and not ms[0].get("names_done"):
                    for m in ms:
                        m["names_done"] = True
                    groups.append(ms[0]["slots"])
        for slots in groups:
            try:
                old = self._names.all()
                for a, b in slots.items():
                    if "net:%d" % a in old or "net:%d" % b in old:
                        self._names.set("net:%d" % b, old.get("net:%d" % a, ""))
            except Exception:
                pass
        for m in failed:
            why = "a refuse (ses Wiimotes ont change entre-temps)" if m["state"] == "refused" else \
                "n'a pas repondu en %d s" % MOVE_WAIT
            self._reply({"ok": False, "message": "deplacement pas fait : le lanceur de %s %s (rien n'a change dans "
                                                 "Cemu)" % (m["name"], why)})
        return now

    def _move_state(self):
        """{"moves": [{name, state (pending|done|no_answer), pairs}]} ; rien sans deplacement."""
        try:
            self._move_tick()
            with self._lock:
                out = [{"name": m["name"], "state": m["state"], "pairs": [list(p) for p in m["pairs"]]}
                       for _, m in sorted(self._moves.items())]
            return {"moves": out} if out else {}
        except Exception:
            return {}

    def give_gamepad(self, key):
        """Le GamePad est pilote par la manette de ce joueur (pour l'instant : manette DSU de l'ami seulement)."""
        key = str(key)
        rstate = self._relay_state()
        if key.startswith("dsuwait:"):           # ami en attente sur le relais : sa manette devient celle qui va a Cemu
            ip = key[8:]
            with self._lock:
                relay = self._relay
            if relay is None or not rstate.get("running"):
                return self._reply({"ok": False, "message": "le relais DSU est arrete"})
            r = relay.set_active(ip)
            if not r["ok"]:
                return self._reply(r)
            name = self._friend_names().get(ip) or ip
            key = "dsu:%d" % rstate.get("slot", 1)
        elif key.startswith("dsu:"):
            name = self._friend_names().get(((rstate.get("agent") or "").rsplit(":", 1)[0])) or \
                self._names.all().get(key) or "l'ami"
        else:
            return self._reply({"ok": False, "message": "pour l'instant, seule une manette DSU d'ami peut prendre le GamePad"})
        n = int(key[4:])
        # adresse ou Cemu lit la manette de l'ami (le relais) : sans elle, Cemu reprend celle de la manette DSU deja dans
        # la place GamePad, ou 127.0.0.1:26760 s'il n'y en a pas (GamePad donne avant a une Wiimote) -> manette introuvable
        addr = rstate.get("cemu_addr") if rstate.get("running") else None
        profile = (settings.load(HOST_SETTINGS, HOST_DEFAULTS, self._config_dir)["gamepad_profile"] or "").strip()
        with self._lock:
            relay = self._relay
        if relay is not None:
            relay.neutral("GamePad donne a %s" % name)   # au repos tant que sa manette n'a rien envoye
        r = self._gamepad_dsu(n, addr, profile)
        return self._done(r, "%s a maintenant le GamePad (joueur 1)" % name)

    def _relay_neutral(self, reason):
        with self._lock:
            relay = self._relay
        if relay is not None:
            relay.neutral(reason)

    def _gamepad_dsu(self, n, addr, profile):
        """Place GamePad -> manette DSU n du serveur addr, boutons du profil ; repli pour les Cemu plus anciens."""
        tries = []
        if addr and profile:
            tries.append("gamepad dsu %d %s %s" % (n, addr, profile))
        if addr:
            tries.append("gamepad dsu %d %s" % (n, addr))          # Cemu sans le profil
        tries.append("gamepad dsu %d" % n)                          # Cemu encore plus ancien
        for line in tries:
            r = self._cemu.command(line)
            if r["ok"] or "usage" not in r["message"]:
                break
        return r

    # ---- Mes manettes (sur ce PC) ----
    def local_pad_start(self):
        r = self._local.start()
        if r["ok"]:
            self._save_host("local_pad_on", True)
        return self._reply(r)

    def local_pad_stop(self):
        self._save_host("local_pad_on", False)
        return self._reply(self._local.stop())

    def take_gamepad_local(self):
        """Le GamePad (joueur 1) est pilote par la Steam Controller de ce PC (sc2dsu, 127.0.0.1:26760)."""
        pad = self._local.first_pad()
        if pad is None:
            return self._reply({"ok": False, "message": "aucune manette sur ce PC : demarre sc2dsu et allume la Steam Controller, "
                                                    "ou branche une manette Xbox"})
        st = self._local.state()
        name = (settings.load(HOST_SETTINGS, HOST_DEFAULTS, self._config_dir)["local_profile"] or "").strip()
        ip, port = st["addr"].rsplit(":", 1)
        prof = ensure_dsu_gamepad_profile(name, ip, port, pad) if name else {"ok": False, "created": False}
        self._relay_neutral("GamePad repris par l'hote")    # la manette de l'ami ne garde aucune touche enfoncee
        r = self._gamepad_dsu(pad, st["addr"], name if prof["ok"] else "")
        extra = " ; " + prof["message"] if prof.get("created") or not prof["ok"] and name else ""
        return self._done(r, "ta manette (ce PC) a maintenant le GamePad (joueur 1)" + extra)

    def _save_host(self, key, value):
        data = settings.load(HOST_SETTINGS, HOST_DEFAULTS, self._config_dir)
        if data.get(key) != value:
            data[key] = value
            settings.save(HOST_SETTINGS, data, self._config_dir)

    def take_gamepad(self):
        """Plus personne ne pilote le GamePad : Cemu ne sait donner le GamePad qu'a une manette reseau, on le donne donc
        a une place Wiimote reseau (pont) que personne n'utilise : ni manette branchee, ni pont annonce par un ami."""
        if self._beta_on():                      # beta : le GamePad revient a la manette de l'hote, jamais a un pont Wiimote vide
            return self.take_gamepad_local()
        with self._lock:
            cemu = dict(self._cemu_state)
        busy, assigned = set(), set()          # busy : Wiimote branchee ou pont annonce par un ami ; assigned : dans une place
        for ctl in cemu.get("controllers", []):
            for d in ctl.get("devices", []):
                if d.get("api") == "Wiimote" and d.get("netslot") is not None:
                    if d.get("connected"):
                        busy.add(d["netslot"])
                    if not ctl.get("gamepad_target"):
                        assigned.add(d["netslot"])
        for f in self._roles.state()["friends"]:
            busy.update(f["slots"])
        free = sorted((n for n in range(4) if n not in busy), key=lambda n: (n in assigned, -n))  # d'abord hors place, 3 avant 0
        if not free:
            return self._reply({"ok": False, "message": "impossible de reprendre le GamePad : les 4 ponts Wiimote sont branches"})
        self._relay_neutral("GamePad repris")
        r = self._cemu.command("gamepad netslot %d" % free[0])
        return self._done(r, "plus personne n'a le GamePad (place GamePad mise sur le pont Wiimote %d, libre)" % free[0])

    def swap(self, a, b):                         # ordres bruts, gardes pour les tests
        return self._done(self._cemu.command("swap %d %d" % (int(a), int(b))), None)

    def gamepad_dsu(self, n):
        return self._done(self._cemu.command("gamepad dsu %d" % int(n)), None)

    def close(self):
        self._running = False
        self._wake.set()
        self.stop_relay(remember=False)
        self._local.close()                       # sc2dsu arrete seulement s'il a ete lance par le lanceur
        if self._discord is not None:
            self._discord.close()                 # beta : statut Discord retire
        self._stream.close()                      # arrete ffmpeg et MediaMTX
        self._roles.close()

    # ---- interne ----
    def _close_game_thread(self, force, name):
        r = self._cemu.command("stop force" if force else "stop", timeout=STOP_TIMEOUT)
        res = close_result(r, name)
        with self._lock:
            self._closing = False
            self._close_msg = res
        self._reply({"ok": res["level"] == "ok", "message": res["message"]})
        self._wake.set()                          # status tout de suite : le nom du jeu disparait


    # ---- beta : qui a vraiment le GamePad, et retour automatique a l'hote ----
    def _gamepad_owner(self, cemu, rstate):
        """Beta, lecture seule : manette de la place GamePad d'apres Cemu (API, numero, branchee) et son adresse DSU lue
        dans controllerN.xml (Cemu le reecrit a chaque commande du lanceur ; le status de Cemu ne donne pas l'adresse).
        kind : local (manette de ce PC, 127.0.0.1:26760), relay (manette d'un ami par le relais), wiimote, other, none,
        unknown (adresse illisible, par exemple profil de jeu)."""
        ctl = next((c for c in cemu.get("controllers", []) if c.get("type") == "Wii U GamePad"), None)
        if ctl is None or not ctl.get("devices"):
            return {"kind": "none"}
        dev = ctl["devices"][0]
        out = {"kind": "other", "api": dev.get("api"), "id": dev.get("id"), "connected": bool(dev.get("connected"))}
        if dev.get("api") == "Wiimote":
            out["kind"] = "wiimote"
            return out
        if dev.get("api") != "DSUController":
            return out
        addr = read_dsu_address(ctl["number"] - 1, self._gp_profile_dir)
        if addr is None:
            out["kind"] = "unknown"
            return out
        out["addr"] = "%s:%d" % addr
        local_port = int(LOCAL_ADDR.rsplit(":", 1)[1])
        relay_port = int((rstate.get("cemu_addr") or "127.0.0.1:%d" % RELAY_PORT).rsplit(":", 1)[1])
        if addr[0] in ("127.0.0.1", "localhost") and addr[1] == local_port:
            out["kind"] = "local"
        elif addr[0] in ("127.0.0.1", "localhost") and addr[1] == relay_port:
            out["kind"] = "relay"
            alive = bool(rstate.get("running") and rstate.get("agent_alive"))
            rf = self._relay_friend(rstate)
            if rf:                                   # nom donne a la main a cette manette pour cet ami, sinon son pseudo
                key = "dsu:%d" % dev.get("id") if dev.get("id") is not None else None
                self._gp_friend = (key and self._owned_names.get(key, rf[1])) or rf[1]
                out["ip"] = rf[0]
            out["friend"] = self._gp_friend
            out["alive"] = alive
        return out

    def _gamepad_watch(self, cemu):
        """Beta : l'ami du relais qui a le GamePad ne repond plus depuis GP_RETURN_AFTER s -> la manette de l'hote
        (meme fonction que le bouton de « Mes manettes »). Rien si Cemu ne repond pas ; une seule fois par depart."""
        if not self._beta_on():
            self._gp_gone_since, self._gp_fired = None, False
            return None
        if not cemu.get("ok"):
            self._gp_gone_since = None              # Cemu ferme ou muet : rien, le compte repart a son retour
            return None
        owner = self._gamepad_owner(cemu, self._relay_state())
        if owner["kind"] != "relay" or owner.get("alive"):
            self._gp_gone_since, self._gp_fired = None, False   # ami la (ou GamePad ailleurs) : nouveau depart possible
            return owner
        if self._gp_fired:
            return owner
        now = self._now()
        if self._gp_gone_since is None:
            self._gp_gone_since = now
        if now - self._gp_gone_since >= GP_RETURN_AFTER:
            self._gp_fired = True                    # une seule tentative par depart, meme si elle echoue
            who = owner.get("friend") or "l'ami"
            r = self.take_gamepad_local()
            msg = ("%s est parti : GamePad rendu a ta manette" % who) if r["ok"] else \
                  ("%s est parti, GamePad PAS rendu : %s" % (who, r["message"]))
            with self._lock:
                self._gp_done = {"ok": r["ok"], "message": msg, "at": now, "friend": owner.get("friend"),
                                 "why": None if r["ok"] else r["message"]}
            self._reply({"ok": r["ok"], "message": msg})
        return owner

    def gamepad_view(self, cemu, rstate):
        """Beta, pour la page hote : {"owner": ..., "return": {"state": "waiting", "left": s, "friend"} | {"state": "done", ...}}."""
        owner = self._gamepad_owner(cemu, rstate) if cemu.get("ok") else {"kind": "unknown"}
        ret = None
        now = self._now()
        if owner["kind"] == "relay" and not owner.get("alive") and self._gp_gone_since is not None and not self._gp_fired:
            ret = {"state": "waiting", "left": max(0, int(round(GP_RETURN_AFTER - (now - self._gp_gone_since)))),
                   "friend": owner.get("friend")}
        else:
            with self._lock:
                done = self._gp_done
            if done and now - done["at"] < GP_DONE_SHOWN:
                ret = {"state": "done", "ok": done["ok"], "message": done["message"], "friend": done.get("friend"),
                       "why": done.get("why")}
        return {"owner": owner, "return": ret}

    def _relay_state(self):
        with self._lock:
            relay = self._relay
        return relay.state() if relay is not None else {"running": False, "error": None}

    def _friend_names(self):
        """{ip: pseudo} des lanceurs des amis vus recemment (canal des roles)."""
        return {f["addr"]: f["name"] for f in self._roles.state()["friends"] if f.get("name")}

    def _players(self, cemu, rstate):
        slot = rstate.get("slot", 1) if rstate.get("running") else 1
        local = self._local.state()
        local_key = "dsu:%d" % local["pads"][0] if local["running"] and local["pads"] else None
        view = pl.build(cemu.get("controllers", []), rstate, self._names.all(), slot, self._friend_names(), local_key,
                        local.get("kind"))
        if self._beta_on():
            try:
                view = self._beta_names(view, rstate)
            except Exception:
                pass                                 # un souci de nom ne casse jamais la liste des joueurs
        return view

    def _done(self, r, text):
        """Reponse d'un ordre qui passe par Cemu : texte en joueurs si ok, reponse de Cemu sinon."""
        if r["ok"] and text:
            r = {"ok": True, "message": "%s (%s)" % (text, r["message"])}
        self._reply(r)
        self._wake.set()                          # status tout de suite apres un changement
        return r

    def _reply(self, r):
        with self._lock:
            self._last_reply = dict(r, time=time.strftime("%H:%M:%S"))
        return r

    def _poll_loop(self):
        while self._running:
            st = self._emu.status()
            st["time"] = time.strftime("%H:%M:%S")
            with self._lock:
                self._cemu_state = st
            if self._running:
                try:
                    self._sync_protection(st)
                except Exception as e:                # ne jamais arreter l'interrogation de Cemu
                    with self._lock:
                        self._protect_error = "erreur interne %s: %s" % (type(e).__name__, e)
                try:
                    self._sync_rumble(st)            # beta : vibrations des places Wiimote
                except Exception as e:                # ne jamais arreter l'interrogation de Cemu
                    with self._lock:
                        self._rumble_error = "erreur interne %s: %s" % (type(e).__name__, e)
                try:
                    self._sync_discord()             # beta : statut Discord (invitations)
                except Exception:                     # ne jamais arreter l'interrogation de Cemu
                    pass
                try:
                    self._gamepad_watch(st)          # beta : retour automatique du GamePad a l'hote
                except Exception as e:                # ne jamais arreter l'interrogation de Cemu
                    self._reply({"ok": False, "message": "retour du GamePad : erreur interne %s: %s" % (type(e).__name__, e)})
                try:
                    self._stream.update(st)
                except Exception as e:                # la diffusion ne doit jamais arreter l'interrogation de Cemu
                    self._reply({"ok": False, "message": "diffusion : erreur interne %s: %s" % (type(e).__name__, e)})
            self._wake.wait(POLL)
            self._wake.clear()
