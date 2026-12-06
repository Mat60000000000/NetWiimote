// Premier lancement guide (ui/bienvenue.html) : 1 role, 2 reglages de l'ami (l'hote passe directement au test),
// 3 test (hote : host_check ; ami : test existant « Tester ma connexion et mon PC »), puis la page du role.
// Le role n'est enregistre qu'a la fin (« C'est pret » ou « Passer ») : si la fenetre est fermee avant, le guide revient.
// « Passer » et « C'est pret » enregistrent config/premier_lancement.json {"fait": true} (firstrun_done).
// bienvenue.html?refaire=1 (etape D, bouton « Refaire le test » de l'onglet Avance, beta) : directement le test, avec
// le role deja enregistre ; rien n'est ecrit (ni role, ni premier_lancement.json) ; « Retour » et « C'est pret »
// ramenent a la page du role. Sans role enregistre : le guide normal.
// BETA COCHEE (seulement) : guide a 5 etapes : 1 role, 2 « Mon materiel » (mon_materiel.html?guide=1), 3 « Ce qu'il me
// manque » (ce_qui_manque.html?guide=1), 4 reglages de l'ami (l'hote passe), 5 test (filtre par le materiel coche).
// Les pages 2 et 3 reviennent ici par bienvenue.html?guide=1&etape=1|4 ou &passer=1 ; le role choisi (et le mode
// essai) voyagent dans sessionStorage (rien d'ecrit sur le disque). bienvenue.html?refaire=1&complet=1 (bouton
// « Revoir tout le guide (essai) », beta) : tout le guide, rien n'est enregistre (ni role, ni premier_lancement.json,
// ni reglages de l'ami) ; seules les reponses de « Mon materiel » sont gardees, comme sur cette page.
// Beta decochee : exactement le guide a 3 etapes d'avant.
const $ = id => document.getElementById(id);
const PAGES = { host: "index.html", friend: "friend.html" };
let api = null, role = null, step = 1, testing = false, hostReport = "";
let maskAllowed = false;                                 // etape 10 : case « Masquer les adresses » (beta seulement)
let retest = new URLSearchParams(location.search).has("refaire");
const GQ = new URLSearchParams(location.search);
let beta = false, complet = GQ.has("complet"), savedRole = null;
const GKEY = "nw_guide";
function guideMode() { return beta && (!retest || complet); }
function guideSave() { try { sessionStorage.setItem(GKEY, JSON.stringify({ role, retest, complet, savedRole })); } catch (e) { /* rien */ } }
function guideLoad() { try { return JSON.parse(sessionStorage.getItem(GKEY) || "null"); } catch (e) { return null; } }
function guideLabels() {
  const L = { s1: "Étape 1/5", s2: "Étape 4/5", s3: "Étape 5/5" };
  for (const k in L) $(k).querySelector(".step-no").textContent = L[k] + (retest ? " · essai, rien n'est enregistré" : "");
}
async function prefillFriend() {
  const st = await call("friend_get_state");
  const s = (st && st.settings) || {};
  if (!$("host").value) $("host").value = s.host || "";
  if (!$("pseudo").value) $("pseudo").value = s.pseudo || "";
  if (!$("code").value) $("code").value = s.code || "";
}

function msg(t, cls) { const m = $("msg"); m.textContent = t || ""; m.className = "msg " + (cls || "err"); }
async function call(name, ...args) {
  try { return await api[name](...args); } catch (e) { return { ok: false, message: String(e && e.message || e) }; }
}

function show(n) {
  step = n;
  for (const k of [1, 2, 3]) $("s" + k).classList.toggle("hidden", k !== n);
  $("back-btn").classList.toggle("hidden", n === 1 && !retest);
  const next = $("next-btn");
  next.textContent = n === 3 ? "C'est prêt" : "Suivant";
  next.disabled = n === 1 ? !role : (n === 3 ? testing : false);
  msg("");
  window.scrollTo(0, 0);
}

function pick(r) {
  role = r;
  $("card-host").setAttribute("aria-pressed", String(r === "host"));
  $("card-friend").setAttribute("aria-pressed", String(r === "friend"));
  $("next-btn").disabled = false;
}

function fields() {
  return { host: $("host").value.trim(), pseudo: $("pseudo").value.trim(), code: $("code").value.trim() };
}
async function saveFriend() {
  const f = fields();
  return call("friend_save", f.host, f.pseudo, null, null, f.code);
}

