// Guide du materiel (beta, page fixe) : agrandissement des photos au clic et retour a la page du role.
// Un clic sur une photo affiche en grand toutes les photos de son cadre (ex. Wiimote blanche et noire cote a cote),
// par-dessus la page ; on ferme avec la croix, un clic a cote de l'image ou la touche Echap. Rien n'est ecrit.
const $ = id => document.getElementById(id);
const PAGES = { host: "index.html", friend: "friend.html" };

function openZoom(frame) {
  const box = $("zoom-imgs");
  box.textContent = "";
  const imgs = [...frame.querySelectorAll("img")];
  for (const im of imgs) {
    const big = document.createElement("img");
    big.src = im.getAttribute("src");
    big.alt = im.alt;
    box.appendChild(big);
  }
  const z = $("zoom");
  z.classList.toggle("many", imgs.length > 1);
  z.style.setProperty("--n", String(imgs.length));
  z.classList.remove("hidden");
  $("zoom-close").focus();
}

function closeZoom() {
  $("zoom").classList.add("hidden");
  $("zoom-imgs").textContent = "";
}

for (const frame of document.querySelectorAll(".ph")) frame.addEventListener("click", () => openZoom(frame));
$("zoom").addEventListener("click", ev => { if (ev.target.tagName !== "IMG") closeZoom(); });   // a cote ou la croix
document.addEventListener("keydown", ev => { if (ev.key === "Escape") closeZoom(); });

$("back-btn").addEventListener("click", async () => {
  if (new URLSearchParams(location.search).get("retour") === "1") { history.back(); return; }   // ouvert depuis le guide
  let role = null;
  try { role = await window.pywebview.api.get_role(); } catch (e) { /* sans lanceur : page d'accueil */ }
  location.href = PAGES[role] || "start.html";
});
