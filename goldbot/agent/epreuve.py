"""Banc d'essai : rejoue le plan de trading jour par jour sur les vrais prix depuis 2006.

Mêmes règles que l'agent (risque par trade, risque total, nombre de positions). Entrée à l'ouverture du lendemain, écart
achat/vente et frais de nuit payés, stop exécuté à l'ouverture si le prix a sauté par-dessus. L'IA n'est pas rejouée :
elle connaît déjà une partie de ce passé, le résultat serait trop beau. On mesure donc le plan, pas ses choix.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import ROOT
from .controle import paris
from .marche import CRYPTO, LOT_MIN, YAHOO, ecart, en_parallele, yahoo
from .plan import JOURS_MIN, strategie, tableau
from .reglages import Reglages

FRAIS_NUIT = {"crypto": .15, "autre": .04}   # par an, sur la valeur engagée


def historique(dossier: Path | None = None) -> dict[str, pd.DataFrame]:
    d = dossier or ROOT / "state" / "historique"
    d.mkdir(parents=True, exist_ok=True)

    def un(s):
        f = d / f"{s}_1d.csv"
        if not f.exists() or time.time() - f.stat().st_mtime > 43200:
            yahoo(s, "1d", "25y")[0].to_csv(f)
        return pd.read_csv(f, index_col=0, parse_dates=True)
    return en_parallele(un, [s for s in YAHOO if strategie(s)])


def rejouer(jours: dict, r: Reglages | None = None, depuis: str = "2006", avant: str = "2100", capital: float = 1000., lots: float = 0.) -> dict:
    r = r or Reglages()
    lignes = []
    for s, j in jours.items():
        if len(j) < JOURS_MIN:
            continue
        t = tableau(j, strategie(s)).shift()          # on agit le lendemain du signal
        x = j[["open", "high", "low", "close"]].join(t).iloc[JOURS_MIN:].assign(s=s)
        x.index = x.index.normalize()
        lignes.append(x)
    t = pd.concat(lignes).sort_index(kind="stable")
    t = t[(t.index >= pd.Timestamp(depuis, tz="UTC")) & (t.index < pd.Timestamp(avant, tz="UTC"))]
    pos: dict[str, dict] = {}
    solde, trades, courbe, sautes = capital, [], [], 0

    def clore(p, prix, date):
        nonlocal solde
        nuit = FRAIS_NUIT["crypto" if p["s"].startswith(CRYPTO) else "autre"] * max(1, (date - p["date"]).days) / 365
        gain = p["v"] * (prix - p["e"] - p["e"] * nuit)
        solde += gain
        trades.append({"symbole": p["s"], "gain": gain, "R": gain / p["mise"], "ouvert": p["date"], "date": date})
        del pos[p["s"]]

    for date, g in t.groupby(level=0):
        g = list(g.itertuples())
        for x in g:                                    # sorties et stops d'abord
            if p := pos.get(x.s):
                if x.sortie is True:
                    clore(p, x.open * (1 - ecart(x.s) / 2), date)
                elif strategie(x.s) == "Tortues":
                    p["stop"] = max(p["stop"], x.stop)
        for x in sorted(g, key=lambda x: x.s):
            e = x.open * (1 + ecart(x.s) / 2)
            if x.entree is not True or x.s in pos or not x.stop < e:
                continue
            deja = [b for p in pos.values() for b in paris(p["s"], 1)]
            if len(pos) >= r.positions_max or any(deja.count(b) >= 2 for b in paris(x.s, 1)):
                continue
            risque = sum(max(0., (p["e"] - p["stop"]) * p["v"]) for p in pos.values())
            valeur = solde + sum((p["c"] - p["e"]) * p["v"] for p in pos.values())
            mise = min(valeur * r.risque_max, valeur * r.risque_total_max - risque)
            v = mise / (e - x.stop)
            if lots:                                   # arrondi au lot inférieur, comme sur un vrai compte
                v = np.floor(v / (LOT_MIN[x.s] * lots) + 1e-9) * LOT_MIN[x.s] * lots
                sautes += mise > 0 and v <= 0
            if mise > 0 and v > 0:
                pos[x.s] = {"s": x.s, "e": e, "stop": x.stop, "v": v, "mise": v * (e - x.stop), "date": date, "c": e}
        for x in g:
            if p := pos.get(x.s):
                k = 1 - ecart(x.s) / 2
                if x.low * k <= p["stop"]:
                    clore(p, min(x.open * k, p["stop"]) if p["date"] != date else p["stop"], date)
                else:
                    p["c"] = x.close * k
        courbe.append((date, solde + sum((p["c"] - p["e"]) * p["v"] for p in pos.values())))
    c = pd.Series(dict(courbe))
    gains = np.array([x["gain"] for x in trades])
    ans = max(.1, (c.index[-1] - c.index[0]).days / 365.25)
    par_an = c.resample("YE").last()
    return {"trades": len(trades), "sautes": int(sautes), "par_an": len(trades) / ans, "reussite": float((gains > 0).mean()) if len(gains) else 0.0,
            "facteur": float(gains[gains > 0].sum() / max(1e-9, -gains[gains < 0].sum())), "final": float(c.iloc[-1]),
            "annuel": float((c.iloc[-1] / capital) ** (1 / ans) - 1), "baisse": float((c / c.cummax() - 1).min()),
            "annees": {d.year: float(v) for d, v in (par_an / par_an.shift(fill_value=capital) - 1).items()}, "courbe": c, "liste": trades}


def lancer(r: Reglages) -> None:
    """Rejoue le plan avec tes réglages, affiche le résultat et le garde pour l'interface."""
    print("Téléchargement des prix depuis 2001, puis test jour par jour…")
    h = historique()
    out = {"risque": r.risque_max, "date": time.strftime("%Y-%m-%d")}
    essais = (("avant", "2006 à 2019 (choix des stratégies), sans limite de lot", {"avant": "2020"}),
              ("apres", "Depuis 2020 (vérification), sans limite de lot", {"depuis": "2020"}),
              *((f"{compte} {c:g}", f"Depuis 2020 avec {c:g} $ sur un compte {compte}", {"depuis": "2020", "capital": c, "lots": lot})
                for compte, lot in (("cent", .01), ("standard", 1.)) for c in sorted({50., 100., 500., 1000., r.capital_simulation})))
    for nom, titre, options in essais:
        x = rejouer(h, r, **options)
        out[nom] = {k: round(x[k], 4) for k in ("trades", "reussite", "facteur", "annuel", "baisse", "final")}
        if not x["trades"]:
            print(f"\n{titre}\n  aucun trade possible : le plus petit lot risquerait trop")
            continue
        print(f"\n{titre}\n  {x['trades']} trades, {x['reussite']:.0%} gagnants, gains / pertes {x['facteur']:.2f}\n"
              f"  {x['annuel']:+.1%} par an, plus forte baisse {x['baisse']:.1%}, {options.get('capital', 1000):.0f} $ -> {x['final']:.0f} $")
        if nom in ("avant", "apres"):
            print("  " + "  ".join(f"{a} {v:+.0%}" for a, v in x["annees"].items()))
    Path(__file__).with_name("epreuve.json").write_text(json.dumps(out), encoding="utf-8")
    print("\nLe passé ne garantit rien : compte sur moins bien en réel.")
