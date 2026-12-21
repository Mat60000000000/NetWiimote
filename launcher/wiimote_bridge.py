#!/usr/bin/env python3
"""
wiimote_bridge.py - envoie une VRAIE Wiimote (appairee en Bluetooth sous Windows) vers un Cemu distant.

A lancer sur le PC de l'ami, avec une version de Cemu modifiee (NetWiimote) chez l'hote.
Les rapports HID bruts de la Wiimote (boutons, accelerometre, MotionPlus, Nunchuk, camera IR)
sont transmis tels quels en UDP, et les ordres de Cemu (LED, vibration, mode de rapport) reviennent.

Prerequis chez l'ami :
  - Python 3 + le module hidapi :   pip install hidapi
  - la Wiimote appairee dans les parametres Bluetooth de Windows
  - WiimoteHook (et tout autre logiciel qui lit la Wiimote) FERME

Usage :
  python wiimote_bridge.py --host 192.168.1.20:26790 --slot 0
Un deuxieme ami utilise --slot 1, etc. (4 slots maximum).
"""
import argparse
import os
import random
import select
import socket
import struct
import sys
import time

VENDOR_NINTENDO = 0x057E
PRODUCTS = (0x0306, 0x0330)          # Wiimote / Wiimote Plus
PRO_CONTROLLER_NAME = "Nintendo RVL-CNT-01-UC"
KIND_INPUT, KIND_KEEPALIVE, KIND_OUTPUT = 1, 2, 3
MAX_INPUT_REPORT = 22


def decode_ir(report):
    """Extrait les points infrarouges visibles d'un rapport d'entree (0x33, 0x36, 0x37).
    Retourne une liste de (x, y) (x: 0..1023, y: 0..767), ou None si le rapport n'a pas d'IR."""
    if not report:
        return None
    rid = report[0]
    dots = []
    if rid == 0x33 and len(report) >= 18:          # 33 BB BB AA AA AA + 12 octets IR "etendu"
        for i in range(4):
            b = report[6 + i * 3: 9 + i * 3]
            x = b[0] | ((b[2] >> 4) & 3) << 8
            y = b[1] | ((b[2] >> 6) & 3) << 8
            if not (x == 1023 and y == 1023):
                dots.append((x, y))
        return dots
    if rid in (0x36, 0x37):                        # IR "basique" : 10 octets, 2 points par groupe de 5
        start = 3 if rid == 0x36 else 6
        if len(report) < start + 10:
            return None
        for g in range(2):
            b = report[start + g * 5: start + g * 5 + 5]
            x1 = b[0] | ((b[2] >> 4) & 3) << 8
            y1 = b[1] | ((b[2] >> 6) & 3) << 8
            x2 = b[3] | ((b[2] >> 0) & 3) << 8
            y2 = b[4] | ((b[2] >> 2) & 3) << 8
            for x, y in ((x1, y1), (x2, y2)):
                if not (x == 1023 and y == 1023):
                    dots.append((x, y))
        return dots
    return None


def seq_newer(a, b):
    """True si a est plus recent que b (numeros de sequence 16 bits)."""
    d = (a - b) & 0xFFFF
    return d != 0 and d < 0x8000


ANSWER_WAIT = 1.0        # ouverture : la Wiimote doit repondre a une demande d'etat en 1 s


def short_path(path):
    """Chemin HID raccourci pour le journal (la fin, qui distingue l'emplacement de la barre)."""
    p = path.decode("utf-8", "replace") if isinstance(path, bytes) else str(path)
    low = p.lower()
    if "vid_" in low:                          # "vid_057e&pid_0306&mi_02#7&2b3c4d5e&0&0000" : mi_02 = emplacement
        p = p[low.index("vid_"):].split("#{")[0]
    return p if len(p) <= 70 else "..." + p[-67:]


def ask_status(dev, wait=ANSWER_WAIT):
    """Demande d'etat (0x15) ; secondes avant la premiere reponse (n'importe quel rapport), ou None."""
    t0 = time.monotonic()
    try:
        if dev.write(bytes([0x15, 0x00])) < 0:
            return None
    except OSError:
        return None
    while time.monotonic() - t0 < wait:
        try:
            data = dev.read(MAX_INPUT_REPORT)
        except OSError:
            return None
        if data:
            return time.monotonic() - t0
        time.sleep(0.005)
    return None


