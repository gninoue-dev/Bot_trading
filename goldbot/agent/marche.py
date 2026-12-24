"""Les yeux de l'agent : les prix de tout le marché et la fiche de chaque actif."""

from __future__ import annotations

import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from ..data import clean, resample
from ..indicators import adx, atr, ema, rsi

DEVISES = ("EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY")  # l'ordre dans lequel on écrit les paires d'habitude
MAJEURES = {"EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF", "USDJPY"}
AUTRES = {"XAUUSD": "GC=F", "XAGUSD": "SI=F", "WTI": "CL=F", "US500": "ES=F", "NAS100": "NQ=F", "US30": "YM=F",
          "BTCUSD": "BTC-USD", "ETHUSD": "ETH-USD", "SOLUSD": "SOL-USD", "XRPUSD": "XRP-USD"}
YAHOO = {a + b: f"{a}{b}=X" for i, a in enumerate(DEVISES) for b in DEVISES[i + 1:]} | AUTRES
# le plus petit lot chez la plupart des courtiers MT5 (l'agent lit la vraie valeur sur ton compte)
LOT_MIN = {"XAUUSD": 1, "XAGUSD": 50, "US500": .1, "NAS100": .1, "US30": .1, "BTCUSD": .01, "ETHUSD": .1, "SOLUSD": 1, "XRPUSD": 100}
CRYPTO = ("BTC", "ETH", "SOL", "XRP", "LTC", "DOGE", "ADA", "BNB")


def ecart(symbole: str) -> float:
    """l'écart achat/vente simulé. Je l'ai pris assez large pour ne pas embellir la simulation"""
    if symbole.startswith(CRYPTO):
        return 0.0012
    return 0.00012 if symbole in MAJEURES else 0.0003


def yahoo(symbole: str, intervalle: str, periode: str) -> tuple[pd.DataFrame, float, pd.Timestamp]:
    """Rend les bougies fermées, le dernier prix et son heure."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{YAHOO[symbole]}?interval={intervalle}&range={periode}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        res = json.load(r)["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({k: q.get(k) for k in ("open", "high", "low", "close", "volume")},
                      index=pd.to_datetime(res["timestamp"], unit="s", utc=True))
    pas = pd.Timedelta(intervalle.replace("m", "min"))
    df = df[df.index + pas <= pd.Timestamp.now(tz="UTC")]
    m = res["meta"]
    return clean(df), float(m["regularMarketPrice"]), pd.to_datetime(m["regularMarketTime"], unit="s", utc=True)


def en_parallele(fonction, elements) -> dict:
    """Fait la même chose pour chaque élément. Si un actif a une erreur, il manque juste dans le résultat."""
    def essai(e):
        try:
            return e, fonction(e)
        except Exception:  # noqa: BLE001 - un actif indisponible ne bloque pas les autres
            return e, None
    with ThreadPoolExecutor(8) as ex:
        return {e: r for e, r in ex.map(essai, elements) if r is not None}


def fiche(h1: pd.DataFrame, bid: float, ask: float) -> dict | None:
    """Les chiffres importants d'un actif. None si on n'a pas assez d'historique."""
    h4 = resample(h1, "H4")
    if len(h4) < 210:
        return None
    prix, c = (bid + ask) / 2, h4["close"]
    a = float(atr(h4).iloc[-1])
    e20, e50, e200 = (float(ema(c, n).iloc[-1]) for n in (20, 50, 200))
    haut, bas = float(h4["high"].iloc[-120:].max()), float(h4["low"].iloc[-120:].min())
    if a <= 0 or haut <= bas:
        return None
    tendance = sum(1 if x else -1 for x in (prix > e20, e20 > e50, e50 > e200))
    f = {"prix": prix, "atr_h4": a, "tendance": tendance, "adx_h4": float(adx(h4).iloc[-1]),
         "rsi_h1": float(rsi(h1["close"]).iloc[-1]), "rsi_h4": float(rsi(c).iloc[-1]),
         "position_20j": (prix - bas) / (haut - bas) * 100, "haut_20j": haut, "bas_20j": bas,
         "var_1j": (prix / float(c.iloc[-7]) - 1) * 100, "var_5j": (prix / float(c.iloc[-31]) - 1) * 100,
         "ecart_atr": (ask - bid) / a}
    # un actif est intéressant s'il a une tendance forte ou s'il est au bord de sa zone. S'il coûte cher à trader, il descend
    f["interet"] = abs(tendance) * f["adx_h4"] / 25 + abs(f["position_20j"] - 50) / 25 - 5 * f["ecart_atr"]
    f["clotures_h4"] = [float(x) for x in c.iloc[-16:]]
    return f


def balayer(bras) -> dict[str, dict]:
    """Les fiches de tous les actifs ouverts, le plus intéressant en premier."""
    def une(s):
        bid, ask = bras.prix(s)
        return fiche(bras.bougies(s), bid, ask)
    fiches = en_parallele(une, bras.symboles()) if bras.parallele else {
        s: f for s in bras.symboles() if (f := une(s))}
    return dict(sorted(fiches.items(), key=lambda x: -x[1]["interet"]))
