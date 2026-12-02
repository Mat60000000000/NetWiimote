"""Modules emulateur (voir base.py). Le reste du lanceur ne doit utiliser que l'interface Emulator."""
from .base import Emulator
from .cemu import CemuEmulator

__all__ = ["Emulator", "CemuEmulator"]
