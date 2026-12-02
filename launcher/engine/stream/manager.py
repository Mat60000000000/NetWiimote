"""Diffusion automatique des ecrans de l'emulateur (cote hote). Rien de propre a un emulateur : tout passe par
l'interface Emulator (screens, open_screen, capture_source, capture_key, capture_size).

Qualite choisie par chaque AMI (pas par l'hote) : chaque ami demande, par le canal des roles, l'ecran qu'il regarde et
sa qualite (set_demand, chaque seconde) ; l'hote ne regle qu'une qualite MAXIMALE par ecran. Un encodage (ffmpeg +
chemin MediaMTX "<ecran>-<qualite>", ex. tv-1080p) par qualite distincte demandee, partage entre les amis qui ont la
meme ; arrete 10 s apres la derniere demande. Le son reste un seul flux par ecran (<ecran>_son).

Quand la diffusion est activee :
  - MediaMTX tourne (relance s'il s'arrete) ;
  - a chaque nouveau jeu, la fenetre de l'ecran est ouverte (ou remise en plein ecran si elle etait deja ouverte en
    petit) sur le moniteur choisi, une seule fois par jeu (ecrans auto_open ; la TV = fenetre principale, jamais touchee) ;
  - ffmpeg capture cette fenetre pour chaque qualite demandee ; relance si la fenetre change (recreee, redimensionnee)
    ou si ffmpeg s'arrete (attente croissante en cas d'echecs repetes).
update(status) est appele par le moteur a chaque interrogation de l'emulateur (toutes les 2 s)."""
import os
import threading
import time

from .. import settings
from . import gpu
from .encoder import Encoder, default_quality, qualities
from .audio import AudioFeed, opus_command
from .proc import Managed as _Managed
from .mediamtx import WEBRTC_PORT, MediaMtx
from .proc import PidFile
from .tools import ffmpeg_has_filter, find_ffmpeg, find_mediamtx, local_ip
from .proc import cleanup_orphans
from .mediamtx import RTSP_PORT

SETTINGS = "stream.json"
DEFAULTS = {"enabled": False, "monitor": 2,
            "max_quality": {}}          # {id de l'ecran: id de la qualite maximale autorisee} ; absent = la plus haute
DEMAND_TTL = 3.0                         # une demande vaut tant que l'ami la repete (chaque seconde)
LINGER = 10.0                            # un encodage plus demande s'arrete au bout de 10 s (evite de relancer pour rien)


def _state(level, text):
    return {"level": level, "text": text}


