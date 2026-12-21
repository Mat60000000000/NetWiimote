// Interface : affiche get_state() chaque seconde et envoie les ordres. Aucune logique de jeu ici.
let api = null;
let relayRunning = false;
let lastPlayers = "";
let busy = false;           // pas de redessin pendant qu'on tape un pseudo ou qu'on choisit dans une liste

function $(id) { return document.getElementById(id); }
function dot(id, color) { $(id).className = "dot " + (color || ""); }

function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}

function nameOf(p) { return p.name || p.default_name; }

// bêta (onglets, cartes joueurs) : un seul vocabulaire dans « Ma partie » : place 1 = « GamePad », place 2 à 5 =
// « Wiimote 1 » à « Wiimote 4 ». Sans les cartes (ancien écran) : textes d'avant, inchangés.
function slotName(place) { return place === 1 ? "GamePad" : "Wiimote " + (place - 1); }
function betaDefault(p) { return /^Joueur \d+$/.test(p.default_name || "") && p.place ? slotName(p.place) : p.default_name; }

function showReply(r) {
  const p = $("last-reply");
  if (!r) { p.textContent = "-"; p.className = "small"; return; }
  p.textContent = (r.time ? r.time + "  " : "") + r.message;
  p.className = "small " + (r.ok ? "ok" : "error");
}

async function order(promise) {
  busy = false;
  const r = await promise;
  showReply(Object.assign({ time: new Date().toLocaleTimeString() }, r));
  lastPlayers = "";          // redessiner tout de suite
  refresh();
}

function holdWhileFocused(e) {
  e.addEventListener("focus", () => busy = true);
  e.addEventListener("blur", () => busy = false);
}

function nameInput(entry) {
  const inp = el("input");
  inp.type = "text";
  inp.maxLength = 24;
  inp.value = entry.name || "";
  inp.placeholder = $("player-cards") ? betaDefault(entry) : entry.default_name;
  holdWhileFocused(inp);
  const save = () => {
    if (inp.value.trim() !== (entry.name || "")) order(api.set_name(entry.key, inp.value));
  };
  inp.addEventListener("change", save);
  inp.addEventListener("keydown", ev => { if (ev.key === "Enter") inp.blur(); });
  return inp;
}

// mode beta : la ligne du tableau devient une carte ; ses elements y sont DEPLACES tels quels
function playerCard(p, tr) {
  const [tdNum, tdName, , tdState, tdAct] = tr.children;
  const card = el("div", undefined, "player-card");
  if (p.place) card.dataset.place = p.place;          // bêta étape 5 : photo et manette dessinées (players_view.js)
  const head = el("div", undefined, "player-head");
  while (tdNum.firstChild) head.appendChild(tdNum.firstChild);
  const state = el("span", undefined, "small");
  while (tdState.firstChild) state.appendChild(tdState.firstChild);
  head.appendChild(state);
  card.appendChild(head);
  const name = el("div", undefined, "player-name");
  while (tdName.firstChild) name.appendChild(tdName.firstChild);
  card.appendChild(name);
  const dev = p.device.replace(/^Wiimote reseau \(pont (\d+)\)$/, "Wiimote réseau, pont $1");
  card.appendChild(el("div", p.kind + " — " + dev + (p.motion ? " · gyro" : ""), "small muted"));
  const act = el("div", undefined, "act-row");
  while (tdAct.firstChild) act.appendChild(tdAct.firstChild);
  if (act.childNodes.length) card.appendChild(act);
  return card;
}

