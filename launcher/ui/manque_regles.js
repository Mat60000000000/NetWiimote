// « Ce qu'il me manque » (beta, etape 5) : regles et textes repris A LA LETTRE de la 1re maquette (Main.dc.html,
// renderVals) et de ses historiques. Fonction pure : NWManque.compute(possede, bluetooth) -> {req, chk, opt, ...}.
// Utilisee par ce_qui_manque.html (les cartes) et mon_materiel.html (le badge orange = nombre de « Il te manque »).
// possede : ids de config/materiel.json (wii, wiiplus, switchpro, ds4, dualsense, switch2, deck, steam2, nunchuk,
// motionplus, ir, dolphin) ; bluetooth : "oui" | "non" | "inconnu" (maquette : yes / no / unknown).
(function () {
  const IMG = {
    wii: "materiel/wiimote_blanche.jpg", wiiNoire: "materiel/wiimote_noire.jpg",
    mpw: "materiel/wiimote_avec_motionplus.jpg", pwNoire: "materiel/wiimote_plus_noire.jpg",
    mp: "materiel/motionplus_accessoire.jpg", ir: "materiel/barre_capteur_ir_usb.jpg", dol: "materiel/dolphin_bar.jpg",
    sp: "materiel/steam_controller_2.jpg", nw: "materiel/nunchuk_blanc.jpg",
  };
  const PADS = ["switchpro", "ds4", "dualsense", "switch2", "deck", "steam2"];
  const BT_TITLES = ["Du Bluetooth pour ton PC", "Un Bluetooth sur ton PC"];

  // une carte : meme ordre d'arguments que mk() dans la maquette
  function mk(id, title, why, tag, kind, img, unlocks, img2, imgB) {
    return { id, title, why, tag, kind, img: img || "", unlocks: unlocks || "", img2: img2 || "", imgB: imgB || "",
             help: BT_TITLES.includes(title) };
  }

  function compute(possede, bluetooth) {
    const o = {};
    for (const id of possede || []) o[id] = true;
    const bt = bluetooth === "oui" ? "yes" : (bluetooth === "non" ? "no" : "unknown");
    const hasWii = !!o.wii, hasPlus = !!o.wiiplus, hasMP = !!o.motionplus;
    const anyW = hasWii || hasPlus;
    const gyroW = hasPlus || (hasWii && hasMP);
    const req = [], chk = [], opt = [];
    if (!gyroW) {
      if (!anyW && !hasMP) req.push(mk("wiimote_mp", `Une Wiimote avec le MotionPlus`, `Soit une Wiimote Plus (le MotionPlus est déjà dedans), soit une Wiimote classique avec l'accessoire MotionPlus à brancher dessus. Sans MotionPlus, certains jeux ne sont pas jouables.`, `Pour jouer à la Wiimote`, "req", IMG.mpw, `Exemples : Nintendo Land, Wii Sports Club, Mario & Sonic aux JO d'hiver de Sotchi 2014`, "", IMG.pwNoire));
      else if (hasWii && !hasMP) req.push(mk("motionplus", `Le MotionPlus`, `Ta Wiimote n'a pas de gyroscope. Il te faut soit l'accessoire MotionPlus à brancher dessus, soit une Wiimote Plus à la place.`, `Pour jouer à la Wiimote`, "req", IMG.mp, `Exemples : Nintendo Land, Wii Sports Club, Mario & Sonic aux JO d'hiver de Sotchi 2014`));
      else req.push(mk("wiimote", `Une Wiimote`, `Tu as l'accessoire MotionPlus : il se branche sur une Wiimote classique, qu'il te faut aussi.`, `Pour jouer à la Wiimote`, "req", IMG.wii, `Exemples : Nintendo Land, Wii Sports Club`));
    }
    if (!o.ir && !o.dolphin) req.push(mk("viser", `Une barre de capteur IR USB ou une Dolphin Bar`, `Pour viser l'écran avec la Wiimote. Une seule des deux suffit.`, `Pour le pointeur`, "req", IMG.ir, `Jeux : Metroid Blast, Mario Party 10, Wii Party U`, IMG.dol));
    if (!PADS.some(k => o[k])) req.push(mk("gyro_pad", `Une manette avec gyroscope`, `Pour jouer avec le GamePad Wii U, il faut une manette avec gyroscope : Switch Pro, DualShock 4, DualSense, Switch 2 Pro, Steam Deck ou Steam Controller 2.` + (o.xbox ? ` Ta manette Xbox tient déjà le GamePad (boutons et sticks), mais sans gyroscope : viser en bougeant la manette ne marche pas.` : ``), `Pour le GamePad`, "req", IMG.sp, `Jeux : Splatoon, Battle Quest`));
    if (!gyroW && !hasMP) chk.push(mk("limite", `Avec une Wiimote classique, tu seras limité`, `Sans le MotionPlus (ni accessoire, ni Wiimote Plus), c'est-à-dire avec une Wiimote classique, tu peux jouer à certains jeux, comme Mario Kart 8, mais tu seras bridé sur d'autres, qui demandent le gyroscope.`, `Bon à savoir`, "chk", IMG.wii, `Bridé sur : Nintendo Land, Wii Sports Club, Mario & Sonic aux JO d'hiver de Sotchi 2014, et d'autres…`, "", IMG.wiiNoire));
    if (!o.dolphin && bt === "no") req.push(mk("bt_non", `Du Bluetooth pour ton PC`, o.ir ? `Ta barre IR sert seulement à viser l'écran : elle ne connecte pas la Wiimote. Sans Bluetooth, ton PC ne pourra pas la reconnaître. Une simple clé Bluetooth USB suffit, pas besoin d'acheter une Dolphin Bar.` : `Sans Bluetooth, ton PC ne pourra pas connecter la Wiimote. Il te faut une clé Bluetooth USB, ou une Dolphin Bar qui le remplace (uniquement pour les Wiimote).`, `Pour connecter la Wiimote`, "req", "", ``));
    if (!o.dolphin && bt !== "yes" && bt !== "no") chk.push(mk("bt_verifier", `Un Bluetooth sur ton PC`, (o.ir ? `Ta barre IR sert seulement à viser l'écran : elle ne connecte pas la Wiimote. Pour la connecter, ton PC doit avoir le Bluetooth, intégré ou avec une clé USB. C'est la seule chose qui te manquera. Si ton PC n'en a pas, une clé Bluetooth suffit, pas besoin d'acheter une Dolphin Bar.` : `Pour connecter la Wiimote, ton PC doit avoir le Bluetooth, intégré ou avec une clé USB. Vérifie que c'est le cas. Une Dolphin Bar peut le remplacer, mais uniquement pour les Wiimote, pas pour les autres manettes.`), `À vérifier`, "chk", "", ``));
    if (!o.nunchuk) opt.push(mk("nunchuk", `Un Nunchuk`, `Un stick en plus pour se déplacer, utile dans certains jeux.`, `Facultatif`, "opt", IMG.nw, `Exemples : Metroid Blast, Mario & Sonic aux JO d'hiver de Sotchi 2014`));
    if (!o.dolphin && o.ir && bt !== "yes") opt.push(mk("dolphin", `Une Dolphin Bar`, `Pas obligatoire : tu as déjà ta barre IR. La Dolphin Bar ne sert que si ton PC n'a pas de Bluetooth, car elle connecte les Wiimote à sa place (uniquement les Wiimote).`, `Facultatif`, "opt", IMG.dol, ``));
    const allGood = req.length === 0;
    return {
      req, chk, opt, allGood, missingCount: req.length,
      allGoodText: chk.length ? `Il reste seulement à vérifier le Bluetooth de ton PC. Ce qui suit est facultatif.` : `Tu peux jouer à tous les jeux de la liste. Ce qui suit est facultatif.`,
      optLabel: allGood ? `Facultatif : tu pourrais ajouter` : `Facultatif`,
      subtitle: allGood ? `Selon ce que tu as coché dans « Mon matériel ».` : `Selon ce que tu as coché dans « Mon matériel », voici ce qu'il te faut pour jouer.`,
    };
  }

  window.NWManque = { compute, IMG, PADS };
})();
