// Lit l'état de l'agent chaque seconde et l'affiche. Les textes passent par textContent, jamais par du HTML.
import { creerScene, pieces } from "./scene.js";
const $ = id => document.getElementById(id);
const demo = globalThis.DEMO;   // visuel de démonstration, sans agent derrière
let e = {}, choix = null, decalage = 0, dernierAvis = 0, premier = true;

const el = (nom, texte = "", classe = "", ...enfants) => { const x = document.createElement(nom); if (texte !== "") x.textContent = texte; if (classe) x.className = classe; x.append(...enfants); return x; };
const argent = (v, signe) => (v ?? 0).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: signe ? "exceptZero" : "auto" }) + " " + (e.monnaie === "USD" ? "$" : e.monnaie ?? "");
const ton = v => v > 0 ? "gain" : v < 0 ? "perte" : "";
const prix = v => Number(v).toLocaleString("fr-FR", { maximumSignificantDigits: 6 });
const heure = d => d ? new Date(d).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
// Ne redessine une liste que si son contenu change : un bouton ne disparaît pas sous la souris
const dit = {};
function liste(id, donnees, dessiner, vide) { const j = JSON.stringify(donnees); if (dit[id] === j) return; dit[id] = j; $(id).replaceChildren(...(donnees.length ? donnees.map(dessiner) : [el("li", vide, "petit")])); }

function avis(texte, ok = true) { const p = el("p", texte.length > 260 ? texte.slice(0, 260) + "…" : texte, ok ? "" : "non"); $("avis").append(p); setTimeout(() => p.remove(), ok ? 5000 : 10000); }
async function commande(quoi, plus = {}) {
  if (demo) { demo.commande(quoi, plus, avis); dessiner(demo.etat); return; }
  try { const r = await fetch("commande", { method: "POST", headers: { "X-Agent": "1" }, body: JSON.stringify({ quoi, ...plus }) }); if (!r.ok) throw 0; }
  catch { avis("Le bot ne répond pas. Vérifie que sa fenêtre est toujours ouverte.", false); }
}
// Bouton qui demande un deuxième clic
function confirmer(b, texte, action) {
  if (b.dataset.sur) { delete b.dataset.sur; b.textContent = b.dataset.nom; action(); return; }
  b.dataset.sur = 1; b.dataset.nom = b.textContent; b.textContent = texte;
  setTimeout(() => { if (b.dataset.sur) { delete b.dataset.sur; b.textContent = b.dataset.nom; } }, 4000);
}

let scene = null;
await document.fonts.load("600 40px Instrument").catch(() => {});
try { scene = creerScene($("scene"), c => choisir(c)); } catch (x) { console.warn(x); $("scene").hidden = true; $("secours").hidden = false; }

function choisir(c) { choix = c === choix ? null : c; scene?.choisir(choix); fiche(); forces(); }
function fiche() {
  const l = Object.entries(e.actifs ?? {}).filter(([s]) => choix && pieces(s).includes(choix)); $("fiche").hidden = !l.length; if (!l.length) return;
  const t = el("table"); t.append(el("tr", "", "", ...["Actif", "Prix", "5 jours", "Tendance"].map(x => el("th", x))));
  for (const [s, a] of l) t.append(el("tr", "", "", el("td", s), el("td", prix(a.prix)), el("td", (a.var_5j > 0 ? "+" : "") + a.var_5j.toFixed(1) + " %", ton(a.var_5j)), el("td", a.tendance > 0 ? "hausse" : a.tendance < 0 ? "baisse" : "neutre")));
  $("fiche").replaceChildren(el("h2", choix), t);
}
function forces() {
  const f = Object.entries(e.forces ?? {}).sort((a, b) => b[1] - a[1]);
  const j = JSON.stringify([f, choix]); if (dit.forces === j) return; dit.forces = j; const actif = document.activeElement?.dataset?.code;
  $("forces").replaceChildren(...f.map(([c, v]) => { const b = el("button", c + " "); b.append(el("span", (v > 0 ? "+" : "") + v.toFixed(1), ton(v))); b.dataset.code = c; b.setAttribute("aria-pressed", c === choix); b.onclick = () => choisir(c); return b; }));
  if (actif) $("forces").querySelector(`[data-code="${actif}"]`)?.focus();
}
function courbe(c) {
  const t = $("courbe"), k = devicePixelRatio, L = t.clientWidth, H = t.clientHeight, g = t.getContext("2d"); t.width = L * k; t.height = H * k; g.scale(k, k);
  if (c.length < 2) c = [c[0] ?? 0, c[0] ?? 0]; const a = Math.min(...c), b = Math.max(...c), y = v => b === a ? H / 2 : H - 6 - (v - a) / (b - a) * (H - 12), x = i => i / (c.length - 1) * (L - 6);
  g.strokeStyle = "#1c5a61"; g.setLineDash([4, 4]); g.beginPath(); g.moveTo(0, y(c[0])); g.lineTo(L, y(c[0])); g.stroke(); g.setLineDash([]);
  g.strokeStyle = "#f0b440"; g.lineWidth = 2; g.beginPath(); c.forEach((v, i) => i ? g.lineTo(x(i), y(v)) : g.moveTo(x(i), y(v))); g.stroke(); g.fillStyle = "#f0b440"; g.beginPath(); g.arc(x(c.length - 1), y(c.at(-1)), 4, 0, 7); g.fill();
}

