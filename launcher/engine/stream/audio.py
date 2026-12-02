"""Son d'un ecran diffuse : l'emulateur l'envoie au lanceur (UDP local), le lanceur le donne a ffmpeg au rythme reel.

  emulateur --UDP 127.0.0.1:in_port--> AudioFeed --UDP 127.0.0.1:out_port (PCM 48 kHz stereo 16 bits)--> ffmpeg

Pourquoi un relais : ffmpeg doit recevoir du son en continu, sinon il bloque aussi l'image. Quand l'emulateur n'envoie
rien (sortie audio pas choisie, jeu en pause), AudioFeed envoie du silence. Il remet aussi le son en stereo s'il arrive
en mono, et rattrape les petites derives d'horloge (reserve gardee entre 20 et 120 ms).

Datagrammes recus (format de Cemu, NetAudioAPI) : 'N' 'A' | flux u8 | canaux u8 | frequence u32 | numero u32 | PCM s16le."""
import socket
import struct
import threading
import time

RATE = 48000
CHANNELS = 2                               # ce que ffmpeg recoit
CHUNK_MS = 10
CHUNK_FRAMES = RATE * CHUNK_MS // 1000     # 480 echantillons par voie
FRAME_BYTES = 2 * CHANNELS
TARGET_MS, MAX_MS = 20, 120                # reserve visee / au-dela on jette le plus ancien
HEADER = 12


def ffmpeg_input(out_port):
    """Arguments d'entree ffmpeg pour ce son."""
    return ["-f", "s16le", "-sample_rate", str(RATE), "-ch_layout", "stereo" if CHANNELS == 2 else "mono",
            "-i", "udp://127.0.0.1:%d?buffer_size=262144" % out_port]


def opus_command(ffmpeg, out_port, url, kbps=128):
    """ffmpeg a part pour le son (flux <ecran>_son chez MediaMTX) : l'image n'attend jamais le son.
    Opus en mode faible retard, paquets de 10 ms."""
    return ([ffmpeg, "-hide_banner", "-loglevel", "warning", "-nostats", "-fflags", "nobuffer"] + ffmpeg_input(out_port) +
            ["-c:a", "libopus", "-b:a", "%dk" % kbps, "-application", "lowdelay", "-frame_duration", "10",
             "-f", "rtsp", "-rtsp_transport", "tcp", url])


class AudioFeed:
    def __init__(self, in_port, out_port):
        self.in_port, self.out_port = in_port, out_port
        self._lock = threading.Lock()
        self._buf = bytearray()
        self._running = False
        self._error = None
        self._last_rx = 0.0
        self._channels = None
        self._packets = 0
        self._dropped_ms = 0
        self._threads = []

    def start(self):
        if self._running:
            return True
        try:
            rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            rx.bind(("127.0.0.1", self.in_port))
            rx.settimeout(0.2)
        except OSError as e:
            self._error = "port du son %d deja pris (un autre lanceur ?) : %s" % (self.in_port, e)
            return False
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._error = None
        self._running = True
        self._threads = [threading.Thread(target=self._recv_loop, args=(rx,), name="son-recu", daemon=True),
                         threading.Thread(target=self._send_loop, args=(tx,), name="son-envoye", daemon=True)]
        for t in self._threads:
            t.start()
        return True

    def stop(self):
        self._running = False
        for t in self._threads:
            t.join(1.0)
        self._threads = []
        with self._lock:
            self._buf.clear()

    def _recv_loop(self, rx):
        try:
            while self._running:
                try:
                    data = rx.recv(65536)
                except socket.timeout:
                    continue
                except OSError:
                    continue
                if len(data) < HEADER or data[:2] != b"NA":
                    continue
                channels = data[3]
                rate = struct.unpack_from("<I", data, 4)[0]
                pcm = data[HEADER:]
                if rate != RATE or channels not in (1, 2):
                    continue                     # Cemu envoie toujours du 48 kHz ; autre chose : ignore
                if channels == 1:                # mono -> stereo
                    n = len(pcm) // 2
                    mono = struct.unpack("<%dh" % n, pcm[:n * 2])
                    pcm = struct.pack("<%dh" % (2 * n), *[s for s in mono for _ in (0, 1)])
                with self._lock:
                    self._buf += pcm[:len(pcm) - len(pcm) % FRAME_BYTES]
                    max_bytes = RATE * MAX_MS // 1000 * FRAME_BYTES
                    if len(self._buf) > max_bytes:          # trop d'avance (derive) : on revient a la reserve visee
                        keep = RATE * TARGET_MS // 1000 * FRAME_BYTES
                        self._dropped_ms += (len(self._buf) - keep) * 1000 // (RATE * FRAME_BYTES)
                        del self._buf[:len(self._buf) - keep]
                    self._last_rx = time.monotonic()
                    self._channels = channels
                    self._packets += 1
        finally:
            rx.close()

    def _send_loop(self, tx):
        chunk = CHUNK_FRAMES * FRAME_BYTES
        silence = bytes(chunk)
        start = time.perf_counter()
        n = 0
        try:
            while self._running:
                with self._lock:
                    if len(self._buf) >= chunk:
                        out = bytes(self._buf[:chunk])
                        del self._buf[:chunk]
                    else:                        # rien (ou pas assez) : silence, sans attendre
                        out = silence
                try:
                    tx.sendto(out, ("127.0.0.1", self.out_port))   # ffmpeg pas encore lance : perdu, sans gravite
                except OSError:
                    pass
                n += 1
                delay = start + n * CHUNK_MS / 1000.0 - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
                elif delay < -0.5:               # gros retard (PC charge) : on repart de maintenant
                    start, n = time.perf_counter(), 0
        finally:
            tx.close()

    def state(self):
        with self._lock:
            age = time.monotonic() - self._last_rx if self._last_rx else None
            return {"running": self._running, "error": self._error, "receiving": age is not None and age < 1.0,
                    "channels": self._channels, "packets": self._packets, "dropped_ms": self._dropped_ms}
