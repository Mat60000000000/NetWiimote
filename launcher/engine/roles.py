"""Canal des roles : le lanceur de chaque ami demande au lanceur de l'hote, chaque seconde, qui tient quoi
(joueurs, GamePad, ecrans diffuses). Rien de propre a un emulateur.

Hote  : RolesServer ecoute en HTTP sur TCP 26792 ; seuls ce PC (LOCAL) et les reseaux autorises sont acceptes :
        reseaux calcules par le pare-feu (engine/firewall.py : reseaux locaux prives de l'hote + WireGuard + « en
        plus »), jamais ecrits en dur (5d-bis) ; sans liste (tests) : ce PC seulement.
        GET /roles?name=<pseudo>&slots=2,3&dsu=1&code=123456
          slots = numeros des ponts Wiimote de l'ami, dsu = 1 si l'ami envoie une manette DSU (reconnue par son adresse),
          code = code de session (engine/access.py) : faux ou absent -> 403 {"error", "bad_code": true}
        Reponse JSON, calculee par la fonction donnee par le moteur (Engine.roles_answer).
        POST /mtx-auth : MediaMTX demande s'il peut laisser faire une action (lecture, envoi...) ; seulement depuis ce PC.
          Envoi (publish) : ce PC seulement ; lecture (read) : adresses admises par le code de session.
        GET /update/zip?code=123456 : zip de mise a jour du lanceur ami (amis admis par le code seulement).
        GET /test/ping?code=..., /test/udp?code=...&id=... : bouton « Tester ma connexion » de l'ami.
        GET /test/data?code=...&secs=3 : donnees pendant 3 s (debit) ; 409 si quelqu'un regarde un flux, 429 si un
        autre ami fait deja le test (un seul a la fois, pour ne pas saturer l'envoi de l'hote).
        Chaque reponse de /roles porte "update" (version, id, size, sha256, protocol, min_protocol) ; un ami dont le
        protocole (proto=) est plus petit que min_protocol est refuse (426, "update_required") avec ces infos.
Ami   : RolesClient interroge l'hote chaque seconde et appelle on_answer(reponse ou None).
Le code de session est verifie par SessionAccess (engine/access.py), donne au serveur."""
import ipaddress
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import update_pack
from . import journaux
from .discord_invite import is_token

PORT = 26792
LOCAL = ["127.0.0.0/8"]           # ce PC : toujours accepte
ALLOWED = LOCAL                   # par defaut (tests) ; le lanceur hote donne Firewall.allowed_networks
TAILNET = "100.64.0.0/10"         # 15/12 : Tailscale, accepte SEULEMENT si l'ami arrive sur l'adresse Tailscale de ce PC
MAX_PROFILE_META = 16 * 1024      # POST /profile (beta) : textes du profil
MAX_PROFILE_IMAGE = 64 * 1024     # POST /profile/image (beta) : une image
SEEN_FOR = 5.0          # un ami est "connecte" s'il a demande dans les 5 dernieres secondes


def trace_line(ip, name, code, ok, slots, offer=None, why=""):
    """Une ligne pour le journal (beta) : seulement « code », « jeton » ou « sans code », AUCUN caractere du code ni du
    jeton (le code n'a que 6 chiffres)."""
    code = str(code or "").strip()
    kind = "jeton" if is_token(code) else ("code" if code else "sans code")
    place = ",".join(str(s) for s in slots) if slots else "aucune"
    if offer is not None:
        place += " (proposees : %s)" % offer
    return "ami %s pseudo=%r %s : %s%s, places %s" % (ip, name, kind, "accepte" if ok else "REFUSE",
                                                       (" (%s)" % why) if why else "", place)


def _v4(ip):
    addr = ipaddress.ip_address(str(ip).split("%")[0])
    if addr.version == 6 and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr


def allowed(ip, networks=ALLOWED, local=None, tailnet=()):
    """ip acceptee : dans un des reseaux, OU (15/12, Tailscale) ip en 100.64.0.0/10 arrivee sur une adresse Tailscale
    de ce PC (local = adresse de ce PC qui a recu la demande ; tailnet = adresses des cartes Tailscale de ce PC).
    Une adresse 100.x arrivee par une autre carte (operateur, partage de connexion) reste refusee."""
    try:
        addr = _v4(ip)
    except ValueError:
        return False
    if any(addr in ipaddress.ip_network(n) for n in networks):
        return True
    if not local or not tailnet or addr.version != 4 or addr not in ipaddress.ip_network(TAILNET):
        return False
    try:
        return str(_v4(local)) in {str(x) for x in tailnet}
    except ValueError:
        return False