class RealHid:
    """Wiimote reelle via le module hid (hidapi)."""

    def __init__(self, interface=None):
        import hid  # noqa: pip install hidapi
        self.hid = hid
        self.dev = None
        self.interface = interface   # numero d'interface HID impose (adaptateur Mayflash : une par Wiimote)
        self._said = {}              # interface -> dernier resultat d'ouverture ecrit (pas de repetition chaque seconde)
        self.writes = 0              # ecritures HID faites (journal : combien pendant une perte)
        self.listen = {}             # ecoute passive : interface -> handle ouvert en LECTURE SEULE (aucune ecriture)
        self.listen_t = {}           # interface -> moment d'ouverture de la connexion d'ecoute
        self.confirm_writes = 0      # ecritures faites pour les verifications (apres un signe)

    def _candidates(self, only=None):
        infos = [i for i in self.hid.enumerate(VENDOR_NINTENDO, 0)
                 if i.get("product_id") in PRODUCTS and i.get("product_string") != PRO_CONTROLLER_NAME]
        if only is not None:
            infos = [i for i in infos if i.get("interface_number") == only]
        infos.sort(key=lambda i: (i.get("interface_number") if i.get("interface_number") is not None else -1))
        return infos

    def open_passive(self, held=()):
        """Ecoute passive pendant une perte : son emplacement + les emplacements libres (pas ceux tenus par un autre pont
        vert), ouverts en lecture seule. AUCUNE ecriture vers la barre. Rend la liste des interfaces ecoutees."""
        held = set(held) - {self.interface}
        for iface in [i for i in self.listen if i in held]:         # pris entre-temps par un autre pont
            self._close_dev(self.listen.pop(iface))
            self.listen_t.pop(iface, None)
        for info in self._candidates():
            iface = info.get("interface_number")
            if iface in self.listen or (iface is not None and iface in held):
                continue
            if self.interface is not None and iface is None:
                continue
            dev = self.hid.device()
            try:
                dev.open_path(info["path"])
            except OSError:
                continue
            dev.set_nonblocking(1)
            self.listen[iface] = dev
            self.listen_t[iface] = time.monotonic()
        return sorted(self.listen, key=lambda i: -1 if i is None else i)

    def read_passive(self):
        """(interface, rapport) au premier rapport arrive tout seul sur un emplacement ecoute, sinon (None, None)."""
        for iface, dev in list(self.listen.items()):
            try:
                data = dev.read(MAX_INPUT_REPORT)
            except OSError:
                self._close_dev(self.listen.pop(iface))
                continue
            if data:
                return iface, bytes(data)
        return None, None

    def _status_on(self, dev):
        """UNE demande d'etat sur dev : ("ok", secondes) | ("refusee", texte) | ("muette", texte)."""
        t0 = time.monotonic()
        self.writes += 1
        self.confirm_writes += 1
        try:
            ok = dev.write(bytes([0x15, 0x00])) >= 0
        except OSError:
            ok = False
        how = "ecriture"
        if not ok and hasattr(dev, "send_output_report"):      # autre methode Windows (HidD_SetOutputReport), si hidapi l'a
            self.writes += 1
            self.confirm_writes += 1
            try:
                ok = dev.send_output_report(bytes([0x15, 0x00])) >= 0
                how = "rapport de sortie (2e methode)"
            except (OSError, AttributeError, ValueError):
                ok = False
        if not ok:
            return "refusee", "ecriture refusee (%.2f s)" % (time.monotonic() - t0)
        while time.monotonic() - t0 < ANSWER_WAIT:
            try:
                data = dev.read(MAX_INPUT_REPORT)
            except OSError:
                return "muette", "lecture impossible apres la demande"
            if data:
                return "ok", time.monotonic() - t0
            time.sleep(0.005)
        return "muette", "demande envoyee (%s), pas de reponse en %.0f s" % (how, ANSWER_WAIT)

    def confirm(self, iface):
        """Signe recu sur iface : connexion d'ecoute fermee, connexion NEUVE, UNE demande d'etat.
        (secondes, detail) si elle repond ; (None, detail) sinon (l'ecoute de cet emplacement est rouverte)."""
        old = self.listen.pop(iface, None)
        age = time.monotonic() - self.listen_t.pop(iface, time.monotonic())
        if old is not None:
            self._close_dev(old)
        info = next((i for i in self._candidates(None) if i.get("interface_number") == iface), None)
        if info is None:
            return None, "emplacement disparu de Windows"
        dev = self.hid.device()
        try:
            dev.open_path(info["path"])
        except OSError as e:
            return None, "connexion neuve impossible (%s)" % e
        dev.set_nonblocking(1)
        kind, v = self._status_on(dev)
        if kind == "ok":
            self.close_listen()
            self.dev = dev
            self.interface = iface if self.interface is not None else None
            self._said.clear()
            return v, "connexion neuve (l'ecoute avait %.0f s)" % age
        # echec : cette connexion neuve devient la connexion d'ecoute (lecture seule a nouveau)
        self.listen[iface] = dev
        self.listen_t[iface] = time.monotonic()
        return None, "%s, connexion neuve (l'ecoute avait %.0f s)" % (v, age)

    def close_listen(self):
        for dev in self.listen.values():
            self._close_dev(dev)
        self.listen = {}
        self.listen_t = {}

    @staticmethod
    def _close_dev(dev):
        try:
            dev.close()
        except Exception:
            pass

    def _note(self, iface, text):
        if self._said.get(iface) != text:
            self._said[iface] = text
            print("%s ouverture interface HID %s : %s" % (time.strftime("%H:%M:%S"), iface, text))

    def open(self):
        # Un adaptateur Mayflash / Dolphin Bar (mode 4) expose une interface HID par emplacement : on garde celle
        # ou une Wiimote REPOND a une demande d'etat (26/11/2026 : une interface vide de la Dolphin Bar peut encore
        # accepter les ecritures ; le seul test d'ecriture faisait croire la Wiimote revenue).
        infos = [i for i in self.hid.enumerate(VENDOR_NINTENDO, 0)
                 if i.get("product_id") in PRODUCTS and i.get("product_string") != PRO_CONTROLLER_NAME]
        if self.interface is not None:
            infos = [i for i in infos if i.get("interface_number") == self.interface]
        infos.sort(key=lambda i: (i.get("interface_number") if i.get("interface_number") is not None else -1))
        if not infos:
            self._note(self.interface, "aucun peripherique Wiimote vu par Windows (Dolphin Bar debranchee ?)")
        for info in infos:
            iface = info.get("interface_number")
            where = "chemin %s" % short_path(info.get("path", b""))
            dev = self.hid.device()
            try:
                dev.open_path(info["path"])
            except OSError as e:
                self._note(iface, "ouverture impossible (%s) - %s" % (e, where))
                continue
            dev.set_nonblocking(1)
            self.writes += 2
            try:
                ok = dev.write(bytes([0x10, 0x00])) >= 0     # vibration coupee : sans effet, sert de test
            except OSError:
                ok = False
            if not ok:
                dev.close()
                self._note(iface, "ecriture refusee (pas de Wiimote a cet emplacement) - %s" % where)
                continue
            answer = ask_status(dev)
            if answer is None:
                dev.close()
                self._note(iface, "ecriture acceptee mais AUCUNE reponse en %.0f s (emplacement vide ?) - %s" % (ANSWER_WAIT, where))
                continue
            self.dev = dev
            self._said.clear()
            print("%s ouverture interface HID %s : la Wiimote repond (%.2f s) - %s" % (time.strftime("%H:%M:%S"), iface, answer, where))
            print("Wiimote sur l'interface HID %s" % iface)
            return True
        return False

    def read(self):
        data = self.dev.read(MAX_INPUT_REPORT)
        return bytes(data) if data else None

    def write(self, payload):
        self.writes += 1
        return self.dev.write(payload) >= 0

    def goodbye(self):
        """Arret propre (14/12) : la Wiimote OUVERTE est remise au repos avant de fermer : mode 0x30 non continu, IR
        coupee, voyants eteints. Rien n'est ecrit pendant une ecoute passive (pas de Wiimote ouverte). -> nombre d'ordres passes."""
        n = 0
        if self.dev is None:
            return n
        for rep in GOODBYE:
            try:
                if self.dev.write(rep) >= 0:
                    n += 1
            except (OSError, ValueError):
                pass
        return n

    def close(self):
        try:
            if self.dev:
                self.dev.close()
        finally:
            self.dev = None
            self.close_listen()