class StreamManager:
    def __init__(self, emulator, config_dir=settings.CONFIG_DIR, auth_url=None, networks=None):
        """auth_url : ou MediaMTX demande qui peut regarder (le canal des roles du lanceur), None = reseaux autorises :
        networks (liste ou fonction, ex. Firewall.allowed_networks ; rien = ce PC seulement)."""
        self.emu = emulator
        self.auth_url = auth_url
        self.networks = networks
        self.config_dir = config_dir
        self.namer = lambda ip: ip     # ip -> pseudo de l'ami (donne par le moteur)
        self._lock = threading.RLock()
        self._cfg = settings.load(SETTINGS, DEFAULTS, config_dir)
        self._pidfile = PidFile(os.path.join(config_dir, "stream_pids.json"))
        self._notes = []
        self._clean_orphans("au demarrage")
        self._mtx = None
        self._enc = {}                 # chemin (ecran-qualite) -> Encoder
        self._enc_screen = {}          # chemin -> (id de l'ecran, id de la qualite)
        self._wanted_at = {}           # chemin -> derniere fois qu'un ami l'a demande
        self._demand = {}              # (id de l'ecran, ip) -> (id de la qualite demandee, heure)
        self._afeed = {}               # id -> AudioFeed (son recu de l'emulateur, donne a ffmpeg en continu)
        self._aenc = {}                # id -> ffmpeg du son (flux <id>_son)
        self._afail = {}               # id -> prochain essai du ffmpeg du son
        self._fail = {}                # chemin -> (echecs de suite, prochain essai)
        self._opened_for = {}          # id -> nom du jeu pour lequel la fenetre a deja ete ouverte automatiquement
        self._open_msg = {}
        self._mtx_error = None
        self._mtx_retry = 0.0          # prochain essai de MediaMTX apres un echec
        self._mtx_wait = None          # depuis quand on attend MediaMTX (affichage "demarrage..." limite)
        self._status = {}
        self._monitors = []
        self._viewers = {}             # chemin -> spectateurs
        self._ip = local_ip()

    # ---- qualites ----
    def _desc(self, sid):
        return next((s for s in self.emu.screens() if s["id"] == sid), None)

    def max_quality(self, desc):
        qs = qualities(desc)
        want = (self._cfg.get("max_quality") or {}).get(desc["id"])
        ids = [q[0] for q in qs]
        return want if want in ids else ids[-1]

    def allowed(self, desc):
        """Qualites autorisees par l'hote pour cet ecran (jusqu'au maximum)."""
        qs = qualities(desc)
        ids = [q[0] for q in qs]
        return qs[:ids.index(self.max_quality(desc)) + 1]

    def clamp(self, desc, qid):
        """Qualite accordee : celle demandee, ramenee au maximum ; inconnue -> 1080p (ou normale), ramenee aussi."""
        allowed = [q[0] for q in self.allowed(desc)]
        all_ids = [q[0] for q in qualities(desc)]
        if qid not in all_ids:
            qid = default_quality(desc)
        if qid in allowed:
            return qid
        return allowed[-1] if all_ids.index(qid) > all_ids.index(allowed[-1]) else allowed[0]

    @staticmethod
    def path(sid, qid):
        return "%s-%s" % (sid, qid)

    @staticmethod
    def audio_path(sid):
        return sid + "_son"

    # ---- ordres ----
    MTX_RETRY = 5.0                    # nouvel essai de MediaMTX 5 s apres un echec
    MTX_WAIT_MAX = 15.0                # "demarrage de MediaMTX..." au plus 15 s, puis erreur claire

    def _clean_orphans(self, when):
        """mediamtx.exe / ffmpeg.exe de la diffusion laisses par un ancien lanceur hote (chemin complet, voir proc.py)."""
        try:
            killed, kept = cleanup_orphans(find_mediamtx(), os.path.join(self.config_dir, "mediamtx.yml"), RTSP_PORT)
        except Exception as e:             # le nettoyage ne doit jamais empecher la diffusion
            self._notes = ["nettoyage des anciens processus impossible : %s" % e]
            return
        self._pidfile.clear()
        notes = []
        if killed:
            notes.append("processus orphelins arretes %s : %s" % (when, ", ".join(killed)))
        if kept:
            notes.append("un autre lanceur hote tourne deja (il garde %s) : ferme-le" % ", ".join(kept))
        self._notes = notes

    def set_enabled(self, enabled):
        if enabled:                        # "Demarrer la diffusion" : d'abord les orphelins, puis un essai tout de suite
            if not (self._mtx and self._mtx.alive()):
                self._clean_orphans("au demarrage de la diffusion")
            with self._lock:
                self._mtx_error, self._mtx_retry, self._mtx_wait = None, 0.0, None
        with self._lock:
            self._cfg["enabled"] = bool(enabled)
            settings.save(SETTINGS, self._cfg, self.config_dir)
            self._opened_for.clear()
            self._fail.clear()
        if not enabled:
            self._stop_all()
        return {"ok": True, "message": "diffusion activee" if enabled else "diffusion arretee"}

    def set_monitor(self, monitor):
        with self._lock:
            self._cfg["monitor"] = max(0, int(monitor))
            settings.save(SETTINGS, self._cfg, self.config_dir)
        return {"ok": True, "message": "ecran %d choisi pour la fenetre GamePad" % self._cfg["monitor"]
                if self._cfg["monitor"] else "fenetre GamePad laissee ou elle est"}

    def set_max_quality(self, screen_id, qid):
        """Qualite maximale que les amis peuvent demander pour cet ecran (selon ce que le PC peut encoder).
        Les amis au-dessus passent tout de suite a ce maximum."""
        desc = self._desc(screen_id)
        if desc is None or qid not in [q[0] for q in qualities(desc)]:
            return {"ok": False, "message": "qualite inconnue"}
        with self._lock:
            mq = dict(self._cfg.get("max_quality") or {})
            mq[screen_id] = qid
            self._cfg["max_quality"] = mq
            settings.save(SETTINGS, self._cfg, self.config_dir)
        label = next(q[1] for q in qualities(desc) if q[0] == qid)
        return {"ok": True, "message": "%s : qualite maximale %s" % (desc["label"], label)}

    def set_demand(self, ip, screen_id, qid):
        """Un ami regarde (ou va regarder) cet ecran dans cette qualite. Repete chaque seconde par le canal des roles.
        screen_id None : l'ami ne regarde rien."""
        now = time.monotonic()
        with self._lock:
            for k in [k for k in self._demand if k[1] == ip and k[0] != screen_id]:
                del self._demand[k]
            if screen_id is not None:
                self._demand[(screen_id, ip)] = (qid, now)

    def granted(self, ip, desc):
        """Qualite accordee a cet ami pour cet ecran (sa demande ou la qualite par defaut, ramenee au maximum)."""
        with self._lock:
            d = self._demand.get((desc["id"], ip))
        return self.clamp(desc, d[0] if d else default_quality(desc))

    def reopen(self, screen_id):
        """Rouvre la fenetre (apres une fermeture par l'hote)."""
        with self._lock:
            monitor = self._cfg["monitor"]
        r = self.emu.open_screen(screen_id, monitor or None)
        with self._lock:
            self._open_msg[screen_id] = r["message"]
        return r

    def close(self):
        self._stop_all()

    # ---- appele par le moteur ----
    def update(self, status):
        with self._lock:
            self._status = status
            enabled = self._cfg["enabled"]
        if not enabled:
            return
        if not self._ensure_mediamtx():
            return
        if not self._monitors and status.get("ok"):
            self._monitors = self.emu.monitors()
        game = status.get("game") if status.get("ok") else None
        for scr in self.emu.screens():
            self._update_screen(scr, game, status)
            running = any(e.alive() for p, e in self._enc.items() if self._enc_screen.get(p, (None,))[0] == scr["id"])
            self._update_audio(scr, running)
        viewers = {}
        if self._mtx:
            for p in list(self._enc) + [self.audio_path(s["id"]) for s in self.emu.screens() if s.get("audio_port")]:
                viewers[p] = self._mtx.viewers(p)
        self._viewers = viewers

    def _ensure_mediamtx(self):
        if self._mtx and self._mtx.alive():
            self._mtx_wait = None
            return True
        now = time.monotonic()
        if self._mtx_wait is None:
            self._mtx_wait = now
        if now < self._mtx_retry:          # echec recent : nouvel essai un peu plus tard
            return False
        self._mtx_retry = now + self.MTX_RETRY
        exe = find_mediamtx()
        if not exe:
            self._mtx_error = "mediamtx.exe introuvable (le mettre dans launcher\\tools\\mediamtx\\ ou dans le dossier MediaMTX a cote du lanceur)"
            return False
        if self._mtx is None:
            self._mtx = MediaMtx(exe, self.config_dir, self._pidfile, self.auth_url, read_networks=self.networks)
        if not self._mtx.start():
            self._mtx_error = "MediaMTX ne demarre pas : " + (self._mtx.error or "raison inconnue")
            return False
        self._mtx_error = None
        self._mtx_wait = None
        return True

    def _wanted(self, desc):
        """Qualites demandees en ce moment pour cet ecran (ramenees au maximum) : {id de la qualite: [ip...]}."""
        now = time.monotonic()
        out = {}
        with self._lock:
            for (sid, ip), (qid, t) in list(self._demand.items()):
                if now - t > DEMAND_TTL:
                    del self._demand[(sid, ip)]
                elif sid == desc["id"]:
                    out.setdefault(self.clamp(desc, qid), []).append(ip)
        return out

    def _stop_path(self, p):
        enc = self._enc.pop(p, None)
        self._enc_screen.pop(p, None)
        self._fail.pop(p, None)
        self._wanted_at.pop(p, None)
        if enc:
            enc.stop()

    def _update_screen(self, desc, game, status):
        sid = desc["id"]
        mine = [p for p, s in self._enc_screen.items() if s[0] == sid]
        if not game:
            for p in mine:
                self._stop_path(p)
            self._opened_for.pop(sid, None)
            return
        scr = (status.get("screens") or {}).get(sid) or {}
        if desc.get("auto_open", True) and self._opened_for.get(sid) != game:
            self._opened_for[sid] = game                       # une seule fois par jeu
            monitor = self._cfg["monitor"]
            if not scr.get("open") or (monitor and not (scr.get("fullscreen") and scr.get("screen") == monitor)):
                # fermee, ou ouverte mais pas en plein ecran sur le moniteur choisi (ex. restee en petit apres le jeu precedent)
                r = self.emu.open_screen(sid, monitor or None)
                self._open_msg[sid] = r["message"]
                for p in mine:
                    self._stop_path(p)                         # la taille va changer : capture relancee au prochain status
                return
        now = time.monotonic()
        wanted = self._wanted(desc)
        for qid in wanted:
            self._wanted_at[self.path(sid, qid)] = now
        # plus demandes depuis LINGER secondes : arretes
        for p in mine:
            if now - self._wanted_at.get(p, 0) > LINGER:
                self._stop_path(p)
        keep = [p for p in self._wanted_at if p.startswith(sid + "-") and now - self._wanted_at[p] <= LINGER]
        ffmpeg = find_ffmpeg()
        for p in keep:
            qid = p[len(sid) + 1:]
            q = next((q for q in qualities(desc) if q[0] == qid), None)
            if q is None:
                continue
            _, _, height, mbps = q
            source = self.emu.capture_source(sid, status, max_height=height) if height else self.emu.capture_source(sid, status)
            key = (self.emu.capture_key(sid, status), qid)
            enc = self._enc.get(p)
            if not source or not ffmpeg:
                if enc:
                    enc.stop()
                continue
            if enc is None:
                enc = self._enc[p] = Encoder("ffmpeg-" + p, ffmpeg, self._pidfile)
                self._enc_screen[p] = (sid, qid)
            if enc.alive() and enc.key == key:
                if enc.proc.ran_for() > 10:
                    self._fail.pop(p, None)                    # tourne bien : on oublie les echecs
                continue
            fails, next_try = self._fail.get(p, (0, 0))
            if not enc.alive() and enc.key is not None:        # s'est arrete tout seul
                fails += 1
                enc.key = None
                next_try = time.time() + min(30, 2 * fails)
                self._fail[p] = (fails, next_try)
            if time.time() < next_try:
                continue
            enc.start(source, key, self._mtx.publish_url(p), mbps)

    def _update_audio(self, scr, video_running):
        """Son de l'ecran : tourne tant qu'une de ses images est envoyee (jamais sans elle). Un ffmpeg a part, pour que
        l'image n'attende jamais le son ; si l'emulateur n'envoie rien, AudioFeed donne du silence."""
        sid, port = scr["id"], scr.get("audio_port")
        if not port:
            return
        feed, aenc = self._afeed.get(sid), self._aenc.get(sid)
        if not video_running:
            if aenc:
                aenc.stop(quit_key="q")
            if feed:
                feed.stop()
            return
        if feed is None:
            feed = self._afeed[sid] = AudioFeed(port, port + 100)      # 26797 -> ffmpeg sur 26897 (local)
        if not feed.start():
            return                                                      # port pris : image seule, erreur affichee
        ffmpeg = find_ffmpeg()
        if not ffmpeg or not self._mtx:
            return
        if aenc is None:
            aenc = self._aenc[sid] = _Managed("ffmpeg-" + self.audio_path(sid), self._pidfile)
        if aenc.alive():
            return
        if time.time() < self._afail.get(sid, 0):
            return
        if aenc.started_at:                                             # s'est arrete : nouvel essai dans 5 s
            self._afail[sid] = time.time() + 5
            aenc.started_at = 0.0
            return
        aenc.start(opus_command(ffmpeg, feed.out_port, self._mtx.publish_url(self.audio_path(sid))))

    def _audio_state(self, scr):
        sid = scr["id"]
        feed, aenc = self._afeed.get(sid), self._aenc.get(sid)
        if not feed or not aenc:
            return _state("off", "arrete (aucun ami ne regarde)")
        fs = feed.state()
        if fs["error"]:
            return _state("error", fs["error"])
        if not aenc.alive():
            tail = " | ".join(aenc.tail(2))
            return _state("error" if aenc.exit_code not in (None, 0) else "wait",
                          "ffmpeg du son arrete" + (" : " + tail if tail else ""))
        if fs["receiving"]:
            return _state("ok", "recu de l'emulateur et envoye")
        return _state("wait", "pas de son recu (silence envoye) : " + scr.get("audio_help", "sortie audio de l'emulateur"))

    def _stop_all(self):
        with self._lock:
            aencs, self._aenc = list(self._aenc.values()), {}
            feeds, self._afeed = list(self._afeed.values()), {}
        for a in aencs:
            a.stop(quit_key="q")
        for f in feeds:
            f.stop()
        with self._lock:
            encs, self._enc = list(self._enc.values()), {}
            self._enc_screen, self._wanted_at, self._fail = {}, {}, {}
            mtx, self._mtx = self._mtx, None
            self._viewers = {}
        for enc in encs:
            enc.stop()
        if mtx:
            mtx.stop()

    # ---- pour le canal des roles (leger : appele chaque seconde par chaque ami) ----
    def public_info(self, ip=None):
        """Ecrans diffuses, vus par l'ami 'ip' : [{"id", "label", "private", "ready", "port", "path", "quality",
        "qualities", "max"}]. path = flux de SA qualite ; ready = ce flux est envoye depuis 1 s."""
        with self._lock:
            enabled, encs = self._cfg["enabled"], dict(self._enc)
            mtx_ok = self._mtx is not None and self._mtx.alive()
        out = []
        for scr in self.emu.screens():
            qid = self.granted(ip, scr)
            p = self.path(scr["id"], qid)
            enc = encs.get(p)
            ready = bool(enabled and mtx_ok and enc and enc.alive() and enc.proc.ran_for() > 1.0)
            item = {"id": scr["id"], "label": scr["label"], "private": bool(scr.get("private")), "ready": ready,
                    "port": WEBRTC_PORT, "path": p, "quality": qid, "max": self.max_quality(scr),
                    "qualities": [{"id": q[0], "label": q[1]} for q in self.allowed(scr)]}
            if scr.get("audio_port"):
                item["audio_path"] = self.audio_path(scr["id"])          # le lecteur l'essaie sans arret (404 = pas encore)
            out.append(item)
        return out

    def watching(self):
        """Raison de ne pas faire de test de debit (quelqu'un regarde un flux), sinon None."""
        with self._lock:
            n = sum(len(v or []) for v in self._viewers.values())
        return ("%d spectateur(s) regardent la diffusion en ce moment" % n) if n else None

    # ---- etat pour l'interface ----
    def state(self):
        with self._lock:
            cfg, status = dict(self._cfg), self._status
            demand = dict(self._demand)
        out = {"enabled": cfg["enabled"], "monitor": cfg["monitor"], "monitors": self._monitors, "notes": self._notes,
               "screens": [], "gpu": gpu.load() if cfg["enabled"] else None}
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            out["tools"] = _state("error", "ffmpeg introuvable (winget install Gyan.FFmpeg)")
        elif not ffmpeg_has_filter(ffmpeg, "gfxcapture"):
            out["tools"] = _state("error", "ffmpeg trop ancien : il faut ffmpeg 8 ou plus (capture de fenetre gfxcapture)")
        elif not find_mediamtx():
            out["tools"] = _state("error", "mediamtx.exe introuvable (launcher\\tools\\mediamtx\\ ou dossier MediaMTX)")
        else:
            out["tools"] = _state("ok", "ffmpeg et MediaMTX trouves")
        if not cfg["enabled"]:
            out["server"] = _state("off", "arrete")
        elif self._mtx_error:
            out["server"] = _state("error", self._mtx_error)
        elif self._mtx and self._mtx.alive():
            out["server"] = _state("ok", "MediaMTX en marche (WebRTC sur le port %d)" % WEBRTC_PORT)
        elif self._mtx_wait is not None and time.monotonic() - self._mtx_wait > self.MTX_WAIT_MAX:
            out["server"] = _state("error", "MediaMTX ne demarre pas depuis %d s (aucune reponse) : clique sur "
                                   "Arreter puis Demarrer la diffusion" % (time.monotonic() - self._mtx_wait))
        else:
            out["server"] = _state("wait", "demarrage de MediaMTX...")
        game = status.get("game") if status.get("ok") else None
        total = 0.0
        for scr in self.emu.screens():
            sid = scr["id"]
            info = (status.get("screens") or {}).get(sid) or {}
            e = {"id": sid, "label": scr["label"], "can_open": scr.get("auto_open", True),
                 "open_message": self._open_msg.get(sid), "max": self.max_quality(scr),
                 "max_choices": [{"id": q[0], "label": q[1]} for q in qualities(scr)], "encodings": []}
            if info.get("unknown"):
                e["window"] = _state("error", "l'emulateur ne dit pas si la fenetre est ouverte (Cemu trop ancien ?)")
            elif info.get("open"):
                e["window"] = _state("ok", "ouverte, %dx%d%s%s" % (info.get("width", 0), info.get("height", 0),
                                     ", plein ecran" if info.get("fullscreen") else "",
                                     ", ecran %d" % info["screen"] if info.get("screen") else ""))
            else:
                e["window"] = _state("wait" if cfg["enabled"] and game else "off", "fermee")
            # encodages en cours : qualite, amis qui l'ont demandee, spectateurs reels et debit
            for p, (s2, qid) in sorted(self._enc_screen.items()):
                if s2 != sid:
                    continue
                q = next((q for q in qualities(scr) if q[0] == qid), None)
                enc = self._enc.get(p)
                who = [self.namer(ip) for (ds, ip), (dq, _) in demand.items() if ds == sid and self.clamp(scr, dq) == qid]
                viewers = self._viewers.get(p, [])
                mbps = sum(v.get("mbps") or 0 for v in viewers)
                total += mbps
                if enc and enc.alive():
                    ready = self._mtx.path_ready(p) if self._mtx else False
                    st = _state("ok" if ready else "wait", "en cours" if ready else "demarrage de ffmpeg...")
                else:
                    fails = self._fail.get(p, (0, 0))[0]
                    tail = " | ".join(enc.proc.tail(2)) if enc else ""
                    st = _state("error" if fails else "wait", "ffmpeg arrete%s%s" % (" (%d echecs)" % fails if fails else "",
                                                                                     " : " + tail if tail else ""))
                item = {"path": p, "quality": q[1] if q else qid, "state": st, "asked_by": who,
                        "viewers": viewers, "mbps": mbps}
                if q and q[2]:
                    sizes = self.emu.capture_size(sid, status, q[2]) if game else None
                    if sizes:
                        (cw, ch), (ow, oh) = sizes
                        item["capture_size"] = "capture %dx%d envoyee en %dx%d%s" % (
                            cw, ch, ow, oh, "" if oh < ch else " (pas de reduction : la fenetre n'est pas plus grande)")
                e["encodings"].append(item)
            if not cfg["enabled"]:
                e["encoder"] = _state("off", "arrete")
            elif not game:
                e["encoder"] = _state("off", "en attente d'un jeu")
            elif not info.get("open"):
                e["encoder"] = _state("wait", "en attente de la fenetre %s" % scr["label"])
            elif not e["encodings"]:
                e["encoder"] = _state("off", "aucun ami ne regarde : rien n'est encode")
            else:
                e["encoder"] = _state("ok", "%d qualite(s) encodee(s)" % len(e["encodings"]))
            if scr.get("audio_port"):
                e["audio"] = self._audio_state(scr) if cfg["enabled"] else _state("off", "arrete")
                total += sum(v.get("mbps") or 0 for v in self._viewers.get(self.audio_path(sid), []))
            out["screens"].append(e)
        out["total_mbps"] = total                      # debit envoye en ce moment (tous les spectateurs, image + son)
        return out
