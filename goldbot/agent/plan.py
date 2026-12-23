"""Le plan de trading, écrit d'avance. L'IA le suit : elle peut écarter un trade ou réduire sa taille, pas en inventer un.

Deux stratégies publiques, gardées parce qu'elles ont gagné après frais avant 2020 PUIS de 2020 à aujourd'hui :
- Tortues (achat) : acheter un plus haut de 55 jours, sortir sous le plus bas de 20 jours. Or, argent, cryptos.
- RSI-2 de Larry Connors (achat) : acheter un repli brutal au-dessus de la moyenne 200 jours, sortir au rebond. Indices US.
Les devises et le pétrole sont surveillés sans être tradés : aucune stratégie testée n'y a gagné (docs/AGENT_IA.md).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..indicators import atr
from .marche import CRYPTO

TORTUES, RSI2 = "Tortues", "RSI-2"
JOURS_MIN = 205


def strategie(symbole: str) -> str:
    s = symbole.upper()
    if s.startswith(("XAU", "GOLD", "XAG", "SILVER", "BTC", "ETH", "SOL", "XRP")):
        return TORTUES if s.startswith(CRYPTO) or s[3:6] in ("USD", "") or s.startswith(("GOLD", "SILVER")) else ""
    return RSI2 if any(n in s for n in ("US500", "SPX", "SP500", "NAS100", "US100", "USTEC", "NDX", "US30", "DJ30", "WS30")) else ""


def rsi2(c: pd.Series) -> pd.Series:
    d = c.diff()
    h, b = (x.ewm(alpha=.5, adjust=False).mean() for x in (d.clip(lower=0), -d.clip(upper=0)))
    return 100 * h / (h + b).replace(0, np.nan)


def tableau(j: pd.DataFrame, nom: str) -> pd.DataFrame:
    """Pour chaque jour clos : entrée, sortie, stop à poser, et part du chemin déjà faite vers une entrée (0 à 1)."""
    c = j["close"]
    if nom == TORTUES:
        haut, bas, long = c.rolling(55).max(), j["low"].rolling(20).min(), c.rolling(55).min()
        return pd.DataFrame({"entree": c >= haut, "sortie": False, "stop": bas, "pret": ((c - long) / (haut - long)).clip(0, 1)})
    r, m200 = rsi2(c), c.rolling(200).mean()
    ok = c > m200
    return pd.DataFrame({"entree": ok & (r < 10), "sortie": c > c.rolling(5).mean(), "stop": c - 3 * atr(j, 20),
                         "pret": ((100 - r) / 90).clip(0, 1).where(ok, 0.)})


def lire(jours: dict[str, pd.DataFrame], ouvertes: list) -> dict:
    """Ce que le plan demande aujourd'hui : entrées permises, sorties, stops à remonter, et état de chaque actif suivi."""
    entrees, sorties, stops, suivi = {}, {}, {}, {}
    prises = {p.symbole: p for p in ouvertes}
    for s, j in jours.items():
        nom = strategie(s)
        if not nom or len(j) < JOURS_MIN:
            continue
        t = tableau(j, nom)
        x = t.iloc[-1]
        # Distance du stop au moment d'une entrée : elle fixe le capital qu'il faut pour le lot minimum
        c = j["close"]
        part = float(((c - t["stop"]) / c)[t["entree"]].median())          # habituelle, mesurée sur les entrées passées
        entree = float(c.iloc[-55:].max()) if nom == TORTUES else float(c.iloc[-1])
        suivi[s] = {"strategie": nom, "pret": round(float(x["pret"]), 3) if x["pret"] == x["pret"] else 0., "distance": entree * part if part > 0 else max(0., entree - float(x["stop"]))}
        p = prises.get(s)
        if p is None:
            if x["entree"]:
                entrees[s] = {"strategie": nom, "sens": 1, "stop": float(x["stop"])}
        elif x["sortie"]:
            sorties[p.id] = f"{nom} : objectif de sortie atteint"
        elif nom == TORTUES and float(x["stop"]) > p.stop:
            stops[p.id] = float(x["stop"])
    return {"entrees": entrees, "sorties": sorties, "stops": stops, "suivi": suivi}