def parse_request(query):
    q = urllib.parse.parse_qs(query)
    name = " ".join((q.get("name", [""])[0]).split())[:24]
    slots = []
    for part in (q.get("slots", [""])[0]).split(","):
        if part.strip().isdigit() and int(part) <= 7:
            slots.append(int(part))
    dsu = q.get("dsu", ["0"])[0] == "1"
    code = q.get("code", [""])[0]
    # want = "tv:1080p" (ecran regarde : qualite voulue), "" = rien ; None = ancien lanceur ami (ne l'envoie pas)
    want = q["want"][0] if "want" in q else ("" if "want=" in query else None)
    return name, slots, dsu, code, want


def parse_proto(query):
    """Protocole du lanceur ami (1 = ancien lanceur qui ne l'envoie pas)."""
    v = urllib.parse.parse_qs(query).get("proto", ["1"])[0]
    return int(v) if v.isdigit() else 1


# ---------------------------------------------------------------- hote
class ExclusiveHTTPServer(ThreadingHTTPServer):
    """Un seul programme sur le port : sous Windows, SO_REUSEADDR (mis par defaut) laissait un deuxieme lanceur hote
    ecouter le meme port, et les amis tombaient au hasard sur l'un ou l'autre."""
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def port_taken_message(port):
    """Qui tient deja ce port : un autre lanceur hote (message dedie) ou un autre programme."""
    from . import procs
    owners = procs.port_owners(tcp=(port,))
    if not owners:
        return "port TCP %d deja pris ou refuse : un autre lanceur hote est-il ouvert ?" % port
    pid, name = next(iter(owners.values()))
    if name.lower() in ("python.exe", "pythonw.exe", "py.exe"):
        return "un autre lanceur hote tourne deja (processus %s numero %d) : ferme-le, puis relance celui-ci" % (name, pid)
    return procs.port_message(owners)


def _valid_networks(nets):
    out = []
    for n in nets or []:
        try:
            ipaddress.ip_network(n)
            out.append(n)
        except (ValueError, TypeError):
            pass
    return out


