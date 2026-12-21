// Mon materiel (beta, etapes 4 et 6) : cartes a cocher + question Bluetooth. Chaque clic est enregistre tout de suite
// dans config/materiel.json (api.materiel_set), sur ce PC seulement ; relu a chaque ouverture (api.materiel_get).
// Etape 6 : UNE detection passive a l'ouverture (api.materiel_detect) + bouton « Detecter a nouveau » ; jamais de
// boucle. Elle pre-coche seulement les cases jamais touchees a la main (mention « detecte »), tout reste modifiable.
// Rien n'est envoye a l'hote ni aux amis.
const $ = id => document.getElementById(id);
const PAGES = { host: "index.html", friend: "friend.html" };
// guide de premier lancement (beta) : mon_materiel.html?guide=1&role=host|friend = etape 2/5 du guide
const GQ = new URLSearchParams(location.search);
const GUIDE = GQ.get("guide") === "1";
const GROLE = GQ.get("role") === "host" ? "host" : (GQ.get("role") === "friend" ? "friend" : null);
const NAMES = { wiiplus: "Wiimote Plus", switchpro: "Switch Pro Controller", ds4: "DualShock 4", dualsense: "DualSense",
  switch2: "Switch 2 Pro Controller", steam2: "Steam Controller 2 (sc2dsu)", xbox: "Manette Xbox", dolphin: "Dolphin Bar" };
const cards = [...document.querySelectorAll(".item[data-id]")];
const btButtons = [...document.querySelectorAll("[data-bt]")];
let state = { possede: [], bluetooth: "inconnu", detecte: [], bt_detecte: false, reglages: [] };
let queue = Promise.resolve();          // un enregistrement a la fois, dans l'ordre des clics
let pending = 0;                        // enregistrements pas encore confirmes
let detecting = false;

for (const c of cards) {                // pastille « detecte » sur la photo
  const s = document.createElement("span");
  s.className = "det hidden";
  s.textContent = "détecté";
  c.appendChild(s);
}

function adopt(r) {
  state = { possede: r.possede || [], bluetooth: r.bluetooth || "inconnu", detecte: r.detecte || [], bt_detecte: !!r.bt_detecte,
    reglages: r.reglages || [] };
  render();
}

function render() {
  const owned = new Set(state.possede), det = new Set(state.detecte);
  for (const c of cards) {
    c.setAttribute("aria-pressed", owned.has(c.dataset.id) ? "true" : "false");
    const d = c.querySelector(".det");
    d.classList.toggle("hidden", !(det.has(c.dataset.id) && owned.has(c.dataset.id)));
    d.textContent = state.reglages.includes(c.dataset.id) ? "d'après tes réglages" : "détecté";
  }
  for (const b of btButtons) b.setAttribute("aria-pressed", b.dataset.bt === state.bluetooth ? "true" : "false");
  $("bt-det").classList.toggle("hidden", !(state.bt_detecte && state.bluetooth === "oui"));
  const n = cards.filter(c => owned.has(c.dataset.id)).length;
  $("count").textContent = n === 0 ? "Rien de coché" : (n === 1 ? "1 élément coché" : n + " éléments cochés");
  // barre du bas (maquette : skipHint / skipLabel / skipBg) + badge orange = nombre d'elements de « Il te manque »
  $("skip-label").textContent = n === 0 ? "Je n'ai aucun de ces éléments" : "Voir ce qu'il me manque";
  $("skip-hint").textContent = n === 0 ? "Tu n'as rien de tout ça ? Passe directement à ce qu'il te manque." : "Quand tu as fini de cocher, vois ce qu'il te manque.";
  $("manque-btn").classList.toggle("zero", n === 0);
  const missing = window.NWManque ? window.NWManque.compute(state.possede, state.bluetooth).missingCount : 0;
  $("manque-badge").textContent = String(missing);
  $("manque-badge").classList.toggle("hidden", missing === 0);
}

function status(text, err) {
  const s = $("status");
  s.textContent = text || "";
  s.classList.toggle("err", !!err);
}

async function reload() {               // etat du fichier, si aucun clic n'attend d'etre enregistre
  try {
    const r = await window.pywebview.api.materiel_get();
    if (pending === 0 && r && Array.isArray(r.possede)) adopt(r);
  } catch (e) { /* on garde l'ecran tel quel */ }
}

// changed = la carte cliquee (son id) ou "bluetooth" : le lanceur n'applique que ce choix et le retient comme « a la main »
function save(next, changed) {
  state = Object.assign({}, state, next, { detecte: state.detecte.filter(x => x !== changed), reglages: state.reglages.filter(x => x !== changed),
    bt_detecte: changed === "bluetooth" ? false : state.bt_detecte });
  render();
  pending++;
  queue = queue.then(async () => {
    let r;
    try { r = await window.pywebview.api.materiel_set(next.possede, next.bluetooth, changed); } catch (e) { r = { ok: false, message: "lanceur injoignable" }; }
    pending--;
    if (r && r.ok) {
      status("Enregistré sur ce PC.");
      if (pending === 0) adopt(r);
    } else {
      status("Non enregistré : " + ((r && r.message) || "erreur inconnue"), true);
      if (pending === 0) await reload();              // refuse : on revient a ce qui est vraiment enregistre
    }
  });
}

