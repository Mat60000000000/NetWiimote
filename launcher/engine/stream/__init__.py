"""Diffusion des ecrans (capture ffmpeg + serveur MediaMTX + WebRTC). Rien de propre a un emulateur :
la fenetre a capturer est donnee par le module emulateur (engine/emulators)."""
from .manager import StreamManager

__all__ = ["StreamManager"]
