// Étape 5 (mode bêta seulement) : AFFICHAGE des profils des joueurs. Rien n'est décidé ici : couleurs, symboles et
// places viennent des profils reçus à l'étape 4 (hôte : app.players_profiles("host") ; ami : la réponse de chaque
// seconde déjà reçue). Les images (photos, symboles partagés) sont lues dans le cache local (profile_image), une fois
// par empreinte, puis gardées ici. Ne touche à aucun bouton d'attribution : on ajoute seulement des dessins.
// Case bêta décochée : NWTabs enlève les cartes et la liste, rien n'est plus demandé.
const NWPlayers = (() => {
  const isHost = !!document.getElementById("players-body");
  const WHO = isHost ? "host" : "friend";
  // joueur sans profil (ancien lanceur, bêta décochée) : Wiimote blanche classique, initiale sur fond gris
  const DEFAULT = { id: null, name: "par défaut", hex: "#e9ecef", plate: "#ffffff", dpad: "#3a3f47", abtn: "#d6dae0",
                    b12: "#c4c9d1", gp: "#3a3f47", frame: "#3a3f47", initialBg: "#6b7385" };
  const imgs = new Map();                  // empreinte -> data: URL (ou null si pas encore là)
  const asked = new Set();
  let palette = [], last = { profiles: [], conflicts: [] }, timer = null, sig = "";
  // étape 7 : état de chaque place reçu de l'hôte ({"3": "ok"|"perdue"|"aucune"}) ; vide = hôte ou lanceur sans cet état
  let pads = {};
  const STATE_TEXT = { ok: "connectée", perdue: "Wiimote perdue", aucune: "pas de manette" };
  function stateOf(player) {
    if (!Object.keys(pads).length) return null;            // rien reçu : comme avant, sans état
    if (!player.place) return "aucune";                    // joueur sans manette (hôte sans manette...)
    return pads[String(player.place)] || null;
  }
  function dot(state) {
    const d = document.createElement("span");
    d.className = "pv-dot st-" + state;
    d.title = STATE_TEXT[state];
    return d;
  }

  function NS(tag, attrs) { return svgEl(tag, attrs); }            // svgEl : profil.js

  function colorOf(prof) {
    const c = prof && palette.find(x => x.id === prof.color);
    return c || DEFAULT;
  }

  function image(h) {                       // depuis le cache local : demandé une fois, jamais sur le réseau ici
    if (!h) return null;
    if (imgs.has(h)) return imgs.get(h);
    if (!asked.has(h)) {
      asked.add(h);
      window.pywebview.api.profile_image(h, WHO).then(u => {
        if (u) { imgs.set(h, u); sig = ""; draw(); } else asked.delete(h);   // pas encore en cache : redemandé plus tard
      }).catch(() => asked.delete(h));
    }
    return null;
  }

  function initialOf(name) {
    const m = String(name || "?").trim().match(/[\p{L}\p{N}]/u);
    return m ? m[0].toUpperCase() : "?";
  }

  function avatar(prof, name) {
    const box = document.createElement("span");
    box.className = "pv-avatar";
    const url = prof && (String(prof.photo || "").startsWith("data:") ? prof.photo : image(prof.photo));
    if (url) {
      const im = document.createElement("img");
      im.src = url;
      im.alt = "";
      box.appendChild(im);
    } else {
      const c = prof ? colorOf(prof) : null;
      box.style.background = c && c.id ? c.hex : DEFAULT.initialBg;
      box.textContent = initialOf(name);
    }
    return box;
  }

  function symbolInto(svg, prof, c, cx, cy, size) {
    const sym = prof ? prof.symbol || "none" : "none";
    if (sym === "none" || sym === "private") return;
    if (sym.startsWith("img:")) {
      const url = image(sym.slice(4));
      if (!url) return;
      svg.appendChild(NS("image", { href: url, x: cx - size / 2, y: cy - size / 2, width: size, height: size,
                                    preserveAspectRatio: "xMidYMid meet" }));
      return;
    }
    if (!SYMBOL_PATHS[sym]) return;
    const g = NS("g", { transform: "translate(" + (cx - size / 2) + "," + (cy - size / 2) + ") scale(" + size / 24 + ")" });
    g.appendChild(NS("path", { d: SYMBOL_PATHS[sym], fill: c.hex, stroke: "rgba(0,0,0,.45)", "stroke-width": "1" }));
    svg.appendChild(g);
  }

  function wiimote(prof) {                  // coque, plaque, croix, A, 1 et 2 ; symbole au centre
    const c = colorOf(prof);
    const s = wiimoteNode(c);               // profil.js : le même dessin que la page profil
    s.setAttribute("class", "pv-wiimote");
    symbolInto(s, prof, c, 30, 99, 24);
    return s;
  }

  function gamepad(prof) {                  // coque = couleur ; boutons, sticks, croix = gp ; cadre de l'écran = frame
    const c = colorOf(prof);
    const s = gamepadNode(c);                // profil.js : le même dessin que l'aperçu du profil
    s.removeAttribute("width"); s.removeAttribute("height");
    s.setAttribute("class", "pv-gamepad");
    symbolInto(s, prof, { hex: c.hex }, 80, 41, 26);
    return s;
  }

  // profil d'un joueur gardé 5 s s'il manque un instant (lecture lente, Cemu qui se réinitialise) : pas de clignotement
  const keptProf = new Map();               // clé de la manette (net:N...) ou place -> {prof, t}
  function profileAt(place, pkey) {
    const p = last.profiles.find(x => (x.places || []).includes(place)) || null;
    const k = pkey || "place:" + place, now = Date.now();
    if (p) { keptProf.set(k, { prof: p, t: now }); return p; }
    const old = keptProf.get(k);
    return old && now - old.t < 5000 ? old.prof : null;
  }

  // ---- un joueur : photo (ou initiale), manette dessinée, nom
  // « Ma partie » : un seul vocabulaire (place 1 = GamePad, places 2-5 = Wiimote 1-4)
  function slotName(place) { return place === 1 ? "GamePad" : "Wiimote " + (place - 1); }
  const DEFAULT_NAME = /^(Joueur \d+|Hote \(manette de ce PC\))$/;
  function shownName(player, prof) {
    if (player.isHost) {                     // pseudo de l'hôte (page profil), sinon le nom de sa manette, sinon « Hôte »
      if (prof && prof.name && prof.name !== "l'hote") return prof.name;
      return player.name && !DEFAULT_NAME.test(player.name) ? player.name : "Hôte";
    }
    if (player.name && !DEFAULT_NAME.test(player.name)) return player.name;
    if (player.default_name && !DEFAULT_NAME.test(player.default_name)) return player.default_name;   // « SAP635 Wiimote »
    if (player.place) return slotName(player.place);
    return player.default_name || (prof && prof.name) || "?";
  }

  // ---- un joueur : photo (ou initiale), manette dessinée, nom
  function badge(player, prof, withName) {
    const b = document.createElement("div");
    b.className = "pv-badge";
    const name = shownName(player, prof);
    const state = stateOf(player);
    const av = document.createElement("span");
    av.className = "pv-av-wrap";
    av.appendChild(avatar(prof, name));
    if (state) av.appendChild(dot(state));
    b.appendChild(av);
    const pad = player.gamepad ? gamepad(prof) : wiimote(prof);
    if (state) pad.classList.add("st-" + state);            // Wiimote entourée d'orange (perdue) ou grisée (aucune)
    b.appendChild(pad);
    if (state) b.dataset.state = state;
    const t = document.createElement("div");
    t.className = "pv-text";
    if (withName) {
      const n = document.createElement("div");
      n.className = "pv-name";
      n.textContent = name + (player.you ? " (toi)" : "");
      t.appendChild(n);
    }
    const d = document.createElement("div");
    d.className = "small muted";
    const parts = [];
    if (player.isHost && name !== "Hôte") parts.push("Hôte");   // sans pseudo, le nom est déjà « Hôte »
    if (withName || player.isHost) parts.push(player.place ? slotName(player.place) : "Pas de manette");
    if (player.gamepad && player.place && player.place !== 1) parts.push("GamePad");
    if (!prof && !player.isHost && withName) parts.push("pas de profil");
    if (state === "perdue") parts.push("Wiimote perdue");
    if (state === "aucune" && player.place) parts.push("pas de manette");
    if (!withName && player.isHost) parts.splice(1);           // carte de l'hôte : « Hôte » suffit (le reste est dans la carte)
    d.textContent = parts.join(" · ");
    if (parts.length) t.appendChild(d);
    if (t.childNodes.length) b.appendChild(t);
    return b;
  }

  function hostProfile() { return last.profiles.find(p => p.key === "hote") || null; }

  // ---- doublon « Joueur 2 : PC de test GamePad DSU 1 » (27/11) : signalé seulement, rien n'est corrigé
  function watch(players) {
    const notes = [], seen = {};
    for (const p of players) {
      if (!p.place) continue;
      seen[p.place] = (seen[p.place] || 0) + 1;
    }
    for (const [pl, n] of Object.entries(seen)) if (n > 1) notes.push("place " + pl + " affichée " + n + " fois");
    for (const c of last.conflicts || []) notes.push("place " + c.place + " réclamée par " + c.who.length + " amis");
    for (const p of last.profiles) {
      for (const pl of p.places || []) {
        const pp = players.find(x => x.place === pl);
        if (!pp) notes.push(p.name + " annoncé à la place " + pl + " qui n'a pas de joueur");
      }
    }
    if (notes.length) console.warn("NetWiimote à surveiller :", notes.join(" ; "));
    return notes;
  }

  function warnBox(into, notes) {
    let w = into.querySelector(".pv-watch");
    if (!notes.length) { if (w) w.remove(); return; }
    if (!w) { w = document.createElement("p"); w.className = "small warn pv-watch"; into.appendChild(w); }
    w.textContent = "À surveiller (fais une capture) : " + notes.join(" ; ");
  }

  // ---- hôte : un dessin dans chaque carte joueur et chaque place
  function drawHost(st) {
    const players = (st && st.players) || [];
    const hp = hostProfile(), hostPlace = hp && (hp.places || [])[0];
    for (const card of document.querySelectorAll(".player-card[data-place]")) {
      const place = +card.dataset.place, p = players.find(x => x.place === place);
      let slot = card.querySelector(".pv-slot");
      if (!slot) { slot = document.createElement("div"); slot.className = "pv-slot"; card.prepend(slot); }
      slot.textContent = "";
      if (p) slot.appendChild(badge(Object.assign({}, p, { isHost: place === hostPlace }), profileAt(place, p.key), place === hostPlace));
    }
    for (const tile of document.querySelectorAll(".place-tile[data-place]")) {
      const place = +tile.dataset.place, p = players.find(x => x.place === place);
      let slot = tile.querySelector(".pv-slot");
      if (!slot) { slot = document.createElement("div"); slot.className = "pv-slot"; tile.insertBefore(slot, tile.children[1] || null); }
      slot.textContent = "";
      if (p) slot.appendChild(badge(Object.assign({}, p, { gamepad: place === 1 || p.gamepad }), profileAt(place, p.key), false));
      else if (pads[String(place)]) {                       // place sans joueur : gris, ou orange si sa Wiimote est perdue
        const st = pads[String(place)], line = document.createElement("div");
        line.className = "pv-free small " + (st === "perdue" ? "warn-text" : "muted");
        line.append(dot(st), document.createTextNode(" " + STATE_TEXT[st]));
        slot.appendChild(line);
      }
    }
    const box = document.getElementById("player-cards");
    if (!box) return;
    // l'hôte toujours en premier : sa carte (s'il a une manette) remontée, sinon une carte « Pas de manette » sans bouton
    for (const old of box.querySelectorAll(".pv-host-card")) old.remove();
    const mine = hostPlace ? box.querySelector('.player-card[data-place="' + hostPlace + '"]') : null;
    if (mine) {
      box.prepend(mine);
    } else {
      const card = document.createElement("div");
      card.className = "player-card pv-host-card";
      card.appendChild(badge({ isHost: true, name: "" }, hp && hp.color !== undefined ? hp : null, true));
      box.prepend(card);
    }
    warnBox(box.parentNode, watch(players));
  }

  // ---- ami (fusion) : un seul tableau des places + une ligne pour ceux qui n'ont pas de place
  function hostName(hp) { return hp && hp.name && hp.name !== "l'hote" ? hp.name : "Hôte"; }
  function drawFriend(players) {
    const row = document.getElementById("nw-fplaces");
    if (!row) return;
    const hp = hostProfile(), hostPlace = hp && (hp.places || [])[0];
    drawFriendPlaces(players, hp, hostPlace);
    const no = document.getElementById("nw-fnoplace");
    if (no) {
      const items = [];
      if (hp && !hostPlace) items.push(hostName(hp) + " (hôte) : pas de manette");
      for (const p of players) if (!p.place) items.push((p.name || "un ami") + " : pas de place");
      no.textContent = items.length ? "Sans place : " + items.join(" · ") : "";
    }
    const hint = row.parentNode.querySelector(".nw-fhint");          // « Les places s'affichent ici… » (tabs.js)
    if (hint) hint.classList.toggle("hidden", players.length > 0 || !!hp);
    warnBox(row.parentNode, watch(players));
  }

  // ---- ami (morceau A) : GamePad + Wiimote 1 à 4 comme chez l'hôte, lecture seule (aucun bouton)
  function drawFriendPlaces(players, hp, hostPlace) {
    const row = document.getElementById("nw-fplaces");
    if (!row) return;
    row.textContent = "";
    for (let place = 1; place <= 5; place++) {
      const p = players.find(x => x.place === place);
      const tile = document.createElement("div");
      tile.className = "place-tile" + (p ? " busy" : "");
      tile.dataset.fplace = place;
      const title = document.createElement("div");
      title.className = "place-title";
      title.textContent = slotName(place);
      tile.appendChild(title);
      const slot = document.createElement("div");
      slot.className = "pv-slot";
      tile.appendChild(slot);
      const txt = document.createElement("div");
      if (p) {
        const isH = !!hostPlace && place === hostPlace;
        const prof = isH ? hp : profileAt(place);
        const fb = document.createElement("div");          // dessins de la maquette : photo + manette
        fb.className = "pv-badge fbadge";
        fb.appendChild(mqAvatar(prof, shownName(Object.assign({}, p, { isHost: isH }), prof), 34));
        if (place === 1) fb.appendChild(maqGamepad(prof ? colorOf(prof) : null, 76, 46));
        else fb.appendChild(mqWiimote(prof, place - 1, 30, 76));
        if (isH) fb.appendChild(Object.assign(document.createElement("span"), { className: "small muted", textContent: "Hôte" }));
        slot.appendChild(fb);
        txt.className = "place-name";
        const n = shownName(Object.assign({}, p, { isHost: isH }), prof);   // pas « Wiimote 1 » sous le titre « Wiimote 1 »
        txt.textContent = (n === slotName(place) ? (prof && prof.name) || "sans pseudo" : n) + (p.you ? " (toi)" : "");   // « Hôte » : écrit dans le dessin
        if (p.you) tile.classList.add("pv-you");
      } else {
        const st = pads[String(place)];
        if (st) {                                           // place libre : gris, ou orange si sa Wiimote est perdue
          const line = document.createElement("div");
          line.className = "pv-free small " + (st === "perdue" ? "warn-text" : "muted");
          line.append(dot(st), document.createTextNode(" " + STATE_TEXT[st]));
          slot.appendChild(line);
        }
        txt.className = "small muted";
        txt.textContent = "libre";
      }
      tile.appendChild(txt);
      row.appendChild(tile);
    }
  }



  // ---- dessins EXACTS de la maquette : maqWiimote / maqGamepad (profil.js), avec le symbole du joueur
  function mqWiimote(prof, led, w, h) {
    const c = prof ? colorOf(prof) : null;
    const sym = c && c.id && prof ? prof.symbol || "none" : "none";
    let sy = null;
    if (sym.startsWith("img:")) { const url = image(sym.slice(4)); if (url) sy = { url: url }; }
    else if (SYMBOL_PATHS[sym]) sy = { d: SYMBOL_PATHS[sym] };
    return maqWiimote(c, sy, led, w, h);
  }
  function mqGamepad(prof) { return maqGamepad(prof ? colorOf(prof) : null, 150, 90); }
  function mqAvatar(prof, name, size) {              // photo ronde, bordure 3px de la couleur du joueur
    const a = avatar(prof, name);
    const c = prof ? colorOf(prof) : null;
    a.classList.add("mq-av", "mq-av" + size);
    a.style.borderColor = c && c.id ? c.hex : "#3a4656";
    return a;
  }

  // ================= disposition de la maquette (hôte) : liste légère à gauche, « Joueur GamePad » + Wiimote 1 à 4 à droite
  const STATE_WORD = { ok: ["Connectée", "st-ok"], perdue: ["Perdue", "st-perdue"], aucune: ["Pas de manette", "st-aucune"] };
  function colorName(prof) { const c = prof && palette.find(x => x.id === prof.color); return c ? c.name : ""; }
  function placeState(place, occupied) {           // mot de l'état d'une place (étape 7), sinon déduit de Cemu
    const w = pads[String(place)];
    return w || (occupied ? "ok" : "aucune");
  }
  function smallWho(prof, name, extra) {          // photo (ou initiale) + pseudo
    const d = document.createElement("div");
    d.className = "who";
    d.appendChild(avatar(prof, name));
    const t = document.createElement("div");
    t.className = "who-text";
    const n = document.createElement("div");
    n.className = "who-name";
    n.textContent = name;
    t.appendChild(n);
    if (extra) { const e = document.createElement("div"); e.className = "small muted"; e.textContent = extra; t.appendChild(e); }
    d.appendChild(t);
    return d;
  }
  function freeBtn(place) {
    const b = document.createElement("button");
    b.className = "free-btn";
    b.textContent = "Libérer";
    b.dataset.free = String(place);
    return b;
  }
  const MQ_ST = { ok: ["Connectée", "#3ddc84", "", "#243041", 1], perdue: ["Perdue", "#f0a35e", "Appuie sur un bouton de la Wiimote", "#f0a35e", 0.6],
                  aucune: ["Pas de manette", "#8391a3", "Glisse un joueur ici", "#2f3a48", 0.45] };
  function drawBoard(st) {
    const players = (st && st.players) || [], waiting = (st && st.waiting) || [];
    const hp = hostProfile(), hostPlace = hp && (hp.places || [])[0];
    const profOf = p => (hostPlace && p.place === hostPlace ? hp : profileAt(p.place, p.key));
    const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
    const gl = document.getElementById("nw-gameline");
    if (gl) {
      const g = (st && st.game) || {}, ok = !(st && st.cemu && !st.cemu.ok);
      gl.textContent = (g.name ? "Jeu en cours : " + g.name : "Aucun jeu") + " · " + (ok ? "Cemu répond" : "Cemu ne répond pas") +
                       " (« Fermer le jeu » : onglet Avancé)";
    }
    // --- gauche : une carte par joueur (photo 50, pseudo, rôle, place ; mini Wiimote tout à droite)
    const list = document.getElementById("nw-plist");
    if (list) {
      list.textContent = "";
      const K = ((st && st.kick) || {}).friends || [], shown = new Set();
      const acts = (t, f) => {                          // beta : Expulser / Bannir (jamais ce PC)
        if (!f || !f.ip || f.ip === "127.0.0.1" || f.ip === "::1") return;
        shown.add(f.ip);
        const a = el("span", "prow-acts");
        for (const [kind, label] of [["kick", "Expulser"], ["ban", "Bannir"]]) {
          const b = el("button", kind === "ban" ? "ban-btn" : "kick-btn", label);
          b.dataset.kick = kind; b.dataset.ip = f.ip; b.dataset.name = f.name || f.ip;
          b.title = kind === "ban" ? "le retirer et bloquer son adresse jusqu'à « Réadmettre » ou « Nouveau code »"
                                   : "le retirer de la session (il peut revenir avec le code)";
          a.appendChild(b);
        }
        t.classList.add("has-acts");
        t.appendChild(a);
      };
      const row = (prof, name, role, tag, tagCls, state, drag, wiiPlace, friend) => {
        const r = el("div", "prow");
        const av = el("span", "pv-av-wrap");
        av.appendChild(mqAvatar(prof, name, 50));
        if (!wiiPlace) av.firstChild.style.borderColor = "#3a4656";      // bordure grise sans Wiimote (maquette)
        if (state) av.appendChild(dot(state));
        r.appendChild(av);
        const t = el("span", "prow-text");
        t.append(el("span", "prow-name", name), el("span", "prow-role", role), el("span", "prow-tag " + tagCls, tag));
        r.appendChild(t);
        const mini = mqWiimote(wiiPlace ? prof : null, null, 22, 56);
        mini.setAttribute("class", "mq-mini" + (wiiPlace ? (pads[String(wiiPlace)] === "perdue" ? " lost" : "") : " off"));
        r.appendChild(mini);
        acts(r, friend);                                // sur sa propre ligne, sous le texte (colonne étroite à 1300 px)
        if (drag) { r.setAttribute("draggable", "true"); r.dataset.drag = drag; }
        list.appendChild(r);
      };
      if (hp && !hostPlace) row(hp, hostName(hp), "Hôte", "Pas de manette", "off", Object.keys(pads).length ? "aucune" : null, "host:0", null);
      const sorted = players.slice().sort((a, b) => (a.place === hostPlace ? -1 : b.place === hostPlace ? 1 : a.place - b.place));
      for (const p of sorted) {
        const prof = profOf(p), w = p.place >= 2 ? p.place : null, s0 = stateOf(p);
        const tag = slotName(p.place) + (p.kind === "Pro Controller" ? " · Pro Controller" : "") + (s0 === "perdue" ? " : perdue" : "");
        const dev = /^Wiimote reseau \(pont \d+\)$/.test(p.device || "") ? "Wiimote + Dolphin Bar" : (p.device || "");   // Wiimote venue du pont
        row(prof, playerName(p), (p.place === hostPlace ? "Hôte · " : "") + dev, tag, s0 === "perdue" ? "lost" : "on",
            s0, (p.swappable || p.gamepad) ? "place:" + p.place : null, w,
            p.place === hostPlace ? null : K.find(f => (f.places || []).includes(p.place)));
      }
      waiting.forEach((w, i) => {                       // son profil (photo, couleur) : l'ami qui tient cette manette DSU
        const wp = last.profiles.find(x => (x.waiting || []).includes(w.key)) || null;
        row(wp, w.name || w.default_name || "manette", w.device || "", "En attente", "off", null, "wait:" + i, null,
            K.find(f => (f.waiting || []).includes(w.key)));
      });
      for (const f of K)                                // ami connecté sans manette dans Cemu : une ligne pour ses boutons
        if (!shown.has(f.ip)) row(null, f.name || f.ip, "Connecté, sans manette dans Cemu", "Sans manette", "off", null, null, null, f);
      if (!list.childNodes.length) list.appendChild(el("p", "small muted", "Personne pour l'instant."));
      const ses = (st && st.session) || {}, rem = (ses.banned || []).map(b => Object.assign({ ban: true }, b))
        .concat((ses.kicked || []).map(k => Object.assign({ ban: false }, k)));
      if (rem.length) {                                 // liste « Retirés » : bannis (et expulsés depuis moins de 8 s)
        const box = el("div", "kick-removed");
        box.appendChild(el("h3", null, "Retirés"));
        for (const x of rem) {
          const r = el("div", "kr-row");
          r.appendChild(el("span", "kr-who", (x.name || x.addr) + " (" + x.addr + ") — " +
            (x.ban ? "banni" + (x.since ? " depuis " + x.since : "") : "expulsé, peut revenir avec le code dans " + Math.ceil(x.left || 0) + " s")));
          const b = el("button", "readmit-btn", "Réadmettre");
          b.dataset.ip = x.addr; b.dataset.name = x.name || x.addr;
          r.appendChild(b);
          box.appendChild(r);
        }
        list.appendChild(box);
      }
    }
    // --- droite : rectangle GamePad
    const gp = document.getElementById("nw-gp");
    if (gp) {
      gp.textContent = "";
      const p = players.find(x => x.place === 1), G0 = gpView();
      const prof = (p ? profOf(p) : null) || (G0.owner.pkey ? last.profiles.find(x => x.key === G0.owner.pkey) || null : null);
      gp.appendChild(mqGamepad(prof));
      const mid = el("div", "gp-mid");
      mid.append(el("div", "mq-label", "Joueur GamePad"), el("div", "gp-title", "GamePad"));
      const G = gpView(), own = gpOwnerText(G.owner, p);
      if (own) {
        const who = el("div", "mq-who");
        if (!(G.owner.kind === "wiimote" && !p)) who.appendChild(mqAvatar(prof, own, 36));   // pont vide : pas de pastille
        who.appendChild(el("span", "gp-name", own));
        mid.appendChild(who);
        gp.setAttribute("draggable", "true"); gp.dataset.drag = "place:1";
      } else {
        mid.appendChild(el("div", "gp-free", "Personne : glisse un joueur ici"));
        gp.removeAttribute("draggable"); delete gp.dataset.drag;
      }
      const R = G.return;                            // retour automatique du GamePad à l'hôte (ami parti)
      if (R && R.state === "waiting")
        mid.appendChild(el("div", "gp-return", (R.friend || "L'ami") + " est parti : le GamePad revient à toi dans " + R.left + " s"));
      else if (R && R.state === "done")
        mid.appendChild(el("div", "gp-return " + (R.ok ? "ok" : "error"), R.ok
          ? (R.friend || "L'ami") + " est parti : GamePad rendu à ta manette"
          : (R.friend || "L'ami") + " est parti, GamePad pas rendu : " + (R.why || "") ));
      gp.appendChild(mid);
      if (G.owner.kind !== "local" && G.owner.kind !== "?" ) {          // le GamePad n'est pas sur ma manette locale
        const tb = document.createElement("button");
        tb.className = "take-btn";
        tb.textContent = "Prendre le GamePad";
        tb.title = "le GamePad passe à ta manette locale (comme « Prendre le GamePad avec ma manette »)";
        gp.appendChild(tb);
      }
      if (own && G.owner.kind !== "local") gp.appendChild(freeBtn(1));
    }
    // --- 4 colonnes Wiimote 1 à 4
    for (const col of document.querySelectorAll("#nw-wcols .wcol[data-place]")) {
      const place = +col.dataset.place, p = players.find(x => x.place === place), prof = p ? profOf(p) : null;
      col.textContent = "";
      const stk = p ? (pads[String(place)] === "perdue" ? "perdue" : "ok") : "aucune";
      const S = MQ_ST[stk];
      col.style.borderColor = S[3];
      col.appendChild(el("div", "mq-label", slotName(place) + (p && p.kind === "Pro Controller" ? " · Pro Controller" : "")));
      const big = mqWiimote(p ? prof : null, place - 1, 54, 135);      // 44 x 110 de la maquette agrandie de 23 %
      big.setAttribute("class", "w-big");
      big.style.opacity = S[4];
      col.appendChild(big);
      const word = el("div", "wstate");
      word.style.color = S[1];
      const d = el("span", "wstate-dot");
      d.style.background = S[1];
      word.append(d, document.createTextNode(S[0]));
      col.appendChild(word);
      const h = !p && held.find(x => x.place === place);
      const rl = (((st && st.releases) || []).find(x => x.place === place));     // bêta : « Libérer » en cours / fait / sans réponse
      if (rl) col.appendChild(el("div", "whint " + (rl.state === "pending" ? "rel-wait" : rl.state === "done" ? "rel-ok" : "rel-no"), releaseText(rl)));
      else col.appendChild(el("div", "whint", h ? (h.present ? "à " + h.name + " (Wiimote perdue)" : "gardée pour " + h.name + " (" + h.left + " s)") : S[2]));
      if (p) {
        const who = el("div", "mq-who");
        who.append(mqAvatar(prof, playerName(p), 34), el("span", "wname", playerName(p)));
        col.appendChild(who);
        col.appendChild(freeBtn(place));
        if (p.swappable) { col.setAttribute("draggable", "true"); col.dataset.drag = "place:" + place; }
        else { col.removeAttribute("draggable"); delete col.dataset.drag; }
      } else { col.removeAttribute("draggable"); delete col.dataset.drag; }
      col.classList.toggle("busy", !!p);
    }
  }


  // ================= page ami, maquette Ami2 : carte « Moi » + « Joueurs dans la partie »
  let mine = null, mineAt = 0;                      // mon profil (local), relu toutes les 5 s
  function roleOf(p, isH) {
    if (isH) return "Hôte";
    const d = p.device || "";
    if (/^Wiimote reseau \(pont \d+\)$/.test(d)) return "Wiimote + Dolphin Bar";
    return d || (p.place === 1 ? "GamePad" : p.place ? "Wiimote" : "");
  }
  function stateWord(st) { return MQ_ST[st] || MQ_ST.aucune; }
  function mySym(prof) {                            // symbole de mon profil local (images en data:)
    const sym = (prof && prof.symbol) || "none";
    if (sym.startsWith("img:")) { const im = (prof.images || []).find(i => "img:" + i.id === sym); return im ? { url: im.data } : null; }
    if (sym.startsWith("host:")) { const im = (window.NW_HOST_IMAGES || []).find(i => "host:" + i.id === sym); return im ? { url: im.data } : null; }
    return SYMBOL_PATHS[sym] ? { d: SYMBOL_PATHS[sym] } : null;
  }
  // ---- mes manettes, d'après l'état LOCAL du lanceur de l'ami (aucun nouvel envoi réseau) :
  // ponts Wiimote (numéro + état), Wiimotes trouvées par la recherche, manette DSU (Steam Controller),
  // et la dernière réponse de l'hôte (places : « Wiimote reseau (pont N) », GamePad à moi, manette DSU en attente).
  let local = null;
  const ME_ST = { ok: ["Connectée", "#3ddc84"], perdue: ["Perdue", "#f0a35e"], aucune: ["Pas de manette", "#8391a3"],
                  detectee: ["Détectée", "#9aa7b8"], attente: ["En attente", "#9aa7b8"], connexion: ["Connexion…", "#9aa7b8"],
                  pasplace: ["Pas de place", "#9aa7b8"], cherche: ["Pas trouvée", "#8391a3"], arret: ["Arrêtée", "#ff5d5d"] };
  function localSummary(st) {
    if (!st) return null;
    const ans = (st.roles && st.roles.answer) || null, steam = st.steam || {};
    return {
      bridges: (st.bridges || []).filter(b => b.slot != null).map(b => ({ slot: b.slot, kind: b.kind, iface: b.interface })),
      found: ((st.search || {}).wiimotes || []).filter(w => w.responding).map(w => w.interface),
      dsu: steam.enabled ? { pad: (steam.pad || {}).level || "off", xbox: !!steam.xbox } : null,
      gpYou: !!(ans && ans.gamepad && ans.gamepad.you),
      dsuState: ans && ans.dsu ? { state: ans.dsu.state, holder: ans.dsu.holder || null } : null,
      pseudo: (st.settings || {}).pseudo || "",
    };
  }
  function friendLocal(st) {
    if (isHost) return;
    const sum = localSummary(st);
    if (JSON.stringify(sum) === JSON.stringify(local)) return;
    local = sum;
    sig = "";
    draw();
  }
  function myPads(players) {
    const rows = [], mineP = players.filter(p => p.you && p.place);
    const gp = mineP.find(p => p.place === 1) || (local && local.gpYou ? { place: 1 } : null);
    if (gp) rows.push({ pad: "gp", label: "GamePad", st: pads["1"] === "perdue" ? "perdue" : "ok", hint: "Tu pilotes le GamePad" });
    else if (local && local.dsu) {                    // ma manette DSU, pas (encore) sur le GamePad
      const dsuLabel = local.dsu.xbox ? "Manette Xbox" : "Manette DSU";   // 21/12 : manette Xbox (XInput)
      if (local.dsuState && local.dsuState.state === "waiting")
        rows.push({ pad: "gp", gray: true, label: dsuLabel, st: "attente",
                    hint: local.dsuState.holder ? local.dsuState.holder + " a le GamePad" : "Le GamePad est déjà pris" });
      else if (local.dsu.pad === "ok")
        rows.push({ pad: "gp", gray: true, label: dsuLabel, st: "detectee", hint: "Tu ne l'utilises pas pour l'instant" });
    }
    const wiiPlaces = mineP.filter(p => p.place >= 2);
    const used = new Set();
    const placeOfSlot = slot => {                     // place de mon pont N, lue dans la réponse de l'hôte
      const p = wiiPlaces.find(x => !used.has(x.place) && x.device === "Wiimote reseau (pont " + slot + ")");
      if (p) used.add(p.place);
      return p ? p.place : null;
    };
    if (local) {
      const br = local.bridges.map(b => Object.assign({}, b, { place: placeOfSlot(b.slot) }));
      for (const b of br) if (!b.place) {             // ancien hôte (sans « device ») : places restantes dans l'ordre
        const p = wiiPlaces.find(x => !used.has(x.place) && !x.device);
        if (p) { used.add(p.place); b.place = p.place; }
      }
      for (const b of br) {
        const lab = b.place ? slotName(b.place) : "Wiimote (pont " + b.slot + ")";
        const lost = b.kind === "lost";                   // état local du pont : plus direct que celui de l'hôte
        if (lost) rows.push({ pad: "wm", place: b.place, label: lab, st: "perdue", hint: "Appuie sur un bouton de la Wiimote" });
        else if (b.kind === "dead") rows.push({ pad: "wm", place: b.place, gray: true, label: lab, st: "arret", hint: "Le pont redémarre tout seul" });
        else if (b.kind === "searching") rows.push({ pad: "wm", gray: true, label: lab, st: "cherche", hint: "Allume ta Wiimote (Dolphin Bar branchée ?)" });
        else if (b.kind === "ok" && b.place) rows.push({ pad: "wm", place: b.place, label: lab, st: "ok", hint: "" });
        else if (b.kind === "ok") rows.push({ pad: "wm", gray: true, label: lab, st: "pasplace", hint: "L'hôte ne t'a pas encore donné de place" });
        else rows.push({ pad: "wm", place: b.place, gray: !b.place, label: lab, st: "connexion", hint: "" });
      }
      const inBridge = new Set(local.bridges.map(b => b.iface));
      for (const f of local.found) if (!inBridge.has(f))
        rows.push({ pad: "wm", gray: true, label: "Wiimote", st: "detectee", hint: "Tu ne l'utilises pas pour l'instant" });
    }
    for (const p of wiiPlaces) if (!used.has(p.place)) // sans état local : d'après la réponse de l'hôte seulement
      rows.push({ pad: "wm", place: p.place, label: slotName(p.place), st: pads[String(p.place)] === "perdue" ? "perdue" : "ok",
                  hint: pads[String(p.place)] === "perdue" ? "Appuie sur un bouton de la Wiimote" : "" });
    if (!rows.length) rows.push({ pad: "wm", gray: true, label: "Pas de place", st: "aucune",
      hint: players.length ? "L'hôte ne t'a pas encore donné de place" : "Rejoins une partie pour avoir une place" });
    return rows;
  }
  function drawMe(players) {
    const box = document.getElementById("nw-me");
    if (!box) return;
    const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
    box.textContent = "";
    const me = players.find(p => p.you && p.place) || null;
    const prof = mine;
    const c = prof ? colorOf(prof) : null;
    const top = el("div", "me-top");
    const nameTxt = (me && me.name) || (local && local.pseudo) || (prof && (prof.pseudo || prof.name)) || "Moi";
    const av = mqAvatar(prof, nameTxt, 84);
    av.style.borderColor = c && c.id ? c.hex : "#3a4656";
    top.appendChild(av);
    const nm = el("div", "me-name");
    nm.append(document.createTextNode(nameTxt + " "), el("span", "me-toi", "(toi)"));
    top.appendChild(nm);
    box.appendChild(top);
    const rows = myPads(players);
    box.appendChild(el("div", "me-sub", rows.length > 1 ? "Mes manettes" : "Ma manette"));
    for (const r of rows) {
      const line = el("div", "me-pad");
      line.dataset.pad = r.pad;
      line.dataset.st = r.st;
      let g;
      if (r.pad === "gp") { g = maqGamepad(r.gray ? null : c, 76, 46); g.setAttribute("class", "me-gp"); }
      else {
        g = maqWiimote(r.gray ? null : c, r.gray ? null : mySym(prof), r.place && !r.gray ? r.place - 1 : null, 30, 76);
        g.setAttribute("class", "me-wm");
        g.style.opacity = r.gray ? 0.45 : r.st === "perdue" ? 0.6 : 1;
      }
      line.appendChild(g);
      line.style.borderColor = r.st === "perdue" ? "#f0a35e" : r.st === "arret" ? "#ff5d5d" : "#243041";
      const t = el("div", "me-pad-text");
      t.appendChild(el("div", "mq-label", r.label));
      const S = ME_ST[r.st];
      const sw = el("div", "wstate me-state");
      sw.style.color = S[1];
      const d = el("span", "wstate-dot");
      d.style.background = S[1];
      sw.append(d, document.createTextNode(S[0]));
      t.appendChild(sw);
      if (r.hint) t.appendChild(el("div", "me-hint", r.hint));
      line.appendChild(t);
      box.appendChild(line);
    }
  }
  function drawFriendList(players) {
    const list = document.getElementById("nw-flist");
    if (!list) return;
    const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
    list.textContent = "";
    const hp = hostProfile(), hostPlace = hp && (hp.places || [])[0];
    const row = (prof, name, you, role, tag, st, wiiPlace) => {
      const r = el("div", "prow frow" + (you ? " me-row" : ""));
      const av = mqAvatar(prof, name, 56);
      if (!wiiPlace) av.style.borderColor = "#3a4656";
      r.appendChild(av);
      const t = el("span", "prow-text");
      const n = el("span", "prow-name", name);
      if (you) n.appendChild(el("span", "me-toi", " (toi)"));
      t.append(n, el("span", "prow-role", role), el("span", "prow-tag fr-tag", tag));
      r.appendChild(t);
      const right = el("span", "frow-right");
      const S = stateWord(st);
      const sw = el("span", "wstate fr-state");
      sw.style.color = S[1];
      const d = el("span", "wstate-dot");
      d.style.background = S[1];
      sw.append(d, document.createTextNode(S[0]));
      right.appendChild(sw);
      const mini = mqWiimote(wiiPlace ? prof : null, null, 22, 56);
      mini.setAttribute("class", "mq-mini" + (wiiPlace ? (st === "perdue" ? " lost" : "") : " off"));
      right.appendChild(mini);
      r.appendChild(right);
      list.appendChild(r);
    };
    if (hp && !hostPlace) row(hp, hostName(hp), false, "Hôte", "Pas de place", "aucune", null);
    const sorted = players.slice().sort((a, b) => (a.you ? -1 : b.you ? 1 : (a.place || 9) - (b.place || 9)));
    for (const p of sorted) {
      const isH = !!hostPlace && p.place === hostPlace;
      const prof = isH ? hp : p.place ? profileAt(p.place) : null;
      const st = p.place ? (pads[String(p.place)] === "perdue" ? "perdue" : "ok") : "aucune";
      const n = shownName(Object.assign({}, p, { isHost: isH }), prof);
      const name = n === slotName(p.place) ? (prof && prof.name) || "sans pseudo" : n;
      row(prof, name, !!p.you, roleOf(p, isH), p.place ? slotName(p.place) + (st === "perdue" ? " : perdue" : "") : "Pas de place",
          st, p.place >= 2 ? p.place : null);
    }
    if (!list.childNodes.length) list.appendChild(el("p", "small muted", "Les joueurs s'affichent ici quand tu as rejoint."));
  }
  async function refreshMine() {
    if (isHost || Date.now() - mineAt < 5000) return;
    mineAt = Date.now();
    try { mine = await window.pywebview.api.profile_get("friend"); sig = ""; draw(); } catch (e) { /* plus tard */ }
  }

  let hostSt = null, friendPlayers = [];

  // ================= étape 8 : glisser-déposer en APERÇU (hôte). Aucun appel au lanceur, rien envoyé à Cemu.
  // Les règles suivent les anciens boutons : échange de deux places Wiimote (swap_players, place libre comprise),
  // donner le GamePad à une manette en attente (give_gamepad), rendre le GamePad (take_gamepad). L'action calculée
  // est gardée dans « action » pour l'étape 9 (pas encore utilisée).
  let held = [];                                  // places gardées 20 s (app.py, places.held_places)
  let drag = null;                                // {kind: "place"|"wait", place, key, name}
  let lastPreview = null;
  let cemuOk = true;                              // dernier état reçu (l'affichage garde l'ancien, l'aperçu non)
  function playerName(p) {
    if (!p) return "?";
    const hp = hostProfile(), hostPlace = hp && (hp.places || [])[0];
    const isH = !!hostPlace && p.place === hostPlace;
    const prof = isH ? hp : profileAt(p.place, p.key);
    const n = shownName(Object.assign({}, p, { isHost: isH }), prof);
    return n === slotName(p.place) ? (prof && prof.name) || slotName(p.place) : n;
  }
  // ---- GamePad : qui l'a vraiment (moteur : manette de la place GamePad + adresse lue dans controller0.xml)
  function gpView() { return (hostSt || {}).gp || { owner: { kind: "?" }, return: null }; }
  function localOk() { const l = (hostSt || {}).local || {}; return !!(l.running && (l.pads || []).length); }
  function gpOwnerText(o, p) {                      // texte du rectangle GamePad (jamais « Personne » si un relais est réglé)
    if (o.kind === "local") return "Toi (manette locale)";
    if (o.kind === "relay") return (p ? playerName(p) : o.friend || "un ami") + (o.alive === false ? " (parti)" : "");
    if (o.kind === "other") return "Manette DSU " + (o.addr || "") + " (réglée à la main ?)";
    if (o.kind === "unknown") return p ? playerName(p) : "Manette inconnue (réglage de Cemu illisible)";
    if (o.kind === "wiimote" && !p) return "GamePad sur un pont Wiimote vide";
    return p ? playerName(p) : null;                 // Wiimote, rien, ou ancien moteur : comme avant
  }
  function decide(src, target) {                   // target : numéro de place, ou "none" (ligne « sans place »)
    const st = hostSt || {}, players = st.players || [], free = st.free_places || [];
    const g = st.game || {};
    if (!cemuOk) return { ok: false, text: "impossible : Cemu ne répond pas" };
    if (g.closing) return { ok: false, text: "impossible : fermeture du jeu en cours" };
    const inGame = g.name ? " — jeu en cours : la Wiimote serait reconnectée (message MotionPlus possible)" : "";
    if (src.kind === "wait") {
      if (target !== 1) return { ok: false, text: "impossible : " + src.name + " a une manette DSU, elle ne peut aller que sur le GamePad" };
      const holder = players.find(x => x.place === 1);
      return { ok: true, text: src.name + " prendrait le GamePad" + (holder ? " (" + playerName(holder) + " repasserait en attente)" : ""),
               action: { fn: "give_gamepad", args: [src.key] } };
    }
    const hp0 = hostProfile(), myPlace = hp0 && (hp0.places || [])[0];
    if (src.kind === "host" || (src.kind === "place" && myPlace && src.place === myPlace && src.place !== 1 && target === 1)) {
      if (target !== 1) return { ok: false, text: "impossible : ta manette locale ne peut aller que sur le GamePad" };
      const o = gpView().owner, p1 = players.find(x => x.place === 1);
      if (o.kind === "local") return { ok: false, text: "le GamePad est déjà à ta manette" };
      if (!localOk()) return { ok: false, text: "impossible : aucune manette sur ce PC (démarre « Mes manettes » et allume la Steam Controller)" };
      const prev = gpOwnerText(o, p1);
      return { ok: true, text: "Tu prendrais le GamePad avec ta manette" + (prev && o.kind !== "wiimote" ? " (" + prev + " le rendrait)" : ""),
               action: { fn: "take_gamepad_local", args: [] } };
    }
    const p = players.find(x => x.place === src.place);
    if (src.place === 1 && target === "none") {      // le GamePad revient à la manette de l'hôte, jamais à une Wiimote
      const o = gpView().owner;
      if (o.kind === "local") return { ok: false, text: "le GamePad est déjà à ta manette" };
      if (!p && o.kind !== "relay" && o.kind !== "other" && o.kind !== "unknown" && o.kind !== "wiimote") return { ok: false, text: "" };
      if (!localOk()) return { ok: false, text: "impossible : aucune manette sur ce PC (démarre « Mes manettes » et allume la Steam Controller)" };
      const who = o.kind === "wiimote" && !p ? "" : gpOwnerText(o, p) || (p ? playerName(p) : "");
      return { ok: true, text: "Le GamePad reviendrait à ta manette" + (who ? " (" + who + " le rendrait)" : ""),
               action: { fn: "take_gamepad_local", args: [] } };
    }
    if (!p) return { ok: false, text: "" };
    const name = playerName(p);
    if (target === "none") return { ok: false, text: "impossible : une Wiimote reste toujours sur une place" };
    if (target === src.place) return { ok: false, text: name + " est déjà sur " + slotName(target) };
    if (target === 1) return { ok: false, text: "impossible : une Wiimote ne peut pas encore piloter le GamePad (prévu plus tard)" };
    if (!p.swappable) return { ok: false, text: "impossible : la manette du GamePad ne peut pas aller sur une place Wiimote" };
    const q = players.find(x => x.place === target);
    if (q) {
      if (!q.swappable) return { ok: false, text: "impossible : " + slotName(target) + " ne peut pas être échangée" };
      return { ok: true, text: name + " deviendrait " + slotName(target) + " (" + playerName(q) + " passerait en " + slotName(src.place) + ")" + inGame,
               action: { fn: "swap_players", args: [src.place, target] } };
    }
    const f = free.find(x => x.place === target);
    if (!f || !f.swappable) return { ok: false, text: "impossible : " + slotName(target) + " est désactivée dans Cemu" };
    const h = held.find(x => x.place === target);
    if (h) return { ok: false, text: "impossible : " + slotName(target) + (h.present ? " est à " + h.name + " (sa Wiimote est perdue, elle peut revenir)"
                                                                       : " est gardée pour " + h.name + " encore " + h.left + " s") };
    return { ok: true, text: name + " deviendrait " + slotName(target) + " (" + slotName(src.place) + " deviendrait libre)" + inGame,
             action: { fn: "swap_players", args: [src.place, target] } };
  }

  // ================= étape 9 : vrai déplacement. Sans jeu : tout de suite au lâcher. Jeu en cours : fenêtre rouge de
  // confirmation. Puis une barre « Déplacé — Annuler » 8 s (échange inverse, une seule fois). Un seul déplacement à la
  // fois ; mêmes fonctions que les anciens boutons (swap_players, give_gamepad, take_gamepad) ; état relu avant chaque appel.
  let moving = false, moveUntil = 0;                 // déplacement en cours ; puis 2 s de calme (lire le nouvel état)
  const MOVE_CALM = 2000, UNDO_FOR = 8000;
  let undoTimer = null;
  function moveBusy() { return moving || Date.now() < moveUntil; }
  const BUSY_TEXT = "impossible : un déplacement est déjà en cours, attends un instant";
  function keyAt(place) { const p = ((hostSt || {}).players || []).find(x => x.place === place); return p ? p.key : null; }
  // messages du moteur (écrits pour les anciens boutons : « joueur N », « place N ») -> les mots des colonnes
  function wiimoteWords(msg) {
    return String(msg || "")
      .replace(/le GamePad \(joueur 1\)/g, "le GamePad")
      .replace(/\b([Ll]a )?place (\d+)\b/g, (m, la, n) => (la ? (la[0] === "L" ? "La " : "la ") : "") + slotName(+n))
      .replace(/\b[Jj]oueur (\d+)\b/g, (m, n) => slotName(+n));
  }
  function snapshot(src, target, d) {               // qui bouge, vers où, et qui occupait la cible au moment du lâcher
    return { src: Object.assign({}, src), target, action: d.action, text: d.text,
             srcKey: src.kind === "wait" ? src.key : keyAt(src.place), tgtKey: target === "none" ? null : keyAt(target),
             game: !!((hostSt || {}).game || {}).name,
             prevGive: prevGive(src, d),
             names: names2(src, target) };
  }
  function prevGive(src, d) {                      // « Prendre le GamePad » sur un ami encore là : la barre peut le lui rendre
    const o = gpView().owner;
    if (src.kind !== "host" || !d.action || d.action.fn !== "take_gamepad_local") return null;
    return o.kind === "relay" && o.alive && o.id != null ? { key: "dsu:" + o.id, name: o.friend || "l'ami" } : null;
  }
  function names2(src, target) {                    // pseudos affichés, pris au lâcher (textes « Déplacé » / « Annulé »)
    const P = (hostSt || {}).players || [];
    const pa = src.kind === "place" ? P.find(x => x.place === src.place) : null, pb = typeof target === "number" ? P.find(x => x.place === target) : null;
    return { a: pa ? playerName(pa) : src.name || "", b: pb ? playerName(pb) : null };
  }
  function swapText(n, from, to) {                  // n.a va de « from » à « to » ; n.b (s'il y en avait un) fait l'inverse
    return n.a + " est maintenant " + slotName(to) + (n.b ? ", " + n.b + " passe en " + slotName(from) : " (" + slotName(from) + " est libre)");
  }
  function confirmBox(snap) {                        // seulement quand un jeu tourne
    closeConfirm();
    const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
    const ov = el("div", "move-overlay");
    ov.id = "nw-move-confirm";
    const box = el("div", "move-box");
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Confirmer le déplacement");
    const who = snap.src.kind === "wait" ? snap.src.name
              : playerName(((hostSt || {}).players || []).find(x => x.place === snap.src.place));
    const dest = snap.target === "none" ? "aucune place (il rend le GamePad)" : slotName(snap.target);
    const back = snap.action.fn === "take_gamepad_local";          // le GamePad revient à la manette de l'hôte
    box.appendChild(el("h2", null, back ? (snap.src.kind === "host" ? "Prendre le GamePad avec ta manette ?" : "Rendre le GamePad à ta manette ?") : "Déplacer " + who + " vers " + dest + " ?"));
    box.appendChild(el("p", "move-detail", snap.text.replace(/ — jeu en cours.*$/, "")));
    box.appendChild(el("p", "move-warn", back ? "Un jeu tourne : le GamePad change de manette tout de suite (celui qui l'avait perd la main)."
                                              : "Un jeu tourne : le jeu va reconnecter la Wiimote (message MotionPlus possible)."));
    const row = el("div", "move-btns");
    const cancel = el("button", null, "Annuler");
    const ok = el("button", "primary warn", "Déplacer");
    row.append(cancel, ok);
    box.appendChild(row);
    ov.appendChild(box);
    cancel.addEventListener("click", () => { closeConfirm(); moving = false; dndText("Annulé : rien n'a été changé.", "", DND_KEEP); });
    ov.addEventListener("click", e => { if (e.target === ov) cancel.click(); });
    ok.addEventListener("click", () => { ok.disabled = cancel.disabled = true; ok.textContent = "Déplacement…"; doMove(snap); });
    document.addEventListener("keydown", escKey);
    document.body.appendChild(ov);
    ok.focus();
  }
  function escKey(e) { if (e.key === "Escape") { const c = document.querySelector("#nw-move-confirm .move-btns button"); if (c && !c.disabled) c.click(); } }
  function closeConfirm() {
    document.removeEventListener("keydown", escKey);
    const o = document.getElementById("nw-move-confirm");
    if (o) o.remove();
  }
  async function freshState() {                      // état frais avant chaque appel : l'ami a pu partir entre-temps
    const api = window.pywebview.api;
    const fresh = await api.get_state();
    cemuOk = !(fresh && fresh.cemu && !fresh.cemu.ok);
    if (cemuOk) hostSt = Object.assign({}, fresh);
    try { const pp = await api.players_profiles(WHO); held = Array.isArray(pp && pp.held) ? pp.held : held; } catch (e) { /* garde la liste */ }
  }
  function finish(r, okText) {                      // okText : notre texte (pseudos + « Wiimote N ») si l'appel a réussi
    moving = false;
    moveUntil = Date.now() + MOVE_CALM;
    r = Object.assign({}, r, { message: r && r.ok && okText ? okText : wiimoteWords(r && r.message) });
    window.__lastMove = r;                            // banc
    if (typeof order === "function") order(Promise.resolve(r));   // app.js : « dernière réponse » + rafraîchissement
    sig = ""; draw();
    return r;
  }
  async function doMove(snap) {
    const api = window.pywebview.api;
    let r;
    try {
      await freshState();
      const src = snap.src.kind === "wait" || snap.src.kind === "host" || snap.src.place === 1 ? snap.src   // GamePad / ma manette : rien ne bouge
                : { kind: "place", place: (((hostSt || {}).players || []).find(x => x.key === snap.srcKey) || {}).place };
      const d = src.place === undefined && src.kind === "place" ? { ok: false, text: "" } : decide(src, snap.target);
      const same = d.ok && d.action && JSON.stringify(d.action) === JSON.stringify(snap.action) &&
                   (snap.target === "none" || keyAt(snap.target) === snap.tgtKey);
      if (!same) r = { ok: false, message: "la situation a changé (" + (d.text || "le joueur n'est plus là") + ") : rien n'a été changé, refais le glissement" };
      else r = await api[snap.action.fn](...snap.action.args);   // même fonction que les anciens boutons
    } catch (e) {
      r = { ok: false, message: "impossible de joindre le lanceur : rien n'a été changé" };
    }
    closeConfirm();
    const isSwap = snap.action.fn === "swap_players";
    const via = r && r.via;                           // 21/12 : « launcher » = ponts renumerotes, Cemu pas touche
    r = finish(r, isSwap ? swapText(snap.names, snap.action.args[0], snap.action.args[1]) : null);
    if (r.ok && isSwap) showUndo(Object.assign({}, snap, { via }), r.message);
    else if (r.ok && snap.prevGive) showUndo(snap, "tu as le GamePad (" + snap.prevGive.name + " l'a rendu)");
    else dndText((r.ok ? "Fait : " : "Pas fait : ") + r.message, r.ok ? "ok" : "error", 6000);
  }
  // ---- « Déplacé — Annuler » : l'échange inverse (même fonction, mêmes deux places), une seule fois, pendant 8 s
  function hideUndo() {
    clearTimeout(undoTimer);
    const u = document.getElementById("nw-undo");
    if (u) u.remove();
  }
  function showUndo(snap, message) {
    hideUndo();
    dndText("", "");
    const t = document.getElementById("nw-dnd-text");
    if (!t) return;
    const bar = document.createElement("div");
    bar.id = "nw-undo";
    bar.className = "undo-bar";
    const txt = document.createElement("span");
    txt.textContent = "Déplacé : " + message + " —";        // le tiret reste collé au texte
    const b = document.createElement("button");
    b.textContent = "Annuler";
    b.addEventListener("click", () => undoMove(snap, b));
    bar.append(txt, b);
    t.before(bar);
    undoTimer = setTimeout(hideUndo, UNDO_FOR);
  }
  async function undoMove(snap, btn) {
    if (moving) { dndText(BUSY_TEXT, "error", DND_KEEP); return; }
    btn.disabled = true;
    moving = true;
    if (snap.prevGive) return undoGive(snap);
    const a = snap.action.args[0], b = snap.action.args[1];   // l'échange a mis srcKey en b (et l'ancien occupant de b en a)
    let r;
    try {
      await freshState();
      const same = snap.via === "launcher" ? keyAt(b) != null       // par le lanceur : la cle reste a la place (net:N)
                 : keyAt(b) === snap.srcKey && keyAt(a) === snap.tgtKey;
      if (!same) r = { ok: false, message: "la situation a changé depuis : rien n'a été annulé" };
      else r = await window.pywebview.api.swap_players(b, a);
    } catch (e) {
      r = { ok: false, message: "impossible de joindre le lanceur : rien n'a été annulé" };
    }
    hideUndo();
    r = finish(r, swapText(snap.names, b, a));
    dndText((r.ok ? "Annulé : " : "Pas annulé : ") + r.message, r.ok ? "ok" : "error", 6000);
  }
  async function undoGive(snap) {                    // « Annuler » après « Prendre le GamePad » : le GamePad revient à l'ami
    let r;
    try {
      await freshState();
      const o = gpView().owner, rs = (hostSt || {}).relay || {};
      if (o.kind !== "local" || !(rs.running && rs.agent_alive)) r = { ok: false, message: "la situation a changé depuis : rien n'a été annulé" };
      else r = await window.pywebview.api.give_gamepad(snap.prevGive.key);   // même fonction que « Donner le GamePad »
    } catch (e) {
      r = { ok: false, message: "impossible de joindre le lanceur : rien n'a été annulé" };
    }
    hideUndo();
    r = finish(r, snap.prevGive.name + " a de nouveau le GamePad");
    dndText((r.ok ? "Annulé : " : "Pas annulé : ") + r.message, r.ok ? "ok" : "error", 6000);
  }
  function startMove(src, target, d) {               // au lâcher (ou « Libérer » le GamePad)
    if (moveBusy()) { dndText(BUSY_TEXT, "error", DND_KEEP); return; }
    moving = true;
    lastPreview = d;
    hideUndo();
    dndText("", "");
    const snap = snapshot(src, target, d);
    if (snap.game) confirmBox(snap);                 // jeu en cours : fenêtre rouge d'abord
    else { dndText("Déplacement…", ""); doMove(snap); }   // sans jeu : tout de suite
  }

  // ================= bêta : « Libérer » une Wiimote d'ami. Le moteur demande à son lanceur (à jour) d'arrêter ce pont ;
  // la place est libre tout de suite. Fenêtre rouge si un jeu tourne ; sinon tout de suite. Avancement dans la colonne.
  function releaseText(r) {
    const w = slotName(r.place);
    if (r.state === "pending") return "Libération en cours… (" + r.name + ", encore " + r.left + " s)";
    if (r.state === "done") return w + " libérée (" + r.name + " peut la relancer)";
    return r.name + " n'a pas répondu : " + w + " pas libérée (essaie « Expulser »)";
  }
  function decideRelease(place) {
    const st = hostSt || {}, g = st.game || {}, w = slotName(place);
    if (!cemuOk) return { ok: false, text: "impossible : Cemu ne répond pas" };
    if (g.closing) return { ok: false, text: "impossible : fermeture du jeu en cours" };
    const p = (st.players || []).find(x => x.place === place);
    if (!p) return { ok: false, text: w + " est déjà libre" };
    const hp = hostProfile(), mine = (hp && (hp.places || []).includes(place)) || p.device === "Wiimote de ce PC";
    if (!/^net:\d$/.test(p.key || "")) return { ok: false, text: mine ? w + " est ta propre Wiimote : rien à libérer (tu peux la glisser sur une autre place)"
                                                                     : w + " n'est pas une Wiimote d'ami : rien à libérer" };
    const fr = ((st.kick || {}).friends || []).filter(f => (f.places || []).includes(place));
    if (!fr.length) return { ok: false, text: w + " : aucun lanceur ami n'annonce cette Wiimote (ami parti ?) : rien à libérer" };
    if (fr.length > 1) return { ok: false, text: w + " : deux amis annoncent cette Wiimote, rien n'a été fait" };
    const f = fr[0];
    if (!f.can_release) return { ok: false, text: "impossible de libérer " + w + " (" + f.name + ") : son lanceur doit être mis à jour (« Mettre à jour », bêta cochée) ; sinon utilise « Expulser »" };
    const cur = (st.releases || []).find(x => x.place === place && x.state === "pending");
    if (cur) return { ok: false, text: releaseText(cur) };
    return { ok: true, name: f.name, text: f.name + " rendrait " + w + " : son lanceur arrête cette Wiimote, la place devient libre ; il pourra la relancer (« Relancer ma Wiimote », première place libre)" };
  }
  function releaseBox(place, d) {
    closeConfirm();
    const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
    const ov = el("div", "move-overlay");
    ov.id = "nw-move-confirm";
    const box = el("div", "move-box");
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Libérer " + slotName(place));
    box.appendChild(el("h2", null, "Libérer " + slotName(place) + " (" + d.name + ") ?"));
    box.appendChild(el("p", "move-detail", d.text));
    box.appendChild(el("p", "move-warn", "Un jeu tourne : le jeu va demander de reconnecter la Wiimote (pause possible)."));
    const row = el("div", "move-btns");
    const cancel = el("button", null, "Annuler");
    const ok = el("button", "primary warn", "Libérer");
    row.append(cancel, ok);
    box.appendChild(row);
    ov.appendChild(box);
    cancel.addEventListener("click", () => { closeConfirm(); moving = false; dndText("Annulé : rien n'a été changé.", "", DND_KEEP); });
    ov.addEventListener("click", e => { if (e.target === ov) cancel.click(); });
    ok.addEventListener("click", () => { ok.disabled = cancel.disabled = true; ok.textContent = "Libération…"; doRelease(place, d); });
    document.addEventListener("keydown", escKey);
    document.body.appendChild(ov);
    ok.focus();
  }
  async function doRelease(place, d) {
    let r;
    try { r = await window.pywebview.api.release_wiimote(place); }
    catch (e) { r = { ok: false, message: "impossible de joindre le lanceur : rien n'a été changé" }; }
    closeConfirm();
    moving = false;
    moveUntil = Date.now() + MOVE_CALM;
    window.__lastRelease = r;                          // banc
    if (typeof order === "function") order(Promise.resolve(r));
    sig = ""; draw();
    dndText(r && r.ok ? "Libération en cours… : " + slotName(place) + " (" + d.name + ")" : "Pas fait : " + ((r && r.message) || ""),
            r && r.ok ? "ok" : "error", 6000);
  }
  function startRelease(place) {
    if (moveBusy()) { dndText(BUSY_TEXT, "error", DND_KEEP); return; }
    const d = decideRelease(place);
    lastPreview = d;
    if (!d.ok) { dndText(d.text, "error", 6000); return; }
    moving = true;
    hideUndo();
    if (((hostSt || {}).game || {}).name) releaseBox(place, d);      // jeu en cours : fenêtre rouge d'abord
    else { dndText("Libération…", ""); doRelease(place, d); }
  }

  // ================= beta : Expulser / Bannir / Réadmettre. Toujours une confirmation ; rouge si un jeu tourne ; la
  // question de la protection des Wiimotes (décochée) est posée dans la même fenêtre. Moteur : kick_friend / ban_friend.
  let kicking = false;
  function kickBox(f, ban, protectOff, forced) {
    closeConfirm();
    const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
    const st = hostSt || {}, game = !!(st.game || {}).name, verb = ban ? "Bannir" : "Expulser";
    const o = gpView().owner, gp = o.kind === "relay" && o.ip === f.ip;
    const ov = el("div", "move-overlay");
    ov.id = "nw-move-confirm";
    const box = el("div", "move-box");
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", verb + " " + f.name);
    box.appendChild(el("h2", null, verb + " " + f.name + " ?"));
    box.appendChild(el("p", "move-detail", f.name + " est retiré de la session : ses manettes sont lâchées par Cemu, ses places libérées" +
      (gp ? (localOk() ? ", le GamePad revient à ta manette" : ", le GamePad reste au repos (aucune manette sur ce PC)") : "") + ". " +
      (ban ? "Son adresse (" + f.ip + ") est bloquée jusqu'à « Réadmettre » ou « Nouveau code »."
           : "Il pourra revenir avec le code.")));
    if (protectOff) box.appendChild(el("p", "move-detail", forced || "La protection des Wiimotes est désactivée : sa Wiimote resterait active. Réactiver la protection et " + verb.toLowerCase() + " ?"));
    if (game) box.appendChild(el("p", "move-warn", "Un jeu tourne : sa manette disparaît tout de suite (le jeu peut se mettre en pause)."));
    const row = el("div", "move-btns");
    const cancel = el("button", null, "Annuler");
    const ok = el("button", "primary" + (game || ban ? " warn" : ""), protectOff ? "Réactiver la protection et " + verb.toLowerCase() : verb);
    row.append(cancel, ok);
    box.appendChild(row);
    ov.appendChild(box);
    cancel.addEventListener("click", () => { closeConfirm(); kicking = false; dndText("Annulé : rien n'a été changé.", "", DND_KEEP); });
    ov.addEventListener("click", e => { if (e.target === ov) cancel.click(); });
    ok.addEventListener("click", () => { ok.disabled = cancel.disabled = true; ok.textContent = ban ? "Bannissement…" : "Expulsion…"; doKick(f, ban, protectOff); });
    document.addEventListener("keydown", escKey);
    document.body.appendChild(ov);
    ok.focus();
  }
  async function doKick(f, ban, protectOk) {
    let r;
    try { r = await window.pywebview.api[ban ? "ban_friend" : "kick_friend"](f.ip, !!protectOk); }
    catch (e) { r = { ok: false, message: "impossible de joindre le lanceur : rien n'a été changé" }; }
    closeConfirm();
    if (r && r.need_protect) { kickBox(f, ban, true, r.message); return; }   // la protection a été décochée entre-temps
    kicking = false;
    window.__lastKick = r;                            // banc
    if (typeof order === "function") order(Promise.resolve(r));
    sig = ""; draw();
    dndText((r && r.ok ? "Fait : " : "Pas fait : ") + ((r && r.message) || ""), r && r.ok ? "ok" : "error", 8000);
  }
  async function doReadmit(ip, name, btn) {
    btn.disabled = true;
    let r;
    try { r = await window.pywebview.api.readmit_friend(ip); }
    catch (e) { r = { ok: false, message: "impossible de joindre le lanceur : rien n'a été changé" }; }
    window.__lastKick = r;
    if (typeof order === "function") order(Promise.resolve(r));
    sig = ""; draw();
    dndText((r && r.ok ? "Fait : " : "Pas fait : ") + ((r && r.message) || ""), r && r.ok ? "ok" : "error", 6000);
  }
  if (isHost) document.addEventListener("click", e => {
    const kb = e.target.closest && e.target.closest("#nw-plist .prow-acts button[data-kick]");
    if (kb) {
      if (kicking || moveBusy()) { dndText(BUSY_TEXT, "error", DND_KEEP); return; }
      kicking = true;
      const pr = (hostSt || {}).protect || {};
      kickBox({ ip: kb.dataset.ip, name: kb.dataset.name }, kb.dataset.kick === "ban", !!(pr.supported && pr.on === false));
      return;
    }
    const rb = e.target.closest && e.target.closest("#nw-plist .readmit-btn");
    if (rb) doReadmit(rb.dataset.ip, rb.dataset.name, rb);
  });

  let dndTimer = null, dropped = false;
  const DND_KEEP = 4000;                            // texte du lâcher / de « Libérer » : visible 4 s puis effacé
  function dndText(text, cls, keepMs) {
    clearTimeout(dndTimer);
    const t = document.getElementById("nw-dnd-text");
    if (t) { t.textContent = text; t.className = "small dnd-text" + (cls ? " " + cls : ""); }
    if (keepMs) dndTimer = setTimeout(() => dndText("", ""), keepMs);
  }
  function clearLit() { for (const e of document.querySelectorAll(".dnd-ok, .dnd-no, .dnd-src")) e.classList.remove("dnd-ok", "dnd-no", "dnd-src"); }
  function targetOf(e) {
    const c = e.target.closest && e.target.closest("#nw-gp, #nw-wcols .wcol[data-place]");
    if (c) return { el: c, place: +c.dataset.place };
    const no = e.target.closest && e.target.closest("#nw-plist");     // la liste : « rendre le GamePad »
    return no ? { el: no, place: "none" } : null;
  }
  function markDraggable(st) { /* disposition de la maquette : les éléments glissables sont posés par drawBoard() */ }
  if (isHost) {
    document.addEventListener("dragstart", e => {
      const src = e.target.closest && e.target.closest("#nw-plist [data-drag], #nw-gp[data-drag], #nw-wcols [data-drag]");
      if (!src) return;
      const st = hostSt || {};
      const [kind, n] = src.dataset.drag.split(":");
      if (kind === "wait") {
        const w = (st.waiting || [])[+n];
        if (!w) return;
        drag = { kind: "wait", key: w.key, name: w.name || w.default_name || "la manette" };
      } else if (kind === "host") {
        drag = { kind: "host", name: "toi" };          // ma ligne : prendre le GamePad avec ma manette locale
      } else {
        drag = { kind: "place", place: +n };
      }
      dropped = false;
      src.classList.add("dnd-src");
      try { e.dataTransfer.setData("text/plain", "nw"); e.dataTransfer.effectAllowed = "move"; } catch (x) { /* banc */ }
      dndText("Glisse sur le GamePad ou sur une Wiimote…", "");
    });
    // « Libérer » : GamePad = reprendre le GamePad (fonction existante) ; Wiimote d'ami = startRelease (bêta).
    document.addEventListener("click", e => {
      const tb = e.target.closest && e.target.closest("#nw-gp .take-btn");
      if (tb) {                                      // « Prendre le GamePad » : comme glisser ma ligne sur le GamePad
        if (moveBusy()) { dndText(BUSY_TEXT, "error", DND_KEEP); return; }
        const d = decide({ kind: "host", name: "toi" }, 1);
        if (d.ok && d.action) startMove({ kind: "host", name: "toi" }, 1, d);
        else dndText(d.text, "error", DND_KEEP);
        return;
      }
      const b = e.target.closest && e.target.closest("#nw-gp .free-btn, #nw-wcols .free-btn");
      if (!b) return;
      const place = +b.dataset.free;
      let d;
      if (place === 1) {
        d = decide({ kind: "place", place: 1 }, "none");
        if (d.ok && d.action) { startMove({ kind: "place", place: 1 }, "none", d); return; }
      }
      else { startRelease(place); return; }            // bêta : vrai « Libérer » d'une Wiimote d'ami
      lastPreview = d;
      dndText((d.ok ? "Aperçu seulement, rien n'a été changé : " : "") + d.text, d.ok ? "ok" : "error", DND_KEEP);
    });
    const over = e => {
      if (!drag) return;
      const t = targetOf(e);
      for (const x of document.querySelectorAll(".dnd-ok, .dnd-no")) if (!t || x !== t.el) x.classList.remove("dnd-ok", "dnd-no");
      if (!t) return;
      const d = moveBusy() ? { ok: false, text: BUSY_TEXT } : decide(drag, t.place);
      if (!d.text) return;
      e.preventDefault();                           // la case accepte le lâcher (la confirmation vient au lâcher)
      t.el.classList.add(d.ok ? "dnd-ok" : "dnd-no");
      t.el.classList.remove(d.ok ? "dnd-no" : "dnd-ok");
      dndText(d.text, d.ok ? "ok" : "error");
    };
    document.addEventListener("dragenter", over);
    document.addEventListener("dragover", over);
    document.addEventListener("drop", e => {
      if (!drag) return;
      const t = targetOf(e);
      if (!t) return;
      e.preventDefault();
      const d = decide(drag, t.place);
      dropped = true;
      if (moveBusy()) { dndText(BUSY_TEXT, "error", DND_KEEP); return; }
      if (d.ok && d.action) { startMove(drag, t.place, d); return; }        // étape 9 : confirmation, puis vrai appel
      lastPreview = d;
      dndText(d.text, "error", DND_KEEP);
    });
    document.addEventListener("dragend", () => {
      if (drag && !dropped) dndText("", "");           // lâché ailleurs : le texte d'aperçu s'en va tout de suite
      drag = null; dropped = false; clearLit();
    });
  }

  // une carte ou une place a perdu son dessin (refaite par app.js / tabs.js) : il faut redessiner, même si les données
  // n'ont pas changé. (Avant : on comparait un compte de dessins mesuré juste après l'effacement : toujours le même,
  // donc plus de redessin tant que la lecture des profils était lente -> places sans photo ni manette.)
  function missing() {
    if (!isHost) return false;
    for (const e of document.querySelectorAll(".player-card[data-place], .place-tile.busy[data-place]"))
      if (!e.querySelector(".pv-slot .pv-badge")) return true;
    const box = document.getElementById("player-cards");
    return !!box && !box.querySelector(".pv-host-card") && !box.querySelector(".pv-badge .pv-text");
  }

  function draw() {
    const players = isHost ? (hostSt || {}).players : friendPlayers;
    const ses = (hostSt || {}).session || {};
    const key = JSON.stringify([last, players, imgs.size, pads, isHost ? [(hostSt || {}).waiting, (hostSt || {}).game, cemuOk, held, (hostSt || {}).gp, localOk(),
                                (hostSt || {}).kick, ses.banned, ses.kicked, (hostSt || {}).releases] : [mine, local]]);
    if (key === sig && !missing()) return;
    if (drag) return;                        // pendant un glissement : on ne refait rien (l'élément tenu resterait orphelin)
    sig = key;
    if (isHost) { drawHost(hostSt); drawBoard(hostSt); } else { drawFriend(friendPlayers); drawMe(friendPlayers); drawFriendList(friendPlayers); }
  }

  async function poll() {
    try {
      const r = await window.pywebview.api.players_profiles(WHO);
      if (!r || !r.beta) return;
      palette = r.palette || palette;
      pads = r.pad_states && typeof r.pad_states === "object" ? r.pad_states : {};
      last = { profiles: r.profiles || [], conflicts: r.conflicts || [] };
      if (!isHost) { friendPlayers = r.players || []; refreshMine(); }
      held = Array.isArray(r.held) ? r.held : [];
      const np = document.getElementById("nw-next-place");     // hôte : prochaine place libre (rien n'est changé)
      if (np && "next_place" in r) {
        np.textContent = r.next_place ? "Prochaine place libre : " + r.next_place.label + " (pont " + r.next_place.slot + ")"
                                      : "Prochaine place libre : aucune (toutes les places Wiimote sont prises)";
      }
      draw();
    } catch (e) { /* lanceur occupé : réessayé à la seconde suivante */ }
  }

  function start() { if (!timer) { timer = setInterval(poll, 1000); poll(); } }
  function stop() {
    clearInterval(timer); timer = null; sig = "";
    const line = document.getElementById("players-line");        // remis exactement comme avant
    if (line) { line.classList.remove("nw-hide"); if (!line.getAttribute("class")) line.removeAttribute("class"); }
  }

  return {
    start, stop, friendLocal,                          // friendLocal : état local de l'ami (carte « Moi »)
    hostState(st) {
      cemuOk = !(st && st.cemu && !st.cemu.ok);
      if (st && st.cemu && !st.cemu.ok && hostSt) { draw(); return; }   // état incomplet : on garde l'ancien
      hostSt = Object.assign({}, st); draw();               // copie : le dernier état complet reste intact
    },     // tabs.js, à chaque état de l'hôte (cartes refaites par app.js)
    _debug: () => ({ imgs: imgs.size, asked: asked.size, last }),
    _decide: (src, target) => decide(src, target),   // banc étape 8
    _lastPreview: () => lastPreview,
  };
})();
