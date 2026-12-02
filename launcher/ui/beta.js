// Case « Mode bêta » (pages hôte et ami), en bas de page dans « À propos ». Décochée : rien ne change dans le lanceur
// (les éléments marqués class="beta-only" restent cachés). Réglage gardé dans config/beta.json.
window.addEventListener("pywebviewready", async () => {
  const footer = document.querySelector("footer.about");
  if (!footer) return;
  const p = document.createElement("p");
  const label = document.createElement("label");
  label.className = "check";
  const box = document.createElement("input");
  box.type = "checkbox";
  box.id = "beta-box";
  label.appendChild(box);
  label.appendChild(document.createTextNode(" Mode bêta (nouveautés en test ; décoché, rien ne change)"));
  p.appendChild(label);
  footer.appendChild(p);
  const apply = on => {
    box.checked = on;
    document.body.classList.toggle("beta-on", on);
    window.dispatchEvent(new CustomEvent("betachange", { detail: on }));
  };
  try { apply(!!(await window.pywebview.api.beta_get()).beta); } catch (e) { apply(false); }
  box.addEventListener("change", async () => {
    let r;
    try { r = await window.pywebview.api.beta_set(box.checked); } catch (e) { r = { ok: false }; }
    apply(r.ok ? box.checked : !box.checked);
  });
});