class RolesServer:
    def __init__(self, answer_fn, port=PORT, networks=ALLOWED, bind="0.0.0.0", access=None, update=None, udp_count=None,
                 stream_busy=None, local=LOCAL, tailnet=None):
        """answer_fn(ip, name, slots, dsu) -> dict JSON ; access = SessionAccess (None : pas de code demande, tests) ;
        update = update_pack.UpdatePack (mise a jour en un clic des lanceurs amis) ou None ;
        networks = liste de reseaux, ou fonction qui la renvoie (relue a chaque demande : Firewall.allowed_networks) ;
        local = reseaux toujours acceptes (ce PC)."""
        self._answer = answer_fn
        self._update = update
        self._udp_count = udp_count       # identifiant de test -> paquets UDP de test recus par le relais (None : relais arrete)
        self._stream_busy = stream_busy   # () -> raison si quelqu'un regarde un flux (pas de test de debit), sinon None
        self._data_lock = threading.Lock()
        self._access = access
        self._networks = networks
        self._tailnet = tailnet          # 15/12 : adresses Tailscale de ce PC (liste ou fonction ; None : aucune)
        self._local = list(local)
        self.port = port
        self._lock = threading.Lock()
        self._friends = {}                    # ip -> {"name", "slots", "dsu", "seen", "you"}
        # profils des joueurs (mode beta, engine/profile_net.ProfileHub) : None ou case beta decochee -> comme avant
        self.profiles = None
        # attribution automatique des places (beta, engine/places.SlotOffers) : « need=N » -> « slot_offer »
        self.places = None
        # etat des manettes par place (beta, engine/pad_states.PadStates) : « wm=2:perdue » -> « pad_states »
        self.pad_states = None
        # beta « Liberer » une Wiimote : release_fn(ip) -> [ponts a liberer pour cet ami] (engine/core.py) ; None = rien
        self.release_fn = None
        # 21/12 : deplacer les Wiimotes d'un ami sans toucher a Cemu : move_fn(ip) -> {"id", "pairs": [[de, vers]]} ou None.
        # Seulement pour un lanceur ami qui annonce « move=1 » (les anciens ne recoivent jamais « move »)
        self.move_fn = None
        self._mtx_refused = {}                # ip -> moment ou MediaMTX a refuse de la laisser regarder
        self.last_local_addr = None           # beta (invitations Discord) : adresse de CE PC qu'un ami a utilisee
        self._traced = {}                     # beta : ip -> derniere ligne ecrite dans le journal (une ligne par changement)
        self._srv = None
        self.error = None
        try:
            self._srv = ExclusiveHTTPServer((bind, port), self._handler())
            self._srv.daemon_threads = True
            threading.Thread(target=self._srv.serve_forever, name="roles-server", daemon=True).start()
        except OSError:
            self.error = port_taken_message(port)

    def networks(self):
        """Reseaux acceptes maintenant : ce PC + la liste donnee (ou ce que renvoie la fonction). Erreur : ce PC seul."""
        try:
            nets = self._networks() if callable(self._networks) else self._networks
        except Exception:
            nets = []
        return self._local + [n for n in _valid_networks(nets) if n not in self._local]

    def tailnet_ips(self):
        """Adresses Tailscale de ce PC (Firewall.tailscale_ips) ; erreur ou rien : []."""
        try:
            t = self._tailnet() if callable(self._tailnet) else self._tailnet
            return list(t or [])
        except Exception:
            return []

    def accepts(self, ip, local):
        """Filtre d'adresses du canal : reseaux autorises, ou Tailscale arrive sur la carte Tailscale de ce PC."""
        return allowed(ip, self.networks(), local, self.tailnet_ips())

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):        # pas de journal dans la console
                pass

            def do_GET(self):
                ip = self.client_address[0]
                url = urllib.parse.urlparse(self.path)
                if not server.accepts(ip, self._local_ip()):
                    return self._send(403, {"ok": False, "error": "adresse %s non autorisee" % ip})
                if url.path == "/update/zip":
                    return self._send_update(ip, url.query)
                if url.path in ("/test/ping", "/test/udp", "/test/data"):
                    return self._send_test(ip, url.path, url.query)
                if url.path == "/profile/image" and self._hub():
                    return self._send_profile_image(ip, url.query)
                if url.path != "/roles":
                    return self._send(404, {"ok": False, "error": "chemin inconnu"})
                name, slots, dsu, code, want = parse_request(url.query)
                if server._access is not None and not server._access.check(ip, code):
                    gone = server._access.removed(ip) if hasattr(server._access, "removed") else None
                    server.trace(ip, trace_line(ip, name, code, False, slots, why=gone or ("code faux" if code else "code manquant")))
                    if gone:                   # expulse / banni par l'hote (beta) : refus marque « retire »
                        with server._lock:
                            server._friends.pop(ip, None)
                        return self._send(403, {"ok": False, "bad_code": True, "removed": gone,
                                                "error": "tu as ete retire de la session par l'hote"})
                    return self._send(403, {"ok": False, "bad_code": True,
                                            "error": "code de session faux" if code else "code de session manquant"})
                if not allowed(ip, LOCAL):     # beta (invitations Discord) : l'adresse par laquelle les amis arrivent
                    try:
                        server.last_local_addr = self.connection.getsockname()[0]
                    except (OSError, IndexError):
                        pass
                update = server._update.info() if server._update is not None else None
                if update and parse_proto(url.query) < update["min_protocol"]:
                    return self._send(426, {"ok": False, "update_required": True, "update": update,
                                            "error": "lanceur trop ancien pour cet hote : mise a jour obligatoire"})
                try:
                    answer = server._answer(ip, name, slots, dsu, want)
                except Exception as e:     # le canal ne doit jamais tomber
                    return self._send(500, {"ok": False, "error": "erreur de l'hote : %s" % e})
                if update:
                    answer = dict(answer, update=update)
                places = server.places
                need = urllib.parse.parse_qs(url.query).get("need", [""])[0]
                if places is not None and need.isdigit() and int(need) > 0 and places.enabled():
                    try:                       # beta : numeros de pont proposes (l'ami ne s'en sert pas encore)
                        offer = places.offer(ip, int(need))
                        if offer is not None:
                            answer = dict(answer, slot_offer=offer)
                    except Exception:          # ne casse jamais l'echange
                        pass
                qs = urllib.parse.parse_qs(url.query)
                pads = server.pad_states
                if pads is not None and qs.get("beta", [""])[0] == "1" and pads.enabled():
                    try:                       # beta : un petit mot par place, rien de plus
                        pads.report(ip, qs.get("wm", [""])[0])
                        answer = dict(answer, pad_states=pads.states())
                    except Exception:
                        pass
                hub = self._hub()
                if hub and urllib.parse.parse_qs(url.query).get("beta", [""])[0] == "1":
                    try:                       # beta : petits textes seulement (jamais d'image ici)
                        hub.touch(ip)
                        answer = dict(answer, profiles=hub.relay(), profile_known=hub.known(ip))
                    except Exception:          # un souci de profil ne casse jamais l'echange
                        pass
                beta = qs.get("beta", [""])[0] == "1"
                can_release = beta and "release" in qs.get("can", [""])[0].split(",")   # lanceur ami qui sait liberer
                rel = server.release_fn
                if rel is not None and beta:
                    try:                       # beta : « libere le pont N » (l'hote a clique « Liberer »)
                        todo = rel(ip)
                        if todo:
                            answer = dict(answer, release=sorted(todo))
                    except Exception:
                        pass
                can_move = qs.get("move", [""])[0] == "1"     # 21/12 : lanceur ami qui sait changer le numero d'un pont
                mv = server.move_fn
                if mv is not None and can_move:
                    try:                       # l'hote deplace une de ses Wiimotes (numero de pont, Cemu inchange)
                        order = mv(ip)
                        if order:
                            answer = dict(answer, move=order)
                    except Exception:
                        pass
                with server._lock:
                    server._friends[ip] = {"name": name, "slots": slots, "dsu": dsu, "seen": time.monotonic(),
                                           "gamepad": bool((answer.get("gamepad") or {}).get("you"))}
                    if can_release:
                        server._friends[ip]["can_release"] = True
                    if can_move:
                        server._friends[ip]["can_move"] = True
                        for k in ("moved", "move_no"):     # dernier ordre « deplacer » applique / refuse (id)
                            v = qs.get(k, [""])[0][:40]
                            if v:
                                server._friends[ip][k] = v
                server.trace(ip, trace_line(ip, name, code, True, slots, answer.get("slot_offer")))
                self._send(200, answer)

            def _local_ip(self):
                try:
                    return self.connection.getsockname()[0]     # adresse de CE PC qui a recu la demande
                except (OSError, AttributeError, IndexError):
                    return None

            def _hub(self):
                hub = server.profiles
                return hub if hub is not None and hub.enabled() else None

            def _profile_post(self, ip, url):
                """POST /profile et /profile/image (beta) : meme filtre d'adresses et meme code de session."""
                hub = self._hub()
                if hub is None:
                    return self._send(404, {"ok": False, "error": "chemin inconnu"})
                if not server.accepts(ip, self._local_ip()):
                    return self._send(403, {"ok": False, "error": "adresse %s non autorisee" % ip})
                q = urllib.parse.parse_qs(url.query)
                if server._access is not None and not server._access.check(ip, q.get("code", [""])[0]):
                    return self._send(403, {"ok": False, "bad_code": True, "error": "code de session faux"})
                limit = MAX_PROFILE_IMAGE if url.path == "/profile/image" else MAX_PROFILE_META
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = -1
                if n < 0 or n > limit:
                    self.close_connection = True              # corps pas lu : connexion fermee
                    return self._send(413, {"ok": False, "message": "trop gros (%d octets au plus)" % limit})
                body = self.rfile.read(n) if n else b""
                try:
                    if url.path == "/profile":
                        r = hub.receive(ip, body)
                    else:
                        r = hub.receive_image(ip, q.get("h", [""])[0], body)
                except Exception as e:                       # jamais de plantage pour un profil
                    r = {"ok": False, "message": "profil refuse (%s)" % type(e).__name__}
                self._send(200, r)

            def _send_profile_image(self, ip, query):
                q = urllib.parse.parse_qs(query)
                if server._access is not None and not server._access.check(ip, q.get("code", [""])[0]):
                    return self._send(403, {"ok": False, "bad_code": True, "error": "code de session faux"})
                got = self._hub().image(q.get("h", [""])[0])
                if not got:
                    return self._send(404, {"ok": False, "error": "image inconnue"})
                data, kind = got
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "private, max-age=86400")
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                ip = self.client_address[0]
                url = urllib.parse.urlparse(self.path)
                if url.path in ("/profile", "/profile/image"):
                    return self._profile_post(ip, url)
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if 0 < n < 65536 else b""
                if urllib.parse.urlparse(self.path).path != "/mtx-auth" or not allowed(ip, ["127.0.0.0/8", "::1/128"]):
                    return self._send(403, {"ok": False, "error": "interdit"})
                try:
                    req = json.loads(body.decode("utf-8") or "{}")
                except ValueError:
                    req = {}
                action, who = req.get("action"), str(req.get("ip") or "")
                if action == "read":
                    ok = server._access is None or server._access.allowed(who)
                elif action in ("publish", "api", "metrics", "pprof"):
                    ok = allowed(who, ["127.0.0.0/8", "::1/128"])
                else:
                    ok = False
                with server._lock:
                    if not ok and action == "read":
                        server._mtx_refused[who] = time.monotonic()
                self._send(200 if ok else 401, {"ok": ok})

            def _send_test(self, ip, path, query):
                q = urllib.parse.parse_qs(query)
                code = q.get("code", [""])[0]
                if server._access is not None and not server._access.check(ip, code):
                    return self._send(403, {"ok": False, "bad_code": True, "error": "code de session faux"})
                count = server._udp_count
                if path == "/test/data":
                    return self._send_data(q)
                if path == "/test/ping":
                    update = server._update.info() if server._update is not None else None
                    return self._send(200, {"ok": True, "udp_test": bool(count and count(None) is not None),
                                            "update": update})
                n = count(q.get("id", [""])[0][:16]) if count else None
                return self._send(200, {"ok": n is not None, "received": n})

            def _send_data(self, q):
                busy = server._stream_busy() if server._stream_busy else None
                if busy:
                    return self._send(409, {"ok": False, "busy": True, "error": busy})
                if not server._data_lock.acquire(blocking=False):
                    return self._send(429, {"ok": False, "busy": True, "error": "un autre ami fait le test de debit"})
                try:
                    try:
                        secs = min(5.0, max(0.5, float(q.get("secs", ["3"])[0])))
                    except ValueError:
                        secs = 3.0
                    block = os.urandom(65536)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    end, sent = time.monotonic() + secs, 0
                    while time.monotonic() < end and sent < 400 * 1024 * 1024:
                        self.wfile.write(block)
                        sent += len(block)
                    self.close_connection = True
                except OSError:
                    pass
                finally:
                    server._data_lock.release()

            def _send_update(self, ip, query):
                code = urllib.parse.parse_qs(query).get("code", [""])[0]
                if server._access is not None and not server._access.check(ip, code):
                    return self._send(403, {"ok": False, "bad_code": True, "error": "code de session faux"})
                data = server._update.data() if server._update is not None else None
                if not data:
                    return self._send(404, {"ok": False, "error": "pas de mise a jour sur cet hote"})
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def _send(self, code, data):
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        return Handler

    def forget(self, ip):
        """Beta (Expulser / Bannir) : l'ami de cette adresse n'est plus dans la liste (ses ponts annonces non plus)."""
        with self._lock:
            return self._friends.pop(ip, None) is not None

    def trace(self, ip, line):
        """Beta : ecrit la ligne dans config\journaux\lanceur.txt (installe seulement si la beta est cochee au
        demarrage), seulement quand elle change pour cet ami. Silencieux en cas d'erreur."""
        try:
            tee = sys.stderr
            if not isinstance(tee, journaux._Tee):
                return
            with self._lock:
                if self._traced.get(ip) == line:
                    return
                self._traced[ip] = line
            tee._j.write("roles : " + line)
        except Exception:
            pass

    def state(self):
        now = time.monotonic()
        with self._lock:
            friends = [dict({"addr": ip, "name": f["name"], "slots": f["slots"], "dsu": f["dsu"], "gamepad": f["gamepad"]},
                            **({"can_release": True} if f.get("can_release") else {}),   # beta seulement (sinon absent)
                            **({"can_move": True} if f.get("can_move") else {}),         # 21/12 : sait deplacer ses ponts
                            **{k: f[k] for k in ("moved", "move_no") if f.get(k)})
                       for ip, f in sorted(self._friends.items()) if now - f["seen"] < SEEN_FOR]
            stream_refused = sorted(ip for ip, t in self._mtx_refused.items() if now - t < SEEN_FOR * 2)
        return {"running": self._srv is not None, "error": self.error, "port": self.port, "friends": friends,
                "stream_refused": stream_refused}

    def close(self):
        if self._srv is not None:
            self._srv.shutdown()
            self._srv.server_close()
            self._srv = None


