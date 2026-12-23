"""Les freins : chaque décision de l'IA passe ici. Une règle non respectée = pas d'ordre."""

from __future__ import annotations

import math

from .marche import CRYPTO, DEVISES
from .reglages import Reglages


def nombre(v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError("nombre manquant ou invalide")
    return float(v)


def paris(symbole: str, sens: int) -> set[tuple[str, int]]:
    """Ce qu'un trade parie : acheter EURUSD, c'est EUR en hausse et USD en baisse. Les cryptos comptent ensemble."""
    if symbole.startswith(CRYPTO):
        return {("CRYPTO", sens)}
    a, b = symbole[:3], symbole[3:6]
    return ({(a, sens)} if a in DEVISES or a in ("XAU", "XAG") else {(symbole, sens)}) | ({(b, -sens)} if b in DEVISES else set())


def verifier_ouverture(a: dict, bras, fiches: dict, r: Reglages, vendredi_soir: bool) -> tuple[str, int, float, float, float]:
    """Renvoie (symbole, sens, volume, stop, objectif) ou lève ValueError avec la raison du refus."""
    s = a.get("symbole")
    if s not in fiches:
        raise ValueError("actif inconnu ou marché fermé")
    if a.get("sens") not in ("achat", "vente"):
        raise ValueError("sens invalide")
    if vendredi_soir and not s.startswith(CRYPTO):
        raise ValueError("vendredi soir : pas de nouvelle position avant le week-end")
    sens = 1 if a["sens"] == "achat" else -1
    stop, objectif, risque = nombre(a.get("stop")), nombre(a.get("objectif")), nombre(a.get("risque_pct")) / 100
    bid, ask = bras.prix(s)
    prix = ask if sens > 0 else bid
    distance, gain = (prix - stop) * sens, (objectif - prix) * sens
    atr = fiches[s]["atr_h4"]
    if distance <= 0 or gain <= 0:
        raise ValueError("stop ou objectif du mauvais côté du prix")
    if not 0.5 * atr <= distance <= 6 * atr:
        raise ValueError(f"stop à {distance / atr:.1f} ATR, permis entre 0,5 et 6")
    if gain < 1.5 * distance:
        raise ValueError(f"gain visé de {gain / distance:.1f} fois le risque, minimum 1,5")
    if ask - bid > 0.15 * distance:
        raise ValueError("écart achat/vente trop cher pour ce stop")
    if risque <= 0:
        raise ValueError("risque nul")
    ouvertes = bras.positions()
    if len(ouvertes) >= r.positions_max:
        raise ValueError(f"déjà {len(ouvertes)} positions ouvertes")
    if any(p.symbole == s for p in ouvertes):
        raise ValueError("déjà une position sur cet actif")
    deja = [b for p in ouvertes for b in paris(p.symbole, p.sens)]
    for b in paris(s, sens):
        if deja.count(b) >= 2:
            raise ValueError(f"déjà deux positions qui parient sur {b[0]} dans ce sens")
    capital = bras.capital()
    montant = capital * min(risque, r.risque_max)
    reste = capital * r.risque_total_max - sum(p.risque for p in ouvertes)
    montant = min(montant, reste)
    if montant <= 0:
        raise ValueError("risque total déjà au maximum")
    volume = bras.volume(s, sens, distance, montant)
    if volume <= 0:
        raise ValueError("capital trop petit pour le lot minimum avec ce stop")
    return s, sens, volume, stop, objectif


def verifier_stop(a: dict, bras) -> tuple[int, float]:
    """Un stop ne peut que se rapprocher du prix : l'IA ne peut jamais agrandir une perte."""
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
