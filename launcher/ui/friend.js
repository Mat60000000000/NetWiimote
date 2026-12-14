// Interface « ami » : affiche friend_get_state() chaque seconde et envoie les ordres. Aucune logique ici.
let api = null;
let joined = false;
let filled = false;          // champs remplis une fois depuis config\ami.json
let lastFound = "";
let lastBridges = "";
const chosen = {};           // interface -> coche ou non : SEULEMENT si l'ami a clique sur la case
let betaOn = false;          // bêta : le pont vient de l'hôte (champ « Premier numéro de pont » grisé)
let lastNotes = "";

function $(id) { return document.getElementById(id); }
const LEVEL = { ok: "green", wait: "yellow", error: "yellow", off: "gray" };
function setDot(id, level) { $(id).className = "dot " + (LEVEL[level] || "gray"); }
function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function ifaceKey(i) { return i === null || i === undefined ? "none" : String(i); }
// cochée : le choix de l'ami s'il a cliqué sur la case, sinon « prête » (une Wiimote endormie à la première recherche
// puis réveillée se coche toute seule ; avant, elle restait décochée et n'était jamais envoyée)
function isChecked(w) { const k = ifaceKey(w.interface); return k in chosen ? chosen[k] : !!w.responding; }
function ifaceName(i) { return i === null || i === undefined ? "Bluetooth" : "interface " + i; }

function showReply(r) {
  const p = $("last-reply");
  if (!r) { p.textContent = "-"; p.className = "small"; return; }
  p.textContent = (r.time ? r.time + "  " : "") + r.message;
  p.className = "small " + (r.ok ? "ok" : "error");
}

async function order(promise) {
  const r = await promise;
  showReply(Object.assign({ time: new Date().toLocaleTimeString() }, r));
  refresh();
}

function fields() {
  return { host: $("host").value, pseudo: $("pseudo").value, code: $("code").value, first: parseInt($("first-slot").value, 10), steam: $("use-steam").checked };
}

function selectedWiimotes(found) {
  return found.filter(isChecked).map(w => w.interface);
}
function refusedWiimotes(found) {      // décochées par l'ami lui-même : seules celles-là sont écartées
  return found.filter(w => chosen[ifaceKey(w.interface)] === false).map(w => w.interface);
}

let foundList = [];

function renderFound(search) {
  $("search-text").textContent = search.busy && !joined ? "Recherche en cours..." : search.message;
  // pendant la session, pas d'orange : la recherche est automatique et le message dit ou on en est
  $("search-text").className = "small" + (!joined && !search.busy && search.done && !search.wiimotes.some(w => w.responding) ? " error" : "");
  // 14/12 : jamais grise par la recherche automatique ; au plus quelques secondes par sa propre recherche
  $("search-btn").disabled = !!search.btn_busy;
  $("search-warn").textContent = search.warn || "";
  $("search-warn").classList.toggle("hidden", !search.warn);
  const key = JSON.stringify(search.wiimotes) + joined + $("first-slot").value + betaOn;
  if (key === lastFound) return;
  lastFound = key;
  foundList = search.wiimotes;
  const box = $("wiimote-list");
  box.textContent = "";
  if (joined) return;                         // pendant la session : les ponts (une Wiimote trouvee part toute seule)
  const first = parseInt($("first-slot").value, 10) || 0;
  let n = 0;
  for (const w of search.wiimotes) {
    const k = ifaceKey(w.interface);
    const line = el("p", undefined, "wiimote-line");
    const cb = el("input"); cb.type = "checkbox"; cb.checked = isChecked(w);
    cb.addEventListener("change", () => { chosen[k] = cb.checked; lastFound = ""; renderFound(search); });
    line.appendChild(cb);
    line.appendChild(document.createTextNode(" "));
    line.appendChild(el("span", undefined, "dot " + (w.responding ? "green" : "gray")));
    const where = w.interface === null ? "Wiimote Bluetooth (sans numéro d'interface)" : "Interface " + w.interface;
    let text = " " + where + " — " + w.product + (w.responding ? " — prête" : " — ne répond pas (rien de connecté ici ?)");
    if (isChecked(w)) { text += betaOn ? "  →  pont proposé par l'hôte" : "  →  pont " + (first + n); n++; }
    else if (w.responding) text += "  —  décochée : ne sera pas envoyée";
    line.appendChild(document.createTextNode(text));
    if (!w.responding) line.classList.add("free");
    box.appendChild(line);
  }
  // avant Rejoindre : message orange tant qu'une Wiimote prête n'est pas envoyée
  const ready = search.wiimotes.filter(w => w.responding);
  const off = ready.filter(w => !isChecked(w));
  let t = "";
  if (off.length) t = "Wiimote prête mais décochée (" + off.map(w => ifaceName(w.interface)).join(", ") +
    ") : elle ne sera pas envoyée. Coche-la pour jouer avec.";
  else if (ready.length) t = "Wiimote prête, pas encore envoyée : clique sur Rejoindre.";
  const note = $("found-note");
  note.textContent = t;
  note.classList.toggle("hidden", !t);
  lastNotes = "";
}

