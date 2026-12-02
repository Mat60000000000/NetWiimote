// Ce qu'il me manque (beta, etape 5) : relit config/materiel.json (api.materiel_get, lecture seule) et affiche les cartes
// calculees par manque_regles.js (« Il te manque », « À vérifier », « Facultatif »). Agrandissement des images au clic,
// aide Bluetooth par-dessus la page. Rien n'est ecrit ici, rien n'est envoye a l'hote ni aux amis.
const $ = id => document.getElementById(id);
const PAGES = { host: "index.html", friend: "friend.html" };
const BT_ICON = '<svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#3A4152" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 7l10 10-5 5V2l5 5L7 17"></path></svg>';

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function frame(srcs, extra) {
  const f = el("div", "ph" + (extra ? " " + extra : ""));
  srcs = srcs.filter(Boolean);
  if (!srcs.length) { f.innerHTML = BT_ICON; return f; }      // carte Bluetooth : symbole, pas d'agrandissement
  if (srcs.length > 1) f.classList.add("two");
  for (const s of srcs) { const im = el("img"); im.src = s; im.alt = ""; f.appendChild(im); }
  f.classList.add("zoomable");
  f.title = "Agrandir";
  f.addEventListener("click", () => openZoom(srcs));
  return f;
}

function row(card) {
  const r = el("div", "row " + card.kind);
  r.dataset.id = card.id;
  r.appendChild(frame([card.img, card.imgB]));
  const b = el("div", "body");
  const h = el("div", "head");
  h.appendChild(el("div", "title", card.title));
  h.appendChild(el("span", "tag", card.tag));
  b.appendChild(h);
  b.appendChild(el("div", "why", card.why));
  if (card.unlocks) b.appendChild(el("div", "unlocks", card.unlocks));
  if (card.help) {
    const hb = el("button", "help-btn", "Comment vérifier si mon PC a le Bluetooth ?");
    hb.type = "button";
    hb.addEventListener("click", openHelp);
    b.appendChild(hb);
  }
  r.appendChild(b);
  if (card.img2) r.appendChild(frame([card.img2], "side"));
  return r;
}

function show(possede, bluetooth) {
  const m = window.NWManque.compute(possede, bluetooth);
  $("subtitle").textContent = m.subtitle;
  $("all-good").classList.toggle("hidden", !m.allGood);
  $("all-good-text").textContent = m.allGoodText;
  $("opt-label").textContent = m.optLabel;
  for (const [k, list] of [["req", m.req], ["chk", m.chk], ["opt", m.opt]]) {
    const box = $("list-" + k);
    box.textContent = "";
    for (const c of list) box.appendChild(row(c));
    $("sec-" + k).classList.toggle("hidden", list.length === 0);
  }
}

// ---- agrandissement (comme le Guide du materiel : croix, clic a cote, Echap) ----
function openZoom(srcs) {
  const box = $("zoom-imgs");
  box.textContent = "";
  for (const s of srcs) { const im = el("img"); im.src = s; im.alt = ""; box.appendChild(im); }
  const z = $("zoom");
  z.classList.toggle("many", srcs.length > 1);
  z.style.setProperty("--n", String(srcs.length));
  z.classList.remove("hidden");
  $("zoom-close").focus();
}
function closeZoom() { $("zoom").classList.add("hidden"); $("zoom-imgs").textContent = ""; }
function zoomOpen() { return !$("zoom").classList.contains("hidden"); }
$("zoom").addEventListener("click", ev => { if (ev.target.tagName !== "IMG") closeZoom(); });

// ---- aide Bluetooth (FAQ) ----
function openHelp() { $("help").classList.remove("hidden"); $("help-close").focus(); }
function closeHelp() { $("help").classList.add("hidden"); }
$("help-close").addEventListener("click", closeHelp);
$("help-shade").addEventListener("click", closeHelp);
for (const im of document.querySelectorAll("#help img")) im.addEventListener("click", () => openZoom([im.getAttribute("src")]));

document.addEventListener("keydown", ev => {
  if (ev.key !== "Escape") return;
  if (zoomOpen()) closeZoom(); else closeHelp();          // Echap ferme d'abord l'image agrandie, puis l'aide
});

async function rolePage() {
  let role = null;
  try { role = await window.pywebview.api.get_role(); } catch (e) { /* sans lanceur : page d'accueil */ }
  return PAGES[role] || "start.html";
}
// guide de premier lancement (beta) : ce_qui_manque.html?guide=1&role=… = etape 3/5 ; « Suivant » passe a l'etape
// suivante du guide. Hors guide, « Suivant » ramene toujours a la page principale du lanceur.
const GQ = new URLSearchParams(location.search);
const GUIDE = GQ.get("guide") === "1";
const GROLE = GQ.get("role") === "host" || GQ.get("role") === "friend" ? GQ.get("role") : "";
$("back-btn").addEventListener("click", () => { location.href = GUIDE ? "mon_materiel.html?guide=1&role=" + GROLE : "mon_materiel.html"; });
$("next-btn").addEventListener("click", async () => { location.href = GUIDE ? "bienvenue.html?guide=1&etape=4" : await rolePage(); });
$("guide-btn").addEventListener("click", () => { location.href = GUIDE ? "materiel.html?retour=1" : "materiel.html"; });
if (GUIDE) {
  document.querySelector(".step-no").textContent = "Étape 3/5";
  const skip = document.createElement("button");
  skip.id = "skip-btn"; skip.type = "button"; skip.className = "skip"; skip.textContent = "Passer";
  $("next-btn").parentNode.insertBefore(skip, $("next-btn"));
  skip.addEventListener("click", () => { location.href = "bienvenue.html?guide=1&passer=1"; });
}

window.addEventListener("pywebviewready", async () => {
  let r = null;
  try { r = await window.pywebview.api.materiel_get(); } catch (e) { /* rien de coche */ }
  show(r && Array.isArray(r.possede) ? r.possede : [], (r && r.bluetooth) || "inconnu");
});