# ---------------------------------------------------------------- ami
class RolesClient:
    def __init__(self, host, info_fn, on_answer=None, port=PORT, period=1.0):
        """info_fn() -> (pseudo, [numeros de ponts], dsu bool, code de session) ; on_answer(reponse ou None) apres
        chaque essai."""
        self.host, self.port = host, port
        self._info = info_fn
        self._on_answer = on_answer
        self._period = period
        self._lock = threading.Lock()
        self._answer = None
        self._error = None
        self._last_ok = None
        self._bad_code = False          # l'hote a repondu "code de session faux" (dernier essai)
        self._removed = None            # beta : l'hote m'a retire ("kicked" expulse, "banned" banni) au dernier essai
        self._update = None             # version annoncee par l'hote (mise a jour en un clic)
        self._update_required = False   # l'hote refuse ce lanceur tant qu'il n'est pas mis a jour
        self._running = True
        threading.Thread(target=self._loop, name="roles-client", daemon=True).start()

    def _url(self):
        info = self._info()
        name, slots, dsu, code = info[:4]
        want = info[4] if len(info) > 4 else ""        # ecran regarde et qualite voulue, ex. "tv:1080p"
        extra = info[5] if len(info) > 5 else {}       # beta : {"beta": "1"} (profils) ; rien sinon
        params = {"name": name or "", "slots": ",".join(str(s) for s in slots), "dsu": "1" if dsu else "0",
                  "code": code or "", "want": want or "", "proto": update_pack.PROTOCOL}
        params.update(extra or {})
        q = urllib.parse.urlencode(params)
        return "http://%s:%d/roles?%s" % (self.host, self.port, q)

    def _loop(self):
        while self._running:
            answer, error, bad_code, update, required = None, None, False, None, False
            removed = None
            try:
                with urllib.request.urlopen(self._url(), timeout=1.5) as r:
                    answer = json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                try:
                    data = json.loads(e.read().decode("utf-8"))
                except (ValueError, OSError):
                    data = {}
                detail = data.get("error")
                if data.get("removed") in ("kicked", "banned"):
                    removed = data["removed"]      # retire par l'hote (bad_code est aussi la : anciens lanceurs)
                if data.get("update_required"):
                    required, update = True, data.get("update")
                    error = "l'hote demande une mise a jour obligatoire : clique sur « Mettre a jour »"
                elif data.get("bad_code"):
                    bad_code = True
                    error = "code refuse par l'hote (%s) : verifie le code de session donne par l'hote" % detail
                else:
                    error = "l'hote refuse (%d%s)" % (e.code, " : " + detail if detail else "")
            except (OSError, ValueError):
                error = ("pas de reponse de l'hote sur le port TCP %d (lanceur hote ouvert ? pare-feu TCP %d du PC hote ?)"
                         % (self.port, self.port))
            with self._lock:
                if not self._running:
                    return
                if error is None or "pas de reponse" not in error:
                    self._removed = removed        # hote injoignable : on garde le dernier verdict
                if answer is not None:
                    self._answer, self._error, self._last_ok = answer, None, time.monotonic()
                    self._bad_code = False
                    self._update, self._update_required = answer.get("update"), False
                elif required:
                    self._update, self._update_required, self._bad_code = update, True, False
                else:
                    self._error = error
                    if error is not None and "pas de reponse" not in error:
                        self._bad_code = bad_code   # hote injoignable : on garde le dernier verdict
                    if self._last_ok is None or time.monotonic() - self._last_ok > 3.0:
                        self._answer = None        # reponse trop ancienne : on ne s'y fie plus
            if self._on_answer:
                try:
                    self._on_answer(self.answer())
                except Exception:
                    pass
            time.sleep(self._period)

    def answer(self):
        with self._lock:
            return self._answer

    def removed(self):
        """Beta : "kicked" / "banned" si l'hote m'a retire de la session au dernier essai, sinon None."""
        with self._lock:
            return self._removed

    def update_info(self):
        """(version annoncee par l'hote ou None, mise a jour obligatoire ?)"""
        with self._lock:
            return self._update, self._update_required

    def state(self):
        with self._lock:
            if self._answer is not None and self._error is None:
                return {"level": "ok", "text": "relie au lanceur de l'hote (%s)" % self.host}
            if self._error:
                lost = None
                if "pas de reponse" in self._error:          # hote injoignable (WireGuard coupe, lanceur ferme...)
                    lost = time.monotonic() - self._last_ok if self._last_ok else 0.0
                return {"level": "error", "text": self._error, "bad_code": self._bad_code, "lost": lost}
            return {"level": "wait", "text": "connexion au lanceur de l'hote..."}

    def close(self):
        with self._lock:
            self._running = False