// bêta : pont proposé par l'hôte (ou message orange s'il n'a rien proposé) ; pendant la session : Wiimote prête mais
// décochée avant Rejoindre -> message orange persistant + bouton « Envoyer cette Wiimote »
function renderNotes(st) {
  const s = $("slot-text");
  const si = st.slot_info;
  let t = "", cls = "small";
  if (betaOn && si) {
    if (si.offer && si.offer.length) { t = "Place proposée par l'hôte : pont " + si.offer.join(", ") + "."; cls = "small ok"; }
    else if (si.offer === null && (si.fallback || []).length) {
      t = "L'hôte n'a pas proposé de place : pont " + si.fallback.join(", ") + " utilisé ; s'il ne marche pas, mets 0 " +
        "dans « Premier numéro de pont » (Quitter, puis Rejoindre).";
      cls = "small error";
    }
  }
  s.textContent = t;
  s.className = cls + (t ? "" : " hidden");
  if (!joined) return;
  const ex = st.excluded_found || [];
  const key = JSON.stringify(ex);
  if (key === lastNotes) return;
  lastNotes = key;
  const note = $("found-note");
  note.textContent = "";
  for (const i of ex) {
    note.appendChild(el("span", "Wiimote prête (" + ifaceName(i) + "), mais tu l'avais décochée avant Rejoindre : " +
      "elle n'est pas envoyée. "));
    const b = el("button", "Envoyer cette Wiimote");
    b.addEventListener("click", () => order(api.friend_include_wiimote(i)));
    note.appendChild(b);
  }
  note.classList.toggle("hidden", !ex.length);
}

function renderBridges(bridges) {
  const key = JSON.stringify(bridges);
  if (key === lastBridges) return;
  lastBridges = key;
  const box = $("bridge-list");
  box.textContent = "";
  for (const b of bridges) {
    const line = el("p");
    line.appendChild(el("span", undefined, "dot " + (LEVEL[b.level] || "gray")));
    const name = b.slot === null ? "Wiimotes" : "Pont " + b.slot + (b.interface === null ? "" : " (interface " + b.interface + ")");
    line.appendChild(el("span", " " + name + " ", "lbl"));
    line.appendChild(el("span", b.text, b.level === "error" ? "error" : ""));
    box.appendChild(line);
    if (b.warning) box.appendChild(el("p", "⚠ " + b.warning, "small error indent"));
  }
}

// bêta : Wiimote libérée par l'hôte (bouton « Libérer » de l'hôte) ; rien si le moteur ne le donne pas
let lastReleased = "";
function renderReleased(list) {
  const key = JSON.stringify(list || []);
  if (key === lastReleased) return;
  lastReleased = key;
  let box = $("released-list");
  if (!box) { box = el("div"); box.id = "released-list"; $("bridge-list").after(box); }
  box.textContent = "";
  for (const r of list || []) {
    const line = el("p", "L'hôte a libéré ta Wiimote (" + r.label + "), à " + r.time + ". Elle ne revient pas toute seule. ", "error");
    const b = el("button", "Relancer ma Wiimote");
    b.dataset.relaunch = String(r.slot);
    b.addEventListener("click", () => { b.disabled = true; order(window.pywebview.api.friend_relaunch_wiimote(r.slot)); });
    line.appendChild(b);
    box.appendChild(line);
  }
}

