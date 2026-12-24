/* Ce code permet de lire l'état de l'agent chaque seconde et de l'afficher.
   J'ai utilisé textContent partout, comme ça un texte ne peut jamais devenir du HTML. */
import { creerRoue, base } from "./roue.js";
import { ia, portrait } from "./mascottes.js";
const $ = id => document.getElementById(id);
const demo = globalThis.DEMO;   // juste pour montrer la page, sans agent derrière
let e = {}, affiche = null, manuel = false, decalage = 0, dernierAvis = 0, premier = true, bougies = [], releve = 0;

const el = (nom, texte = "", classe = "", ...enfants) => { const x = document.createElement(nom); if (texte !== "") x.textContent = texte; if (classe) x.className = classe; x.append(...enfants); return x; };
const argent = (v, signe) => (v ?? 0).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: signe ? "exceptZero" : "auto" }) + " " + (e.monnaie === "USD" ? "$" : e.monnaie ?? "");
const ton = v => v > 0 ? "gain" : v < 0 ? "perte" : "", pc = (v, s = "") => (v > 0 ? s : "") + (v * 100).toLocaleString("fr-FR", { maximumFractionDigits: 1 }) + " %";
const prix = v => Number(v).toLocaleString("fr-FR", { maximumSignificantDigits: 6 });
const portee = p => p.capital_min === null || p.capital_min === undefined || p.capital_min <= e.capital;
const dit = {};
function liste(id, donnees, dessiner, vide) { const j = JSON.stringify(donnees); if (dit[id] === j) return; dit[id] = j; $(id).replaceChildren(...(donnees.length ? donnees.map(dessiner) : vide ? [el("p", vide, "vide")] : [])); }
function avis(texte, ok = true) { const p = el("p", texte.length > 220 ? texte.slice(0, 220) + "…" : texte, ok ? "" : "non"); $("avis").append(p); setTimeout(() => p.remove(), ok ? 4500 : 10000); }
async function commande(quoi, plus = {}) {
  if (demo) { demo.commande(quoi, plus, avis); dessiner(demo.etat); return; }
  try { const r = await fetch("commande", { method: "POST", headers: { "X-Agent": "1" }, body: JSON.stringify({ quoi, ...plus }) }); if (!r.ok) throw 0; }
  catch { avis("Le bot ne répond pas. Vérifie que sa fenêtre est toujours ouverte.", false); }
}
function confirmer(b, texte, action) {   // il faut cliquer une deuxième fois
  if (b.dataset.sur) { delete b.dataset.sur; b.textContent = b.dataset.nom; action(); return; }
  b.dataset.sur = 1; b.dataset.nom = b.textContent; b.textContent = texte;
  setTimeout(() => { if (b.dataset.sur) { delete b.dataset.sur; b.textContent = b.dataset.nom; } }, 4000);
}

// les chiffres du capital, en pixels comme les personnages
const F = { "0": ["111", "101", "101", "101", "111"], "1": ["010", "110", "010", "010", "111"], "2": ["111", "001", "111", "100", "111"], "3": ["111", "001", "111", "001", "111"], "4": ["101", "101", "111", "001", "001"], "5": ["111", "100", "111", "001", "111"], "6": ["111", "100", "111", "101", "111"], "7": ["111", "001", "010", "010", "010"], "8": ["111", "101", "111", "101", "111"], "9": ["111", "101", "111", "001", "111"], ",": ["0", "0", "0", "1", "1"], "-": ["000", "000", "111", "000", "000"], "$": ["01110", "10100", "01110", "00101", "11110"], " ": ["0", "0", "0", "0", "0"] };
let montre = null, fil = 0;
function chiffres(v, sens) {
  const mot = v.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).replace(/\s/g, " ").replace("−", "-") + (e.monnaie === "USD" ? " $" : ""); let x = 0, d = "";
  for (const c of mot) { const f = F[c] ?? F[" "]; f.forEach((l, j) => [...l].forEach((b, i) => { if (b === "1") d += `M${x + i} ${j}h.96v.96h-.96z`; })); x += f[0].length + 1; }
  const s = $("capital"); s.setAttribute("viewBox", `0 0 ${x} 5`); let p = s.firstChild; if (!p) { p = document.createElementNS("http://www.w3.org/2000/svg", "path"); s.append(p); } p.setAttribute("d", d); p.setAttribute("fill", sens > 0 ? "#2ee6a0" : sens < 0 ? "#ff5470" : "#eef2ff");
}
function capital(v) {
  cancelAnimationFrame(fil); $("capitalTexte").textContent = "Capital : " + argent(v); const a = montre ?? v, t0 = performance.now(), sens = v - a;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || Math.abs(sens) < .005) { montre = v; chiffres(v, e.jour); return; }
  const pas = t => { const u = Math.min(1, (t - t0) / 900); montre = a + sens * (1 - (1 - u) ** 3); chiffres(montre, u < 1 ? sens : e.jour); if (u < 1) fil = requestAnimationFrame(pas); }; fil = requestAnimationFrame(pas);
}

