"""Les réglages de l'agent (config/agent.toml, sinon config/agent.example.toml)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from ..config import ROOT, MT5Config, RiskConfig


@dataclass
class Reglages:
    mode: str = "simulation"          # simulation | mt5
    compte_reel: bool = False         # à activer soi-même, sinon on accepte seulement un compte démo MT5
    capital_simulation: float = 1000.0
    compte_cent: bool = True          # pour simuler les lots d'un compte « cent » (100 fois plus petits)
    minutes: int = 60                 # le temps entre deux analyses
    ia: str = "claude"
    modele: str = ""
    commande: list[str] = field(default_factory=list)
    delai_ia: int = 300
    risque_max: float = 0.01          # pour un seul trade
    risque_total_max: float = 0.03    # pour toutes les positions ouvertes
    positions_max: int = 4
    perte_jour_max: float = 0.03
    baisse_max: float = 0.12          # depuis le plus haut : on ferme tout et l'agent s'arrête
    symboles: list[str] = field(default_factory=list)   # vide = tout le marché
    mt5: MT5Config = field(default_factory=MT5Config)
    notify: dict = field(default_factory=dict)

    def garde(self) -> RiskConfig:
        return RiskConfig(max_daily_loss=self.perte_jour_max, max_drawdown=self.baisse_max)


def charger(chemin: str | Path | None = None) -> Reglages:
    p = Path(chemin) if chemin else ROOT / "config" / "agent.toml"
    if not chemin and not p.exists():
        p = ROOT / "config" / "agent.example.toml"
    d = tomllib.loads(p.read_text(encoding="utf-8"))
    r = Reglages(**{**d, "mt5": MT5Config(**d.get("mt5", {}))})
    if r.mode not in ("simulation", "mt5"):
        raise ValueError("mode doit valoir « simulation » ou « mt5 »")
    if not 0 < r.risque_max <= 0.03 or not r.risque_max <= r.risque_total_max <= 0.10:
        raise ValueError("risque_max va jusqu'à 3 % et risque_total_max jusqu'à 10 %")
    if not 0 < r.perte_jour_max <= 0.10 or not 0 < r.baisse_max <= 0.30:
        raise ValueError("perte_jour_max va jusqu'à 10 % et baisse_max jusqu'à 30 %")
    if r.minutes < 5 or r.positions_max < 1:
        raise ValueError("minutes doit être ≥ 5 et positions_max ≥ 1")
    return r