function renderRepair(r) {
  const p = $("bar-repair");
  const show = !!(r && r.text);
  p.classList.toggle("hidden", !show);
  if (!show) return;
  p.textContent = (r.time ? r.time + " — " : "") + r.text;
  p.className = "small" + (r.level === "error" ? " error" : "");
}

// mise a jour en un clic : bandeau quand l'hote a une autre version ; bouton TOUJOURS utilisable
function renderUpdate(u) {
  const box = $("update-box");
  const show = !!u && (u.available || u.busy || (u.status && u.status.level === "error"));
  box.classList.toggle("hidden", !show);
  if (!show) return;
  const h = u.host || {};
  let t = "L'hôte a la version " + (h.version || "?") + ", tu as la version " + u.local.version + ". ";
  if (u.mandatory) t += "Mise à jour OBLIGATOIRE : l'hôte refuse cette version (son fonctionnement a changé). " +
    "Clique sur « Mettre à jour » : le lanceur se met à jour et se relance tout seul.";
  else t += "Mise à jour conseillée : clique sur « Mettre à jour » (tes réglages sont gardés ; si tu joues, " +
    "tes manettes sont arrêtées proprement, puis le lanceur se relance tout seul).";
  $("update-text").textContent = t;
  $("update-btn").disabled = !!u.busy;
  const s = u.status;
  $("update-status").textContent = s ? s.text : "";
  $("update-status").className = "small " + (s && s.level === "error" ? "error" : "");
  // signature (etape 5c) : version de test de l'hote = message discret ; fausse ou plus ancienne = avertissement
  $("update-note").textContent = u.note ? "Version de test de l'hôte (non signée)." : "";
  $("update-note").classList.toggle("hidden", !u.note);
  const w = u.warning;
  $("update-warning").classList.toggle("hidden", !w);
  $("update-warning-text").textContent = w ? "⚠ " + w.text : "";
  $("update-anyway-btn").disabled = !!u.busy;
}

// decodage H.264 annonce par WebView2 (1080p et 4K) : demande au navigateur lui-meme (le lanceur ne peut pas le savoir)
async function decodeOne(w, h, mbps) {
  const mc = navigator.mediaCapabilities;
  if (!mc || !mc.decodingInfo) throw new Error("mediaCapabilities absent");
  const base = { width: w, height: h, bitrate: mbps * 1e6, framerate: 60 };
  try {
    return await mc.decodingInfo({ type: "webrtc", video: Object.assign({ contentType: "video/H264;profile-level-id=42e01f;packetization-mode=1" }, base) });
  } catch (e) {
    return await mc.decodingInfo({ type: "media-source", video: Object.assign({ contentType: 'video/mp4; codecs="avc1.42E034"' }, base) });
  }
}
async function decodeInfo() {
  const out = { ua: (navigator.userAgent.match(/Edg\/([\d.]+)/) || [])[1] || "", error: null };
  try {
    for (const [k, w, h, m] of [["1080p", 1920, 1080, 10], ["2160p", 3840, 2160, 30]]) {
      const r = await decodeOne(w, h, m);
      out[k] = { supported: !!r.supported, smooth: !!r.smooth, powerEfficient: !!r.powerEfficient };
    }
  } catch (e) { out.error = String(e && e.message || e); }
  return out;
}

// bouton « Tester ma connexion et mon PC »
const TEST_DOT = { ok: "green", warn: "yellow", error: "yellow", info: "gray" };
let testShown = null;
let maskAllowed = false;                                 // etape 10 : case « Masquer les adresses » (beta seulement)
function renderTest(t) {
  if (!t) return;
  $("test-btn").disabled = !!t.busy;
  $("test-status").textContent = t.busy ? (t.progress || "test en cours...") : (t.result ? "test de " + t.result.time : "");
  $("copy-btn").classList.toggle("hidden", !t.result || t.busy);
  $("mask-label").classList.toggle("hidden", !t.result || t.busy || !maskAllowed);   // etape 10 : beta seulement
  $("test-raw-box").classList.toggle("hidden", !t.result);
  if (!t.result || testShown === t.result.time + t.result.report) return;
  testShown = t.result.time + t.result.report;
  $("test-raw").textContent = t.result.report;
  drawTest(t.result.lines, testShown);
}