function renderPlayers(st) {
  const c = st.cemu;
  if (c.ok) { dot("cemu-dot", "green"); $("cemu-text").textContent = "Cemu répond (" + c.time + ")"; }
  else { dot("cemu-dot", "red"); $("cemu-text").textContent = c.error; }
  $("raw").textContent = c.controllers.filter(x => x.type).map(x =>
    "Controller " + x.number + " : " + x.type + (x.gamepad_target ? " (gamepad)" : "") + " | " +
    (x.devices.map(d => d.name + (d.connected ? "" : " (pas connectée)")).join(", ") || "aucune manette")).join("\n");

  const cards = $("player-cards");     // onglets beta : une carte par joueur au lieu des lignes du tableau
  const key = JSON.stringify([st.players, st.free_places, st.waiting, !!cards]);
  if (busy || key === lastPlayers) return;
  lastPlayers = key;

  const body = $("players-body");
  body.textContent = "";
  if (cards) cards.textContent = "";
  const B = !!cards;                    // bêta : « GamePad » / « Wiimote N »
  const targets = st.players.filter(p => p.swappable).map(p => ({ place: p.place, label: B
      ? "avec " + slotName(p.place) + (p.name ? " (" + p.name + ")" : "") : "avec le joueur " + p.place + " (" + nameOf(p) + ")" }))
    .concat(st.free_places.filter(f => f.swappable).map(f => ({ place: f.place, label: B
      ? "vers " + slotName(f.place) + " (libre)" : "vers la place " + f.place + " (libre)" })))
    .sort((a, b) => a.place - b.place);
  if (!st.players.length) {
    const tr = el("tr");
    const td = el("td", c.ok ? "Aucun joueur connecté pour l'instant." : "—", "muted");
    td.colSpan = 5; tr.appendChild(td); body.appendChild(tr);
    if (cards) cards.appendChild(el("p", td.textContent, "muted"));
  }
  for (const p of st.players) {
    const tr = el("tr");
    const tdNum = el("td", undefined, "num"); tdNum.appendChild(el("span", B ? slotName(p.place) : "Joueur " + p.place, "pill")); tr.appendChild(tdNum);
    const tdName = el("td"); tdName.appendChild(nameInput(p)); tr.appendChild(tdName);
    tr.appendChild(el("td", p.kind + " — " + p.device + (p.motion ? " · gyro" : "")));
    const state = el("td");
    state.appendChild(el("span", undefined, "dot green"));
    state.appendChild(document.createTextNode(" connecté"));
    tr.appendChild(state);
    const act = el("td");
    const others = targets.filter(t => t.place !== p.place);
    if (p.swappable && others.length) {
      const sel = el("select");
      for (const t of others) { const o = el("option", t.label); o.value = t.place; sel.appendChild(o); }
      holdWhileFocused(sel);
      const b = el("button", "Changer de numéro");
      b.title = B ? "échanger " + slotName(p.place) + " avec la manette choisie" : "échanger le joueur " + p.place + " avec le joueur choisi";
      b.addEventListener("click", () => order(api.swap_players(p.place, parseInt(sel.value, 10))));
      act.appendChild(b); act.appendChild(document.createTextNode(" ")); act.appendChild(sel);
    } else if (p.gamepad) {
      act.appendChild(el("span", B ? "reste sur le GamePad" : "garde le numéro 1 (GamePad)", "muted"));
    }
    if (p.gamepad) {
      const b = el("button", "Reprendre le GamePad");
      b.title = "plus personne ne pilote le GamePad (la manette de ce joueur repasse en attente)";
      b.addEventListener("click", () => order(api.take_gamepad()));
      act.appendChild(document.createTextNode(" "));
      act.appendChild(b);
    }
    tr.appendChild(act);
    if (cards) cards.appendChild(playerCard(p, tr));   // memes elements (memes boutons, memes actions), ranges en carte
    else body.appendChild(tr);
  }

  const others = $("others");
  others.textContent = "";
  for (const w of st.waiting) {
    const line = el("p", undefined, "waiting");
    line.appendChild(el("span", undefined, "dot yellow"));
    line.appendChild(document.createTextNode(" "));
    if (w.fixed_name) line.appendChild(el("strong", nameOf(w)));
    else line.appendChild(nameInput(w));
    line.appendChild(document.createTextNode(" — " + w.device + " : " + (w.note || "connecté, pas encore dans la partie") + " "));
    const b = el("button", "Donner le GamePad", "primary");
    b.title = B ? "le GamePad sera piloté par cette manette" : "le joueur 1 (GamePad) sera piloté par cette manette";
    b.addEventListener("click", () => order(api.give_gamepad(w.key)));
    line.appendChild(b);
    others.appendChild(line);
  }
  for (const f of st.free_places) {
    const line = el("p", undefined, "free");
    line.appendChild(el("span", undefined, "dot gray"));
    line.appendChild(document.createTextNode((B ? " " + slotName(f.place) : " Place " + f.place) + " : libre (" + f.kind + ", " + f.reason + ")"));
    others.appendChild(line);
  }
}

