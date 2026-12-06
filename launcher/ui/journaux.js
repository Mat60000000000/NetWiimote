// Beta (etape 15 bis) : volet « Journal precedent » dans « Details techniques » (pages hote et ami).
// Le texte vient du lanceur deja masque (compte Windows toujours, adresses selon la case) ; relu a chaque ouverture.
// « Copier » copie ce MEME texte. Rien n'est envoye a l'hote.
(() => {
  const $ = id => document.getElementById(id);
  async function load() {
    const r = await window.pywebview.api.logs_previous_get();
    if (r && r.beta) $("prev-logs").textContent = r.text;
  }
  window.addEventListener("pywebviewready", () => {
    const box = $("prev-logs-box");
    if (!box) return;
    box.addEventListener("toggle", () => { if (box.open) load(); });
    $("prev-logs-copy").addEventListener("click", async () => {
      const r = await window.pywebview.api.logs_previous_copy();
      $("prev-logs-msg").textContent = r ? r.message : "";
      $("prev-logs-msg").className = "small " + (r && r.ok ? "ok" : "error");
      load();
    });
  });
})();
