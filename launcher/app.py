"""Interface du launcher : une fenetre pywebview qui transmet les ordres des pages aux moteurs. Rien d'autre.
Lancement :  py app.py   (depuis le dossier launcher ; une fois avant : py -m pip install pywebview)

Pages : ui/start.html (choix du role), ui/index.html (hote), ui/friend.html (ami). Le role choisi est memorise
dans config/launcher.json : au lancement suivant, on arrive directement sur la bonne page.
Premier lancement guide : engine/firstrun.py (ui/bienvenue.html, seulement sur une installation neuve du setup unique)."""
import base64
import inspect
import os
import sys
import threading

import webview

from engine import Engine, Friend
from engine import settings
from engine import firstrun
from engine import materiel
from engine import materiel_detect
from engine import materiel_test
from engine import hostcheck
from engine import nettest
from engine import about
from engine import updater
from engine import profile
from engine import profiles
from engine import profile_net
from engine import demarrage
from engine import journaux
from engine import discord_invite
from engine.emulators.cemu import profiles as cemu_profiles
from engine import places as places_mod
from engine import pad_states as pad_states_mod

HERE = os.path.dirname(os.path.abspath(__file__))
HOST_KEY = "hote"          # cle de l'hote dans le registre des profils
PAGES = {"host": "index.html", "friend": "friend.html", None: "start.html"}
ICON = os.path.join(HERE, "ui", "netwiimote.ico")   # icone de la fenetre (fichier local)