// ---- pare-feu : les cases cochees sont gardees entre deux rafraichissements ----
const fwChecked = {};
let fwShown = "", fwCandidates = [];
function renderFirewall(f) {
  if (!f) return;
  const busyText = { scan: "lecture...", configure: "configuration (réponds à la fenêtre de Windows)...",
                     cleanup: "suppression (réponds à la fenêtre de Windows)..." }[f.busy] || "";
  $("fw-busy").textContent = busyText + (f.scan_time && !f.busy ? "lu à " + f.scan_time : "");
  $("fw-configure-btn").disabled = !!f.busy;
  $("fw-scan-btn").disabled = !!f.busy;
  renderFirewallNets(f.networks);
  const box = $("fw-rules");
  box.textContent = "";
  if (f.error) box.appendChild(el("p", f.error, "error"));
  for (const r of f.rules) {
    const p = el("p");
    p.appendChild(el("span", undefined, "dot " + (r.level === "ok" ? "green" : "yellow")));
    p.appendChild(document.createTextNode(" " + r.protocol + " " + r.port + " (" + r.use + ") : " + r.text));
    box.appendChild(p);
  }
  const m = f.message;
  $("fw-message").textContent = m ? m.time + "  " + m.message : "";
  $("fw-message").className = "small " + (m ? (m.ok ? "ok" : "error") : "");
  // liste des anciennes regles : redessinee seulement si elle change
  fwCandidates = f.candidates;
  const key = JSON.stringify([f.candidates.map(c => c.id), f.all_ok]);
  $("fw-clean-note").textContent = !f.candidates.length ? "Aucune." : (f.all_ok
    ? "Vérifie la liste : décoche ce que tu veux garder. Rien n'est supprimé sans ton clic et l'accord de Windows."
    : "D'abord « Configurer le pare-feu » : les règles du lanceur doivent être en place avant de supprimer les anciennes.");
  $("fw-clean-btn").disabled = !!f.busy || !f.all_ok || !f.candidates.length;
  if (key === fwShown) return;
  fwShown = key;
  const cbox = $("fw-candidates");
  cbox.textContent = "";
  for (const c of f.candidates) {
    if (!(c.id in fwChecked)) fwChecked[c.id] = true;
    const line = el("p", undefined, "small");
    const cb = el("input"); cb.type = "checkbox"; cb.checked = fwChecked[c.id]; cb.disabled = !f.all_ok;
    cb.addEventListener("change", () => { fwChecked[c.id] = cb.checked; });
    line.appendChild(cb);
    line.appendChild(document.createTextNode(" « " + c.name + " » — " + c.action + " " + (c.protocol || "") + " " +
      (c.ports || "tous les ports") + ", depuis " + c.remote + (c.program ? ", programme " + c.program : "") +
      (c.enabled ? "" : " (inactive)") + " — " + c.why));
    cbox.appendChild(line);
  }
}

