// Onglets « Ma partie » / « Avancé » (mode bêta seulement, pages hôte et ami). Les sections EXISTANTES sont déplacées
// (rien n'est recopié ni changé : leurs boutons et leurs mises à jour restent les mêmes). Une marque est laissée à la
// place d'origine de chaque élément déplacé : case bêta décochée -> tout est remis exactement où c'était, onglets et
// profil enlevés = l'ancien écran.
// Sections : attribut data-tab="game" (Ma partie) ou "adv" (Avancé) dans index.html / friend.html.
// Pas de réseau : « Mon profil » montre seulement le profil de la personne devant l'écran (NWProfile, profil.js).
const NWTabs = (() => {
  const isHost = !!document.getElementById("players-body");
  let active = false, built = [], marks = [], current = "game", lastState = null, wasJoined = false, joinTimer = null;
  // ami (morceau B) : bloc « Rejoindre » replié une fois connecté ; une ligne courte avec « Quitter » le remplace
  const fold = { bar: null, sec: null, text: null, toggle: null, pywarn: null, userOpen: false };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function move(node, into) {                        // déplace en laissant une marque à la place d'origine
    const mark = document.createComment("nw-tab");
    node.parentNode.insertBefore(mark, node);
    marks.push([mark, node]);
    into.appendChild(node);
  }

  function show(tab) {
    current = tab;
    for (const b of document.querySelectorAll(".tab-btn")) b.classList.toggle("active", b.dataset.tab === tab);
    for (const p of document.querySelectorAll(".tab-panel")) p.classList.toggle("hidden", p.dataset.tab !== tab);
  }

  // ---- hôte : GamePad + places Wiimote 1 à 4 sur une ligne (lu dans l'état déjà affiché, rien de nouveau)
  let placesKey = "";
  function renderPlaces(st) {
    const row = document.getElementById("nw-places");
    if (!row || !st) return;
    // état incomplet (Cemu ne répond pas, se réinitialise) : on garde l'affichage d'avant
    if (st.cemu && !st.cemu.ok && row.childNodes.length) return;
    const players = st.players || [], free = st.free_places || [];
    const key = JSON.stringify([players.map(p => [p.place, p.key, p.name, p.default_name, p.device]), free.map(f => f.place)]);
    if (key === placesKey && row.childNodes.length) return;     // rien n'a changé : tuiles (et dessins) gardées
    placesKey = key;
    row.textContent = "";
    for (let place = 1; place <= 5; place++) {
      const p = players.find(x => x.place === place), f = free.find(x => x.place === place);
      const tile = el("div", "place-tile" + (p ? " busy" : ""));
      tile.dataset.place = place;                     // étape 5 : photo et couleur du joueur (players_view.js)
      tile.appendChild(el("div", "place-title", place === 1 ? "GamePad" : "Wiimote " + (place - 1)));
      if (p) {
        // même vocabulaire que les cartes : pas de « Joueur N » (le titre dit déjà « Wiimote N »)
        tile.appendChild(el("div", "place-name", p.name || (/^Joueur \d+$/.test(p.default_name || "") ? "sans pseudo" : p.default_name)));
        tile.appendChild(el("div", "small muted", p.device));
      } else {
        tile.appendChild(el("div", "small muted", f ? "libre" : "désactivée"));
      }
      row.appendChild(tile);
    }
  }

  function build() {
    const main = document.querySelector("main.page");
    const title = main.querySelector(".title-row");
    const pick = tab => [...main.querySelectorAll('section[data-tab="' + tab + '"], details[data-tab="' + tab + '"]')];
    const gameSecs = pick("game"), advSecs = pick("adv");      // lues AVANT de créer les onglets
    const bar = el("div", "tabs");
    for (const [tab, label] of [["game", "Ma partie"], ["adv", "Avancé"]]) {
      const b = el("button", "tab-btn", label);
      b.dataset.tab = tab;
      b.addEventListener("click", () => show(tab));
      bar.appendChild(b);
    }
    const game = el("div", "tab-panel"), adv = el("div", "tab-panel");
    game.dataset.tab = "game";
    adv.dataset.tab = "adv";
    title.after(bar, game, adv);
    built.push(bar, game, adv);
    // signature (5c) : juste sous le titre, avant les onglets (sinon elle tombait tout en bas de la page)
    const sig = document.getElementById("signature-line");
    if (sig) {
      const mark = document.createComment("nw-tab");
      sig.parentNode.insertBefore(mark, sig);
      marks.push([mark, sig]);                            // remise à sa place quand la case bêta est décochée
      bar.before(sig);
    }
    const profile = el("div", "nw-profile");
    let advFirst = null;
    if (isHost) {
      // disposition de la maquette (30/11/2026) : code de session en haut (petit, pleine largeur) ; dessous, à gauche
      // « Joueurs dans la partie » (liste légère), à droite « Joueur GamePad » + 4 colonnes Wiimote 1 à 4 (players_view.js).
      // Les anciennes cartes (nom, Changer de numéro, vers Wiimote…, Reprendre le GamePad) vont dans « Avancé »,
      // section « Attribution des manettes » : mêmes éléments, mêmes fonctions.
      const code = el("section", "code-mini code-wide");
      const line = el("div", "code-line");
      line.appendChild(el("span", "code-label", "Code de session"));
      const txt = el("span", "session-code", (document.getElementById("session-code") || {}).textContent || "------");
      txt.id = "nw-code";
      const copy = el("button", null, "Copier");
      copy.addEventListener("click", () => copyCode(txt.textContent.replace(/\s/g, ""), copy));
      const renew = el("button", null, "Nouveau code");      // même bouton que dans Avancé (même confirmation)
      renew.id = "nw-new-code";
      renew.addEventListener("click", () => { const b = document.getElementById("new-code-btn"); if (b) b.click(); });
      const btns = el("span", "code-btns");
      btns.append(renew, copy);
      line.append(txt, el("span", "small muted", "À donner à tes amis (Discord...)."), btns);
      code.appendChild(line);
      const top = el("div", "host-top board-top");
      const left = el("section", "plist-box"), right = el("section", "pads-box");
      left.appendChild(el("h2", null, "Joueurs dans la partie"));
      const gl = el("p", "small muted");
      gl.id = "nw-gameline";
      left.appendChild(gl);
      const plist = el("div", "plist");
      plist.id = "nw-plist";
      left.appendChild(plist);
      left.appendChild(el("p", "small muted", "Glisse un joueur sur le GamePad ou sur une Wiimote pour le déplacer (« Annuler » pendant 8 s ; confirmation si un jeu tourne)."));
      const gp = el("div", "gp-rect");
      gp.id = "nw-gp";
      gp.dataset.place = "1";
      right.appendChild(gp);
      const cols = el("div", "wcols");
      cols.id = "nw-wcols";
      for (let place = 2; place <= 5; place++) {
        const c = el("div", "wcol");
        c.dataset.place = String(place);
        cols.appendChild(c);
      }
      right.appendChild(cols);
      const dnd = el("p", "small dnd-text");             // texte de l'aperçu du glisser-déposer et de « Libérer »
      dnd.id = "nw-dnd-text";
      right.appendChild(dnd);
      const next = el("p", "small muted next-place");   // prochaine place libre (affichage seulement)
      next.id = "nw-next-place";
      right.appendChild(next);
      top.append(left, right);
      game.append(code, top);
      // « Wiimote de ce PC » (bouton « Chercher les Wiimotes ») : reste dans « Ma partie », sous le tableau
      for (const sct of gameSecs.filter(s => s.dataset.order === "board")) move(sct, game);
      // anciennes cartes -> « Avancé » (section déplacée telle quelle, avec ses boutons)
      const assign = el("section", "assign-box");
      assign.appendChild(el("h2", null, "Attribution des manettes"));
      adv.appendChild(assign);
      for (const sct of gameSecs.filter(s => s.dataset.order !== "board")) move(sct, assign);
      const cards = el("div", "player-cards");           // cartes des joueurs (remplies par app.js, mêmes boutons)
      cards.id = "player-cards";
      const table = assign.querySelector("table");
      table.before(cards);
      built.push(cards);                                  // enlevée quand la case est décochée
      game.append(el("h2", "band-title", "Mon profil"), profile);
    } else {
      const before = gameSecs.filter(s => s.dataset.order === "top"), after = gameSecs.filter(s => s.dataset.order !== "top");
      for (const s of before) move(s, game);
      // morceau B : ligne courte « Connecté à … » + Quitter, au-dessus du bloc « Rejoindre » (replié une fois connecté)
      const joinBtn = document.getElementById("join-btn");
      fold.sec = joinBtn ? joinBtn.closest("section") : null;
      if (fold.sec) {
        const bar = el("section", "join-mini hidden");
        const dotEl = el("span", "dot green");
        fold.text = el("span", "join-mini-text");
        const quit = el("button", "primary warn", "Quitter");
        quit.addEventListener("click", () => joinBtn.click());            // même bouton, même fonction qu'avant
        fold.toggle = el("button", "link-btn", "Afficher la connexion ▸");
        fold.toggle.addEventListener("click", () => { fold.userOpen = !fold.userOpen; applyFold(); });
        bar.append(dotEl, fold.text, quit, fold.toggle);
        fold.sec.before(bar);
        fold.bar = bar;
        built.push(bar);
        fold.pywarn = el("p", "small error hidden", "");                 // problème de Python : signalé ici (détail dans Avancé)
        fold.sec.appendChild(fold.pywarn);
        built.push(fold.pywarn);
      }
      // fusion : un seul tableau des places (photo, manette, pastille, pseudo, « (toi) » / « Hôte ») + une ligne pour
      // ceux qui n'ont pas de place ; l'ancienne ligne de texte des joueurs va dans « Avancé »
      // maquette Ami2 (30/11/2026) : à gauche « Moi » (photo, ma manette, son état), à droite « Joueurs dans la partie »
      // (photo, pseudo, rôle, place, état, mini Wiimote). L'ancien tableau des places (lecture seule) va dans « Avancé ».
      const fboard = el("div", "fboard");
      const meBox = el("section", "me-box");
      meBox.id = "nw-me";
      const flist = el("section", "flist-box");
      flist.appendChild(el("h2", null, "Joueurs dans la partie"));
      const fl = el("div", "plist");
      fl.id = "nw-flist";
      flist.appendChild(fl);
      fboard.append(meBox, flist);
      const fplaces = el("section", "places-box");
      fplaces.appendChild(el("h2", null, "Places (tableau)"));
      const hint = el("p", "small muted nw-fhint", "Les places s'affichent ici quand tu as rejoint.");
      fplaces.appendChild(hint);
      const frow = el("div", "places");
      frow.id = "nw-fplaces";
      fplaces.appendChild(frow);
      const fno = el("p", "small muted noplace");
      fno.id = "nw-fnoplace";
      fplaces.appendChild(fno);
      game.appendChild(fboard);
      game.append(el("h2", "band-title", "Mon profil"), profile);
      for (const s of after) move(s, game);
      advFirst = fplaces;
    }
    for (const s of advSecs) move(s, adv);
    if (advFirst) adv.appendChild(advFirst);             // ami : l'ancien tableau des places, lecture seule, dans « Avancé »
    const pLine = !isHost && document.getElementById("players-line");
    if (pLine) {                                          // fusion : ancienne ligne de texte des joueurs dans « Avancé »
      const pSec = el("section", "players-text-box");
      pSec.appendChild(el("h2", null, "Joueurs (texte)"));
      adv.appendChild(pSec);
      move(pLine, pSec);
    }
    const pyLine = !isHost && document.getElementById("python-line");
    if (pyLine) {                                         // morceau B : version de Python dans « Avancé »
      const pySec = el("section", "py-box");
      pySec.appendChild(el("h2", null, "Python"));
      adv.appendChild(pySec);
      move(pyLine, pySec);
    }
    profile.innerHTML = NWProfile.CARDS;
    NWProfile.mount(profile, isHost ? "host" : "friend").catch(() => {});
    document.body.classList.add("tabs-on");
    show("game");
    redrawPlayers();
    if (typeof NWPlayers !== "undefined") NWPlayers.start();
  }

  function copyCode(code, btn) {
    const done = ok => { btn.textContent = ok ? "Copié" : "Copie impossible"; setTimeout(() => { btn.textContent = "Copier"; }, 1500); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(code).then(() => done(true), () => done(fallbackCopy(code)));
    } else {
      done(fallbackCopy(code));
    }
  }

  function fallbackCopy(code) {
    const t = el("textarea");
    t.value = code;
    document.body.appendChild(t);
    t.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    t.remove();
    return ok;
  }

  function redrawPlayers() {                          // hôte : tableau <-> cartes tout de suite
    if (!isHost) return;
    try { lastPlayers = ""; } catch (e) { /* app.js absent */ }
    if (typeof refresh === "function") refresh().catch(() => {});
  }

  // ---- ami (morceau B) : replié seulement quand la session marche ; erreur, déconnexion ou Quitter -> rouvert
  let foldState = { phase: "idle", trouble: false };
  function applyFold() {
    if (!fold.sec || !fold.bar) return;
    const running = foldState.phase === "running" && !foldState.trouble;
    const folded = running && !fold.userOpen;
    fold.sec.classList.toggle("nw-folded", folded);
    fold.bar.classList.toggle("hidden", !running);
    fold.toggle.textContent = folded ? "Afficher la connexion ▸" : "Replier ▴";
  }
  function friendState(st) {
    if (!active || isHost || !st) return;
    if (typeof NWPlayers !== "undefined" && NWPlayers.friendLocal) NWPlayers.friendLocal(st);   // carte « Moi » : mes manettes
    const trouble = !!(st.refused || st.host_lost);
    if (st.phase === "idle" || trouble) fold.userOpen = false;   // erreur ou déconnexion : bloc rouvert tout seul
    foldState = { phase: st.phase, trouble };
    if (fold.text) {
      const s = st.settings || {};
      fold.text.textContent = "Connecté à " + (s.host || "l'hôte") + (s.pseudo ? " comme " + s.pseudo : "");
    }
    if (fold.pywarn) {
      const py = st.python;
      const bad = py && (!py.ok || py.warning);
      fold.pywarn.textContent = bad ? "Problème avec Python : " + (py.error || py.warning) + " (détails dans « Avancé »)" : "";
      fold.pywarn.classList.toggle("hidden", !bad);
    }
    applyFold();
  }

  function unbuild() {
    if (typeof NWPlayers !== "undefined") NWPlayers.stop();
    if (fold.sec) {                                   // remis exactement comme avant
      fold.sec.classList.remove("nw-folded");
      if (!fold.sec.getAttribute("class")) fold.sec.removeAttribute("class");
    }
    Object.assign(fold, { bar: null, sec: null, text: null, toggle: null, pywarn: null, userOpen: false });
    for (const [mark, node] of marks.reverse()) {     // remet chaque élément à sa place d'origine
      mark.parentNode.insertBefore(node, mark);
      mark.remove();
    }
    marks = [];
    placesKey = "";
    for (const e of built) e.remove();
    built = [];
    document.body.classList.remove("tabs-on");
    redrawPlayers();
  }

  function setBeta(on) {
    if (on === active) return;
    active = on;
    if (on) {
      build();
      if (!isHost) {                                     // ami : après « Rejoindre », « Ma partie » s'affiche
        wasJoined = typeof joined !== "undefined" && joined;
        joinTimer = setInterval(() => {
          const j = typeof joined !== "undefined" && joined;
          if (j && !wasJoined) show("game");
          wasJoined = j;
        }, 500);
      }
    } else {
      clearInterval(joinTimer);
      unbuild();
    }
  }

  window.addEventListener("betachange", ev => setBeta(!!ev.detail));
  return {
    hostState(st) {
      lastState = st;
      if (!active) return;
      renderPlaces(st);
      if (typeof NWPlayers !== "undefined") NWPlayers.hostState(st);
      const c = document.getElementById("nw-code"), sc = document.getElementById("session-code");
      if (c && sc) c.textContent = sc.textContent;     // même texte que le bloc complet
    },   // appelé par app.js à chaque état
    show,
    friendState,                                       // appelé par friend.js à chaque état
  };
})();
