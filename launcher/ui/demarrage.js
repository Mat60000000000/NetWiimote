// Beta (etape 11) : case « Lancer NetWiimote au demarrage de Windows » (onglet Avance, pages hote et ami).
// L'etat vient toujours du registre (relu a chaque ouverture) ; rien n'est ecrit sans clic.
(() => {
  const $ = id => document.getElementById(id);
  function show(r) {
    const box = $("startup-box");
    if (!r || !box) return;
    box.checked = !!r.on;
    const msg = $("startup-msg"), rw = $("startup-rewrite");
    let t = r.message || "", bad = r.ok === false;
    if (r.stale) {
      t = "L'entrée de démarrage de Windows ouvre un autre NetWiimote (dossier déplacé ou autre installation) : "
        + (r.command || "") + ". Clique sur « Réécrire » pour qu'elle ouvre ce lanceur, ou décoche la case pour la retirer.";
      bad = true;
    }
    msg.textContent = t;
    msg.className = "small " + (bad ? "error" : "ok") + (t ? "" : " hidden");
    rw.classList.toggle("hidden", !r.stale);
  }
  window.addEventListener("pywebviewready", async () => {
    const api = window.pywebview.api, box = $("startup-box");
    if (!box) return;
    show(await api.startup_get());
    box.addEventListener("change", async ev => show(await api.startup_set(ev.target.checked)));
    $("startup-rewrite").addEventListener("click", async () => show(await api.startup_set(true)));
  });
})();
