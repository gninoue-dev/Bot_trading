"""Ce que toutes les stratégies doivent rendre.
On leur donne les bougies, et pour chaque bougie fermée elles disent :
- `signal` : +1 achat, -1 vente, 0 rien (on entre à l'ouverture suivante)
- `sl` : la distance du stop en dollars (obligatoire : AUCUN trade sans stop)
- `tp` : la distance de l'objectif en dollars (NaN = pas d'objectif)
Elles donnent aussi les règles pour gérer la position (stop à l'entrée, stop qui suit, sortie après un temps).
Le MÊME code sert au backtest, au papier et au réel.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Management:
    breakeven_r: float = 0.0       # >0 : le stop remonte au prix d'entrée (+frais) quand le gain atteint X R
    trail_atr: float = 0.0         # >0 : le stop suit à X ATR du meilleur prix
    trail_after_r: float = 0.0     # le stop ne commence à suivre qu'après X R
    max_bars: int = 0              # >0 : on sort après X bougies
    exit_hour_utc: int = -1        # >=0 : on ferme à cette heure (stratégies de la journée)
    exit_on_opposite: bool = True  # un signal dans l'autre sens ferme la position


@dataclass
class Strategy:
    name: str = "base"
    params: dict = field(default_factory=dict)
    management: Management = field(default_factory=Management)

    def signals(self, df: pd.DataFrame) -> pd.DataFrame:  # pragma: no cover - interface
        raise NotImplementedError

    @staticmethod
    def frame(index: pd.Index) -> pd.DataFrame:
        return pd.DataFrame({"signal": np.zeros(len(index), dtype=int), "sl": np.nan, "tp": np.nan,
                             "atr": np.nan, "exit_long": False, "exit_short": False}, index=index)

    def describe(self) -> str:
        p = ", ".join(f"{k}={v}" for k, v in self.params.items())
        return f"{self.name}({p})"
