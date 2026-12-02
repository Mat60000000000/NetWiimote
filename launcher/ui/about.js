// Bloc « À propos » (pages hôte et ami) : créateur, liens (officiels + config/apropos.json), licence et crédits.
// La page ne donne jamais d'adresse au lanceur : seulement un numéro, le lanceur ouvre l'adresse de sa propre liste.
window.addEventListener("pywebviewready", async () => {
  const box = document.getElementById("about");
  if (!box) return;
  let a;
  try { a = await window.pywebview.api.about(); } catch (e) { return; }
  const api = window.pywebview.api;
  function link(text, title, onClick) {
    const l = document.createElement("a");
    l.href = "#";
    l.textContent = text;
    if (title) l.title = title;
    l.addEventListener("click", ev => { ev.preventDefault(); onClick(); });
    return l;
  }
  box.textContent = "";
  const who = document.createElement("p");
  who.textContent = "Créateur : " + a.createur + " — version " + (a.version || "de développement (hôte)");
  box.appendChild(who);
  if (a.liens.length) {
    const p = document.createElement("p");
    a.liens.forEach((l, i) => {
      if (i) p.appendChild(document.createTextNode(" · "));
      p.appendChild(link(l.nom, l.url, () => api.open_link(i)));
    });
    box.appendChild(p);
  }
  if (a.licence) {
    const p = document.createElement("p");
    p.appendChild(document.createTextNode("NetWiimote est sous licence "));
    p.appendChild(link(a.licence.nom, a.licence.url, () => api.open_credit(-1)));
    p.appendChild(document.createTextNode(" (fichier LICENSE)."));
    box.appendChild(p);
  }
  if (a.credits && a.credits.length) {
    const d = document.createElement("details");
    const s = document.createElement("summary");
    s.textContent = "Crédits et licences";
    d.appendChild(s);
    const ul = document.createElement("ul");
    a.credits.forEach((c, i) => {
      const li = document.createElement("li");
      li.appendChild(link(c.nom, c.url, () => api.open_credit(i)));
      li.appendChild(document.createTextNode(" — " + c.licence + (c.note ? " (" + c.note + ")" : "")));
      ul.appendChild(li);
    });
    d.appendChild(ul);
    const p = document.createElement("p");
    p.appendChild(link("Ouvrir le texte complet (LICENCES_TIERCES.txt)", "", () => api.open_licences()));
    d.appendChild(p);
    box.appendChild(d);
  }
  if (a.error) {
    const e = document.createElement("p");
    e.className = "error";
    e.textContent = a.error;
    box.appendChild(e);
  }
});
