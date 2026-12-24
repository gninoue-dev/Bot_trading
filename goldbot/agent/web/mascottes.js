// Un petit personnage par IA, dessiné pixel par pixel. # couleur, + ombre, o oeil, . vide
export const IAS = {
  claude: { nom: "Claude", couleur: "#e8825f", ombre: "#b65a3c", dessin: [
    "............", "..########..", "..########..", ".##########.", "############", "#.########.#", "..########..", "..########..", "..#.#..#.#..", "..#.#..#.#..", "............"], yeux: [[3, 4], [7, 4]] },
  chatgpt: { nom: "ChatGPT", couleur: "#35d0a5", ombre: "#1d8f70", dessin: [
    ".....##.....", ".....++.....", "..########..", ".##########.", ".##########.", "+##########+", "+##########+", ".##########.", "..########..", "...##..##...", "..+++..+++.."], yeux: [[3, 5], [7, 5]] },
  gemini: { nom: "Gemini", couleur: "#7aa2ff", ombre: "#b482ff", dessin: [
    ".....##.....", ".....##.....", "....####....", "...######...", ".##########.", "############", "############", ".++++++++++.", "...++++++...", "....++++....", ".....++....."], yeux: [[3, 5], [7, 5]] },
  deepseek: { nom: "DeepSeek", couleur: "#4f7dff", ombre: "#dfe8ff", dessin: [
    "....#.#.....", ".....#......", "...######.#.", "..########.#", ".###########", "###########.", "##########..", "#+++++####..", ".+++++++#...", "..+++++.....", "............"], yeux: [[2, 5], [6, 5]] },
  opencode: { nom: "OpenCode", couleur: "#d6dcf2", ombre: "#7f8bb3", dessin: [
    "############", "#++++++++++#", "############", "############", "############", "############", "############", "############", "...++++++...", "..########..", "............"], yeux: [[3, 4], [7, 4]] },
  local: { nom: "IA locale", couleur: "#f3e3c3", ombre: "#c7a877", dessin: [
    "..##....##..", "..##....##..", "..########..", ".##########.", ".##########.", ".##########.", "..##++++##..", "..##++++##..", "..########..", "...######...", "...##..##..."], yeux: [[3, 4], [7, 4]] },
};
export const ia = n => IAS[n] ?? { ...IAS.opencode, nom: n };

// (x, y) : centre ; t : taille d'un pixel ; regard : [-1..1, -1..1] ; humeur : normal, content, triste, dort
export function dessiner(g, nom, x, y, t, regard = [0, 0], humeur = "normal", cligne = false) {
  const m = ia(nom), x0 = x - 6 * t, y0 = y - 5.5 * t;
  m.dessin.forEach((l, j) => [...l].forEach((c, i) => { if (c === ".") return; g.fillStyle = c === "+" ? m.ombre : m.couleur; g.fillRect(x0 + i * t, y0 + j * t, t + .6, t + .6); }));
  for (const [i, j] of m.yeux) {
    const a = x0 + i * t, b = y0 + j * t; g.fillStyle = "#0a1024";
    if (humeur === "dort" || cligne) g.fillRect(a, b + t, 2 * t, t * .5);
    else if (humeur === "content") { g.fillRect(a, b + t * .6, t * .7, t * .9); g.fillRect(a + t * .6, b, t * .8, t * .7); g.fillRect(a + t * 1.3, b + t * .6, t * .7, t * .9); }
    else { g.fillRect(a, b - t * .2, 2 * t, 2.2 * t); g.fillStyle = "#fff"; g.fillRect(a + t * (.6 + regard[0] * .5), b + t * (.45 + regard[1] * .55), t * .8, t * .8); }
  }
}
export function portrait(toile, nom) { const g = toile.getContext("2d"); toile.width = toile.height = 112; g.clearRect(0, 0, 112, 112); dessiner(g, nom, 56, 56, 8); }