// beta (etape 7) : seulement les lignes du materiel coche dans « Mon materiel » (test_filtre.js) ; sinon toutes
async function drawTest(all, key) {
  const box = $("test-lines");
  const lines = window.NWTestFiltre ? await window.NWTestFiltre.apply(all, box) : all;
  if (key !== testShown) return;                         // un resultat plus recent est arrive entre-temps
  box.textContent = "";
  for (const l of lines) {
    const p = el("p");
    const d = el("span"); d.className = "dot " + (TEST_DOT[l.level] || "gray");
    p.appendChild(d);
    p.appendChild(el("span", " " + l.title, "lbl"));
    p.appendChild(el("span", " " + l.text, l.level === "error" || l.level === "warn" ? "error" : ""));
    box.appendChild(p);
    if (l.action) box.appendChild(el("p", "→ Fais ceci : " + l.action, "small error indent"));
  }
}

function render(st) {
  joined = st.joined;
  betaOn = !!st.beta;
  if (!filled) {
    filled = true;
    $("host").value = st.settings.host || "";
    $("pseudo").value = st.settings.pseudo || "";
    $("code").value = st.settings.code || "";
    $("first-slot").value = st.settings.first_slot;
    $("use-steam").checked = !!st.settings.use_steam;
  }
  $("auto-search").checked = st.settings.auto_search !== false;
  // 27/11/2026 : deja rejoint -> plus de « avant la partie » (le test marche aussi pendant la session)
  $("test-when").textContent = joined
    ? "Tu as déjà rejoint : le test marche quand même, le débit est seulement sauté si quelqu'un regarde."
    : "Lance-le plutôt avant la partie.";
  const btn = $("join-btn");
  btn.textContent = st.phase === "idle" ? "Rejoindre" : (st.phase === "stopping" ? "Arrêt..." : "Quitter");
  btn.className = st.phase === "idle" ? "primary" : "primary warn";
  btn.disabled = st.phase === "stopping";
  let phase = { idle: "pas connecté", joining: "connexion en cours", running: "connecté", stopping: "arrêt en cours" }[st.phase];
  if (st.refused) phase = "refusé par l'hôte : le code de session a changé, entre le nouveau code puis clique sur Rejoindre";
  else if (st.host_lost) phase = st.host_lost;
  const rm = st.removed && st.phase !== "joining" && st.phase !== "running" ? st.removed : null;   // bêta : retiré par l'hôte
  if (rm) phase = rm.kind === "banned"
    ? "Tu as été retiré de la session par l'hôte (banni, à " + rm.time + ") : l'hôte doit te réadmettre avant que tu puisses revenir."
    : "Tu as été retiré de la session par l'hôte (expulsé, à " + rm.time + ") : tu peux revenir avec le code, clique sur Rejoindre.";
  $("phase-text").textContent = phase + (st.progress ? " — " + st.progress : "");
  $("phase-text").className = st.refused || st.host_lost || rm ? "error" : "muted";
  for (const id of ["host", "pseudo", "code", "first-slot", "use-steam"]) $(id).disabled = st.phase !== "idle";
  // bêta : le pont vient de l'hôte ; le champ ne resert que si l'hôte n'a rien proposé (message orange)
  const fb = !!(st.slot_info && st.slot_info.offer === null && (st.slot_info.fallback || []).length);
  if (betaOn && !fb) $("first-slot").disabled = true;
  $("first-slot").title = betaOn && !fb ? "Bêta : c'est l'hôte qui propose le pont" : "";
  renderNotes(st);
  // code refuse pendant la session : seul le code se change, sans Quitter (manette et Wiimote repartent seules)
  if (st.refused) $("code").disabled = false;
  $("code-btn").classList.toggle("hidden", !st.refused);

  const py = st.python;
  const pl = $("python-line");
  if (!py) { pl.textContent = ""; }
  else if (!py.ok) { pl.textContent = py.error; pl.className = "small error"; }
  else if (py.warning) { pl.textContent = py.warning; pl.className = "small error"; }
  else { pl.textContent = "Python " + py.version + " (" + py.cmd.join(" ") + ")"; pl.className = "small"; }

  const s = st.steam;
  setDot("sc2-dot", s.sc2dsu.level); $("sc2-text").textContent = s.sc2dsu.text; $("sc2-text").className = s.sc2dsu.level === "error" ? "error" : "";
  setDot("pad-dot", s.pad.level); $("pad-text").textContent = s.pad.text;
  let ag = s.agent;
  const dsu = st.roles && st.roles.answer && st.roles.answer.dsu;
  if (dsu && dsu.state === "waiting" && ag.level !== "error")      // un autre ami a la manette DSU de Cemu
    ag = { level: "wait", text: "ta manette attend : le GamePad est à " + (dsu.holder || "un autre ami") + " (l'hôte peut te le donner)" };
  setDot("agent-dot", ag.level); $("agent-text").textContent = ag.text; $("agent-text").className = ag.level === "error" ? "error" : "";

  renderUpdate(st.update);
  renderTest(st.nettest);
  if (st.last_reply) showReply(st.last_reply);   // dernier message du moteur (ex. « tout est lance » apres la connexion)
  renderFound(st.search);
  renderBridges(st.bridges);
  renderReleased(st.released);
  renderRepair(st.repair);
  const ws = st.wiimote_summary, wl = $("wiimote-summary");
  wl.textContent = "";
  if (ws) {
    wl.appendChild(el("span", undefined, "dot " + (LEVEL[ws.level] || "gray")));
    wl.appendChild(el("span", " " + ws.text, ws.level === "error" ? "error" : ""));
  }
  renderRoles(st.roles);
  if (typeof NWTabs !== "undefined") NWTabs.friendState(st);   // bêta : bloc « Rejoindre » replié (rien si décochée)
  $("raw").textContent = Object.entries(st.logs).map(([k, lines]) => "== " + k + "\n" + lines.join("\n")).join("\n\n") || "(aucun programme lancé)";
}