for (const c of cards) c.addEventListener("click", () => {
  const id = c.dataset.id;
  const owned = state.possede.includes(id) ? state.possede.filter(x => x !== id) : state.possede.concat([id]);
  save({ possede: cards.map(x => x.dataset.id).filter(x => owned.includes(x)), bluetooth: state.bluetooth }, id);
});
for (const b of btButtons) b.addEventListener("click", () => {
  if (b.dataset.bt !== state.bluetooth) save({ possede: state.possede, bluetooth: b.dataset.bt }, "bluetooth");
});

// detection : une seule a la fois, jamais relancee toute seule
async function detect() {
  if (detecting) return;
  detecting = true;
  $("detect-btn").disabled = true;
  $("detect-text").textContent = "Détection de ce qui est branché ou appairé sur ce PC…";
  let r;
  try { r = await window.pywebview.api.materiel_detect(); } catch (e) { r = { ok: false, message: "lanceur injoignable" }; }
  if (r && Array.isArray(r.found)) {
    const names = r.found.map(i => NAMES[i] || i);
    let t = names.length ? "Détecté sur ce PC : " + names.join(", ") + "." : "Rien détecté sur ce PC.";
    if (r.found_bt === "oui") t += " Ton PC a le Bluetooth (une manette y est appairée).";
    if ((r.reglages || []).includes("steam2")) t += " Steam Controller 2 cochée d'après tes réglages (« Utiliser ma Steam Controller »).";
    if ((r.possede || []).includes("xbox") && !r.found.includes("xbox"))
      t += " Aucune manette Xbox trouvée : branche-la en USB (ou allume-la en Bluetooth), puis clique sur « Détecter à nouveau ».";
    if (r.errors && r.errors.length) t += " Détection incomplète : coche toi-même ce qui manque.";
    $("detect-text").textContent = t;
    queue = queue.then(reload);                       // apres les clics deja partis
  } else {
    $("detect-text").textContent = "Détection impossible" + (r && r.message ? " (" + r.message + ")" : "") + " : coche toi-même.";
  }
  detecting = false;
  $("detect-btn").disabled = false;
}
$("detect-btn").addEventListener("click", detect);

window.addEventListener("pywebviewready", async () => {
  try {
    const r = await window.pywebview.api.materiel_get();
    if (r && Array.isArray(r.possede)) adopt(r);
  } catch (e) {
    status("Impossible de relire tes réponses : rien n'est coché.", true);
  }
  render();
  for (const el of cards.concat(btButtons).concat([$("manque-btn"), $("count")])) el.disabled = false;
  detect();
});

// « Voir ce qu'il me manque » : attend la fin des enregistrements en cours, puis ouvre la page (elle relit le fichier)
// pastille verte du haut (« Rien de coché » / « N éléments cochés ») : meme effet que le bouton du bas
$("count").addEventListener("click", () => { if (!$("manque-btn").disabled) $("manque-btn").click(); });
$("manque-btn").addEventListener("click", async () => {
  await queue;
  location.href = GUIDE ? "ce_qui_manque.html?guide=1&role=" + (GROLE || "") : "ce_qui_manque.html";
});

// guide : « Étape 2/5 », Retour = choix du role, « Passer » = fin du guide (comme dans bienvenue.html)
if (GUIDE) {
  document.querySelector(".step-no").textContent = "Étape 2/5";
  const skip = document.createElement("button");
  skip.id = "skip-btn"; skip.type = "button"; skip.className = "skip"; skip.textContent = "Passer";
  document.querySelector(".top").appendChild(skip);
  skip.addEventListener("click", async () => { await queue; location.href = "bienvenue.html?guide=1&passer=1"; });
}
// hote : ses reponses ne partent chez aucun ami (texte de l'ami garde tel quel)
(async () => {
  let role = GROLE;
  if (!GUIDE) { try { role = await new Promise(r => window.addEventListener("pywebviewready", async () => r(await window.pywebview.api.get_role()))); } catch (e) { role = null; } }
  if (role === "host") document.querySelector(".private").textContent = "Tes réponses restent sur ce PC : elles ne sont envoyées à aucun ami.";
})();

$("back-btn").addEventListener("click", async () => {
  if (GUIDE) { await queue; location.href = "bienvenue.html?guide=1&etape=1"; return; }
  let role = null;
  try { role = await window.pywebview.api.get_role(); } catch (e) { /* sans lanceur : page d'accueil */ }
  location.href = PAGES[role] || "start.html";
});