// bêta (étape 5c) : réseaux autorisés calculés + champ « Réseaux en plus ». Sans bêta : f.networks absent, rien.
let fwNetsShown = "", fwExtraEditing = false;
let fwNoteOld = null;
function renderFirewallNets(n) {
  const box = $("fw-nets"), note = $("fw-note");
  if (fwNoteOld === null) fwNoteOld = note.textContent;
  note.textContent = n ? "Crée ou met à jour les règles du lanceur (réseaux ci-dessous seulement, jamais Internet). "
    + "Windows demande une fois l'autorisation (fenêtre Oui / Non)." : fwNoteOld;
  if (!n) { if (fwNetsShown) { box.textContent = ""; fwNetsShown = ""; } return; }
  const key = JSON.stringify(n);
  if (key === fwNetsShown || fwExtraEditing) return;
  fwNetsShown = key;
  box.textContent = "";
  const p = el("p", undefined, "small");
  const parts = n.lan.map(x => x.net + " (réseau local, " + x.from + ")")
    .concat(n.wireguard.map(x => x.net + " (WireGuard, " + x.from + ")"))
    .concat((n.tailscale || []).map(x => x.net + " (Tailscale, seulement par la carte " + x.from + ")"))
    .concat(n.extra.filter(x => !n.lan.concat(n.wireguard).some(y => y.net === x)).map(x => x + " (en plus)"));
  p.textContent = "Réseaux autorisés : " + (parts.length ? parts.join(", ")
    : "aucun détecté (rien ne sera ouvert : ajoute un réseau en plus)") + ". Jamais Internet.";
  box.appendChild(p);
  if (n.error) box.appendChild(el("p", n.error, "small error"));
  const line = el("p", undefined, "small");
  line.appendChild(document.createTextNode("Réseaux en plus (ex. WireGuard sur la box : 10.6.0.0/24) : "));
  const inp = el("input"); inp.type = "text"; inp.size = 34; inp.value = n.extra.join(", ");
  inp.addEventListener("focus", () => { fwExtraEditing = true; });
  inp.addEventListener("blur", () => { fwExtraEditing = false; });
  const btn = el("button", "Enregistrer");
  btn.addEventListener("mousedown", e => e.preventDefault());
  btn.addEventListener("click", () => { fwExtraEditing = false; fwNetsShown = ""; order(api.firewall_set_extra(inp.value)); });
  line.appendChild(inp); line.appendChild(document.createTextNode(" ")); line.appendChild(btn);
  box.appendChild(line);
}

function firewallCleanup() {
  const chosen = fwCandidates.filter(c => fwChecked[c.id]);
  if (!chosen.length) { showReply({ ok: false, message: "aucune règle cochée" }); return; }
  const list = chosen.map(c => "- " + c.name + " (" + c.why + ")").join("\n");
  if (confirm("Supprimer ces " + chosen.length + " règle(s) du pare-feu ?\n\n" + list)) order(api.firewall_cleanup(chosen.map(c => c.id)));
}

// ---- Mes manettes (sc2dsu sur ce PC) ----
let localOurs = false, localRunning = false;
function renderLocal(l) {
  if (!l) return;
  localOurs = !!l.ours; localRunning = l.sc2dsu_up !== undefined ? !!l.sc2dsu_up : !!l.running;   // sc2dsu ouvert
  const lv = { ok: "green", wait: "yellow", error: "red", off: "gray" };
  dot("local-sc2-dot", lv[l.sc2dsu.level]); $("local-sc2-text").textContent = l.sc2dsu.text;
  $("local-sc2-text").className = l.sc2dsu.level === "error" ? "error" : "";
  dot("local-pad-dot", lv[l.pad.level]); $("local-pad-text").textContent = l.pad.text;
  if (l.xbox && $("local-xbox-text")) { dot("local-xbox-dot", lv[l.xbox.level]); $("local-xbox-text").textContent = l.xbox.text; }
  $("local-btn").textContent = localOurs ? "Arrêter sc2dsu" : "Démarrer sc2dsu";
  $("local-btn").disabled = localRunning && !localOurs;      // lance a la main : on ne le ferme pas
  $("local-take-btn").disabled = !(l.pads && l.pads.length);
}

function renderSession(st) {
  const s = st.session;
  if (!s) return;
  $("session-code").textContent = s.code.slice(0, 3) + " " + s.code.slice(3);
  const names = {};
  for (const f of ((st.roles || {}).friends || [])) names[f.addr] = f.name;
  dot("admitted-dot", s.admitted.length ? "green" : "gray");
  $("admitted-text").textContent = s.admitted.length ? s.admitted.map(ip => (names[ip] ? names[ip] + " (" + ip + ")" : ip)).join(", ") : "aucun";
  const refused = s.refused.map(r => r.addr + " (" + r.why + ")");
  const r = st.relay || {};
  if (r.not_admitted) refused.push(r.not_admitted.split(":")[0] + " (manette DSU sans code)");
  for (const ip of ((st.roles || {}).stream_refused || [])) refused.push(ip + " (diffusion sans code)");
  // Wiimotes reseau : Cemu jette les paquets des adresses non admises (case cochee)
  const p = st.protect || {}, c = p.cemu;
  const box = $("protect-wiimotes");
  if (document.activeElement !== box) box.checked = !!p.on;
  let t = "";
  if (!st.cemu || !st.cemu.ok) t = "(Cemu ne répond pas)";
  else if (p.error && !c) t = "— ce Cemu.exe ne sait pas encore protéger les Wiimotes";
  else if (p.error) t = "— Cemu : " + p.error;
  else if (!c) t = "— ce Cemu.exe ne sait pas encore protéger les Wiimotes";
  else if (c.mode === "disabled") t = "— Wiimotes réseau désactivées dans Cemu (lancé sans CEMU_NETWIIMOTE)";
  else if (c.mode === "open") t = "— Cemu : ouvertes à tous";
  else {
    t = "— Cemu : protégées (" + (c.allow.length ? c.allow.join(", ") : "aucun ami") + " + ce PC)";
    if (c.rejected) t += ", " + c.rejected + " paquet(s) refusé(s)";
    if (c.last_rejected) refused.push(c.last_rejected + " (Wiimote sans code)");
  }
  $("protect-text").textContent = t;
  $("refused-text").textContent = refused.length ? "Refusés : " + refused.join(", ") : "";
}