function graphe() {
  const t = $("bougies"), k = devicePixelRatio, L = t.clientWidth, H = t.clientHeight, g = t.getContext("2d"); t.width = L * k; t.height = H * k; g.scale(k, k); if (!bougies.length || !L) return;
  const n = Math.min(bougies.length, Math.floor((L - 80) / 7)), D = bougies.length - n, v = bougies.slice(D), p = (e.positions ?? []).find(q => q.symbole === affiche), plan = e.plan?.[affiche]?.strategie, c = bougies.map(b => b[4]);
  const lignes = [];   // ce que la stratégie regarde sur cet actif
  if (plan === "Tortues") lignes.push(["Plus haut 55 j", "#ffe066", i => i < 55 ? null : Math.max(...c.slice(i - 55, i))], ["Plus bas 20 j", "#ff8f4d", i => i < 20 ? null : Math.min(...bougies.slice(i - 20, i).map(b => b[3]))]);
  else lignes.push(["Moyenne 50 j", "#38d6c4", i => i < 50 ? null : c.slice(i - 49, i + 1).reduce((a, b) => a + b) / 50]);
  let bas = Math.min(...v.map(b => b[3]), ...(p ? [p.stop, p.entree] : [])), haut = Math.max(...v.map(b => b[2]), ...(p ? [p.entree] : [])); const m = (haut - bas) * .06; bas -= m; haut += m;
  const y = q => H - 8 - (q - bas) / (haut - bas) * (H - 16), pas = (L - 80) / n, x = i => 8 + (i + .5) * pas;
  g.font = "13px Instrument, sans-serif"; g.textBaseline = "middle"; g.fillStyle = "#9aa8d0"; g.strokeStyle = "#1a2342"; for (let i = 0; i < 4; i++) { const q = bas + (haut - bas) * (i + .5) / 4; g.beginPath(); g.moveTo(0, y(q)); g.lineTo(L - 72, y(q)); g.stroke(); g.fillText(prix(q), L - 66, y(q)); }
  for (const [, o, f] of lignes) { g.strokeStyle = o; g.lineWidth = 1.5; g.beginPath(); let la = false; v.forEach((_, i) => { const q = f(i + D); if (q === null || q < bas || q > haut) { la = false; return; } la ? g.lineTo(x(i), y(q)) : g.moveTo(x(i), y(q)); la = true; }); g.stroke(); }
  v.forEach(([, o, h, b, f], i) => { g.strokeStyle = g.fillStyle = f >= o ? "#2ee6a0" : "#ff5470"; g.lineWidth = 1; g.beginPath(); g.moveTo(x(i), y(h)); g.lineTo(x(i), y(b)); g.stroke(); const a = y(Math.max(o, f)); g.fillRect(x(i) - pas * .34, a, pas * .68, Math.max(1.5, y(Math.min(o, f)) - a)); });
  const niveau = (q, o, mot) => { g.setLineDash([5, 4]); g.strokeStyle = o; g.beginPath(); g.moveTo(0, y(q)); g.lineTo(L - 72, y(q)); g.stroke(); g.setLineDash([]); g.fillStyle = o; g.fillRect(L - 72, y(q) - 10, 72, 20); g.fillStyle = "#0a1024"; g.fillText(mot, L - 66, y(q) + 1); };
  if (p) { niveau(p.stop, "#ff5470", "Stop"); niveau(p.entree, "#5b8cff", "Entrée"); }
  let X = 10; for (const [mot, o] of lignes) { g.fillStyle = o; g.fillText(mot, X, 10); X += g.measureText(mot).width + 16; }
}
async function charger(force) {
  if (!affiche || (!force && Date.now() - releve < 60000)) return; releve = Date.now(); const s = affiche;
  try { const b = demo ? demo.bougies(s) : await (await fetch("bougies/" + encodeURIComponent(s))).json(); if (s === affiche) { bougies = b; graphe(); } } catch { /* on réessaie dans une minute */ }
}
function montrer(s) { if (!s || s === affiche) return; affiche = s; roue.choisir(base(s)); $("choix").value = s; bougies = []; charger(true); }
const roue = creerRoue($("roue"), p => {
  const l = Object.keys(e.actifs ?? {}), s = l.find(x => base(x) === p) ?? l.filter(x => x.includes(p)).sort((a, b) => Math.abs(e.actifs[b].var_5j) - Math.abs(e.actifs[a].var_5j))[0]; if (s) { manuel = true; montrer(s); }
});

