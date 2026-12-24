"""Suivre la tendance quand le prix casse son plus haut (H4 ou D1), comme les « Turtles ».
L'idée : on achète un nouveau plus haut de N bougies, on vend un nouveau plus bas, et
on laisse courir les gains avec un stop qui suit. Il y a peu de trades, les gains sont rares mais
gros. Ça a plutôt bien marché sur l'or dans le passé, parce qu'il fait de longues tendances.
- Entrée : la bougie ferme au-dessus du plus haut des `entry` bougies d'avant (ou sous le plus bas).
- Filtre : le prix est du bon côté de l'EMA longue (on va seulement dans le sens de la tendance).
- Filtre 200 jours (activé au départ) : on achète seulement au-dessus de la moyenne
200 jours et on vend seulement en dessous. En walk-forward le profit factor passe de 1,50 à 1,76.
- Stop de départ : `sl_atr` ATR ; sortie : cassure dans l'autre sens du canal `exit` OU stop qui suit.
Les réglages de départ sont ceux que le walk-forward H4 a choisis presque à chaque fois (20 / 10 / 200 / 2,0).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..indicators import atr, donchian, ema, higher_tf
from .base import Management, Strategy


@dataclass
class DonchianTrend(Strategy):
    name: str = "donchian_trend"
    params: dict = field(default_factory=lambda: {"entry": 20, "exit": 10, "trend_ema": 200, "sl_atr": 2.0,
                                                  "regime_filter": True})
    management: Management = field(default_factory=lambda: Management(trail_atr=3.0, trail_after_r=1.0))

    def signals(self, df: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        out = self.frame(df.index)
        a = atr(df, 20)
        hi, lo = donchian(df, p["entry"])
        xhi, xlo = donchian(df, p["exit"])
        trend = ema(df["close"], p["trend_ema"])
        long_ = (df["close"] > hi) & (df["close"] > trend)
        short = (df["close"] < lo) & (df["close"] < trend)
        if p.get("regime_filter"):
            # la tendance de fond (EMA 200 jours) : on va seulement dans son sens
            d1 = higher_tf(df, "1D", lambda b: ema(b["close"], 200)) if _intraday(df) else ema(df["close"], 200)
            d1_up = df["close"] > d1
            long_ &= d1_up | d1.isna()
            short &= ~d1_up & d1.notna()
        out.loc[long_, "signal"] = 1
        out.loc[short, "signal"] = -1
        out["sl"] = np.where(out["signal"] != 0, p["sl_atr"] * a, np.nan)
        out["exit_long"] = df["close"] < xlo
        out["exit_short"] = df["close"] > xhi
        out["atr"] = a
        return out


def _intraday(df: pd.DataFrame) -> bool:
    return len(df) > 2 and (df.index[1] - df.index[0]) < pd.Timedelta("1D")