// bêta : case « Vibrations », sous la protection des Wiimotes. Créée seulement quand le moteur donne st.rumble (bêta) ;
// retirée sinon : bêta décochée, l'écran reste celui d'avant.
// bêta : message unique du moteur au premier lancement (« Tes profils de manettes Cemu ont été sauvegardés dans … »)
let cemuBackupShown = null;
function showCemuBackup(st) {
  const b = st.cemu_backup;
  if (!b || b.time === cemuBackupShown) return;
  cemuBackupShown = b.time;
  showReply(b);
}

function renderRumble(st) {
  const r = st.rumble;
  let row = $("rumble-row");
  if (!r) { if (row) row.remove(); return; }
  if (!row) {
    row = document.createElement("p");
    row.id = "rumble-row";
    const lab = document.createElement("label"), box = document.createElement("input");
    box.type = "checkbox"; box.id = "rumble-on";
    lab.append(box, document.createTextNode(" Vibrations"));
    const txt = document.createElement("span"); txt.id = "rumble-text"; txt.className = "small muted"; txt.style.display = "none";
    const help = document.createElement("span"); help.className = "small muted rumble-help";
    help.textContent = "Fait vibrer les Wiimotes de tes amis dans les jeux.";
    help.style.display = "block";                      // sous la case : état (s'il y en a un), puis l'explication
    row.append(lab, txt, help);
    $("protect-wiimotes").closest("p").after(row);
    box.addEventListener("change", ev => order(api.set_rumble_on(ev.target.checked)));
  }
  const box = $("rumble-on");
  if (document.activeElement !== box) box.checked = !!r.on;
  const t = $("rumble-text");
  let text = "", bad = false;
  if (r.old_cemu) { text = "Cemu à mettre à jour"; bad = true; }
  else if (!st.cemu || !st.cemu.ok) text = "(Cemu ne répond pas)";
  else if (r.error) { text = "— Cemu : " + r.error; bad = true; }
  t.textContent = text;
  t.style.display = text ? "block" : "none";
  t.className = "small " + (bad ? "error" : "muted");
}