# Wiimote eteinte derriere une Dolphin Bar : le peripherique USB reste la, la lecture rend juste "rien". Sans
# precaution, le pont continue d'envoyer ses signes de vie et Cemu croit la Wiimote toujours reglee (mode de
# rapport, IR, MotionPlus actif) alors qu'elle repart de zero en se rallumant -> pointeur et boutons faux.
# Regle : une Wiimote reglee par Cemu envoie en continu (~100/s). Si elle se tait SILENCE s apres avoir envoye en
# continu, le pont se tait aussi vers Cemu (Cemu la lache au bout de 3 s) ; a son retour il attend que HOLD s soient
# passees depuis le silence, puis reprend : Cemu la voit comme une nouvelle Wiimote et refait tout le reglage.
# 26/11/2026 (23 h) : chez un ami, la Wiimote a quitte la Dolphin Bar ; le pont gardait sa connexion HID morte
# (ecritures ratees « ECHEC : Wiimote absente ? » pendant 17 min, jamais comptees) et ne la cherchait plus jamais.
# Maintenant : plus rien recu depuis SILENCE s (ni rapport, ni reponse a la demande d'etat envoyee chaque seconde)
# ou FAIL_MAX ecritures ratees de suite -> « Wiimote perdue » : connexion HID fermee, nouvelle recherche chaque
# seconde (chemin HID peut-etre nouveau), et AUCUN signe de vie vers Cemu tant qu'elle ne repond pas.
# Seuil releve de 1,5 s a 3,5 s (26/11/2026) : un trou de lecture court (Wiimote secouee, pause pendant que Cemu
# active le MotionPlus...) faisait lacher la Wiimote par Cemu, qui refaisait tout le reglage (message « MotionPlus
# pas connecte » dans le jeu), parfois en boucle. Pendant un trou plus court que SILENCE, les signes de vie continuent :
# Cemu garde la Wiimote telle qu'elle est. Si elle revient REMISE A ZERO (rallumee : rapports 0x30 alors que Cemu
# l'avait mise dans un autre mode), on fait comme pour une Wiimote muette (Cemu la regle de nouveau).
SILENCE = 3.5
HOLD = 4.0
GAP_LOG = 0.3            # trou de lecture journalise (avec l'heure) a partir de 0,3 s
RESET_GAP = 0.8          # apres un trou d'au moins 0,8 s, un rapport 0x30 inattendu = Wiimote remise a zero
STREAM_MIN = 30          # rapports par seconde pour dire "Cemu l'a reglee en continu"
PROBE_EVERY = 1.0        # Wiimote silencieuse : demande d'etat (0x15) chaque seconde (une Wiimote presente repond)
PROBE_AFTER = 1.0        # ... a partir de 1 s sans rien recevoir
RETRY_FAST, RETRY_FAST_FOR, RETRY_SLOW = 1.0, 20.0, 5.0   # recherche de la Wiimote absente : 1 s pendant 20 s, puis 5 s
# 27/11/2026 : chez un ami, apres retrait des piles, chaque ecriture refusee par la barre bloquait le pont ~1 s (hidapi
# attend la fin de l'envoi) ; pendant ce temps il ne verifiait rien, puis des paquets de ~200 vieux rapports 0x37
# arrivaient et remettaient la presence a zero : jamais « perdue », rapports envoyes a Cemu. Maintenant la presence
# repose sur les ECRITURES : 2 ecritures refusees en 10 s = perdue, meme si des donnees arrivent (une lecture ne
# remet plus les echecs a zero, seule une ecriture reussie le fait).
WRITE_FAILS = 2          # ecritures refusees ...
WRITE_FAILS_FOR = 10.0   # ... en 10 s : Wiimote perdue
SIGNS = (0x20, 0x30)     # ecoute passive : seuls signes de retour valables (etat, bouton en mode de base)
GOODBYE = (bytes([0x12, 0x00, 0x30]), bytes([0x13, 0x00]), bytes([0x1A, 0x00]), bytes([0x11, 0x00]))   # arret propre
STOP_CHECK = 0.1          # --stop-file : regarde toutes les 0,1 s si le lanceur demande l'arret