// ---- etape 3 : le test ----
const LEVEL_WORD = { ok: "ok", warn: "à regarder", error: "problème" };
async function renderLines(all, report) {
  const box = $("test-lines");
  // beta (etape 7) : seulement les lignes du materiel coche dans « Mon materiel » ; sinon toutes (test_filtre.js)
  const lines = window.NWTestFiltre ? await window.NWTestFiltre.apply(all, box) : all;
  box.textContent = "";
  const n = { ok: 0, warn: 0, error: 0 };
  for (const l of lines || []) {
    if (n[l.level] !== undefined) n[l.level]++;
    const row = document.createElement("div"); row.className = "tline";
    const dot = document.createElement("span"); dot.className = "tdot " + (l.level || "");
    dot.title = LEVEL_WORD[l.level] || "info";
    const body = document.createElement("div"); body.className = "tbody";
    const t = document.createElement("span"); t.className = "ttitle"; t.textContent = l.title;
    const x = document.createElement("span"); x.className = "ttext"; x.textContent = l.text;
    body.append(t, x);
    if (l.action) { const a = document.createElement("span"); a.className = "tdo"; a.textContent = "→ Fais ceci : " + l.action; body.append(a); }
    row.append(dot, body);
    box.append(row);
  }
  const s = $("summary");
  s.textContent = "";
  for (const [k, word] of [["ok", "ok"], ["warn", "à regarder"], ["error", "problème" + (n.error > 1 ? "s" : "")]]) {
    const sp = document.createElement("span");
    const d = document.createElement("span"); d.className = "tdot " + k; d.style.marginTop = "0";
    sp.append(d, document.createTextNode(n[k] + " " + word));
    s.append(sp);
  }
  s.classList.remove("hidden");
  $("red-note").classList.toggle("hidden", n.error === 0);
  $("raw").textContent = report || "";
  $("raw-box").classList.toggle("hidden", !report);
  $("copy-btn").classList.toggle("hidden", !report);
  $("mask-label").classList.toggle("hidden", !report || !maskAllowed);
}

function testing_(on, text) {
  testing = on;
  $("retest-btn").disabled = on;
  $("next-btn").disabled = on && step === 3;
  $("test-status").textContent = text || "";
}

async function runHostTest() {
  testing_(true, "Test en cours (quelques secondes)...");
  const r = await call("host_check");
  hostReport = (r && r.report) || "";
  renderLines((r && r.lines) || [{ level: "warn", title: "Test du PC", text: (r && r.message) || "test impossible",
                                    action: "refais le test plus tard (Avancé)" }], hostReport);
  testing_(false, "");
}

// decodage H.264 annonce par WebView2 (meme mesure que la page ami)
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

const sleep = ms => new Promise(r => setTimeout(r, ms));
async function runFriendTest() {
  testing_(true, "Test en cours (environ 20 s)...");
  const before = await call("friend_get_state");
  const prev = before && before.nettest && before.nettest.result;
  const prevKey = prev ? prev.time + prev.report : null;
  const f = fields();
  const r = await call("friend_test", f.host, f.code, await decodeInfo());
  if (r && r.ok === false) {
    renderLines([{ level: "error", title: "Test", text: r.message || "test impossible", action: "vérifie l'adresse de l'hôte (Retour)" }], "");
    testing_(false, "");
    return;
  }
  for (let i = 0; i < 240; i++) {                          // au plus 2 min
    await sleep(500);
    const st = await call("friend_get_state");
    const t = st && st.nettest;
    if (!t) continue;
    if (t.busy) { $("test-status").textContent = t.progress || "Test en cours..."; continue; }
    const res = t.result;
    if (res && res.time + res.report !== prevKey) {
      renderLines(res.lines, res.report);
      testing_(false, "");
      return;
    }
  }
  testing_(false, "Le test ne répond pas : tu peux continuer et le refaire plus tard (Avancé).");
}

function startTest() {
  $("s3-title").textContent = role === "host" ? "On teste ton PC" : "On teste ta connexion et ton PC";
  $("s3-lead").textContent = role === "host"
    ? "Rien à régler côté hôte : je vérifie le pare-feu, Cemu NetWiimote, tes outils et tes manettes."
    : "Je vérifie que l'hôte répond, ton code, la qualité de ta connexion, ton PC, Python et tes manettes.";
  $("summary").classList.add("hidden");
  $("test-lines").textContent = "";
  $("red-note").classList.add("hidden");
  $("copy-btn").classList.add("hidden");
  $("mask-label").classList.add("hidden");
  $("raw-box").classList.add("hidden");
  return role === "host" ? runHostTest() : runFriendTest();
}

// ---- fin : C'est pret / Passer ----
async function finish() {
  if (retest) { location.href = PAGES[savedRole || role]; return; }       // refaire le test : rien n'est ecrit
  await call("firstrun_done");
  if (role) await call("set_role", role);
  location.href = role ? PAGES[role] : "start.html";
}

