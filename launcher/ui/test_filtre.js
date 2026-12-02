// « Mon materiel » (beta, etape 7) : le test n'affiche que les lignes du materiel coche (regle : engine/materiel_test.py).
// NWTestFiltre.apply(lignes, boite) -> lignes a afficher ; ajoute au-dessus de la boite « Matériel pris en compte : … »
// avec un lien « Modifier ». Beta decochee, materiel jamais rempli ou lanceur muet : les lignes telles quelles, aucun
// texte ajoute (comme avant). Le rapport a copier n'est jamais filtre.
window.NWTestFiltre = {
  async apply(lines, box) {
    let v = null;
    try { v = await window.pywebview.api.test_view(lines || []); } catch (e) { v = null; }
    const old = document.getElementById("mat-note");      // apres la reponse : jamais deux textes
    if (old) old.remove();
    if (!v || !v.active || !Array.isArray(v.lines)) return lines || [];
    const p = document.createElement("p");
    p.id = "mat-note";
    p.style.cssText = "font-size:13px;color:#9aa7b8;margin:8px 0;line-height:1.5";
    p.textContent = v.note + (v.hidden ? " " + v.hidden + (v.hidden > 1 ? " lignes masquées." : " ligne masquée.") : "") + " ";
    const a = document.createElement("a");
    a.href = "mon_materiel.html";
    a.id = "mat-edit";
    a.textContent = "Modifier";
    a.style.cssText = "color:#3be0c0";
    p.appendChild(a);
    box.parentNode.insertBefore(p, box);
    return v.lines;
  }
};