class StopAsked(Exception):
    """Le lanceur a demande l'arret (fichier --stop-file cree)."""
CONFIRM_PAUSE = 2.0      # verification ratee sur une interface : pas de nouvelle verification avant 2 s
# 27/11/2026 : chez un ami la reprise prenait 20 a 75 s : la verification passait par la connexion d'ecoute, ouverte quand
# l'emplacement etait vide ; les lectures y arrivent, mais les ecritures y sont sans doute refusees. Chaque verification
# se fait donc sur une connexion NEUVE (comme Dolphin, qui rouvre le peripherique), et le journal distingue
# « ecriture refusee » et « pas de reponse ». Toujours aucune ecriture sans un vrai signe (bouton appuye).
QUIET_PROBES = 2         # Wiimote silencieuse : au plus 2 demandes d'etat, puis plus aucune ecriture (perdue)
ACTIVE_TRIES = 3         # au demarrage du pont : 3 essais d'ouverture (avec ecritures), ensuite ecoute passive
HELD_EVERY = 2.0         # relecture de la liste des emplacements tenus par les autres ponts (fichier du lanceur)
FAIL_MAX = 5             # ecritures HID ratees de suite -> Wiimote perdue (Dolphin Bar sans Wiimote : l'ecriture echoue)

# Beta (lanceur ami, option --led-file) : la vraie Wiimote allume le voyant de SA place, comme une Wii U.
# Cemu allume le voyant du numero de manette (GamePad = manette 1) : Wiimote 1 = manette 2 -> voyant 2, ... manette 5 ->
# voyants 1+2 (WiimoteControllerProvider::set_led). On decale d'un cran, seulement dans l'ordre 0x11 (voyants) que Cemu
# envoie deja : aucune ecriture en plus. Bits 4..7 = voyants ; bits 0..3 (dont la vibration, bit 0) jamais touches.
# Toute autre valeur de voyants passe telle quelle.
LED_SHIFT = {0x20: 0x10, 0x40: 0x20, 0x80: 0x40, 0x30: 0x80}


def shift_leds(payload):
    """Ordre Cemu -> meme ordre, voyants decales d'un cran (0x11 seulement). Les autres ordres sont rendus tels quels."""
    if len(payload) >= 2 and payload[0] == 0x11:
        leds = payload[1] & 0xF0
        if leds in LED_SHIFT:
            return payload[:1] + bytes([LED_SHIFT[leds] | (payload[1] & 0x0F)]) + payload[2:]
    return payload


class LedPlaceFile:
    """Fichier ecrit par le lanceur ami : "1" = beta cochee (decalage), sinon rien. Relu seulement quand un ordre
    voyants arrive (rare). Sans --led-file (ancien lanceur) : jamais de decalage."""
    def __init__(self, path):
        self.path = path

    def on(self):
        if not self.path:
            return False
        try:
            with open(self.path, encoding="utf-8") as f:
                return f.read(8).strip() == "1"
        except OSError:
            return False


class SlotFile:
    """21/12 : --slot-file ecrit par le lanceur ami quand l'hote deplace la Wiimote : le pont change de numero SANS
    fermer la Wiimote. Pour Cemu c'est comme un pont relance (la place suivie garde son ancien pont 3 s, puis le
    nouveau la prend : jamais deux ponts sur une place). Fichier absent, illisible ou hors 0..3 : rien ne change."""
    def __init__(self, path):
        self.path = path

    def read(self):
        if not self.path:
            return None
        try:
            with open(self.path, encoding="utf-8") as f:
                n = int(f.read(8).strip())
        except (OSError, ValueError):
            return None
        return n if 0 <= n <= 3 else None


OUT_NAMES = {0x10: "vibration", 0x11: "voyants", 0x12: "mode de rapport", 0x13: "IR (horloge)", 0x14: "haut-parleur",
             0x15: "demande d'etat", 0x16: "ecriture memoire", 0x17: "lecture memoire", 0x18: "son", 0x19: "son (muet)",
             0x1A: "IR (camera)"}


def describe_out(p):
    """Ordre Cemu -> Wiimote en clair (journal). None pour la vibration seule (trop frequente)."""
    if not p:
        return None
    rid = p[0]
    if rid == 0x10:
        return None
    name = OUT_NAMES.get(rid, "rapport 0x%02X" % rid)
    if rid == 0x12 and len(p) >= 3:
        return "%s 0x%02X%s" % (name, p[2], " continu" if p[1] & 0x04 else "")
    if rid == 0x16 and len(p) >= 6:
        addr = (p[2] << 16) | (p[3] << 8) | p[4]
        size = p[5]
        return "%s %s 0x%06X <- %s" % (name, "registre" if p[1] & 0x04 else "eeprom", addr, p[6:6 + size].hex())
    if rid == 0x17 and len(p) >= 7:
        addr = (p[2] << 16) | (p[3] << 8) | p[4]
        return "%s 0x%06X (%d octets)" % (name, addr, (p[5] << 8) | p[6])
    if rid in (0x13, 0x1A, 0x11) and len(p) >= 2:
        return "%s 0x%02X" % (name, p[1])
    return name