const PHASES = { connexion: "Connexion au marché…", balayage: "La pieuvre parcourt le marché…", "réflexion": "L'IA réfléchit…", ordres: "Ordres en cours…", panne: "Connexion perdue, nouvel essai…" };
function texteEtat() {
  if (e.arret) return "Arrêt d'urgence. " + e.arret;
  if (PHASES[e.phase]) return PHASES[e.phase];
  if (!e.actif) return "En pause";
  const s = Math.max(0, Math.round(e.prochaine - Date.now() / 1000 - decalage));
  return s ? `En marche, prochaine analyse dans ${s >= 60 ? Math.ceil(s / 60) + " min" : s + " s"}` : "En marche";
}

function dessiner(n) {
  e = n; decalage = e.heure ? e.heure - Date.now() / 1000 : 0;
  $("etat").textContent = texteEtat();
  $("marche").textContent = e.arret ? "Lever l'arrêt" : e.actif ? "Mettre en pause" : "Démarrer"; $("marche").classList.toggle("fort", !e.actif);
  $("analyser").disabled = e.phase !== "repos" || Boolean(e.arret);
  if (document.activeElement !== $("ia")) { liste("ia", e.ias ?? [], x => { const o = el("option", x); o.value = x; return o; }, ""); $("ia").value = e.ia; }
  if (document.activeElement !== $("compte")) $("compte").value = e.mode;
  for (const a of e.avis ?? []) if (a.id > dernierAvis) { if (!premier) avis(a.texte, a.ok); dernierAvis = a.id; }
  premier = false;
  if (e.capital === undefined) return;
  const c = e.courtier; $("courtier").textContent = [c.nom, c.type === "simulation" ? "" : "compte " + c.type, c.numero, c.serveur].filter(Boolean).join(", ");
  $("capital").textContent = argent(e.capital); $("jour").replaceChildren(el("span", argent(e.jour, true), ton(e.jour)), " aujourd'hui");
  $("gains").textContent = argent(e.gains); $("pertes").textContent = argent(e.pertes); const m = Math.max(e.gains, e.pertes) || 1;
  $("bGains").style.width = e.gains / m * 100 + "%"; $("bPertes").style.width = e.pertes / m * 100 + "%";
  $("bilan").textContent = !e.nb_clos ? "Aucun trade fermé pour le moment." : `${e.nb_clos} trade${e.nb_clos > 1 ? "s" : ""}, ${Math.round(e.nb_gagnes / e.nb_clos * 100)} % gagnants.` + (e.nb_clos < 50 ? " Attends au moins 50 trades pour juger." : "");
  courbe(e.courbe);
  liste("clos", e.clos.slice(-6).reverse(), x => el("li", "", "", el("span", `${x.sens > 0 ? "Achat" : "Vente"} ${x.symbole}`), el("span", argent(x.gain, true), ton(x.gain))), "Rien encore.");
  $("latent").textContent = e.positions.length ? argent(e.latent, true) : ""; $("latent").className = ton(e.latent);
  liste("positions", e.positions, p => {
    // De gauche à droite : stop, entrée (changement de couleur), objectif. Le trait blanc est le prix.
    const place = v => p.objectif && p.stop ? Math.max(0, Math.min(100, (v - p.stop) / (p.objectif - p.stop) * 100)) : 50;
    const j = el("div", "", "jauge", el("i")); j.style.setProperty("--e", place(p.entree) + "%"); j.firstChild.style.left = place(p.prix) + "%"; j.setAttribute("role", "img"); j.setAttribute("aria-label", `Prix ${prix(p.prix)}, entrée ${prix(p.entree)}`);
    const b = el("button", "Fermer"); b.onclick = () => confirmer(b, "Confirmer ?", () => commande("fermer", { id: p.id }));
    return el("li", "", "", el("div", "", "", el("strong", `${p.sens > 0 ? "Achat" : "Vente"} ${p.symbole}`), el("strong", argent(p.profit, true), ton(p.profit))), j,
      el("div", "", "petit", el("span", "Stop " + prix(p.stop)), el("span", "Objectif " + prix(p.objectif))), el("div", "", "petit", el("span", p.risque === null ? "Sans stop" : "Perte au stop : " + argent(p.risque)), b));
  }, "Aucune. L'IA n'ouvre que si plusieurs signaux concordent.");
  $("toutFermer").hidden = !e.positions.length;
  const a = e.analyse; liste("pensee", [a], () => el("span", a.texte || "Pas encore d'analyse. Lance la première avec « Analyser maintenant ».", "", ...(a.texte ? [...(a.resultats ?? []).filter(r => r.startsWith("refusé")).map(r => el("small", "Bloqué par les freins, " + r.slice(9))), el("small", `${a.ia}, ${heure(a.date)}`)] : [])));
  liste("ordres", e.ordres.slice(-8).reverse(), o => el("li", o.ordre, "", el("small", `${heure(o.date)}, ${o.ok ? "accepté, n° " + o.ticket : "refusé : " + o.reponse}`)), "Aucun ordre envoyé.");
  forces(); fiche(); scene?.maj(e);
}

$("marche").onclick = () => commande(e.arret ? "reprendre" : e.actif ? "pause" : "demarrer");
$("analyser").onclick = () => commande("analyser");
$("toutFermer").onclick = ev => confirmer(ev.currentTarget, "Tout fermer et mettre en pause ?", () => commande("tout_fermer"));
$("ia").onchange = ev => { commande("ia", { nom: ev.target.value }); ev.target.blur(); };
$("compte").onchange = ev => { commande("compte", { mode: ev.target.value }); ev.target.blur(); };
addEventListener("keydown", ev => { if (ev.key === "Escape" && choix) choisir(choix); });

if (demo) { dessiner(demo.etat); demo.vivre?.(dessiner); }
else for (;;) {
  try { const r = await fetch("etat"); if (!r.ok) throw 0; dessiner(await r.json()); }
  catch { $("etat").textContent = "Le bot est arrêté. Relance-le pour continuer."; }
  await new Promise(r => setTimeout(r, 1000));
}