function renderRelay(r) {
  relayRunning = !!r.running;
  $("relay-btn").textContent = relayRunning ? "Arrêter" : "Démarrer";
  $("relay-btn").className = relayRunning ? "primary warn" : "primary";
  if (!relayRunning) {
    $("relay-text").textContent = r.error ? "arrêté : " + r.error : "arrêté";
    $("relay-text").className = r.error ? "error" : "";
    dot("agent-dot"); $("agent-text").textContent = "Ami : -";
    dot("relay-cemu-dot"); $("relay-cemu-text").textContent = "Cemu (côté relais) : -";
    $("relay-stats").textContent = "";
    return;
  }
  $("relay-text").textContent = "démarré (ami sur " + r.listen + ", Cemu sur " + r.cemu_addr + ", manette DSU " + r.slot + ")";
  $("relay-text").className = "";
  const wait = (r.waiting || []).length ? " — en attente : " + r.waiting.join(", ") : "";
  if (r.agent_alive) { dot("agent-dot", "green"); $("agent-text").textContent = "Ami actif (sa manette va à Cemu) : " + r.agent + wait; }
  else if (wait) { dot("agent-dot", "yellow"); $("agent-text").textContent = "Ami actif silencieux" + (r.agent ? " (" + r.agent + ")" : "") + wait; }
  else if (r.agent) { dot("agent-dot", "red"); $("agent-text").textContent = "Ami silencieux depuis 3 s (" + r.agent + ")"; }
  else { dot("agent-dot", "yellow"); $("agent-text").textContent = "En attente de l'ami (dsu_agent.py)"; }
  if (r.cemu_alive) { dot("relay-cemu-dot", "green"); $("relay-cemu-text").textContent = "Cemu lit la manette de l'ami"; }
  else { dot("relay-cemu-dot", "yellow"); $("relay-cemu-text").textContent = "Cemu ne lit pas encore la manette de l'ami (profil DSU 127.0.0.1:26761 ?)"; }
  let s = "ami → Cemu : " + r.packets_to_cemu + " paquets | Cemu → ami : " + r.packets_to_friend +
          " paquets | numéro DSU vu chez l'ami : " + (r.seen_slots.length ? r.seen_slots.join(", ") : "aucun");
  if (r.seen_slots.length && r.seen_slots.indexOf(r.friend_slot) < 0)
    s += "  (attention : sc2dsu n'envoie pas le numéro " + r.friend_slot + ")";
  $("relay-stats").textContent = s;
}

function renderGame(st) {
  const g = st.game || {};
  $("game-text").textContent = g.name ? "Jeu en cours : " + g.name : "Aucun jeu";
  const btn = $("close-game-btn");
  btn.disabled = !g.name || !!g.closing;
  btn.textContent = g.closing ? "Fermeture en cours…" : "Fermer le jeu";
  const msg = $("game-msg");
  const res = g.result;
  if (g.closing) {
    msg.textContent = "fermeture du jeu en cours (jusqu'à 20 s)…";
    msg.className = "small";
  } else if (res) {
    msg.textContent = res.message;
    msg.className = "small " + (res.level === "ok" ? "ok" : "error");
  }
  const force = $("force-close-btn");
  force.className = (!g.closing && res && res.need_force && g.name) ? "" : "hidden";
}

async function closeGame(force) {
  $("close-game-btn").disabled = true;
  $("force-close-btn").className = "hidden";
  const r = await api.close_game(force);   // rend la main tout de suite, le resultat arrive par get_state
  if (!r.ok) showReply(Object.assign({ time: new Date().toLocaleTimeString() }, r));
  refresh();
}

// ---- diffusion des ecrans (seulement si le module emulateur sait le faire) ----
const LEVEL_DOT = { ok: "green", wait: "yellow", error: "red", off: "gray" };
let streamEnabled = false, monitorsShown = "";

function setLine(dotId, textId, s) { dot(dotId, LEVEL_DOT[s.level] || "gray"); $(textId).textContent = s.text; }

