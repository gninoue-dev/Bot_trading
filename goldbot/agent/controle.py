"""Les freins : chaque décision de l'IA passe ici. Si ce n'est pas dans le plan ou si c'est trop risqué, aucun ordre ne part."""

from __future__ import annotations

import math
from datetime import datetime, timezone

from .marche import CRYPTO, DEVISES
from .reglages import Reglages


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


def nombre(v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError("nombre manquant ou invalide")
    return float(v)


def paris(symbole: str, sens: int) -> set[tuple[str, int]]:
    """Sur quoi un trade parie vraiment : acheter EURUSD, c'est EUR qui monte et USD qui baisse. Les cryptos comptent ensemble."""
    if symbole.startswith(CRYPTO):
        return {("CRYPTO", sens)}
    a, b = symbole[:3], symbole[3:6]
    return ({(a, sens)} if a in DEVISES or a in ("XAU", "XAG") else {(symbole, sens)}) | ({(b, -sens)} if b in DEVISES else set())


def verifier_ouverture(a: dict, bras, plan: dict, r: Reglages, prudence: float = 1.0) -> tuple[str, int, float, float]:
    """Rend (symbole, sens, volume, stop), ou une ValueError qui explique le refus. Le sens et le stop viennent du plan, pas de l'IA."""
    s = a.get("symbole")
    if s not in plan["entrees"]:
        raise ValueError("le plan ne prévoit pas ce trade")
    if s not in bras.symboles():
        raise ValueError("marché fermé")
    sens, stop, risque = plan["entrees"][s]["sens"], plan["entrees"][s]["stop"], nombre(a.get("risque_pct")) / 100
    bid, ask = bras.prix(s)
    distance = ((ask if sens > 0 else bid) - stop) * sens
    if distance <= 0:
        raise ValueError("le prix est déjà passé sous le stop")
    if ask - bid > 0.15 * distance:
        raise ValueError("écart achat/vente trop cher pour ce stop")
    if risque <= 0:
        raise ValueError("risque nul")
    ouvertes = bras.positions()
    if len(ouvertes) >= r.positions_max:
        raise ValueError(f"déjà {len(ouvertes)} positions ouvertes")
    if any(p.symbole == s for p in ouvertes):
        raise ValueError("déjà une position sur cet actif")
    if any(c["symbole"] == s and c["date"][:10] == maintenant().date().isoformat() for c in bras.clos()):
        raise ValueError("déjà fermé aujourd'hui, on attend demain")
    deja = [b for p in ouvertes for b in paris(p.symbole, p.sens)]
    for b in paris(s, sens):
        if deja.count(b) >= 2:
            raise ValueError(f"déjà deux positions qui parient sur {b[0]} dans ce sens")
    capital = bras.capital()
    montant = min(capital * min(risque, r.risque_max) * prudence, capital * r.risque_total_max - sum(p.risque for p in ouvertes))
    if montant <= 0:
        raise ValueError("risque total déjà au maximum")
    volume = bras.volume(s, sens, distance, montant)
    if volume <= 0:
        raise ValueError("capital trop petit pour le lot minimum avec ce stop")
    return s, sens, volume, stop


def sante(clos: list[dict]) -> float | None:
    """TSSF (livre Forexagone) : une note de santé sur les 50 derniers trades. Sous 1, la stratégie devient risquée."""
    g = [c["gain"] for c in clos[-50:] if c["gain"]]
    gagnes, perdus = [x for x in g if x > 0], [-x for x in g if x < 0]
    if len(g) < 20:
        return None      # pas encore assez de trades pour juger
    if not perdus:
        return 9.99
    pct = 100 * len(gagnes) / len(g)
    if pct <= 10:
        return 0.0
    rapport = (sum(gagnes) / len(gagnes)) / (sum(perdus) / len(perdus))
    return round(min(9.99, rapport / ((110 - pct) / (pct - 10) + 1)), 2)


def verifier_stop(a: dict, bras) -> tuple[int, float]:
    """Un stop peut seulement se rapprocher du prix, du coup l'IA ne peut jamais agrandir une perte."""
    p = next((p for p in bras.positions() if p.id == a.get("id")), None)
    if p is None:
        raise ValueError("position inconnue")
    stop = nombre(a.get("stop"))
    bid, ask = bras.prix(p.symbole)
    if p.stop and (stop - p.stop) * p.sens <= 0:
        raise ValueError("le stop ne peut que se rapprocher du prix")
    if ((bid if p.sens > 0 else ask) - stop) * p.sens <= 0:
        raise ValueError("stop déjà dépassé par le prix")
    return p.id, stop