function renderRoles(r) {
  setDot("roles-dot", r.channel.level);
  $("roles-text").textContent = r.channel.text;
  $("roles-text").className = r.channel.level === "error" ? "error" : "";
  const a = r.answer;
  let holder = "-", hlevel = "off";
  if (a) {
    const g = a.gamepad || {};
    const scr = (a.screens || []).find(s => s.private) || {};
    if (!a.game) { holder = "aucun jeu lancé chez l'hôte"; }
    else if (g.you) {
      hlevel = "ok";
      holder = "chez toi" + (scr.ready ? " — image du GamePad diffusée" : " — l'hôte ne diffuse pas encore l'image (diffusion arrêtée ?)");
      if (!scr.ready) hlevel = "wait";
    } else if (g.holder) { holder = "chez " + g.holder + " (joueur " + g.place + ")"; }
    else { holder = "personne"; }
    $("players-line").textContent = a.game ? "Jeu : " + a.game + " — joueurs : " + (a.players || []).map(p =>
      p.place + ". " + p.name + (p.you ? " (toi)" : "") + (p.gamepad ? " [GamePad]" : "")).join(", ") : "";
  } else { $("players-line").textContent = ""; }
  setDot("holder-dot", hlevel);
  $("holder-text").textContent = holder;
  setDot("gpwin-dot", r.window.level);
  $("gpwin-text").textContent = r.window.text;
  $("gpwin-text").className = r.window.level === "error" ? "error" : "";
  const canOpen = !!(a && (a.screens || []).some(s => s.ready && s.for_you));
  $("gpwin-open").className = canOpen && !r.window.open ? "" : "hidden";
  if (document.activeElement !== $("view-mode")) $("view-mode").value = r.view_mode || "auto";
  // ma qualite, par ecran : choix limites au maximum de l'hote ; l'hote encode chaque qualite demandee
  const notes = [];
  for (const sid of ["tv", "gamepad"]) {
    const sel = $("q-" + sid);
    const scr = a ? (a.screens || []).find(s => s.id === sid) : null;
    const mine = (r.quality || {})[sid];
    const list = scr && scr.qualities ? scr.qualities : [];
    const key = JSON.stringify([list, scr ? scr.quality : null, mine]);
    if (document.activeElement !== sel && sel.dataset.shown !== key) {
      sel.dataset.shown = key;
      sel.textContent = "";
      if (!list.length) { const o = document.createElement("option"); o.textContent = "(pas encore connu)"; sel.appendChild(o); }
      for (const q of list) {
        const o = document.createElement("option"); o.value = q.id;
        // 27/11/2026, un ami via WireGuard : 1080p et 1440p sans freeze, 2160p (30 Mbit/s) freeze de temps en temps
        o.textContent = q.label + ({"1080p": " — par défaut",
                                    "1440p": " — bonne qualité conseillée si la connexion suit",
                                    "2160p": " — peut saccader selon la connexion, essaie 1440p ou 1080p si ça freeze"}[q.id] || "");
        o.selected = q.id === (scr.quality || mine); sel.appendChild(o);
      }
    }
    sel.disabled = !list.length;
    if (scr && mine && scr.quality !== mine) notes.push((sid === "tv" ? "TV" : "GamePad") + " : limitée par l'hôte à " +
      ((list.find(q => q.id === scr.quality) || {}).label || scr.quality));
  }
  $("q-note").textContent = notes.join(" ; ");
  $("gpwin-close").className = r.window.open ? "" : "hidden";
  if (document.activeElement !== $("gp-display")) $("gp-display").value = String(r.display);
  $("gp-smooth").checked = r.smooth !== false;
  if (document.activeElement !== $("gp-sound")) $("gp-sound").checked = r.sound !== false;
}