class Api:
    """Les seules fonctions visibles depuis les pages (pywebview.api.xxx). Les moteurs sont caches (noms en _)
    et crees seulement quand une page s'en sert."""

    def __init__(self):
        self._lock = threading.Lock()
        self._host_engine = None
        self._friend_engine = None
        self._profile = profile.ProfileStore(settings.CONFIG_DIR)                              # ami
        self._host_profile = profile.ProfileStore(settings.CONFIG_DIR, profile.HOST_PROFILE_DIR)  # hote
        self._registry = profiles.PlayerProfiles()                                              # joueurs (hote)
        self._hub = None                                                                        # beta : profils reseau
        self._places = None                                                                     # beta : places auto
        self._pads = None                                                                       # beta : etat des manettes
        self._own_imgs = {}            # beta : symbole PRIVE de l'hote, montre seulement sur son propre ecran (jamais relaye)

    def _host(self):
        with self._lock:
            if self._host_engine is None:
                self._host_engine = Engine(restore=not getattr(self, "windows_start", False))   # etape 11
                # beta : profils des amis recus et relayes par le canal des roles (rien si la case beta est decochee)
                self._hub = profile_net.ProfileHub(self._registry, self._host_profile,
                                                   beta_fn=lambda: profile.get_beta(settings.CONFIG_DIR),
                                                   owners_fn=self._host_engine.profile_owners, host_name=self._host_pseudo)
                self._host_in_registry()          # l'hote prend sa couleur (ou la premiere libre) avant les amis
                # beta : prochaine place libre (A) et numeros de pont proposes aux amis beta (B) ; aucune commande a Cemu
                self._places = places_mod.SlotOffers(self._host_engine.slot_view,
                                                     beta_fn=lambda: profile.get_beta(settings.CONFIG_DIR))
                self._host_engine.set_slot_offers(self._places)
                # beta : etat des manettes par place (ok / perdue / aucune), lecture seule
                self._pads = pad_states_mod.PadStates(self._host_engine.pad_view,
                                                      beta_fn=lambda: profile.get_beta(settings.CONFIG_DIR))
                self._host_engine.set_pad_states(self._pads)
                self._host_engine.set_profile_hub(self._hub)
            return self._host_engine

    def _friend(self):
        with self._lock:
            if self._friend_engine is None:
                self._friend_engine = Friend()
                self._friend_engine.exit_app = self._exit_for_update
                self._friend_engine.profile_store = self._profile          # beta : profil envoye a l'hote
            return self._friend_engine

    def _exit_for_update(self):
        """Mise a jour : la fenetre se ferme (main() arrete alors tout proprement) ; au pire, sortie forcee 10 s apres."""
        threading.Timer(10.0, lambda: os._exit(0)).start()
        for w in list(webview.windows):
            try:
                w.destroy()
            except Exception:
                pass

    def _close(self):
        for eng in (self._host_engine, self._friend_engine):
            if eng is not None:
                eng.close()

    # ---- a propos (pages hote et ami) ----
    def about(self):
        return about.load()

    def open_link(self, index):
        return about.open_link(index)

    def open_credit(self, index):                       # « À propos » : page officielle d'un credit
        return about.open_credit(index)

    def open_licences(self):                            # « À propos » : LICENCES_TIERCES.txt
        return about.open_licences()

    # ---- mode beta (pages hote et ami ; decoche : rien ne change) ----
    def beta_get(self):
        return {"beta": profile.get_beta(settings.CONFIG_DIR)}

    def beta_set(self, on):
        return profile.set_beta(on, settings.CONFIG_DIR)

    # ---- « Mon materiel » (beta, etape 4 de la 1re maquette) : config/materiel.json, sur ce PC seulement.
    # Rien n'est envoye sur le reseau : aucun moteur ne lit ce fichier. Beta decochee : enregistrement refuse.
    def materiel_get(self):
        return materiel.get(settings.CONFIG_DIR)

    def materiel_set(self, owned, bluetooth, changed=None):
        if not profile.get_beta(settings.CONFIG_DIR):
            return {"ok": False, "message": "mode beta decoche : rien n'est enregistre"}
        try:
            return materiel.save(owned, bluetooth, settings.CONFIG_DIR, changed)
        except Exception as e:
            return {"ok": False, "message": "non enregistre (%s)" % type(e).__name__}

    # etape 6 (beta) : detection PASSIVE (liste des peripheriques de Windows + une question a sc2dsu local), une a la
    # fois ; pre-coche seulement les cases jamais touchees a la main. Rien n'est envoye sur le reseau.
    _detect_lock = threading.Lock()

    def materiel_detect(self):
        if not profile.get_beta(settings.CONFIG_DIR):
            return {"ok": False, "message": "mode beta decoche : pas de detection"}
        if not self._detect_lock.acquire(blocking=False):
            return {"ok": False, "busy": True, "message": "detection deja en cours"}
        try:
            found = materiel_detect.detect()
            # case « Utiliser ma Steam Controller » (reglages de l'ami) : Steam Controller 2 pre-cochee « d'apres tes
            # reglages » si elle n'a jamais ete cochee / decochee a la main (le choix a la main gagne toujours)
            steam = settings.load("ami.json", {"use_steam": False}, settings.CONFIG_DIR).get("use_steam") is True
            out = materiel.apply_detection(found["ids"], found["bluetooth"], settings.CONFIG_DIR,
                                           from_settings=["steam2"] if steam else [])
            out.update(ok=bool(out.get("ok")), found=found["ids"], found_bt=found["bluetooth"],
                       lines=found["lines"], errors=found["errors"])
            return out
        except Exception as e:
            return {"ok": False, "message": "detection impossible (%s)" % type(e).__name__}
        finally:
            self._detect_lock.release()

    # bouton « Chercher les Wiimotes » de la page hote (pour tous, sans beta) : verification seulement, rien n'est
    # connecte, appaire, ecrit ni envoye sur le reseau (liste des peripheriques de Windows, lue seulement)
    _host_wii_lock = threading.Lock()

    def host_wiimote_check(self):
        if not self._host_wii_lock.acquire(blocking=False):
            return {"ok": False, "busy": True, "text": "recherche déjà en cours"}
        try:
            out = materiel_detect.host_wiimotes()
            out["ok"] = True
            return out
        except Exception as e:
            return {"ok": False, "text": "recherche impossible (%s)" % type(e).__name__}
        finally:
            self._host_wii_lock.release()

    # etape 7 (beta) : lignes du test (page ami et guide) a afficher selon « Mon materiel ». Lecture seule ; le rapport
    # a copier reste complet. Beta decochee, materiel jamais rempli ou erreur : toutes les lignes, rien de plus.
    def test_view(self, lines):
        try:
            beta = profile.get_beta(settings.CONFIG_DIR)
            state = materiel.get(settings.CONFIG_DIR) if beta else {}
            use_steam = beta and settings.load("ami.json", {"use_steam": False}, settings.CONFIG_DIR).get("use_steam") is True
            return materiel_test.view(lines, beta, state, use_steam)
        except Exception:
            return {"active": False, "lines": lines if isinstance(lines, list) else [], "hidden": 0, "note": ""}

    # ---- etape 5 (beta) : affichage des profils des joueurs. Lecture seule, rien n'est envoye sur le reseau ici :
    # l'hote lit ses profils recus, l'ami lit la reponse de chaque seconde deja recue et son cache d'images.
    def players_profiles(self, who="friend"):
        if not profile.get_beta(settings.CONFIG_DIR):
            return {"beta": False, "profiles": []}
        out = {"beta": True, "palette": profile.PALETTE, "profiles": [], "conflicts": []}
        if who == "host":
            if self._hub is not None:
                out["profiles"], out["conflicts"] = self._hub.relay(), list(self._hub.conflicts)
                if self._pads is not None:
                    try:
                        out["pad_states"] = self._pads.states()
                    except Exception:
                        out["pad_states"] = {}
                if self._places is not None:
                    try:
                        out["next_place"] = self._places.next_free()       # A : affichage seulement
                    except Exception:
                        out["next_place"] = None
                    try:                                                   # etape 8 : places gardees (apercu)
                        held = self._places.held_places()
                        for h in held:
                            who = self._registry.get(h.pop("ip"))
                            h["name"] = who["name"] if who else "un ami"
                        out["held"] = held
                    except Exception:
                        out["held"] = []
                try:                                                       # manettes DSU en attente -> profil de l'ami (page hote seulement)
                    for ip, keys in self._host_engine.waiting_owners().items():
                        pk = self._hub.public_key(ip)
                        for p in out["profiles"]:
                            if p["key"] == pk:
                                p["waiting"] = keys
                except Exception:
                    pass
                own = self._host_profile.net_view()
                sym = own["symbol"]
                for p in out["profiles"]:
                    if p["key"] == HOST_KEY and sym.startswith("img:"):      # son symbole, meme prive, chez lui seulement
                        im = next((i for i in own["images"] if i["id"] == sym[4:]), None)
                        if im and profile_net.check_image(im["data"])[0]:
                            h = profile_net.image_hash(im["data"])
                            self._own_imgs = {h: im["data"]}
                            p["symbol"] = "img:" + h
            return out
        f = self._friend_engine
        roles = f._roles if f is not None else None
        answer = roles.answer() if roles is not None else None
        out["profiles"] = (answer or {}).get("profiles") or []
        out["players"] = (answer or {}).get("players") or []
        out["pad_states"] = (answer or {}).get("pad_states") or {}
        return out

    def profile_image(self, h, who="friend"):
        """data: URL d'une image deja recue (cache), ou None. Jamais de telechargement ici."""
        h = str(h or "")
        data = None
        if who == "host" and self._hub is not None:
            got = self._hub.local_image(h)
            data = got[0] if got else self._own_imgs.get(h)
        elif who != "host" and self._friend_engine is not None and self._friend_engine.profile_sync is not None:
            data = self._friend_engine.profile_sync.cache.get(h)
        kind = profile_net.sniff(data) if data else None
        if not kind:
            return None
        return "data:%s;base64,%s" % (kind, base64.b64encode(data).decode("ascii"))

    # ---- profils (beta) : page profil.html pour l'ami (who="friend", config/profil) et pour l'hote (who="host",
    # config/profil_hote). Cote hote, la couleur passe par le registre des joueurs (engine/profiles.py) : une couleur
    # n'est prise que par un seul joueur. Rien sur le reseau a cette etape.
    def _store(self, who):
        return self._host_profile if who == "host" else self._profile

    def _host_in_registry(self):
        """L'hote est un joueur du registre (cle "hote") ; son profil y est remis a jour a chaque changement."""
        return self._registry.join(HOST_KEY, self._host_pseudo(), self._host_profile.summary())

    def _host_pseudo(self):
        return self._host_profile.pseudo(profile.HOST_PSEUDO) or "Hôte"      # sans pseudo choisi (defaut vide)

    def profile_set_pseudo(self, name, who="host"):
        """Pseudo de l'hote (beta) : envoye aux amis dans le champ « name » des profils deja relayes."""
        if who != "host":
            return {"ok": False, "message": "le pseudo de l'ami se regle dans l'ecran Rejoindre"}
        return self._after(who, self._host_profile.set_pseudo(name))

    def profile_get(self, who="friend"):
        r = self._store(who).get()
        sync = self._friend_engine.profile_sync if (who == "friend" and self._friend_engine is not None) else None
        if sync is not None and profile.get_beta(settings.CONFIG_DIR):
            r["net"] = sync.status                             # « profil envoye a l'hote » ou le refus de l'hote
            r.update(self._host_symbols(sync, r["symbol"]))
        if who == "host":
            me = self._host_in_registry()["profile"]
            r["color"] = me["color"]                       # profil absent : couleur par defaut du registre
            r["color_default"] = me["color_default"]
            r["taken"] = {c: n for c, n in self._registry.taken().items() if c != me["color"]}
            r["pseudo"] = r.get("pseudo") or profile.HOST_PSEUDO
        return r

    def _host_symbols(self, sync, saved):
        """Etape 6 (beta, ami) : images partagees par l'hote DEJA telechargees (cache), jamais de nouveau telechargement.
        Le symbole enregistre n'est pas reecrit : s'il vise une image que l'hote ne partage plus (ou pas encore recue),
        il s'affiche « pas de symbole » ; elle revient si l'hote la repartage."""
        roles = self._friend_engine._roles if self._friend_engine is not None else None
        answer = (roles.answer() if roles is not None else None) or {}
        host = next((p for p in answer.get("profiles") or [] if p.get("key") == HOST_KEY), None) or {}
        out = []
        for h in host.get("images") or []:
            data = sync.cache.get(h) if isinstance(h, str) else None
            kind = profile_net.sniff(data) if data else None
            if kind:
                out.append({"id": h, "data": "data:%s;base64,%s" % (kind, base64.b64encode(data).decode("ascii"))})
        shown = saved
        if profile.is_host_symbol(saved) and saved[5:] not in [i["id"] for i in out]:
            shown = "none"
        return {"host_images": out, "symbol": shown, "symbol_saved": saved}

    def profile_set_color(self, color, who="friend"):
        if who == "host":
            self._host_in_registry()
            r = self._registry.set_color(HOST_KEY, color)
            if not r["ok"]:
                return r
            return self._after(who, self._store(who).set_color(color))
        prev = self._profile.get()["color"]
        r = self._profile.set_color(color)
        sync = self._friend_engine.profile_sync if self._friend_engine is not None else None
        if r["ok"] and sync is not None and profile.get_beta(settings.CONFIG_DIR):
            sent = sync.push()                                 # l'hote verifie « une couleur par joueur »
            if sent.get("refused") == "color":
                self._profile.set_color(prev) if prev else self._profile.clear_color()
                return {"ok": False, "message": "%s (tu gardes ta couleur d'avant)" % sent.get("message")}
            if sent.get("ok"):
                r = dict(r, message=r["message"] + " et envoyee a l'hote")
        return r

    def profile_set_symbol(self, symbol, who="friend"):
        return self._after(who, self._store(who).set_symbol(symbol))

    def profile_set_photo(self, data, who="friend"):
        return self._after(who, self._store(who).set_photo(data))

    def profile_add_image(self, data, who="friend"):
        return self._after(who, self._store(who).add_image(data))

    def profile_remove_image(self, iid, who="friend"):
        return self._after(who, self._store(who).remove_image(iid))

    def profile_set_shared(self, iid, on, who="host"):
        """Image « Partagee » / « Privee » (hote et ami) : seules les partagees quittent le PC (beta)."""
        return self._after(who, self._store(who).set_shared(iid, bool(on)))

    def _after(self, who, r):
        if who == "host" and r.get("ok"):
            self._host_in_registry()
            if self._hub is not None:
                self._hub.host_changed()                       # relais : profil de l'hote relu
        if who == "friend" and r.get("ok") and self._friend_engine is not None and self._friend_engine.profile_sync:
            self._friend_engine.profile_sync.changed()         # beta : envoye a l'hote (seulement si ca a change)
        return r

    # ---- role ----
    def get_role(self):
        return settings.get_role()

    def set_role(self, role):
        return settings.set_role(role)

    # ---- hote ----
    def start_relay(self):
        return self._host().start_relay()

    def stop_relay(self):
        return self._host().stop_relay()

    def local_pad_start(self):
        return self._host().local_pad_start()

    def local_pad_stop(self):
        return self._host().local_pad_stop()

    def take_gamepad_local(self):
        return self._host().take_gamepad_local()

    def take_gamepad(self):
        return self._host().take_gamepad()

    def get_state(self):
        st = self._host().get_state()
        owner = (st.get("gp") or {}).get("owner") or {}      # beta seulement (« gp » absent sinon)
        if owner.get("ip") and self._hub is not None:
            try:
                owner["pkey"] = self._hub.public_key(owner["ip"])
            except Exception:
                pass
        return nettest.mask_user_deep(st)          # etape 15 : nom du compte Windows masque partout a l'affichage

    def set_name(self, key, name):
        return self._host().set_name(key, name)

    def swap_players(self, a, b):
        return self._host().swap_players(a, b)

    def give_gamepad(self, key):
        return self._host().give_gamepad(key)

    def close_game(self, force=False):
        return self._host().close_game(force)

    def stream_enable(self, enabled):
        return self._host().stream_enable(enabled)

    def stream_monitor(self, monitor):
        return self._host().stream_monitor(monitor)

    def stream_max_quality(self, screen_id, quality):
        return self._host().stream_max_quality(screen_id, quality)

    def new_session_code(self):
        return self._host().new_session_code()

    def kick_friend(self, ip, protect_ok=False):          # beta : bouton « Expulser » (refuse par le moteur sinon)
        return self._host().kick_friend(ip, bool(protect_ok))

    def ban_friend(self, ip, protect_ok=False):           # beta : bouton « Bannir »
        return self._host().ban_friend(ip, bool(protect_ok))

    def readmit_friend(self, ip):                         # beta : bouton « Readmettre » (liste « Retires »)
        return self._host().readmit_friend(ip)

    def release_wiimote(self, place):                     # beta : « Liberer » sous une Wiimote d'ami
        return self._host().release_wiimote(place)

    def protect_wiimotes(self, on):
        return self._host().protect_wiimotes(on)

    def set_rumble_on(self, on):                          # beta : case « Vibrations » (onglet Avance)
        return self._host().set_rumble_on(bool(on))

    # ---- beta : invitations Discord (onglet Avance des pages hote et ami) ----
    def host_discord_state(self):
        return self._host().discord_state().get("discord") or {"on": False, "beta": False}

    def host_discord_set(self, on):
        r = self._host().set_discord_on(bool(on))
        return dict(self._host().discord_state().get("discord") or {}, **r)

    def friend_discord_state(self):
        if not profile.get_beta(settings.CONFIG_DIR):
            return {"on": False, "beta": False}
        return self._friend().discord_state()

    def friend_discord_set(self, on):
        r = self._friend().set_discord_on(bool(on))
        return dict(r, **{k: v for k, v in self._friend().discord_state().items() if k != "message"})

    def friend_discord_answer(self, yes):                 # « Rejoindre la partie de <hote> ? » Oui / Non
        return self._friend().discord_answer(bool(yes))

    def host_check(self):                                # premier lancement guide (etape B) : test du PC hote
        """Ne lance PAS le moteur hote (ni Cemu, ni serveur) : lecture seule. {"lines", "counts", "report"}."""
        try:
            self._host_check_last = hostcheck.run(settings.CONFIG_DIR, HERE)
            return nettest.report_view(self._host_check_last, config_dir=settings.CONFIG_DIR)
        except Exception as e:
            return {"lines": [{"level": "warn", "title": "Test du PC", "text": "test impossible (%s)" % type(e).__name__,
                               "action": "refais le test plus tard"}], "counts": {"ok": 0, "warn": 1, "error": 0},
                    "report": ""}

    def host_install_cemu_profiles(self):                # beta (etape 9A) : bouton « Installer les profils manette NetWiimote »
        """Ajoute seulement les profils « NetWiimote pont 0..3 » absents de controllerProfiles, apres sauvegarde datee."""
        if not profile.get_beta(settings.CONFIG_DIR):
            return {"ok": False, "message": "Profils manette NetWiimote : mode bêta seulement"}
        try:
            # etape 15 bis : chemin de sauvegarde (AppData) affiche avec C:/Users/xxx
            return nettest.mask_user_deep(cemu_profiles.install_net_wiimote_profiles())
        except Exception as e:
            return {"ok": False, "message": "Profils manette NetWiimote : impossible (%s), rien n'a été ajouté" % type(e).__name__}

    def host_check_last(self):                           # etape 10 : dernier test hote, revu avec la case actuelle
        res = getattr(self, "_host_check_last", None)
        return nettest.report_view(res, config_dir=settings.CONFIG_DIR) if res else None

    def report_mask_get(self):                           # trois cases « Masquer les IP / MAC / mon pseudo » (config local)
        m = nettest.masks_get(settings.CONFIG_DIR)
        return dict(m, on=m["ip"] or m["mac"], beta=profile.get_beta(settings.CONFIG_DIR))

    def report_mask_set(self, on):                       # ancienne case unique (compatibilite) : IP + MAC
        ok = nettest.hide_addresses_set(bool(on), settings.CONFIG_DIR)
        return {"ok": ok, "on": nettest.hide_addresses_get(settings.CONFIG_DIR)}

    def report_masks_set(self, kind, on):                # une des trois cases : "ip", "mac" ou "pseudo"
        ok = nettest.masks_set(str(kind), bool(on), settings.CONFIG_DIR)
        return dict(nettest.masks_get(settings.CONFIG_DIR), ok=ok)

    def logs_previous_get(self):                         # beta (etape 15 bis) : volet « Journal precedent »
        """Journaux du lancement precedent (lanceur, ponts, agent), nom du compte masque, adresses selon la case."""
        if not profile.get_beta(settings.CONFIG_DIR):
            return {"beta": False, "text": ""}
        text = nettest.mask_text(nettest.mask_user(journaux.texte_precedents(settings.CONFIG_DIR)), settings.CONFIG_DIR)
        return {"beta": True, "text": text or "(aucun journal précédent pour l'instant)"}

    def logs_previous_copy(self):                        # bouton « Copier » du volet : MEME texte que celui affiche
        r = self.logs_previous_get()
        if not r["beta"]:
            return {"ok": False, "message": "mode bêta seulement"}
        ok = nettest.copy_to_clipboard(r["text"])
        return {"ok": ok, "message": "journal précédent copié" if ok else
                "copie impossible : sélectionne le texte et fais Ctrl+C"}

    def startup_get(self):                               # beta (etape 11) : relu dans le registre a chaque fois
        try:
            st = demarrage.state()
        except Exception as e:
            st = {"on": False, "stale": False, "command": None, "ok": False,
                  "message": "Démarrage avec Windows : état illisible (%s)" % type(e).__name__}
        return dict(st, beta=profile.get_beta(settings.CONFIG_DIR))

    def startup_set(self, on):                           # beta (etape 11) : seulement au clic sur la case
        if not profile.get_beta(settings.CONFIG_DIR):
            return dict(demarrage.state(), ok=False, beta=False, message="Démarrage avec Windows : mode bêta seulement")
        return dict(demarrage.set_on(bool(on)), beta=True)

    def host_copy_report(self, text):                    # premier lancement guide (etape C) : rapport du test hote
        text = nettest.mask_user(str(text)) if text else text         # masque aussi ici (2e securite)
        if text:                                                      # cases IP / MAC / pseudo cochees
            text = nettest.mask_text(text, settings.CONFIG_DIR)
        ok = bool(text) and nettest.copy_to_clipboard(text)
        return {"ok": ok, "message": "rapport copie : colle-le (Ctrl+V) ou tu veux" if ok else
                "copie impossible : ouvre « Texte du rapport », selectionne-le et fais Ctrl+C"}

    def firstrun_done(self):                             # premier lancement guide : « Passer » ou « C'est pret »
        try:
            return firstrun.mark_done(settings.CONFIG_DIR)
        except Exception as e:
            return {"ok": False, "message": "non enregistre (%s)" % type(e).__name__}

    def firewall_scan(self):
        return self._host().firewall_scan()

    def firewall_configure(self):
        return self._host().firewall_configure()

    def firewall_cleanup(self, ids):
        return self._host().firewall_cleanup(ids)

    def firewall_set_extra(self, text):                   # beta : « Reseaux en plus » du pare-feu
        return self._host().firewall_set_extra(str(text or ""))

    def stream_reopen(self, screen_id):
        return self._host().stream_reopen(screen_id)

    # ---- ami ----
    def friend_get_state(self):
        return nettest.mask_user_deep(self._friend().get_state())    # etape 15 : journal, mise a jour...

    def friend_test(self, host, code, decode=None):
        return self._friend().test_connection(host, code, decode if isinstance(decode, dict) else None)

    def friend_auto_search(self, on):
        return self._friend().set_auto_search(bool(on))

    def friend_copy_report(self):
        return self._friend().copy_report()

    def friend_update(self):
        return self._friend().update_now()

    def friend_update_anyway(self):
        return self._friend().update_anyway()

    def friend_set_code(self, code):
        return self._friend().set_code(code)

    def friend_save(self, host, pseudo, first_slot, use_steam, code=None):
        return self._friend().save_settings(host, pseudo, first_slot, use_steam, code)

    def friend_search(self):
        return self._friend().search_wiimotes()

    def friend_join(self, host, pseudo, first_slot, use_steam, wiimotes, code="", refused=None):
        return self._friend().join(host, pseudo, first_slot, use_steam, wiimotes, code, refused)

    def friend_include_wiimote(self, iface):
        return self._friend().include_wiimote(iface)

    def friend_leave(self):
        return self._friend().leave()

    def friend_relaunch_wiimote(self, slot):             # beta : « Relancer ma Wiimote » (liberee par l'hote)
        return self._friend().relaunch_wiimote(slot)

    def friend_gamepad_display(self, display):
        return self._friend().set_gamepad_display(display)

    def friend_gamepad_smooth(self, on):
        return self._friend().set_gamepad_smooth(on)

    def friend_gamepad_sound(self, on):
        return self._friend().set_gamepad_sound(on)

    def friend_view_mode(self, mode):
        return self._friend().set_view_mode(mode)

    def friend_quality(self, screen_id, quality):
        return self._friend().set_quality(screen_id, quality)

    def friend_gamepad_open(self):
        return self._friend().gamepad_window_open()

    def friend_gamepad_close(self):
        return self._friend().gamepad_window_close()


