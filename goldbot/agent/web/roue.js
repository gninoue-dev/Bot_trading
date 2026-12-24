/* La roue : l'IA au milieu, les étapes de son travail autour et les actifs sur le bord.
   Rien n'est décoratif : le faisceau montre l'étape en cours, et l'arc d'une pièce dit si son signal est proche. */
import { dessiner, ia } from "./mascottes.js";
const TAU = Math.PI * 2, GAIN = "#2ee6a0", PERTE = "#ff5470", BLEU = "#5b8cff";
const ETAPES = [["Prix", "#4fd0ff", "balayage"], ["Tendance", "#5b8cff", "balayage"], ["Tortues", "#ffb84d", "balayage"], ["RSI-2", "#c77bff", "balayage"], ["Moyenne 200 j", "#38d6c4", "balayage"],
  ["Plan", "#ffe066", "réflexion"], ["Santé", "#ff7ab8", "réflexion"], ["Risque", "#ff5470", "ordres"], ["Stop", "#ff8f4d", "ordres"], ["Ordre", "#2ee6a0", "ordres"]];
const PIECES = [["XAUUSD", "Or", "#f5c04a"], ["USD", "$", "#7fc48d"], ["BTCUSD", "₿", "#f7933a"], ["EUR", "€", "#6d8dff"], ["US500", "500", "#e0567a"], ["GBP", "£", "#b58cff"], ["ETHUSD", "Ξ", "#93a4ff"], ["JPY", "¥", "#ff8080"],
  ["XAGUSD", "Ag", "#c5d0de"], ["CHF", "Fr", "#ff6b6b"], ["SOLUSD", "◎", "#a978ff"], ["CAD", "C$", "#ff9d7a"], ["NAS100", "100", "#3fbde8"], ["AUD", "A$", "#7ed957"], ["XRPUSD", "XRP", "#9fb4c8"], ["US30", "30", "#e8c35a"], ["NZD", "N$", "#4fd0b8"]];
const calme = matchMedia("(prefers-reduced-motion: reduce)");

export function base(s) {   // le nom chez le courtier -> la pièce
  const u = s.toUpperCase();
  for (const [m, p] of [[/^(XAU|GOLD)/, "XAUUSD"], [/^(XAG|SILVER)/, "XAGUSD"], [/500|^SPX/, "US500"], [/NAS|USTEC|US100|NDX/, "NAS100"], [/^(US30|DJ30|WS30)/, "US30"]]) if (m.test(u)) return p;
  return PIECES.find(p => p[0].length === 6 && u.startsWith(p[0]))?.[0] ?? s;
}

