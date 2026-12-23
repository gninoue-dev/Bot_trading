"""Tableau de bord : une page HTML locale, réécrite après chaque analyse."""

from __future__ import annotations

import json
from html import escape as e
from pathlib import Path


def journal(chemin: Path) -> list[dict]:
    return [json.loads(x) for x in chemin.read_text(encoding="utf-8").splitlines() if x.strip()] if chemin.exists() else []


def bilan(clos: list[dict]) -> str:
    if not clos:
        return "Aucun trade fermé pour le moment."
    gagnes = [c["gain"] for c in clos if c["gain"] > 0]
    pertes = -sum(c["gain"] for c in clos if c["gain"] < 0)
    facteur = f"{sum(gagnes) / pertes:.2f}" if pertes else "pas encore de perte"
    suite = " Trop peu pour juger : attends au moins 50 trades." if len(clos) < 50 else ""
    return f"{len(clos)} trades fermés, {100 * len(gagnes) / len(clos):.0f} % gagnants, gains / pertes : {facteur}.{suite}"


def ecrire(agent) -> Path:
    b, notes = agent.bras, journal(agent.journal)
    caps = [n["capital"] for n in notes if "capital" in n] or [b.capital()]
    bas, haut = min(caps), max(caps)
    marge = (haut - bas) or 1
    points = " ".join(f"{i * 800 / max(1, len(caps) - 1):.1f},{190 - (c - bas) / marge * 180:.1f}" for i, c in enumerate(caps))
    lignes = "".join(f"<tr><td>{e(p.symbole)}</td><td>{'achat' if p.sens > 0 else 'vente'}</td><td>{p.entree:.6g}</td><td>{p.stop:.6g}</td>"
                     f"<td>{f'{p.objectif:.6g}' if p.objectif else 'selon le plan'}</td><td class={'gain' if p.profit >= 0 else 'perte'}>{p.profit:+.2f}</td></tr>" for p in b.positions())
    decisions = "".join(f"<article><time>{e(n['date'][:16].replace('T', ' '))}</time><p>{e(n.get('analyse') or n.get('blocage') or ('Erreur : ' + n['erreur'] if n.get('erreur') else 'Gestion automatique du plan'))}</p>"
                        f"<ul>{''.join(f'<li>{e(x)}</li>' for x in n.get('resultats', []))}</ul></article>" for n in reversed([n for n in notes if n.get('analyse') or n.get('blocage') or n.get('erreur') or n.get('resultats')][-20:]))
    html = f"""<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="60">
<title>Agent de trading</title><style>
body{{font:16px/1.5 system-ui,sans-serif;background:#10151f;color:#e8ecf3;max-width:900px;margin:auto;padding:24px}}
h1 strong{{font-size:2.4rem;display:block}}svg{{width:100%;height:200px;background:#182030;border-radius:8px}}
table{{width:100%;border-collapse:collapse}}td,th{{text-align:left;padding:8px;border-bottom:1px solid #2a3547}}.defile{{overflow-x:auto}}
.gain{{color:#5fd38d}}.perte{{color:#ff8a8a}}article{{border-top:1px solid #2a3547;padding:12px 0}}time,.note{{color:#9fb0c8}}</style>
<h1>Capital, compte {e(agent.r.mode)}<strong>{b.capital():,.2f} {e(b.monnaie)}</strong></h1><p class="note">{e(bilan(b.clos()))} Cerveau : {e(agent.cerveau.nom)}.</p>
<svg viewBox="0 0 800 200" preserveAspectRatio="none" role="img" aria-label="Courbe du capital, de {bas:.2f} à {haut:.2f}"><polyline points="{points}" fill="none" stroke="#d4a017" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>
<h2>Positions ouvertes</h2><div class="defile"><table><tr><th>Actif<th>Sens<th>Entrée<th>Stop<th>Objectif<th>Résultat</tr>{lignes or '<tr><td colspan=6>Aucune</td></tr>'}</table></div>
<h2>Décisions de l'IA</h2>{decisions}</html>"""
    p = agent.dossier / "tableau.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(html, encoding="utf-8")
    return p
