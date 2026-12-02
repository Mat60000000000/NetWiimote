"""Charge de la carte graphique NVIDIA (pour l'hote) : nvidia-smi, lu au plus toutes les 2 s. None sans carte NVIDIA."""
import shutil
import subprocess
import threading
import time

NO_WINDOW = 0x08000000
_lock = threading.Lock()
_cache = {"t": 0.0, "value": None}


def load():
    """{"gpu": %, "nvenc": %, "sessions": n} ou None."""
    with _lock:
        if time.monotonic() - _cache["t"] < 2.0:
            return _cache["value"]
        _cache["t"] = time.monotonic()
    value = None
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            out = subprocess.run([exe, "--query-gpu=utilization.gpu,utilization.encoder,encoder.stats.sessionCount",
                                  "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=2,
                                 creationflags=NO_WINDOW).stdout.strip().splitlines()
            gpu, enc, sessions = (float(x) for x in out[0].split(","))
            value = {"gpu": gpu, "nvenc": enc, "sessions": int(sessions)}
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            value = None
    with _lock:
        _cache["value"] = value
    return value