export function creerRoue(toile, choisir) {
  const g = toile.getContext("2d"); let L, H, cx, cy, R, e = { phase: "connexion", positions: [] }, choix = null, avant = performance.now(), regard = [0, 0], tour = 0;
  let traits = [], etincelles = [], fete = 0, chute = 0, titre = "", cible = null, saut = 0, survol = null;
  const lieu = i => { const a = tour + i / PIECES.length * TAU - TAU / 4; return [cx + Math.cos(a) * R, cy + Math.sin(a) * R, a]; };
  const etape = i => { const a = -tour * .6 + i / ETAPES.length * TAU - TAU / 4; return [cx + Math.cos(a) * R * .56, cy + Math.sin(a) * R * .56]; };
  const par = {}; let actifs = {};

  function maj(n) {
    const vieux = e; e = n; actifs = {};
    for (const [s, a] of Object.entries(e.actifs ?? {})) actifs[base(s)] = { ...a, s };
    for (const [s, p] of Object.entries(e.plan ?? {})) actifs[base(s)] = { ...actifs[base(s)], ...p, s };
    for (const [d, v] of Object.entries(e.forces ?? {})) actifs[d] = { var_5j: v };
    for (const k in par) delete par[k];
    for (const p of e.positions ?? []) par[base(p.symbole)] = p;
    if (vieux.nb_clos !== undefined && e.nb_clos > vieux.nb_clos) for (const c of e.clos.slice(vieux.nb_clos - e.nb_clos)) evenement(base(c.symbole), c.gain);
    for (const p of e.positions ?? []) if (vieux.positions && vieux.nb_clos !== undefined && !vieux.positions.some(q => q.id === p.id)) comete(base(p.symbole), BLEU);
    if (calme.matches) image(performance.now());
  }
  function comete(s, couleur, versHaut) {
    const i = PIECES.findIndex(p => p[0] === s); if (i < 0) return; const [x, y] = lieu(i);
    for (let k = 0; k < 14; k++) traits.push({ x: versHaut ? x : cx, y: versHaut ? y : cy, X: versHaut ? L + 20 : x, Y: versHaut ? -20 : y, t: -k * .035, d: .7 + Math.random() * .25, c: k % 3 ? couleur : "#fff", w: (Math.random() - .5) * 40 });
  }
  function evenement(s, gain) {
    comete(s, gain > 0 ? GAIN : PERTE, gain > 0); titre = `${s.length > 6 ? s : (PIECES.find(p => p[0] === s)?.[0] ?? s)} ${gain > 0 ? "+" : ""}${gain.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    if (gain <= 0) { chute = 2.5; return; }
    fete = 3.2;
    for (let f = 0; f < 5; f++) { const x = cx + (Math.random() - .5) * R * 2.2, y = cy - Math.random() * R * .9; for (let k = 0; k < 34; k++) { const a = Math.random() * TAU, v = 60 + Math.random() * 170; etincelles.push({ x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, t: -f * .28, c: ["#fff", GAIN, "#ffe066", ia(e.ia).couleur][k % 4] }); } }
  }
  const cercle = (x, y, r) => { g.beginPath(); g.arc(x, y, Math.max(0, r), 0, TAU); };
  const lueur = (c, n) => { g.shadowColor = c; g.shadowBlur = n; };
  function eclair(x, y, X, Y, c, t, force = 1) {
    g.save(); lueur(c, 14); g.strokeStyle = c;
    for (let k = 0; k < 2; k++) {
      g.lineWidth = k ? 1 : 2.6 * force; g.globalAlpha = k ? 1 : .75; g.beginPath(); g.moveTo(x, y); const n = 12, dx = X - x, dy = Y - y, l = Math.hypot(dx, dy) || 1;
      for (let i = 1; i < n; i++) { const u = i / n, o = Math.sin(u * 13 + t * 9 + k * 2) * Math.sin(u * 29 - t * 13) * 9 * Math.sin(u * Math.PI); g.lineTo(x + dx * u - dy / l * o, y + dy * u + dx / l * o); }
      g.lineTo(X, Y); g.stroke(); if (k) g.strokeStyle = "#fff";
    }
    g.restore();
  }

  function image(ms) {
    const fixe = calme.matches, dt = fixe ? 0 : Math.min(.05, (ms - avant) / 1000), t = fixe ? 1.3 : ms / 1000; avant = ms; if (!L) return;
    const M = ia(e.ia), phase = e.phase, agit = ["balayage", "réflexion", "ordres"].includes(phase), dort = !e.actif && !agit;
    tour += dt * (phase === "balayage" ? .16 : .025); fete = Math.max(0, fete - dt); chute = Math.max(0, chute - dt);
    g.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0); g.clearRect(0, 0, L, H);
    // le fond : une lumière de la couleur de l'IA et une grille de points
    const fond = g.createRadialGradient(cx, cy, R * .1, cx, cy, R * 1.7); fond.addColorStop(0, M.couleur + "2e"); fond.addColorStop(.5, "#1a255022"); fond.addColorStop(1, "#0c112200"); g.fillStyle = fond; g.fillRect(0, 0, L, H);
    g.fillStyle = "#6f86d022"; for (let x = 14; x < L; x += 28) for (let y = 14; y < H; y += 28) g.fillRect(x, y, 1.5, 1.5);
    if (fete) { g.save(); g.translate(cx, cy); g.rotate(t * .25); g.fillStyle = GAIN + "14"; for (let i = 0; i < 14; i++) { g.beginPath(); g.moveTo(0, 0); g.arc(0, 0, L, i / 14 * TAU, (i + .45) / 14 * TAU); g.fill(); } g.restore();
      g.strokeStyle = GAIN; for (let k = 0; k < 3; k++) { const r = ((3.2 - fete) * .8 + k * .33) % 1; g.globalAlpha = 1 - r; g.lineWidth = 3; cercle(cx, cy, R * (.5 + r * 1.4)); g.stroke(); } g.globalAlpha = 1; }

    // l'anneau montre combien d'actifs montent, comme un égaliseur
    const vals = Object.values(e.actifs ?? {}), hausse = vals.length ? vals.filter(a => a.var_1j > 0).length / vals.length : .5;
    for (let i = 0; i < 120; i++) {
      const a = i / 120 * TAU - TAU / 4, vert = i / 120 < hausse, b = (fixe ? .5 : .5 + .5 * Math.sin(i * .7 + t * (agit ? 9 : 2.2)) * Math.sin(i * .23 - t * 1.7)) * (agit ? 1 : .6), r = R * .78, r2 = r + R * (.035 + .055 * b);
      g.strokeStyle = vert ? GAIN : "#6f7fc8"; g.globalAlpha = .35 + .65 * b; g.lineWidth = Math.max(1.6, R * .012); g.beginPath(); g.moveTo(cx + Math.cos(a) * r, cy + Math.sin(a) * r); g.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2); g.stroke();
    }
    g.globalAlpha = 1;
    // l'arc du bord avance jusqu'à la prochaine analyse
    if (e.actif && e.prochaine) { const u = Math.max(.002, Math.min(1, 1 - (e.prochaine - Date.now() / 1000) / (e.minutes * 60))), a = u * TAU - TAU / 4; g.save(); lueur(GAIN, 16); g.strokeStyle = GAIN; g.lineWidth = 3; g.beginPath(); g.arc(cx, cy, R * 1.2, -TAU / 4, a); g.stroke(); g.fillStyle = "#fff"; cercle(cx + Math.cos(a) * R * 1.2, cy + Math.sin(a) * R * 1.2, 5); g.fill(); g.restore(); }
    // le balayage, comme un radar
    if (phase === "balayage") { const a = fixe ? 0 : t * 2.4; if (g.createConicGradient) { const c = g.createConicGradient(a, cx, cy); c.addColorStop(0, "#4fd0ff00"); c.addColorStop(.86, "#4fd0ff00"); c.addColorStop(1, "#4fd0ff66"); g.fillStyle = c; cercle(cx, cy, R * 1.02); g.fill(); }
      saut -= dt; if (saut <= 0 || cible === null) { cible = Math.floor(Math.random() * PIECES.length); saut = .32; } }
    else cible = null;
    if (cible !== null) { const [x, y] = lieu(cible); eclair(cx, cy, x, y, PIECES[cible][2], t, .7); }
    // un éclair sur chaque position ouverte, vert si elle gagne, rouge si elle perd
    PIECES.forEach(([s], i) => { const p = par[s]; if (!p) return; const [x, y] = lieu(i); eclair(cx, cy, x, y, p.profit >= 0 ? GAIN : PERTE, t); });

    // les étapes du travail
    const taille = Math.max(17, R * .1), actif = ETAPES.map((x, i) => [x, i]).filter(([x]) => x[2] === phase), courante = actif.length ? actif[Math.floor(t * 2.2) % actif.length][1] : -1;
    ETAPES.forEach(([nom, c, ph], i) => {
      const [x, y] = etape(i), vif = i === courante, p = vif ? 1.18 : 1;
      if (vif) eclair(cx, cy, x, y, c, t, .6);
      g.save(); g.globalAlpha = agit && ph !== phase ? .45 : 1; if (vif) lueur(c, 22); g.fillStyle = "#0d1430"; cercle(x, y, taille * p); g.fill(); g.strokeStyle = c; g.lineWidth = vif ? 2.5 : 1.5; g.stroke(); g.shadowBlur = 0; icone(nom, x, y, taille * p * .5, c, t); if (vif) { g.font = '600 14px Instrument, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.lineWidth = 5; g.strokeStyle = '#0c1122'; g.strokeText(nom, x, y + taille * 1.18 + 13); g.fillStyle = '#fff'; g.fillText(nom, x, y + taille * 1.18 + 13); } g.restore();
    });

    // les pièces tournent sur elles-mêmes, et leur arc se remplit quand le signal approche
    const rp = Math.max(13, R * .085);
    PIECES.forEach(([s, signe, c], i) => {
      const [x, y, a] = lieu(i), d = actifs[s], plan = s.length > 3, r = rp * (plan ? 1.12 : .82) * (choix === s || survol === s ? 1.2 : 1), tourne = fixe ? 1 : Math.cos(Math.sin(t * .9 + i * 1.7) * 1.05), l = Math.max(.16, Math.abs(tourne)), ep = r * .3 * Math.sqrt(1 - l * l) * Math.sign(fixe ? 1 : Math.sin(t * .9 + i * 1.7));
      g.save(); g.globalAlpha = d ? 1 : .35;
      if (plan && d?.pret !== undefined) { g.strokeStyle = "#ffffff22"; g.lineWidth = 3; cercle(x, y, r + 7); g.stroke(); const pret = d.pret, signal = (e.signaux ?? []).some(q => base(q) === s); if (signal) lueur("#ffe066", 20); g.strokeStyle = signal ? "#ffe066" : c; g.beginPath(); g.arc(x, y, r + 7, -TAU / 4, -TAU / 4 + TAU * Math.max(.01, pret)); g.stroke(); g.shadowBlur = 0; }
      g.fillStyle = "#0008"; g.beginPath(); g.ellipse(x - ep, y, r * l, r, 0, 0, TAU); g.fillStyle = sombre(c); g.fill(); g.fillRect(Math.min(x, x - ep), y - r, Math.abs(ep), r * 2);
      const f = g.createLinearGradient(x - r, y - r, x + r, y + r); f.addColorStop(0, "#ffffff"); f.addColorStop(.22, c); f.addColorStop(1, sombre(c)); g.fillStyle = f; g.beginPath(); g.ellipse(x, y, r * l, r, 0, 0, TAU); g.fill();
      g.strokeStyle = "#0a102466"; g.lineWidth = 1.5; g.beginPath(); g.ellipse(x, y, r * l * .8, r * .8, 0, 0, TAU); g.stroke();
      g.save(); g.translate(x, y); g.scale(l, 1); g.fillStyle = "#0a1024"; g.font = `600 ${r * (signe.length > 2 ? .72 : signe.length > 1 ? .9 : 1.25)}px Instrument, sans-serif`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(signe, 0, r * .06); g.restore();
      if (d?.var_5j !== undefined && (R > 150 || plan)) { const px = x + Math.cos(a) * (r + 30), py = y + Math.sin(a) * (r + 21); g.font = "600 13px Instrument, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle"; g.lineWidth = 4; g.strokeStyle = "#0c1122"; const v = `${d.var_5j > 0 ? "+" : ""}${d.var_5j.toFixed(1)} %`; g.strokeText(v, px, py); g.fillStyle = d.var_5j >= 0 ? GAIN : PERTE; g.fillText(v, px, py); }
      g.restore();
    });

    // le personnage
    const r0 = R * .29, bat = phase === "réflexion" ? 1 + Math.sin(t * 6) * .03 : 1; g.save(); lueur(M.couleur, 34); g.fillStyle = "#0a1024"; cercle(cx, cy, r0 * bat); g.fill(); g.strokeStyle = M.couleur; g.lineWidth = 4; g.stroke(); g.restore();
    g.strokeStyle = M.couleur + "66"; g.lineWidth = 2; for (let k = 0; k < 3; k++) { g.beginPath(); g.arc(cx, cy, r0 + 9, t * (agit ? 2.4 : .5) + k * TAU / 3, t * (agit ? 2.4 : .5) + k * TAU / 3 + 1.2); g.stroke(); }
    let vise = null; if (cible !== null) vise = lieu(cible); else if (courante >= 0) vise = etape(courante); else if (choix) vise = lieu(PIECES.findIndex(p => p[0] === choix));
    const but = vise ? [Math.sign(vise[0] - cx) * Math.min(1, Math.abs(vise[0] - cx) / 60), Math.sign(vise[1] - cy) * Math.min(1, Math.abs(vise[1] - cy) / 60)] : [Math.sin(t * .6) * .6, 0];
    regard = regard.map((v, i) => v + (but[i] - v) * (fixe ? 1 : Math.min(1, dt * 14)));
    const bond = fete ? -Math.abs(Math.sin(t * 9)) * r0 * .22 : dort ? Math.sin(t * 1.5) * 2 : Math.sin(t * 3) * 3, px = r0 * .115;
    dessiner(g, e.ia, cx + (chute ? Math.sin(t * 40) * chute * 1.5 : 0), cy + (fixe ? 0 : bond), px, regard, fete ? "content" : dort ? "dort" : "normal", !fixe && t % 4.3 < .13);
    if (dort) { g.fillStyle = "#c9d3f2"; for (let k = 0; k < 3; k++) { const u = ((t * .35 + k / 3) % 1); g.globalAlpha = Math.sin(u * Math.PI); g.font = `600 ${11 + u * 12}px Instrument, sans-serif`; g.fillText("z", cx + r0 * (.45 + u * .5), cy - r0 * (.45 + u * .75)); } g.globalAlpha = 1; }
    if (phase === "réflexion") for (let k = 0; k < 3; k++) { g.fillStyle = "#fff"; g.globalAlpha = .3 + .7 * Math.max(0, Math.sin(t * 6 - k)); cercle(cx + (k - 1) * 11, cy + r0 * .78, 3.2); g.fill(); g.globalAlpha = 1; }
    if (fete || chute) { const c = fete ? GAIN : PERTE; g.save(); g.font = `600 ${Math.max(20, R * .13)}px Instrument, sans-serif`; g.textAlign = "center"; g.textBaseline = "middle"; const w = g.measureText(titre).width + 40, y = cy - r0 - 34; g.fillStyle = "#0a1024ee"; lueur(c, 24); g.fillRect(cx - w / 2, y - 24, w, 48); g.strokeStyle = c; g.lineWidth = 2; g.strokeRect(cx - w / 2, y - 24, w, 48); g.shadowBlur = 0; g.fillStyle = c; g.fillText(titre, cx, y + 2); g.restore(); }
    // les comètes et les feux d'artifice
    traits = traits.filter(p => (p.t += dt / p.d) < 1); g.save(); g.lineCap = "round"; for (const p of traits) { if (p.t < 0) continue; const q = u => [p.x + (p.X - p.x) * u * u + p.w * Math.sin(u * Math.PI), p.y + (p.Y - p.y) * u + p.w * Math.sin(u * Math.PI)], [x, y] = q(p.t), [X, Y] = q(Math.max(0, p.t - .16)); lueur(p.c, 12); g.strokeStyle = p.c; g.lineWidth = 3; g.beginPath(); g.moveTo(X, Y); g.lineTo(x, y); g.stroke(); } g.restore();
    etincelles = etincelles.filter(p => (p.t += dt) < 1.3); for (const p of etincelles) { if (p.t < 0) continue; p.x += p.vx * dt; p.y += p.vy * dt; p.vy += 120 * dt; g.globalAlpha = 1 - p.t / 1.3; g.fillStyle = p.c; g.fillRect(p.x, p.y, 3, 3); } g.globalAlpha = 1;
  }
  const sombre = c => { const n = parseInt(c.slice(1), 16); return `rgb(${[n >> 16, n >> 8 & 255, n & 255].map(v => Math.round(v * .5)).join()})`; };
  function icone(nom, x, y, r, c, t) {   // les petits dessins faits à la main
    g.strokeStyle = g.fillStyle = c; g.lineWidth = 2; g.lineCap = g.lineJoin = "round"; const l = (...p) => { g.beginPath(); p.forEach(([a, b], i) => i ? g.lineTo(x + a * r, y + b * r) : g.moveTo(x + a * r, y + b * r)); g.stroke(); };
    if (nom === "Prix") [[-.7, .2], [0, -.5], [.7, -.9]].forEach(([a, h]) => { l([a, .9], [a, h]); g.fillRect(x + a * r - 2.5, y + (h + .3) * r, 5, (.5 - h) * r * .7); });
    else if (nom === "Tendance") { l([-.9, .7], [-.2, 0], [.2, .35], [.9, -.7]); l([.35, -.75], [.9, -.7], [.85, -.15]); }
    else if (nom === "Tortues") { g.beginPath(); g.arc(x, y + r * .3, r * .75, Math.PI, 0); g.closePath(); g.stroke(); l([.75, .3], [1.05, .05]); l([-.45, .35], [-.45, .75]); l([.45, .35], [.45, .75]); }
    else if (nom === "RSI-2") l([-1, 0], [-.5, 0], [-.2, -.8], [.2, .8], [.5, 0], [1, 0]);
    else if (nom === "Moyenne 200 j") { g.beginPath(); g.moveTo(x - r, y + r * .5); g.bezierCurveTo(x - r * .2, y + r * .6, x, y - r * .5, x + r, y - r * .6); g.stroke(); }
    else if (nom === "Plan") { g.strokeRect(x - r * .65, y - r * .85, r * 1.3, r * 1.7); l([-.3, -.35], [.3, -.35]); l([-.3, .05], [.3, .05]); l([-.3, .45], [.1, .45]); }
    else if (nom === "Santé") { g.beginPath(); g.moveTo(x, y + r * .8); g.bezierCurveTo(x - r * 1.5, y - r * .2, x - r * .6, y - r * 1.1, x, y - r * .35); g.bezierCurveTo(x + r * .6, y - r * 1.1, x + r * 1.5, y - r * .2, x, y + r * .8); g.stroke(); }
    else if (nom === "Risque") { l([0, -.95], [.8, -.6], [.7, .3], [0, .95], [-.7, .3], [-.8, -.6], [0, -.95]); }
    else if (nom === "Stop") { l(...Array.from({ length: 9 }, (_, i) => [Math.cos((i + .5) * TAU / 8) * .95, Math.sin((i + .5) * TAU / 8) * .95])); l([-.4, 0], [.4, 0]); }
    else l([-.8, .1], [-.2, .65], [.85, -.6]);
  }
  const taille = () => { L = toile.clientWidth; H = toile.clientHeight; toile.width = L * devicePixelRatio; toile.height = H * devicePixelRatio; cx = L / 2; cy = H / 2; R = Math.min(L * (L < 600 ? .335 : .36), H * .385); image(performance.now()); };
  new ResizeObserver(taille).observe(toile);
  const trouver = ev => { const b = toile.getBoundingClientRect(), x = ev.clientX - b.left, y = ev.clientY - b.top; return PIECES.find((p, i) => Math.hypot(lieu(i)[0] - x, lieu(i)[1] - y) < Math.max(24, R * .11))?.[0] ?? null; };
  toile.addEventListener("pointermove", ev => { survol = trouver(ev); }); toile.addEventListener("click", ev => { const p = trouver(ev); if (p) choisir(p); });
  const boucle = ms => { if (!calme.matches && !document.hidden) image(ms); requestAnimationFrame(boucle); }; requestAnimationFrame(boucle);
  return { maj, evenement, choisir(c) { choix = c; if (calme.matches) image(0); } };
}
