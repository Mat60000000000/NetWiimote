// Beta : invitations Discord (onglet Avance). Page hote : case « Invitations Discord » (statut avec « Rejoindre »).
// Page ami : case « Accepter les invitations Discord » ; une invitation recue -> « Rejoindre la partie de <hote> ? »
// (Oui / Non) -> adresse et jeton remplis, puis clic sur « Rejoindre ». Rien n'est ecrit sans clic sur la case.
(() => {
  const $ = id => document.getElementById(id);
  function line(id, text, cls) {
    const p = $(id);
    if (!p) return;
    p.textContent = text || "";
    p.className = "small " + (cls || "muted") + (text ? "" : " hidden");
  }
  function show(r, host) {
    const box = $(host ? "discord-host-box" : "discord-friend-box");
    if (!r || !box) return;
    box.checked = !!r.on;
    let st = "";
    if (r.on) {
      st = r.ready ? "Discord : connecté." : "Discord : pas connecté (ouvre l'application Discord sur ce PC ; nouvel essai toutes les 15 s).";
      if (host && r.ready) st += r.addr
        ? " Invitations vers " + r.addr + (r.source === "vue" ? "" : " (adresse devinée : elle sera corrigée dès qu'un ami se connecte)")
          + " — " + (r.players || 1) + " sur 5."
        : " Adresse de ce PC introuvable : invitations impossibles pour l'instant.";
    }
    line("discord-status", st, r.on && !r.ready ? "error" : "muted");
    if (r.message !== undefined) line("discord-msg", r.message || "", r.ok === false ? "error" : "ok");
  }
  window.addEventListener("pywebviewready", () => {
    const api = window.pywebview.api;
    const hostBox = $("discord-host-box"), friendBox = $("discord-friend-box");
    if (!hostBox && !friendBox) return;
    const host = !!hostBox;
    let asking = false;
    async function refresh() {
      let r;
      try { r = host ? await api.host_discord_state() : await api.friend_discord_state(); } catch (e) { return; }
      show(host ? r : Object.assign({}, r, { message: undefined }), host);
      if (!host && r && r.message) line("discord-msg", r.message, "error");
      if (!host && r && r.pending && !asking) {
        asking = true;
        const yes = window.confirm("Rejoindre la partie de " + r.pending.host + " ?");
        const a = await api.friend_discord_answer(yes);
        line("discord-msg", a.message || "", a.ok === false ? "error" : "ok");
        if (yes && a.ok && a.host && a.code && $("host") && $("code") && $("join-btn")) {
          $("host").value = a.host;
          $("code").value = a.code;
          $("join-btn").click();
        }
        asking = false;
      }
    }
    (hostBox || friendBox).addEventListener("change", async ev => {
      show(host ? await api.host_discord_set(ev.target.checked) : await api.friend_discord_set(ev.target.checked), host);
    });
    refresh();
    setInterval(refresh, 1500);
  });
})();