function renderStream(st) {
  const show = (st.features || []).indexOf("screens") >= 0 && st.stream;
  $("stream-section").className = show ? "" : "hidden";
  if (!show) return;
  const s = st.stream;
  streamEnabled = s.enabled;
  $("stream-btn").textContent = s.enabled ? "Arrêter la diffusion" : "Démarrer la diffusion";
  $("stream-btn").className = s.enabled ? "primary warn" : "primary";
  // liste des ecrans : redessinee seulement si elle change (sinon on ne peut pas choisir)
  const key = JSON.stringify([s.monitors, s.monitor]);
  if (key !== monitorsShown && document.activeElement !== $("stream-monitor")) {
    monitorsShown = key;
    const sel = $("stream-monitor");
    sel.textContent = "";
    const opts = [{ v: 0, t: "là où elle est" }].concat((s.monitors.length ? s.monitors : [{ number: 1 }, { number: 2 }]).map(m =>
      ({ v: m.number, t: m.number + (m.width ? " (" + m.width + "x" + m.height + (m.primary ? ", principal" : "") + ")" : "") })));
    for (const o of opts) { const e = el("option", o.t); e.value = o.v; if (o.v === s.monitor) e.selected = true; sel.appendChild(e); }
  }
  setLine("stream-tools-dot", "stream-tools-text", s.tools);
  setLine("stream-server-dot", "stream-server-text", s.server);
  const box = $("stream-screens");
  // liste « Qualité maximale » ouverte : on ne redessine pas CE bloc (sinon elle se referme), mais le reste de la page
  // continue d'etre mis a jour (avant : un "return" ici gelait tout l'affichage tant que la liste gardait le focus)
  const frozen = box.contains(document.activeElement) && document.activeElement.tagName === "SELECT";
  if (!frozen) box.textContent = "";
  for (const scr of (frozen ? [] : s.screens)) {
    const w = el("p"); w.appendChild(el("span", undefined, "dot " + (LEVEL_DOT[scr.window.level] || "gray")));
    w.appendChild(document.createTextNode(" Fenêtre " + scr.label + " : " + scr.window.text + " "));
    if (s.enabled && scr.can_open && scr.window.level !== "ok") {
      const b = el("button", "Ouvrir la fenêtre " + scr.label);
      b.addEventListener("click", () => order(api.stream_reopen(scr.id)));
      w.appendChild(b);
    }
    box.appendChild(w);
    const e = el("p"); e.appendChild(el("span", undefined, "dot " + (LEVEL_DOT[scr.encoder.level] || "gray")));
    e.appendChild(document.createTextNode(" Capture " + scr.label + " : " + scr.encoder.text));
    box.appendChild(e);
    // qualite maximale autorisee (selon ce que ce PC peut encoder) ; chaque ami choisit la sienne en dessous
    const mx = el("p", "Qualité maximale " + scr.label + " : ");
    const ms = el("select");
    for (const q of scr.max_choices) { const x = el("option", q.label); x.value = q.id; x.selected = q.id === scr.max; ms.appendChild(x); }
    ms.addEventListener("change", ev => { ev.target.blur(); order(api.stream_max_quality(scr.id, ev.target.value)); });
    mx.appendChild(ms);
    box.appendChild(mx);
    for (const enc of scr.encodings) {             // un encodage par qualite demandee, partage entre amis
      const p = el("p"); p.appendChild(el("span", undefined, "dot " + (LEVEL_DOT[enc.state.level] || "gray")));
      const who = enc.asked_by.length ? enc.asked_by.join(", ") : "plus personne (arrêt dans 10 s)";
      p.appendChild(document.createTextNode("  " + enc.quality + " : " + enc.state.text + " — pour " + who +
        " — " + enc.viewers.length + " spectateur(s), " + enc.mbps.toFixed(1) + " Mbit/s envoyés" +
        (enc.capture_size ? " — " + enc.capture_size.replace("envoyee", "envoyée").replace("reduction", "réduction").replace("fenetre", "fenêtre") : "")));
      box.appendChild(p);
    }
    if (scr.audio) {
      const a = el("p"); a.appendChild(el("span", undefined, "dot " + (LEVEL_DOT[scr.audio.level] || "gray")));
      a.appendChild(document.createTextNode(" Son " + scr.label + " : " + scr.audio.text));
      box.appendChild(a);
    }

    if (scr.open_message) box.appendChild(el("p", "Dernière réponse de l'émulateur : " + scr.open_message, "small muted"));
  }
  if (s.enabled && !frozen) box.appendChild(el("p", "Débit envoyé en ce moment (tous les spectateurs) : " +
    (s.total_mbps || 0).toFixed(1) + " Mbit/s" + (s.gpu ? " — carte graphique " + s.gpu.gpu.toFixed(0) + " %, encodeur NVENC " +
    s.gpu.nvenc.toFixed(0) + " % (" + s.gpu.sessions + " encodage(s), tous programmes)" : ""), "small muted"));
  $("stream-notes").textContent = (s.notes || []).join(" ; ");
  const r = st.roles || {};
  // un autre lanceur hote garde le canal des roles (ou la diffusion) : message en haut de la page
  const other = [r.error || ""].concat(s.notes || []).find(t => t.indexOf("un autre lanceur hote") >= 0);
  $("other-host").textContent = other ? "⚠ " + other.charAt(0).toUpperCase() + other.slice(1) : "";
  $("other-host").classList.toggle("hidden", !other);
  if (r.error) { dot("roles-dot", "red"); $("roles-text").textContent = r.error; }
  else if (!r.friends || !r.friends.length) { dot("roles-dot", "gray"); $("roles-text").textContent = "aucun (port TCP " + r.port + ")"; }
  else {
    dot("roles-dot", "green");
    $("roles-text").textContent = r.friends.map(f => (f.name || "?") + " (" + f.addr + ")" + (f.gamepad ? " — a le GamePad" : "")).join(", ");
  }
}