def describe_in(r):
    """Reponses notables Wiimote -> Cemu (journal) : etat, lecture memoire, accuse de reception. None sinon."""
    if not r:
        return None
    rid = r[0]
    if rid == 0x20 and len(r) >= 7:
        return "etat : extension %s, batterie %d%%" % ("branchee" if r[3] & 0x02 else "absente", r[6] * 100 // 255)
    if rid == 0x21 and len(r) >= 6:
        err = r[3] & 0x0F
        return "lecture memoire 0x....%02X%02X : %s %s" % (r[4], r[5], "erreur %d" % err if err else "ok", r[6:22].hex())
    if rid == 0x22 and len(r) >= 5:
        return "accuse %s : %s" % (OUT_NAMES.get(r[3], "0x%02X" % r[3]), "ok" if r[4] == 0 else "erreur %d" % r[4])
    return None


def read_held(path):
    """Interfaces tenues par les autres ponts verts (fichier ecrit par le lanceur) ; [] si absent."""
    if not path:
        return []
    try:
        import json
        with open(path, encoding="utf-8") as f:
            return [int(i) for i in json.load(f) if isinstance(i, int)]
    except (OSError, ValueError, TypeError):
        return []


def run(args, device):
    host, port = args.host.rsplit(":", 1)
    target = (host, int(port))
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setblocking(False)
    led_place = LedPlaceFile(getattr(args, "led_file", None))   # beta : voyant de la place (lanceur ami)
    out_seq = random.randrange(0, 0x10000)   # depart aleatoire : un redemarrage rapide n'est pas pris pour un doublon
    last_cmd_seq = None                      # derniere sequence d'ordre Cemu -> Wiimote acceptee
    last_cmd_time = 0.0
    last_keepalive = 0.0
    connected = False
    last_retry = 0.0
    not_found_said = 0.0
    lost_t = time.monotonic()    # absente depuis (essais chaque seconde pendant 20 s, puis toutes les 5 s)
    passive_ok = hasattr(device, "open_passive")    # vraie Wiimote (hidapi) : ecoute passive pendant une perte
    tries = 0                    # essais d'ouverture actifs depuis le demarrage
    lost_once = False            # deja perdue une fois : plus jamais d'ouverture active, seulement l'ecoute
    listening = []               # interfaces ecoutees en passif
    last_held = 0.0
    lost_writes0 = 0             # compteur d'ecritures au moment de la perte
    lost_checks0 = 0             # compteur des ecritures de verification au moment de la perte
    quiet_probes = 0             # demandes d'etat envoyees depuis le dernier rapport recu
    fail_times = []              # moments des ecritures refusees (remis a zero par une ecriture reussie seulement)
    ignored = {}                 # ecoute passive : rapports ignores par type (pas des signes de retour)
    ignored_t = time.monotonic()
    confirm_block = {}           # interface -> pas de verification avant ce moment
    rx_types = {}                # types des rapports recus depuis le dernier bilan
    sent = recv = 0
    last_stat = time.monotonic()
    last_ir = 0.0
    ir_dots = None
    ir_hist = {}
    # Presence : la Wiimote est "la" seulement si elle a envoye quelque chose depuis moins de SILENCE s (rapport, ou
    # reponse a notre demande d'etat). Sinon : AUCUN signe de vie vers Cemu (il ne doit pas la croire presente).
    last_input = None            # dernier rapport lu (None : rien depuis l'ouverture)
    last_data = None             # dernier rapport de donnees 0x30..0x3f
    fails = 0                    # ecritures HID ratees de suite (Dolphin Bar sans Wiimote : l'ecriture echoue)
    rate_t, rate_n = time.monotonic(), 0
    streaming = False            # Cemu l'a reglee (rapports en continu)
    silent_since = None          # le pont se tait vers Cemu depuis ce moment (perdue / remise a zero)
    stream_id = None             # type des rapports envoyes en continu (0x30..0x3f, regle par Cemu)
    max_gap = 0.0                # plus grand trou de lecture depuis le dernier bilan
    last_probe = 0.0
    probes = 0                   # reponses 0x20 attendues a NOS demandes d'etat (pas pour Cemu)
    cemu_status_until = 0.0      # reponse 0x20 attendue a une demande d'etat de Cemu (pour lui)
    log_t, log_n = time.monotonic(), 0
    opened_t = None              # moment de la derniere ouverture (bilan 3 s apres)
    rx_open = tx_open = 0        # rapports recus de la Wiimote / envoyes a Cemu depuis l'ouverture

    def stamp():
        return time.strftime("%H:%M:%S")

    def log(text):
        nonlocal log_t, log_n
        if not args.verbose:
            return
        now_ = time.monotonic()
        if now_ - log_t > 1.0:
            log_t, log_n = now_, 0
        log_n += 1
        if log_n <= 15:              # au plus 15 lignes par seconde (le reglage de Cemu en envoie une dizaine)
            print(text)

    def send(kind, payload=b""):
        nonlocal out_seq
        pkt = b"WM" + bytes([args.slot, kind]) + struct.pack("<H", out_seq) + payload
        out_seq = (out_seq + 1) & 0xFFFF
        try:
            sock.sendto(pkt, target)
        except OSError:
            pass

    def hid_write(payload):
        """Ecriture vers la Wiimote ; echecs dates (presence = ecritures acceptees)."""
        nonlocal fails, fail_times
        t = time.monotonic()
        try:
            ok = device.write(payload)
        except OSError:
            ok = False
        took = time.monotonic() - t
        if ok is False:
            fails += 1
            fail_times = [x for x in fail_times if t - x < WRITE_FAILS_FOR] + [t]
            print("%s ecriture refusee (%s) : bloquee %.2f s" % (stamp(), OUT_NAMES.get(payload[0], "0x%02x" % payload[0])
                                                               if payload else "?", took))
        else:
            fails = 0
            fail_times = []
        return ok

    def drain_cemu():
        while True:
            try:
                sock.recvfrom(2048)
            except (BlockingIOError, OSError):
                return

    print("Bridge -> %s (slot %d). Ctrl+C pour arreter." % (args.host, args.slot))
    stop_file = getattr(args, "stop_file", None)
    stop_t = 0.0
    slot_file = SlotFile(getattr(args, "slot_file", None))
    slot_t = 0.0
    while True:
        now = time.monotonic()
        if stop_file and now - stop_t >= STOP_CHECK:
            stop_t = now
            if os.path.exists(stop_file):
                raise StopAsked()
        if slot_file.path and now - slot_t >= STOP_CHECK:        # meme rythme que --stop-file
            slot_t = now
            new_slot = slot_file.read()
            if new_slot is not None and new_slot != args.slot:
                print("%s numero de pont change : %d -> %d (deplace par l'hote ; la Wiimote reste ouverte)" % (
                    stamp(), args.slot, new_slot))
                args.slot = new_slot
                last_cmd_seq = None              # ordres de Cemu pour ce numero : nouvelle numerotation
        if not connected:
            if passive_ok and (lost_once or tries >= ACTIVE_TRIES):
                # ECOUTE PASSIVE : aucune ecriture vers la barre ; on attend qu'un rapport arrive tout seul (bouton
                # appuye, Wiimote reconnectee), puis UNE demande d'etat pour verifier, et seulement alors on reprend
                if now - last_held >= HELD_EVERY:
                    last_held = now
                    now_listen = device.open_passive(read_held(args.held_file))
                    if now_listen != listening:
                        listening = now_listen
                        print("%s ecoute passive (aucune ecriture) : interface(s) HID %s" % (
                            stamp(), ", ".join("?" if i is None else str(i) for i in listening) or "aucune (barre debranchee ?)"))
                try:
                    iface, rep = device.read_passive()
                except OSError:
                    iface, rep = None, None
                if rep and (rep[0] not in SIGNS or now < confirm_block.get(iface, 0.0)):
                    k = "0x%02x" % rep[0] if rep[0] not in SIGNS else "0x%02x (pendant la pause)" % rep[0]
                    ignored[k] = ignored.get(k, 0) + 1
                    rep = None
                if ignored and now - ignored_t >= 10.0:
                    print("%s ecoute : rapports ignores (pas un signe de retour) : %s" % (
                        stamp(), ", ".join("%s x%d" % kv for kv in sorted(ignored.items()))))
                    ignored, ignored_t = {}, now
                if rep:
                    print("%s signe recu sur l'interface HID %s (rapport 0x%02x) : verification par une demande d'etat"
                          % (stamp(), iface, rep[0]))
                    old = device.interface
                    answer, detail = device.confirm(iface)
                    if answer is None:
                        confirm_block[iface] = time.monotonic() + CONFIRM_PAUSE
                        print("%s interface HID %s : %s ; je continue d'ecouter" % (stamp(), iface, detail))
                    else:
                        if old is not None and iface != old:
                            print("%s Wiimote retrouvee sur l'interface HID %s (avant : %s)" % (stamp(), iface, old))
                        total = device.writes - lost_writes0
                        checks = device.confirm_writes - lost_checks0
                        print("%s ouverture interface HID %s : la Wiimote repond (%.2f s, %s) ; ecritures vers la barre "
                              "pendant la perte : %d hors verifications, %d pour les verifications apres un bouton "
                              "appuye (%.0f s apres la perte)" % (stamp(), iface, answer, detail, total - checks, checks,
                                                                   now - lost_t))
                        listening = []
                        connected = True
                        fail_times = []
                        confirm_block = {}
                        lost_t = now
                        probes = quiet_probes = 0
                        last_input = now
                        last_data = None
                        opened_t, rx_open, tx_open = now, 0, 0
                        fails = 0
                        streaming = False
                        stream_id = None
                        last_probe = 0.0
                        drain_cemu()
                        print("Wiimote trouvee et ouverte (elle repond).")
                        continue
                time.sleep(0.01)
                continue
            # Wiimote absente depuis longtemps : moins d'ecritures vers une Dolphin Bar vide (essai toutes les 5 s)
            if now - last_retry > (RETRY_FAST if now - lost_t < RETRY_FAST_FOR else RETRY_SLOW):
                last_retry = now
                tries += 1
                if device.open():
                    connected = True
                    lost_t = now
                    probes = 0
                    last_input = now                 # elle vient de repondre (verifie a l'ouverture)
                    last_data = None
                    opened_t, rx_open, tx_open = now, 0, 0
                    fails = 0
                    streaming = False
                    stream_id = None
                    last_probe = 0.0
                    quiet_probes = 0
                    drain_cemu()                     # vieux ordres de Cemu : pas pour cette Wiimote
                    print("Wiimote trouvee et ouverte (elle repond).")
                elif now - not_found_said >= 10.0:
                    not_found_said = now
                    print("Aucune Wiimote detectee (appairee dans Windows ? WiimoteHook ferme ?)")
            time.sleep(0.05)
            continue

        # Wiimote -> Cemu
        lost_why = None
        try:
            for _ in range(32):
                report = device.read()
                if not report:
                    break
                gap = now - last_input if last_input is not None else 0.0
                rx_types[report[0]] = rx_types.get(report[0], 0) + 1
                if gap >= GAP_LOG and streaming and silent_since is None:   # au repos, une Wiimote ne dit rien : normal
                    max_gap = max(max_gap, gap)
                    print("%s trou de lecture de %.2f s (Wiimote -> pont), puis rapport 0x%02x" % (stamp(), gap, report[0]))
                if streaming and silent_since is None and gap > SILENCE:
                    lost_why = "trou de lecture de %.1f s pendant le flux continu" % gap
                    break                        # ce paquet n'est PAS transmis a Cemu
                if (streaming and silent_since is None and gap >= RESET_GAP and report[0] == 0x30
                        and stream_id not in (None, 0x30)):
                    silent_since = now                  # remise a zero : on se tait, Cemu la lache puis la regle de nouveau
                    streaming = False
                    print("%s Wiimote revenue remise a zero apres %.1f s : je le dis a Cemu (il la reglera de "
                          "nouveau)." % (stamp(), gap))
                last_input = now
                quiet_probes = 0
                rx_open += 1
                if 0x30 <= report[0] <= 0x3F:
                    last_data = now
                    if silent_since is None:
                        stream_id = report[0]
                rate_n += 1
                ours = report[0] == 0x20 and probes > 0 and now >= cemu_status_until
                if ours:
                    probes -= 1
                if silent_since is not None:
                    if now - silent_since < HOLD:
                        continue             # Cemu ne l'a peut-etre pas encore lachee : on attend, sans rien envoyer
                    silent_since = None
                    streaming = False
                    stream_id = None
                    print("%s Wiimote de retour : Cemu va la regler de nouveau (mode, IR, MotionPlus)." % stamp())
                if ours:
                    continue                 # reponse a notre demande d'etat : pas pour Cemu
                d = describe_in(report)
                if d:
                    log("  <- Wiimote : " + d)
                send(KIND_INPUT, report)
                sent += 1
                tx_open += 1
                if args.ir:
                    d = decode_ir(report)
                    if d is not None:
                        ir_dots = d
                        ir_hist[len(d)] = ir_hist.get(len(d), 0) + 1
        except OSError:
            print("%s Wiimote deconnectee." % stamp())
            device.close()
            connected = False
            silent_since = now
            lost_t = now
            lost_once = True
            listening = []
            last_held = 0.0
            lost_writes0 = getattr(device, "writes", 0)
            lost_checks0 = getattr(device, "confirm_writes", 0)
            continue

        if opened_t is not None and now - opened_t >= 3.0:
            print("%s 3 s apres l'ouverture : %d rapport(s) recu(s) de la Wiimote, %d envoye(s) a Cemu%s" % (
                stamp(), rx_open, tx_open, "" if silent_since is None else " (attente : Cemu doit d'abord la lacher)"))
            opened_t = None

        if now - rate_t >= 1.0:
            if rate_n >= STREAM_MIN and silent_since is None:
                streaming = True
            rate_t, rate_n = now, 0

        # Wiimote silencieuse depuis plus de PROBE_AFTER s : demande d'etat chaque seconde (une Wiimote presente
        # repond tout de suite, meme si elle n'envoie rien d'autre)
        quiet_for = now - last_input if last_input is not None else now - last_retry
        if (lost_why is None and (last_input is None or quiet_for > PROBE_AFTER) and now - last_probe >= PROBE_EVERY
                and quiet_probes < QUIET_PROBES):
            quiet_probes += 1
            if now - last_probe > 2.5:
                probes = 0                           # demandes trop anciennes : plus de reponse attendue
            last_probe = now
            if hid_write(bytes([0x15, 0x00])) is not False:
                probes = min(probes + 1, 4)

        # perdue : plus rien depuis SILENCE s (ni rapport ni reponse), ou plusieurs ecritures HID ratees de suite ->
        # connexion HID fermee, la Wiimote est cherchee de nouveau (chemin HID peut-etre different), reglage complet
        recent_fails = [x for x in fail_times if now - x < WRITE_FAILS_FOR]
        if lost_why or len(recent_fails) >= WRITE_FAILS or fails >= FAIL_MAX or quiet_for > SILENCE:
            why = lost_why or (("%d ecritures refusees en %.0f s" % (len(recent_fails), WRITE_FAILS_FOR))
                               if len(recent_fails) >= WRITE_FAILS else
                               ("%d ecritures ratees de suite" % fails) if fails >= FAIL_MAX else
                               ("aucune reponse depuis %.1f s" % quiet_for))
            fail_times = []
            print("%s Wiimote perdue (%s) : %s ; elle sera reglee de nouveau a son retour "
                  "(appuie sur un bouton pour la reveiller)." % (stamp(), why, "j'ecoute sans rien envoyer" if passive_ok
                                                                   else "je la cherche de nouveau"))
            device.close()
            connected = False
            streaming = False
            silent_since = now if silent_since is None else silent_since
            lost_t = now
            lost_once = True
            listening = []
            last_held = 0.0
            lost_writes0 = getattr(device, "writes", 0)
            lost_checks0 = getattr(device, "confirm_writes", 0)
            continue

        # reglee en continu, puis plus aucun rapport de donnees alors qu'elle repond : remise a zero (rallumee)
        if streaming and silent_since is None and last_data is not None and now - last_data > SILENCE:
            silent_since = now
            streaming = False
            print("%s Wiimote revenue remise a zero (elle repond mais n'envoie plus rien) : je le dis a Cemu (il la "
                  "reglera de nouveau)." % stamp())

        present = last_input is not None and quiet_for <= SILENCE
        if present and silent_since is None and now - last_keepalive > 1.0:
            last_keepalive = now
            send(KIND_KEEPALIVE)

        # Cemu -> Wiimote
        ready, _, _ = select.select([sock], [], [], 0.001)
        handled = 0
        while ready and handled < 16:          # au plus 16 ordres par tour : la presence est verifiee entre deux
            handled += 1
            try:
                data, _addr = sock.recvfrom(2048)
            except (BlockingIOError, OSError):
                break
            if len(data) >= 6 and data[:2] == b"WM" and data[2] == args.slot and data[3] == KIND_OUTPUT:
                seq = struct.unpack_from("<H", data, 4)[0]
                # Cemu envoie chaque ordre deux fois (avec le meme numero) : on ignore le doublon.
                # Apres 2 s sans ordre, on repart de zero : Cemu a pu etre relance (numeros remis a 0).
                if last_cmd_seq is None or now - last_cmd_time > 2.0 or seq_newer(seq, last_cmd_seq):
                    last_cmd_seq = seq
                    last_cmd_time = now
                    payload = data[6:]
                    if payload[:1] == b"\x15":
                        cemu_status_until = now + 0.5
                    if payload[:1] == b"\x11" and led_place.on():
                        payload = shift_leds(payload)      # beta : voyant de la place (meme ordre, rien en plus)
                    d = describe_out(payload)
                    ok = hid_write(payload)
                    recv += 1
                    if d:
                        log("  -> Wiimote : %s%s" % (d, "" if ok is not False else "  (ECHEC : Wiimote absente ?)"))
                    if ok is False and len([x for x in fail_times if time.monotonic() - x < WRITE_FAILS_FOR]) >= WRITE_FAILS:
                        break                  # ecritures refusees : on arrete, la perte est declaree au tour suivant
            ready, _, _ = select.select([sock], [], [], 0)

        if args.ir and now - last_ir > 0.5:
            last_ir = now
            if ir_dots is None:
                print("IR: aucun rapport avec camera IR recu (Cemu n'a pas active l'IR ?)")
            else:
                total = sum(ir_hist.values()) or 1
                hist = " ".join("%d pts: %d%%" % (k, 100 * v // total) for k, v in sorted(ir_hist.items(), reverse=True))
                print("IR points: %-40s | derniere demi-seconde -> %s" % (
                    ", ".join("(%d,%d)" % p for p in ir_dots) or "AUCUN", hist))
                ir_hist = {}

        if args.verbose and now - last_stat > 1.0:
            last_stat = now
            print("rapports envoyes: %d  ordres recus: %d  plus grand trou de lecture: %.2f s  types recus: %s" % (
                sent, recv, max_gap, " ".join("0x%02x:%d" % kv for kv in sorted(rx_types.items())) or "-"))
            max_gap = 0.0
            rx_types = {}


def main():
    ap = argparse.ArgumentParser(description="Envoie une Wiimote reelle vers un Cemu distant (NetWiimote)")
    ap.add_argument("--host", required=True, help="adresse du Cemu modifie, ip:port (ex: 192.168.1.20:26790)")
    ap.add_argument("--slot", type=int, default=0, choices=range(4), help="numero de slot 0..3 (un par joueur)")
    ap.add_argument("--interface", type=int, default=None,
                    help="(adaptateur Mayflash) numero d'interface HID a utiliser (0..3) ; par defaut : la premiere ou une Wiimote repond")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--held-file", default=None,
                    help="(lanceur) fichier JSON des interfaces tenues par les autres ponts : jamais ecoutees pendant une perte")
    ap.add_argument("--led-file", default=None,
                    help="(lanceur, beta) fichier : \"1\" = la Wiimote allume le voyant de sa place (Wiimote 1 -> voyant 1)")
    ap.add_argument("--ir", action="store_true", help="(diagnostic) affiche les points infrarouges vus par la Wiimote")
    ap.add_argument("--stop-file", default=None,
                    help="(lanceur) fichier : des qu'il existe, arret propre (Wiimote remise en mode 0x30, IR coupee, voyants eteints)")
    ap.add_argument("--slot-file", default=None,
                    help="(lanceur) fichier : numero de pont 0..3 ; s'il change, le pont change de numero sans fermer la Wiimote")
    ap.add_argument("--simulate", action="store_true", help="(test) simule une Wiimote sans materiel")
    args = ap.parse_args()
    if args.simulate:
        from wiimote_sim import SimWiimote
        device = SimWiimote()
    else:
        try:
            device = RealHid(args.interface)
        except ImportError:
            print("Le module 'hid' manque. Installe-le avec :  pip install hidapi")
            sys.exit(1)
    try:
        import signal
        if hasattr(signal, "SIGBREAK"):                      # Ctrl+Pause / fermeture de console : comme Ctrl+C
            signal.signal(signal.SIGBREAK, signal.default_int_handler)
    except (ImportError, ValueError, OSError):
        pass
    try:
        run(args, device)
    except (KeyboardInterrupt, StopAsked):
        pass
    finally:
        # arret propre (Ctrl+C, Ctrl+Pause, fichier d'arret du lanceur) : Wiimote remise au repos. Un arret force
        # (taskkill /F) ne passe jamais ici : find_wiimotes.py remet alors la Wiimote au repos a la recherche suivante.
        bye = getattr(device, "goodbye", None)
        n = 0
        try:
            n = bye() if bye else 0
            device.close()
        except Exception:
            pass
        print("%s arret propre : %s" % (time.strftime("%H:%M:%S"), "Wiimote remise au repos (mode 0x30, IR coupee, "
              "voyants eteints)" if n else "aucune Wiimote ouverte, rien envoye"), flush=True)


if __name__ == "__main__":
    main()