const PHASES = { connexion: "Connexion au marché…", balayage: "Je parcours tous les marchés…", "réflexion": "Je vérifie le plan…", ordres: "J'envoie les ordres…", panne: "Connexion perdue, nouvel essai…" };
function texteEtat() {
  if (e.arret) return "Arrêt d'urgence. " + e.arret; if (PHASES[e.phase]) return PHASES[e.phase]; if (!e.actif) return "En pause";
  const s = Math.max(0, Math.round(e.prochaine - Date.now() / 1000 - decalage)); return s ? `En marche, prochain passage dans ${s >= 60 ? Math.ceil(s / 60) + " min" : s + " s"}` : "En marche";
}
function listeIas() {
  liste("listeIas", [e.ia, e.ia_prete, ...(e.ias ?? [])], (x, i) => {
    if (i < 2) return ""; const choisi = x.nom === e.ia, c = el("canvas"); portrait(c, x.nom);
    const b = el("button", choisi ? (e.ia_prete ? "Connectée" : e.ia_prete === false ? "Réessayer" : "Vérification…") : x.installee ? "Choisir" : "À installer", choisi && e.ia_prete ? "fort" : ""); b.disabled = !x.installee || (choisi && e.ia_prete !== false);
    b.onclick = () => commande("ia", { nom: x.nom });
    return el("li", "", "", c, el("div", "", "", el("strong", ia(x.nom).nom), el("p", x.installee && !(choisi && e.ia_prete === false) ? "Installée sur ce PC" : x.aide)), b);
  });
}

