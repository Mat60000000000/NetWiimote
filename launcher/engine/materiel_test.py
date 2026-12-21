"""« Mon materiel » (beta, etape 7) : le test « Tester ma connexion et mon PC » (et celui du guide) n'affiche que les
lignes du materiel coche. Fonction pure : ne mesure rien, n'envoie rien, ne change pas le rapport a copier (complet).

Lignes filtrees (titre exact -> groupe) ; TOUTES les autres lignes sont toujours affichees :
  Ami  : « Wiimote » (recherche des Wiimotes), « Module hidapi »         -> groupe Wiimote
         « sc2dsu », « Steam Controller », « Steam » (ouvert / ferme)  -> groupe Steam Controller 2
  Hote : « Dolphin Bar ou Wiimote (sur ce PC) »                        -> groupe Wiimote
         « sc2dsu (Steam Controller) »                                 -> groupe Steam Controller 2
  Jamais filtrees : « Wiimote (UDP 26790) » (un pont tourne vraiment), « Python », « Python (Wiimotes de ce PC) »,
  reseau, pare-feu, Cemu, GPU, ecrans, WebView2, ffmpeg, MediaMTX, version, debit...
Groupe Wiimote = Wiimote, Wiimote Plus, MotionPlus, Nunchuk, barre IR, Dolphin Bar (chacun suppose une Wiimote).
Groupe Steam Controller 2 = Steam Controller 2, ou la case « Utiliser ma Steam Controller » de l'ami cochee.
Une ligne filtree reste affichee si : son groupe est coche, OU la derniere detection a vu ce materiel sur ce PC (meme
decoche a la main), OU elle est en erreur (rouge). Jamais remplie (pas de fichier, aucune reponse) ou beta decochee :
toutes les lignes, sans texte en plus (comme avant)."""

WIIMOTE = ("wii", "wiiplus", "motionplus", "nunchuk", "ir", "dolphin")
STEAM = ("steam2",)
XBOX = ("xbox",)                 # 21/12 : ligne « Manette Xbox » du test de l'ami
GROUPS = {"Wiimote": WIIMOTE, "Module hidapi": WIIMOTE, "Dolphin Bar ou Wiimote (sur ce PC)": WIIMOTE,
          "sc2dsu": STEAM, "Steam Controller": STEAM, "Steam": STEAM, "sc2dsu (Steam Controller)": STEAM,
          "Manette Xbox": XBOX}
NAMES = {"wii": "Wiimote", "wiiplus": "Wiimote Plus", "switchpro": "Switch Pro Controller", "ds4": "DualShock 4",
         "dualsense": "DualSense", "switch2": "Switch 2 Pro Controller", "deck": "Steam Deck",
         "steam2": "Steam Controller 2", "xbox": "Manette Xbox", "nunchuk": "Nunchuk", "motionplus": "MotionPlus", "ir": "barre de capteur IR",
         "dolphin": "Dolphin Bar"}


def filled(state):
    """« Mon materiel » a-t-il ete rempli ? (une case cochee, ou un choix fait a la main, meme tout decocher)"""
    state = state or {}
    return bool(state.get("possede") or state.get("manuel") or state.get("bt_manuel"))


def view(lines, beta, state, use_steam=False):
    """{"active", "lines": lignes a afficher, "hidden": nombre cache, "note": texte ou ""}. Jamais d'exception."""
    lines = [l for l in (lines or []) if isinstance(l, dict)]
    if not beta or not filled(state):
        return {"active": False, "lines": lines, "hidden": 0, "note": ""}
    have = set(state.get("possede") or []) | set(state.get("vu") or [])
    if use_steam:
        have.add("steam2")
    shown = [l for l in lines if l.get("title") not in GROUPS or l.get("level") == "error"
             or have.intersection(GROUPS[l.get("title")])]
    owned = [NAMES[i] for i in NAMES if i in (state.get("possede") or [])]
    seen = [NAMES[i] for i in NAMES if i in (state.get("vu") or []) and i not in (state.get("possede") or [])]
    note = "Matériel pris en compte : " + (", ".join(owned) if owned else "aucun") + "."
    if seen:
        note += " Vu sur ce PC mais pas coché : " + ", ".join(seen) + " (ses lignes restent affichées)."
    return {"active": True, "lines": shown, "hidden": len(lines) - len(shown), "note": note}