async function next() {
  if (step === 1) {
    if (!role) return;
    if (guideMode()) { guideSave(); location.href = "mon_materiel.html?guide=1&role=" + role; return; }
    if (role === "friend") {
      const st = await call("friend_get_state");
      const s = (st && st.settings) || {};
      if (!$("host").value) $("host").value = s.host || "";
      if (!$("pseudo").value) $("pseudo").value = s.pseudo || "";
      if (!$("code").value) $("code").value = s.code || "";
      show(2);
      $("host").focus();
    } else {
      show(3);
      startTest();
    }
  } else if (step === 2) {
    if (!fields().host) { msg("Tape l'adresse que l'hôte t'a donnée (ou clique « Passer »)."); $("host").focus(); return; }
    if (!retest) await saveFriend();              // essai du guide (beta) : les reglages de l'ami ne sont pas ecrits
    show(3);
    startTest();
  } else {
    finish();
  }
}

window.addEventListener("pywebviewready", async () => {
  api = window.pywebview.api;
  $("card-host").addEventListener("click", () => pick("host"));
  $("card-friend").addEventListener("click", () => pick("friend"));
  $("next-btn").addEventListener("click", next);
  $("back-btn").addEventListener("click", () => {
    if (retest && (!guideMode() || step === 1)) { location.href = PAGES[savedRole || role]; return; }
    if (testing) return;
    if (guideMode() && (step === 2 || (step === 3 && role === "host"))) {          // retour a « Ce qu'il me manque »
      guideSave(); location.href = "ce_qui_manque.html?guide=1&role=" + role; return;
    }
    show(step === 3 && role === "friend" ? 2 : 1);
  });
  $("skip-btn").addEventListener("click", async () => {
    if (step >= 2 && role === "friend" && !retest) await saveFriend();
    finish();
  });
  $("retest-btn").addEventListener("click", () => { if (!testing) startTest(); });
  call("report_mask_get").then(r => {                   // trois cases IP / MAC / pseudo : config local ; beta seulement
    for (const k of ["ip", "mac", "pseudo"]) $("mask-" + k).checked = !!(r && r[k]);
    maskAllowed = !!(r && r.beta);
    $("mask-label").classList.toggle("hidden", !maskAllowed || $("copy-btn").classList.contains("hidden"));
  });
  for (const k of ["ip", "mac", "pseudo"]) $("mask-" + k).addEventListener("change", async ev => {
    await call("report_masks_set", k, ev.target.checked);
    if (testing) return;
    if (role === "host") {
      const r = await call("host_check_last");
      if (r) { hostReport = r.report || ""; renderLines(r.lines, r.report); }
    } else {
      const st = await call("friend_get_state");
      const res = st && st.nettest && st.nettest.result;
      if (res) renderLines(res.lines, res.report);
    }
  });
  $("copy-btn").addEventListener("click", async () => {
    const r = role === "host" ? await call("host_copy_report", hostReport) : await call("friend_copy_report");
    msg((r && r.message) || "", r && r.ok ? "warn" : "err");
  });
  for (const id of ["host", "pseudo", "code"])
    $(id).addEventListener("keydown", ev => { if (ev.key === "Enter") next(); });
  const b = await call("beta_get");
  beta = !!(b && b.beta === true);
  if (beta && GQ.get("guide") === "1") return resumeGuide();
  if (retest) startRetest(); else if (guideMode()) guideLabels();
});

// beta : retour dans le guide depuis « Mon materiel » / « Ce qu'il me manque »
async function resumeGuide() {
  const g = guideLoad() || {};
  retest = !!g.retest; complet = !!g.complet; savedRole = g.savedRole || null;
  if (g.role === "host" || g.role === "friend") pick(g.role);
  guideLabels();
  if (GQ.get("passer") === "1") { finish(); return; }
  if (GQ.get("etape") === "4" && role) {
    if (role === "friend") { await prefillFriend(); show(2); $("host").focus(); }
    else { show(3); startTest(); }
    return;
  }
  show(1);
}

async function startRetest() {
  const r = await call("get_role");
  if (r !== "host" && r !== "friend") { retest = false; if (guideMode()) guideLabels(); return; }   // pas de role : guide normal
  role = r; savedRole = r;
  if (complet && beta) {                        // « Revoir tout le guide (essai) » : depuis le choix du role
    pick(r); guideLabels(); show(1); return;
  }
  if (role === "friend") {
    const st = await call("friend_get_state");
    const s = (st && st.settings) || {};
    $("host").value = s.host || ""; $("pseudo").value = s.pseudo || ""; $("code").value = s.code || "";
  }
  $("s3").querySelector(".step-no").textContent = "Refaire le test";
  $("back-btn").textContent = "Retour à ma page";
  $("skip-btn").classList.add("hidden");
  show(3);
  startTest();
}
