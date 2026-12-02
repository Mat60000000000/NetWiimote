"""Ancien emplacement du client Cemu : le code est maintenant dans engine/emulators/cemu/client.py.
Gardé quelque temps pour ne rien casser ; a supprimer quand plus rien ne l'importe."""
from .emulators.cemu.client import *          # noqa: F401,F403
from .emulators.cemu.client import CEMU_ADDR, NO_REPLY, STOP_TIMEOUT, CemuClient, parse_device, parse_game, parse_status  # noqa: F401