function dessiner(n) {
  const clos = e.nb_clos; e = n; decalage = e.heure ? e.heure - Date.now() / 1000 : 0; const m = ia(e.ia);
  $("etat").textContent = texteEtat(); if ($("nomIa").textContent !== m.nom || !dit.logo) { dit.logo = 1; $("nomIa").textContent = m.nom; portrait($("logo"), e.ia); document.documentElement.style.setProperty("--ia", m.couleur); }
  $("marche").textContent = e.arret ? "Lever l'arrêt" : e.actif ? "Mettre en pause" : "Démarrer"; $("marche").classList.toggle("fort", !e.actif);
  $("analyser").disabled = e.phase !== "repos" || Boolean(e.arret);
  $("connecter").textContent = e.ia_prete ? `${m.nom} connecté` : e.ia_prete === false ? "Connecter mon IA" : `Vérification de ${m.nom}…`; listeIas();
  if (document.activeElement !== $("compte")) $("compte").value = e.mode;
  for (const a of e.avis ?? []) if (a.id > dernierAvis) { if (!premier) avis(a.texte, a.ok); dernierAvis = a.id; } premier = false;
  roue.maj(e); if (e.capital === undefined) return;
  if (clos !== undefined && e.nb_clos > clos) { const s = $("salle"), c = ton(e.clos.at(-1).gain); s.classList.add(c || "gain"); setTimeout(() => s.classList.remove("gain", "perte"), 3000); }
  if (montre === null || Math.abs(e.capital - (dit.capital ?? 0)) > .004) { dit.capital = e.capital; capital(e.capital); }
  $("jour").replaceChildren(el("span", argent(e.jour, true), ton(e.jour)), ` aujourd'hui, ${e.courtier.type === "simulation" ? "compte fictif" : "compte " + e.courtier.type + " " + e.courtier.numero}`);
  liste("chiffres", [["Gains", argent(e.gains), "gain"], ["Pertes", argent(e.pertes), "perte"], ["Trades gagnés", e.nb_clos ? `${e.nb_gagnes} sur ${e.nb_clos}` : "0", ""], ["Actifs à ta portée", `${Object.values(e.plan).filter(portee).length} sur ${Object.keys(e.plan).length}`, ""], ["Santé du plan", e.sante === null || e.sante === undefined ? "après 20 trades" : e.sante.toLocaleString("fr-FR") + (e.sante < 1 ? ", risque réduit" : ""), e.sante < 1 && e.sante !== null ? "perte" : ""]],
    ([a, b, c]) => el("div", "", "", el("dt", a), el("dd", b, c)));
  liste("positions", e.positions, p => { const b = el("button", "Fermer"); b.onclick = () => confirmer(b, "Confirmer ?", () => commande("fermer", { id: p.id }));
    return el("div", "", "position" + (p.profit < 0 ? " moins" : ""), el("div", "", "", el("strong", `${p.sens > 0 ? "Achat" : "Vente"} ${p.symbole}`), el("strong", argent(p.profit, true), ton(p.profit))), el("div", "", "", el("small", `Stop ${prix(p.stop)}`), b)); }, "Aucune position. J'attends un signal du plan.");
  $("toutFermer").hidden = !e.positions.length;
  $("pensee").textContent = e.analyse.texte || "";
  const l = [...e.ordres.map(o => [o.date, o.ok ? o.ordre : `${o.ordre} : refusé, ${o.reponse}`, o.ok ? "" : "perte"]), ...e.clos.map(c => [c.date, `${c.symbole} fermé, ${argent(c.gain, true)}`, ton(c.gain)])].sort((a, b) => b[0].localeCompare(a[0])).slice(0, 40);
  liste("journal", l, ([d, x, c]) => el("li", "", "", el("time", new Date(d).toDateString() === new Date().toDateString() ? new Date(d).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : new Date(d).toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit" })), el("span", x, c)), "Les ordres apparaîtront ici.");
  const noms = Object.keys(e.actifs).sort((a, b) => (b in e.plan) - (a in e.plan) || a.localeCompare(b)); if (document.activeElement !== $("choix")) { liste("choix", noms, s => { const o = el("option", s); o.value = s; return o; }); if (affiche) $("choix").value = affiche; }
  if (!manuel || !(affiche in e.actifs)) montrer(e.positions[0]?.symbole ?? e.signaux[0] ?? Object.entries(e.plan).sort((a, b) => b[1].pret - a[1].pret)[0]?.[0] ?? noms[0]);
  const q = e.plan[affiche]; if (affiche) $("gTitre").textContent = `${affiche} ${prix(e.actifs[affiche]?.prix ?? 0)}` + (q ? `, ${q.strategie}${e.signaux.includes(affiche) ? " : signal" : ""}${portee(q) ? "" : `, demande environ ${argent(Math.ceil(q.capital_min / 10) * 10).replace(",00", "")}`}` : ", surveillé, non tradé");
  charger(); const loin = Object.values(e.plan).filter(p => !portee(p)).length, type = e.compte_cent ? "cent" : "standard", depart = e.depart ?? e.capital;
  $("depart").hidden = e.mode !== "simulation"; if (document.activeElement !== $("montant") && dit.depart !== e.depart) { dit.depart = e.depart; $("montant").value = e.depart; }
  // on prend le test fait avec le capital le plus proche de celui de la personne
  const cle = Object.keys(e.epreuve ?? {}).filter(k => k.startsWith(type + " ")).sort((a, b) => Math.abs(Math.log(a.split(" ")[1] / depart)) - Math.abs(Math.log(b.split(" ")[1] / depart)))[0], t = e.epreuve?.[cle];
  $("epreuve").textContent = e.mode === "mt5" && loin > Object.keys(e.plan).length / 2 ? "Ton capital est trop petit pour la plupart des actifs du plan sur ce compte. Un compte « cent » les rend accessibles."
    : t?.trades ? `Test depuis 2020 avec ${cle.split(" ")[1]} $ (compte ${type}) : ${pc(t.annuel, "+")} par an, pire baisse ${pc(t.baisse)}, ${pc(t.reussite)} de trades gagnants. Le passé ne garantit rien.` : "";
}

$("marche").onclick = () => commande(e.arret ? "reprendre" : e.actif ? "pause" : "demarrer");
$("analyser").onclick = () => commande("analyser");
$("connecter").onclick = () => $("ias").showModal();
$("toutFermer").onclick = ev => confirmer(ev.currentTarget, "Tout fermer et mettre en pause ?", () => commande("tout_fermer"));
$("compte").onchange = ev => { commande("compte", { mode: ev.target.value }); ev.target.blur(); };
$("choix").onchange = ev => { manuel = true; montrer(ev.target.value); ev.target.blur(); };
$("depart").onsubmit = ev => { ev.preventDefault(); confirmer(ev.target.querySelector("button"), "Effacer et repartir ?", () => commande("capital", { montant: Number($("montant").value) })); };
new ResizeObserver(graphe).observe($("bougies"));

if (demo) { demo.brancher?.(dessiner); dessiner(demo.etat); }
else for (;;) {
  try { const r = await fetch("etat"); if (!r.ok) throw 0; dessiner(await r.json()); }
  catch (x) { if (x instanceof TypeError && !/fetch/i.test(x.message)) console.error(x); $("etat").textContent = "Le bot est arrêté. Relance-le pour continuer."; }
  await new Promise(r => setTimeout(r, 1000));
}
