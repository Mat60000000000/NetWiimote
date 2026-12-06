// Bloc « Mon profil » (bêta) : photo recadrée en rond, couleur de Wiimote, symbole. Tout est gardé par le lanceur
// (config/profil pour l'ami, config/profil_hote pour l'hôte ; rien sur le réseau). Les images sont converties ici en
// PNG de la bonne taille ; le lanceur refuse le reste.
// Réutilisable : NWProfile.mount(conteneur, "friend" | "host") ; les éléments sont trouvés par data-id DANS le
// conteneur (jamais d'id global : la page ami / hôte a déjà ses propres id, ex. last-reply). Deux dispositions :
// la page profil.html et les 3 cartes de l'onglet « Ma partie » (NWProfile.CARDS).
const ALLOWED = ["image/png", "image/jpeg", "image/webp"];

// dessins des symboles (24 x 24)
const SYMBOL_PATHS = {
  star: "M12 2l2.9 6.6 7.1.6-5.4 4.7 1.6 7L12 17.3 5.8 20.9l1.6-7L2 9.2l7.1-.6z",
  heart: "M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54z",
  bolt: "M13 2L4 14h6l-1 8 9-12h-6z",
  moon: "M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z",
  drop: "M12 2C12 2 5 10 5 14.5a7 7 0 0 0 14 0C19 10 12 2 12 2z",
  diamond: "M12 2l8 10-8 10-8-10z",
};
const SVGNS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs) {
  const e = document.createElementNS(SVGNS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  return e;
}

function symbolNode(id, color, images) {
  if (id.startsWith("host:")) {                                 // étape 6 : image partagée par l'hôte (déjà reçue)
    const im = (window.NW_HOST_IMAGES || []).find(i => "host:" + i.id === id);
    if (!im) return symbolNode("none", null, images);
    const img = document.createElement("img");
    img.src = im.data;
    return img;
  }
  if (id.startsWith("img:")) {
    const im = (images || []).find(i => "img:" + i.id === id);
    if (!im) return symbolNode("none", null, images);          // image supprimée entre-temps
    const img = document.createElement("img");
    img.src = im.data;
    return img;
  }
  const s = svgEl("svg", { viewBox: "0 0 24 24" });
  if (id === "none") {
    s.appendChild(svgEl("path", { d: "M6 6l12 12M18 6L6 18", stroke: "#8B93A7", "stroke-width": "2.5", "stroke-linecap": "round" }));
  } else {
    s.appendChild(svgEl("path", { d: SYMBOL_PATHS[id], fill: color || "#E8EAF0" }));
  }
  return s;
}

// petite Wiimote dessinée avec les couleurs choisies (pas d'image officielle)
function wiimoteNode(c) {
  const s = svgEl("svg", { viewBox: "0 0 60 180", width: "40", height: "120" });
  s.appendChild(svgEl("rect", { x: 2, y: 2, width: 56, height: 176, rx: 14, fill: c.hex, stroke: "rgba(0,0,0,.35)" }));
  s.appendChild(svgEl("rect", { x: 9, y: 10, width: 42, height: 160, rx: 10, fill: c.plate }));
  s.appendChild(svgEl("rect", { x: 25, y: 18, width: 10, height: 30, rx: 2, fill: c.dpad }));
  s.appendChild(svgEl("rect", { x: 15, y: 28, width: 30, height: 10, rx: 2, fill: c.dpad }));
  s.appendChild(svgEl("circle", { cx: 30, cy: 66, r: 8, fill: c.abtn, stroke: "rgba(0,0,0,.3)" }));
  s.appendChild(svgEl("circle", { cx: 30, cy: 132, r: 5, fill: c.b12, stroke: "rgba(0,0,0,.3)" }));
  s.appendChild(svgEl("circle", { cx: 30, cy: 150, r: 5, fill: c.b12, stroke: "rgba(0,0,0,.3)" }));
  return s;
}

// petit GamePad dessiné : coque = couleur, boutons / sticks / croix = gp, cadre de l'écran = frame (aussi players_view.js)
function gamepadNode(c) {
  const s = svgEl("svg", { viewBox: "0 0 160 90", width: "120", height: "68" });
  s.appendChild(svgEl("rect", { x: 2, y: 4, width: 156, height: 82, rx: 16, fill: c.hex, stroke: "rgba(0,0,0,.35)" }));
  s.appendChild(svgEl("rect", { x: 40, y: 12, width: 80, height: 58, rx: 4, fill: c.frame }));
  s.appendChild(svgEl("rect", { x: 46, y: 17, width: 68, height: 48, rx: 2, fill: "#1b1f27" }));
  for (const x of [21, 139]) s.appendChild(svgEl("circle", { cx: x, cy: 26, r: 9, fill: c.gp, stroke: "rgba(0,0,0,.3)" }));
  s.appendChild(svgEl("rect", { x: 17, y: 46, width: 8, height: 24, rx: 1.5, fill: c.gp }));
  s.appendChild(svgEl("rect", { x: 9, y: 54, width: 24, height: 8, rx: 1.5, fill: c.gp }));
  for (const [x, y] of [[139, 48], [139, 68], [129, 58], [149, 58]])
    s.appendChild(svgEl("circle", { cx: x, cy: y, r: 4.5, fill: c.gp, stroke: "rgba(0,0,0,.3)" }));
  return s;
}


// ---- dessins EXACTS de la maquette (launcher/maquette/DESSINS_MAQUETTE.md) : page hôte bêta (« Ma partie » et aperçu du profil)
const MQ_EMB = { mario: "#d4202a", luigi: "#2f9e44", peach: "#ee6fa5", daisy: "#d98a1a", harmony: "#5fbfae", yoshi: "#6fb02a",
                 birdo: "#ec5fb5", toad: "#c8262e", wario: "#5d2f93", waluigi: "#5d2f93", dk: "#7a4a22", bowser: "#1f5a2e",
                 boo: "#9a4bd0", goomba: "#a35d3d", kamek: "#2f9fe0", flora: "#35993a" };
const MQ_INK_WHITE = ["mario", "luigi", "waluigi", "goomba", "kamek", "flora"];
const MQ_GRAY = { hex: "#3a4656", plate: "#3a4656", dpad: "#27303c", abtn: "#2e3846", b12: "#2e3846" };
let mqClipN = 0;
// c : couleur de la palette (null = gris) ; sym : {d: chemin 24x24} ou {url: image} ou null ; led : 1..4 (null = sans voyants)
function maqWiimote(c, sym, led, w, h) {
  const on = !!(c && c.id), k = on ? c : MQ_GRAY;
  const s = svgEl("svg", { width: w, height: h, viewBox: "0 0 44 110", "aria-hidden": "true" });
  const id = "mqclip" + (++mqClipN);
  const cp = svgEl("clipPath", { id: id });
  cp.appendChild(svgEl("circle", { cx: 22, cy: 64, r: 8 }));
  s.appendChild(cp);
  s.appendChild(svgEl("rect", { x: 3, y: 2, width: 38, height: 106, rx: 12, fill: k.hex, stroke: "rgba(255,255,255,0.35)", "stroke-width": 2 }));
  s.appendChild(svgEl("rect", { x: 8, y: 50, width: 28, height: 52, rx: 9, fill: k.plate }));
  s.appendChild(svgEl("path", { d: "M18 10h8v6h6v8h-6v6h-8v-6h-6v-8h6z", fill: k.dpad }));
  s.appendChild(svgEl("circle", { cx: 22, cy: 40, r: 5.5, fill: k.abtn }));
  const has = on && sym && (sym.d || sym.url);
  s.appendChild(svgEl("circle", { cx: 22, cy: 64, r: 8.5, fill: has ? "#ffffff" : "transparent", stroke: has ? "rgba(0,0,0,0.18)" : "transparent", "stroke-width": 1 }));
  if (has && sym.url) s.appendChild(svgEl("image", { href: sym.url, x: 14, y: 56, width: 16, height: 16, preserveAspectRatio: "xMidYMid slice", "clip-path": "url(#" + id + ")" }));
  else if (has) {                                  // symboles du lanceur (24 x 24) ramenés à 14 x 14 comme la maquette
    const g = svgEl("g", { transform: "translate(15,57) scale(" + 14 / 24 + ")" });
    g.appendChild(svgEl("path", { d: sym.d, fill: MQ_EMB[c.id] || c.hex }));
    s.appendChild(g);
  }
  s.appendChild(svgEl("circle", { cx: 22, cy: 79, r: 2.8, fill: k.b12 }));
  s.appendChild(svgEl("circle", { cx: 22, cy: 86, r: 2.8, fill: k.b12 }));
  if (led) {
    const ink = on ? (MQ_INK_WHITE.includes(c.id) ? "#ffffff" : "#1b2531") : "#cfd8e3";
    [9, 16.5, 24, 31.5].forEach((x, i) => s.appendChild(svgEl("rect", { x: x, y: 93, width: 5, height: 4, rx: 1,
      fill: i + 1 === led ? ink : "rgba(128,128,128,0.35)" })));
  }
  return s;
}
// GamePad (viewBox 0 0 150 90), coins très arrondis (rx 26)
function maqGamepad(c, w, h) {
  const on = !!(c && c.id);
  const body = on ? c.hex : "#2b3848", plate = on ? c.gp || c.plate : "#4a5b70", frame = on ? c.frame || plate : "#4a5b70";
  const s = svgEl("svg", { width: w, height: h, viewBox: "0 0 150 90", role: "img", "aria-label": "Icône GamePad" });
  s.appendChild(svgEl("rect", { x: 2, y: 8, width: 146, height: 74, rx: 26, fill: body, stroke: "rgba(255,255,255,0.35)", "stroke-width": 2 }));
  s.appendChild(svgEl("rect", { x: 36, y: 18, width: 78, height: 52, rx: 7, fill: frame }));
  s.appendChild(svgEl("rect", { x: 41, y: 23, width: 68, height: 42, rx: 4, fill: "#0b1118" }));
  const pl = { fill: plate, stroke: "rgba(0,0,0,0.18)" };
  s.appendChild(svgEl("circle", Object.assign({ cx: 20, cy: 36, r: 9, "stroke-width": 1 }, pl)));
  s.appendChild(svgEl("circle", Object.assign({ cx: 130, cy: 36, r: 9, "stroke-width": 1 }, pl)));
  s.appendChild(svgEl("path", Object.assign({ d: "M21 52h6v5h5v6h-5v5h-6v-5h-5v-6h5z", "stroke-width": 1 }, pl)));
  for (const [x, y] of [[128, 55], [128, 67], [122, 61], [134, 61], [75, 77]])
    s.appendChild(svgEl("circle", Object.assign({ cx: x, cy: y, r: 3.2, "stroke-width": 0.8 }, pl)));
  return s;
}

const NWProfile = {
  mount(root, WHO) {
  const $ = id => root.querySelector('[data-id="' + id + '"]');
  const api = () => window.pywebview.api;
  let prof = null;
  function reply(r) {
    const p = $("last-reply");
    p.textContent = r.message || "-";
    p.className = "small " + (r.ok ? "ok" : "error");
  }
  
  async function reload() {
    prof = await api().profile_get(WHO);
    render();
  }
  
  function colorOf(id) { return prof.palette.find(c => c.id === id) || null; }
  
  function render() {
    const net = $("net-status");                   // beta : profil envoyé à l'hôte, ou son refus
    if (net) {
      net.textContent = prof.net ? "Réseau : " + prof.net.text : "";
      net.className = "small " + (prof.net ? (prof.net.level === "ok" ? "ok" : prof.net.level === "error" ? "error" : "muted") : "");
    }
    const mine = $("my-symbols") || $("symbols");   // cartes : mes images à part
    if (mine !== $("symbols")) mine.textContent = "";
    const c = colorOf(prof.color);
    window.NW_HOST_IMAGES = prof.host_images || [];
    // aperçu
    $("pv-photo").src = prof.photo || "";
    $("pv-photo").style.visibility = prof.photo ? "visible" : "hidden";
    $("pv-wiimote").textContent = "";
    if (c) {                                       // hôte et ami : les dessins de la maquette, même taille qu'avant (Wiimote 120 de haut, GamePad 120 de large), voyant 1
      const sym = prof.symbol || "none";
      let sy = null;
      if (sym.startsWith("img:")) { const im = (prof.images || []).find(i => "img:" + i.id === sym); if (im) sy = { url: im.data }; }
      else if (sym.startsWith("host:")) { const im = (window.NW_HOST_IMAGES || []).find(i => "host:" + i.id === sym); if (im) sy = { url: im.data }; }
      else if (SYMBOL_PATHS[sym]) sy = { d: SYMBOL_PATHS[sym] };
      const wm = maqWiimote(c, sy, 1, 48, 120);
      wm.setAttribute("class", "pv-wm-maq");
      $("pv-wiimote").appendChild(wm);
      const gp = maqGamepad(c, 120, 72);
      gp.setAttribute("class", "pv-gp-preview pv-gp-maq");
      $("pv-wiimote").appendChild(gp);
    } else if (c) {
      $("pv-wiimote").appendChild(wiimoteNode(c));
      const gp = gamepadNode(c);                    // morceau A : le GamePad à la même couleur
      gp.setAttribute("class", "pv-gp-preview");
      $("pv-wiimote").appendChild(gp);
    }
    $("pv-symbol").textContent = "";
    $("pv-symbol").appendChild(symbolNode(prof.symbol, c ? c.hex : null, prof.images));
    const pr = $("pseudo-row");                     // hôte seulement : son pseudo, montré aux amis
    if (pr) {
      pr.classList.toggle("hidden", WHO !== "host");
      if (WHO === "host" && document.activeElement !== $("pseudo")) $("pseudo").value = prof.pseudo || "";
    }
    $("pv-text").textContent = c ? c.name + (prof.color_default ? " (par défaut : choisis ta couleur)" : "") : "aucune couleur choisie";
    // palette : pastille coupée en diagonale (55 % / 45 %)
    const pal = $("palette");
    pal.textContent = "";
    for (const col of prof.palette) {
      const b = document.createElement("button");
      const takenBy = (prof.taken || {})[col.id];
      b.className = "swatch" + (col.id === prof.color ? " selected" : "") + (takenBy ? " taken" : "");
      b.title = takenBy ? col.name + " : déjà prise par " + takenBy : col.name;
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.style.background = "linear-gradient(135deg, " + col.sw[0] + " 54.5%, " + col.sw[1] + " 55.5%)";   // diagonale lissee
      b.appendChild(chip);
      b.appendChild(document.createTextNode(col.name));
      if (takenBy) {                                // couleur gardée à pleine intensité, « prise par <pseudo> » à côté
        const by = document.createElement("span");
        by.className = "taken-by";
        by.textContent = "prise par " + takenBy;
        b.appendChild(by);
      }
      b.addEventListener("click", async () => { reply(await api().profile_set_color(col.id, WHO)); reload(); });
      pal.appendChild(b);
    }
    // symboles : proposés, puis les images de l'ami
    const sy = $("symbols");
    sy.textContent = "";
    const ids = prof.symbols.map(s => ({ id: s.id, name: s.name, own: false }))
      .concat((prof.host_images || []).map((im, i) => ({ id: "host:" + im.id, name: "Symbole de l'hôte " + (i + 1), own: false, host: true })))
      .concat(prof.images.map((im, i) => ({ id: "img:" + im.id, name: "Mon image " + (i + 1), own: true, iid: im.id, shared: im.shared })));
    for (const s of ids) {
      const b = document.createElement("button");
      b.className = "sym" + (s.id === prof.symbol ? " selected" : "");
      b.title = s.name + (s.own ? " (clic droit : supprimer)" : "");
      if (s.host) b.classList.add("sym-host");
      b.appendChild(symbolNode(s.id, c ? c.hex : null, prof.images));
      b.addEventListener("click", async () => { reply(await api().profile_set_symbol(s.id, WHO)); reload(); });
      if (s.own) b.addEventListener("contextmenu", async ev => {
        ev.preventDefault();
        if (!confirm("Supprimer cette image ?")) return;
        reply(await api().profile_remove_image(s.iid, WHO)); reload();
      });
      if (s.own) {               // hôte : Partagée / Privée sous chacune de ses images
        const cell = document.createElement("div");
        cell.className = "sym-cell";
        const t = document.createElement("button");
        t.className = "share" + (s.shared ? " on" : "");
        t.textContent = s.shared ? "Partagée" : "Privée";
        t.title = "seules les images partagées sont envoyées aux autres joueurs (mode bêta) ; une image privée ne quitte jamais ce PC";
        t.addEventListener("click", async () => { reply(await api().profile_set_shared(s.iid, !s.shared, WHO)); reload(); });
        cell.appendChild(b);
        cell.appendChild(t);
        mine.appendChild(cell);
      } else {
        (s.own ? mine : sy).appendChild(b);
      }
    }
  }
  
  // ---- lecture d'une image choisie : PNG, JPEG ou WebP seulement (type annoncé ET premiers octets), jamais de SVG
  async function readImage(file) {
    if (!file) return null;
    if (!ALLOWED.includes(file.type)) { reply({ ok: false, message: "format refusé : PNG, JPEG ou WebP seulement" }); return null; }
    const head = new Uint8Array(await file.slice(0, 12).arrayBuffer());
    const isPng = head[0] === 0x89 && head[1] === 0x50 && head[2] === 0x4e && head[3] === 0x47;
    const isJpg = head[0] === 0xff && head[1] === 0xd8 && head[2] === 0xff;
    const isWebp = String.fromCharCode(...head.slice(0, 4)) === "RIFF" && String.fromCharCode(...head.slice(8, 12)) === "WEBP";
    if (!(isPng || isJpg || isWebp)) { reply({ ok: false, message: "ce fichier n'est pas une vraie image PNG, JPEG ou WebP" }); return null; }
    try { return await createImageBitmap(file); }
    catch (e) { reply({ ok: false, message: "image illisible" }); return null; }
  }
  
  // ---- photo : recadrage en rond (zoom + décalage), sortie 128 px
  const crop = { img: null, scale: 1, base: 1, x: 0, y: 0 };
  const VIEW = 256, R = 110;              // taille de la zone, rayon du rond gardé
  
  function clampCrop() {
    const w = crop.img.width * crop.scale, h = crop.img.height * crop.scale;
    // le rond doit rester couvert par l'image
    crop.x = Math.min(VIEW / 2 - R, Math.max(VIEW / 2 + R - w, crop.x));
    crop.y = Math.min(VIEW / 2 - R, Math.max(VIEW / 2 + R - h, crop.y));
  }
  
  function drawCrop() {
    const ctx = $("crop").getContext("2d");
    ctx.clearRect(0, 0, VIEW, VIEW);
    if (!crop.img) return;
    ctx.drawImage(crop.img, crop.x, crop.y, crop.img.width * crop.scale, crop.img.height * crop.scale);
    ctx.save();                            // assombrit hors du rond
    ctx.fillStyle = "rgba(0,0,0,.55)";
    ctx.beginPath();
    ctx.rect(0, 0, VIEW, VIEW);
    ctx.arc(VIEW / 2, VIEW / 2, R, 0, Math.PI * 2, true);
    ctx.fill();
    ctx.strokeStyle = "#3DDBC0";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(VIEW / 2, VIEW / 2, R, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
  }
  
  function setZoom(percent) {
    if (!crop.img) return;
    const cx = (VIEW / 2 - crop.x) / crop.scale, cy = (VIEW / 2 - crop.y) / crop.scale;   // point au centre, gardé
    crop.scale = crop.base * percent / 100;
    crop.x = VIEW / 2 - cx * crop.scale;
    crop.y = VIEW / 2 - cy * crop.scale;
    clampCrop();
    drawCrop();
  }
  
  function photoPng() {
    const size = prof.photo_size;
    const out = document.createElement("canvas");
    out.width = out.height = size;
    const ctx = out.getContext("2d");
    const k = size / (2 * R);              // rond de la zone -> image de sortie
    ctx.imageSmoothingQuality = "high";
    ctx.beginPath();
    ctx.arc(size / 2, size / 2, size / 2, 0, Math.PI * 2);
    ctx.clip();                            // hors du rond : transparent
    ctx.drawImage(crop.img, (crop.x - (VIEW / 2 - R)) * k, (crop.y - (VIEW / 2 - R)) * k,
                  crop.img.width * crop.scale * k, crop.img.height * crop.scale * k);
    return out.toDataURL("image/png");
  }
  
  function symbolPng(img) {
    const size = prof.symbol_size;
    const out = document.createElement("canvas");
    out.width = out.height = size;
    const ctx = out.getContext("2d");
    ctx.imageSmoothingQuality = "high";
    const k = Math.min(size / img.width, size / img.height);       // carré : image entière, centrée
    const w = img.width * k, h = img.height * k;
    ctx.drawImage(img, (size - w) / 2, (size - h) / 2, w, h);
    return out.toDataURL("image/png");
  }
  
  function wire() {
    const ps = $("pseudo");
    if (ps) {
      const save = async () => { reply(await api().profile_set_pseudo(ps.value, WHO)); reload(); };
      ps.addEventListener("change", save);
      ps.addEventListener("keydown", ev => { if (ev.key === "Enter") ps.blur(); });
    }
    $("photo-pick").addEventListener("click", () => $("photo-file").click());
    $("photo-file").addEventListener("change", async ev => {
      const img = await readImage(ev.target.files[0]);
      ev.target.value = "";
      if (!img) return;
      crop.img = img;
      crop.base = (2 * R) / Math.min(img.width, img.height);      // zoom 100 % : le rond est juste couvert
      crop.scale = crop.base;
      crop.x = VIEW / 2 - img.width * crop.scale / 2;
      crop.y = VIEW / 2 - img.height * crop.scale / 2;
      $("zoom").value = 100;
      clampCrop();
      drawCrop();
      $("photo-save").disabled = false;
      $("crop-area").classList.remove("hidden");     // aperçu de recadrage : seulement pendant le recadrage
      reply({ ok: true, message: "règle le zoom et la position, puis « Enregistrer la photo »" });
    });
    $("zoom").addEventListener("input", ev => setZoom(+ev.target.value));
    const box = $("crop-box");
    let drag = null;
    box.addEventListener("pointerdown", ev => {
      if (!crop.img) return;
      drag = { x: ev.clientX, y: ev.clientY, ox: crop.x, oy: crop.y };
      box.setPointerCapture(ev.pointerId);
      box.classList.add("dragging");
    });
    box.addEventListener("pointermove", ev => {
      if (!drag) return;
      const k = VIEW / (box.getBoundingClientRect().width || VIEW);   // zone affichée plus petite (fenêtre étroite)
      crop.x = drag.ox + (ev.clientX - drag.x) * k;
      crop.y = drag.oy + (ev.clientY - drag.y) * k;
      clampCrop();
      drawCrop();
    });
    const end = () => { drag = null; box.classList.remove("dragging"); };
    box.addEventListener("pointerup", end);
    box.addEventListener("pointercancel", end);
    box.addEventListener("wheel", ev => {
      if (!crop.img) return;
      ev.preventDefault();
      const z = Math.min(400, Math.max(100, +$("zoom").value - Math.sign(ev.deltaY) * 10));
      $("zoom").value = z;
      setZoom(z);
    }, { passive: false });
    $("photo-save").addEventListener("click", async () => {
      if (!crop.img) return;
      const r = await api().profile_set_photo(photoPng(), WHO);
      reply(r);
      if (r.ok) {                                    // photo enregistrée : fin du recadrage
        crop.img = null;
        $("photo-save").disabled = true;
        $("crop-area").classList.add("hidden");
      }
      reload();
    });
    $("photo-remove").addEventListener("click", async () => { reply(await api().profile_set_photo(null, WHO)); reload(); });
    $("sym-pick").addEventListener("click", () => $("sym-file").click());
    $("sym-file").addEventListener("change", async ev => {
      const img = await readImage(ev.target.files[0]);
      ev.target.value = "";
      if (!img) return;
      reply(await api().profile_add_image(symbolPng(img), WHO));
      reload();
    });
  }
  wire();
  return reload();
  },
};

// cartes de l'onglet « Ma partie » : 1. photo + couleur, 2. symbole, 3. mes symboles personnalisés (Partagée / Privée)
NWProfile.CARDS = `
<div class="profile-cards">
  <section class="pcard">
    <h2>Photo et couleur</h2>
    <p data-id="pseudo-row" class="pseudo-row hidden"><label class="small">Mon pseudo
      <input type="text" data-id="pseudo" maxlength="24" placeholder="ex. Sam"></label></p>
    <div class="preview"><img data-id="pv-photo" class="photo-round" alt=""><span data-id="pv-wiimote"></span>
      <span data-id="pv-symbol" class="sym"></span><span data-id="pv-text" class="muted small"></span></div>
    <div data-id="crop-area" class="crop-area hidden">
      <div class="crop-box" data-id="crop-box"><canvas data-id="crop" width="256" height="256"></canvas></div>
      <p class="small muted">Glisse l'image pour la décaler ; le rond est ce qui sera gardé.</p>
      <label class="small zoom-row">Zoom <input type="range" data-id="zoom" min="100" max="400" value="100"></label>
    </div>
    <p><button data-id="photo-pick" type="button">Choisir une image…</button>
      <input type="file" data-id="photo-file" accept="image/png,image/jpeg,image/webp" class="hidden">
      <button data-id="photo-save" class="primary" disabled>Enregistrer</button> <button data-id="photo-remove">Enlever</button></p>
    <div class="palette" data-id="palette"></div>
  </section>
  <section class="pcard">
    <h2>Symbole</h2>
    <div class="symbols" data-id="symbols"></div>
  </section>
  <section class="pcard">
    <h2>Mes symboles</h2>
    <div class="symbols" data-id="my-symbols"></div>
    <p><button data-id="sym-pick">Ajouter mon image…</button>
      <input type="file" data-id="sym-file" accept="image/png,image/jpeg,image/webp" class="hidden"></p>
    <p class="small muted">PNG, JPEG ou WebP, 96 px. Clic droit sur une image pour la supprimer.</p>
    <p data-id="last-reply" class="small">-</p>
    <p data-id="net-status" class="small"></p>
  </section>
</div>`;