// 5c : ligne discrete sur la signature de ce lanceur (aucun bouton, aucun blocage)
function renderSignature(s) {
  const p = $("signature-line");
  if (!p) return;
  if (!s) { p.textContent = ""; p.className = "small muted hidden"; return; }
  if (s.etat === "officielle") { p.textContent = "Version officielle signée (" + s.version + ")"; p.className = "small muted"; }
  else if (s.etat === "fausse") { p.textContent = "Signature invalide"; p.title = s.raison || ""; p.className = "small error"; }
  else { p.textContent = "Version de test (non signée)"; p.className = "small muted"; }
}

async function refresh() {
  const st = await api.get_state();
  renderSignature(st.signature);
  renderRelay(st.relay);
  renderSession(st);
  renderRumble(st);
  showCemuBackup(st);
  renderFirewall(st.firewall);
  renderLocal(st.local);
  renderPlayers(st);
  renderGame(st);
  renderStream(st);
  if (typeof NWTabs !== "undefined") NWTabs.hostState(st);   // onglets beta : places GamePad / Wiimote (rien si decoche)
}

async function installCemuProfiles() {           // beta (etape 9A) : seulement au clic
  const btn = $("cemu-profiles-btn"), msg = $("cemu-profiles-msg");
  btn.disabled = true;
  try {
    const r = await api.host_install_cemu_profiles();
    msg.textContent = r.message;
    msg.className = "small " + (r.ok ? "ok" : "error");
  } finally { btn.disabled = false; }
}

// « Chercher les Wiimotes » (page hote) : verification seulement, rien n'est connecte ni modifie
async function hostSearchWiimotes() {
  const btn = $("host-search-btn"), msg = $("host-search-text");
  btn.disabled = true;
  msg.textContent = "Recherche...";
  msg.className = "small";
  try {
    const r = await api.host_wiimote_check();
    msg.textContent = r.text;
    msg.className = "small " + (r.ok && (r.bar || r.wiimote) ? "ok" : (r.ok ? "" : "error"));
  } catch (e) {
    msg.textContent = "recherche impossible";
    msg.className = "small error";
  } finally { btn.disabled = false; }
}

window.addEventListener("pywebviewready", () => {
  api = window.pywebview.api;
  $("host-search-btn").addEventListener("click", hostSearchWiimotes);
  $("local-btn").addEventListener("click", () => order(localOurs ? api.local_pad_stop() : api.local_pad_start()));
  $("local-take-btn").addEventListener("click", () => order(api.take_gamepad_local()));
  $("fw-configure-btn").addEventListener("click", () => order(api.firewall_configure()));
  $("fw-scan-btn").addEventListener("click", () => order(api.firewall_scan()));
  $("fw-clean-btn").addEventListener("click", firewallCleanup);
  $("cemu-profiles-btn").addEventListener("click", installCemuProfiles);
  $("protect-wiimotes").addEventListener("change", ev => order(api.protect_wiimotes(ev.target.checked)));
  $("new-code-btn").addEventListener("click", () => {
    if (confirm("Nouveau code ? Les amis déjà connectés devront taper le nouveau code.")) order(api.new_session_code());
  });
  $("relay-btn").addEventListener("click", () => order(relayRunning ? api.stop_relay() : api.start_relay()));
  $("close-game-btn").addEventListener("click", () => closeGame(false));
  $("stream-btn").addEventListener("click", () => order(api.stream_enable(!streamEnabled)));
  $("stream-monitor").addEventListener("change", ev => order(api.stream_monitor(parseInt(ev.target.value, 10))));
  $("force-close-btn").addEventListener("click", () => closeGame(true));
  refresh();
  setInterval(refresh, 1000);
});