def _start_options():
    """Icone de la fenetre si cette version de pywebview la prend (parametre icon) et si le fichier existe ;
    sinon rien (l'icone de pythonw.exe, comme avant)."""
    try:
        if os.path.isfile(ICON) and "icon" in inspect.signature(webview.start).parameters:
            return {"icon": ICON}
    except (TypeError, ValueError):
        pass
    return {}


def main():
    # beta (invitations Discord) : une seule fenetre. Ouvert par Discord (« Rejoindre ») alors qu'un lanceur tourne
    # deja : on se ferme tout de suite, l'invitation arrive au lanceur deja ouvert (evenement ACTIVITY_JOIN).
    first = discord_invite.claim_instance()
    if not first and discord_invite.launched_by_discord():
        return
    updater.mark_started(HERE, settings.CONFIG_DIR)     # « cette version demarre » (verifie apres une mise a jour)
    updater.clean_old_temp_async()      # anciens %TEMP%\netwiimote_maj_* (plus d'1 h sans changement), fil a part
    try:          # etape 15 bis (beta) : config\\journaux\\lanceur.txt (plantage Python avec la trace complete)
        if profile.get_beta(settings.CONFIG_DIR):
            journaux.installer_lanceur(settings.CONFIG_DIR)
    except Exception:
        pass
    api = Api()
    api.windows_start = demarrage.FLAG in sys.argv[1:]   # etape 11 : ouvert par Windows au demarrage
    try:          # premier lancement guide (setup unique) ; a la moindre erreur : l'ancienne page
        page = firstrun.start_page(settings.CONFIG_DIR, os.path.join(HERE, "ui"))
    except Exception:
        page = PAGES.get(settings.get_role(), "start.html")
    try:
        webview.create_window("NetWiimote", os.path.join(HERE, "ui", page), js_api=api, width=900, height=760)
        webview.start(**_start_options())
    finally:
        api._close()          # ferme le relais, les ponts, l'agent et sc2dsu (s'il a ete lance par nous)


if __name__ == "__main__":
    main()