async function refresh() {
  render(await api.friend_get_state());
}

function save() {
  if (joined) return;
  const f = fields();
  api.friend_save(f.host, f.pseudo, isNaN(f.first) ? null : f.first, f.steam, f.code);
}

window.addEventListener("pywebviewready", () => {
  api = window.pywebview.api;
  $("join-btn").addEventListener("click", () => {
    if (joined) { order(api.friend_leave()); return; }
    const f = fields();
    order(api.friend_join(f.host, f.pseudo, isNaN(f.first) ? -1 : f.first, f.steam, selectedWiimotes(foundList), f.code, refusedWiimotes(foundList)));
  });
  $("search-btn").addEventListener("click", () => order(api.friend_search()));
  $("auto-search").addEventListener("change", ev => order(api.friend_auto_search(ev.target.checked)));
  $("code-btn").addEventListener("click", () => order(api.friend_set_code($("code").value)));
  $("update-btn").addEventListener("click", () => order(api.friend_update()));
  $("update-anyway-btn").addEventListener("click", () => order(api.friend_update_anyway()));
  $("test-btn").addEventListener("click", async () => order(api.friend_test($("host").value, $("code").value, await decodeInfo())));
  $("copy-btn").addEventListener("click", () => order(api.friend_copy_report()));
  api.report_mask_get().then(r => {                     // trois cases IP / MAC / pseudo : config local ; beta seulement
    for (const k of ["ip", "mac", "pseudo"]) $("mask-" + k).checked = !!(r && r[k]);
    maskAllowed = !!(r && r.beta); testShown = null; refresh();
  });
  for (const k of ["ip", "mac", "pseudo"])
    $("mask-" + k).addEventListener("change", async ev => {
      await api.report_masks_set(k, ev.target.checked);
      testShown = null;                                 // le texte affiche change : redessiner
      refresh();
    });
  $("gpwin-open").addEventListener("click", () => order(api.friend_gamepad_open()));
  $("gpwin-close").addEventListener("click", () => order(api.friend_gamepad_close()));
  $("gp-display").addEventListener("change", ev => order(api.friend_gamepad_display(parseInt(ev.target.value, 10))));
  $("gp-smooth").addEventListener("change", ev => order(api.friend_gamepad_smooth(ev.target.checked)));
  $("gp-sound").addEventListener("change", ev => order(api.friend_gamepad_sound(ev.target.checked)));
  $("view-mode").addEventListener("change", ev => order(api.friend_view_mode(ev.target.value)));
  for (const sid of ["tv", "gamepad"])
    $("q-" + sid).addEventListener("change", ev => order(api.friend_quality(sid, ev.target.value)));
  for (const id of ["host", "pseudo", "code", "first-slot", "use-steam"]) $(id).addEventListener("change", save);
  $("first-slot").addEventListener("input", () => { lastFound = ""; });
  refresh();
  setInterval(refresh, 1000);
});
