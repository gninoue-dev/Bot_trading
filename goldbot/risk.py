"""Les limites du bot en réel. Elles passent AVANT la stratégie : on protège le capital d'abord.
- la taille dépend du risque, avec les vrais chiffres de l'actif ;
- une perte maximale par jour (plus d'entrée jusqu'au lendemain) ;
- une chute maximale = ARRÊT TOTAL (on ferme tout, et il faut redémarrer à la main) ;
- pas d'entrée si le spread est trop grand, pendant les annonces ou le vendredi soir ;
- tout est gardé sur le disque (plus haut, capital du matin, arrêt d'urgence).
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import RiskConfig


@dataclass
class SymbolSpec:
    name: str
    tick_size: float        # le plus petit mouvement du prix
    tick_value: float       # ce que vaut un tick en $ pour 1 lot
    volume_min: float
    volume_step: float
    volume_max: float
    digits: int = 2
    stops_level: int = 0    # la distance minimale du stop (en points) chez le courtier
    point: float = 0.01

    def loss_per_lot(self, price_distance: float) -> float:
        return price_distance / self.tick_size * self.tick_value


def position_size(equity: float, risk_pct: float, sl_distance: float, spec: SymbolSpec,
                  max_risk_min_lot: float | None = None) -> float:
    """Calcule les lots pour perdre environ risk_pct du capital si le stop est touché.
    Petit compte : si même le lot minimum dépasse risk_pct, on l'accepte seulement si la perte
    reste ≤ max_risk_min_lot du capital (jamais plus, 1,5 × risk_pct au départ).
    """
    if max_risk_min_lot is None:
        max_risk_min_lot = 1.5 * risk_pct
    if sl_distance <= 0 or equity <= 0:
        return 0.0
    budget = equity * risk_pct
    per_lot = spec.loss_per_lot(sl_distance)
    raw = budget / per_lot
    lots = math.floor(raw / spec.volume_step + 1e-9) * spec.volume_step
    if lots < spec.volume_min:
        # petit compte : on accepte le lot minimum tant qu'il reste sous le plafond
        lots = spec.volume_min if spec.volume_min * per_lot <= equity * max_risk_min_lot + 1e-9 else 0.0
    return round(min(lots, spec.volume_max), 2)


def min_lot_risk_pct(equity: float, sl_distance: float, spec: SymbolSpec) -> float:
    """Le risque (en % du capital) d'un trade au lot minimum avec ce stop."""
    return spec.volume_min * spec.loss_per_lot(sl_distance) / equity if equity > 0 else float("inf")


def money(amount: float, currency: str = "USD") -> str:
    """Écrit un montant. Sur un compte cent (USC) on montre aussi combien ça fait en dollars."""
    if currency.upper() in ("USC", "USX", "CENT", "US CENT"):
        return f"{amount:,.0f} USC ({amount / 100:,.2f} $)".replace(",", " ")
    return f"{amount:,.2f} {currency}".replace(",", " ")


@dataclass
class RiskState:
    peak_equity: float = 0.0
    day: str = ""
    day_start_equity: float = 0.0
    halted: bool = False            # arrêt d'urgence après une trop grosse chute : on redémarre À LA MAIN
    halted_reason: str = ""
    last_bar: str = ""              # la dernière bougie vue, pour ne pas trader deux fois la même

    @classmethod
    def load(cls, path: Path) -> "RiskState":
        if path.exists():
            return cls(**json.loads(path.read_text()))
        return cls()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2))


class RiskGuard:
    def __init__(self, cfg: RiskConfig, state_path: Path):
        self.cfg = cfg
        self.path = state_path
        self.state = RiskState.load(state_path)

    def update(self, equity: float, now: datetime) -> list[str]:
        """Met à jour le capital. Rend les alertes à envoyer."""
        alerts: list[str] = []
        s = self.state
        today = now.strftime("%Y-%m-%d")
        if s.day != today:
            s.day, s.day_start_equity = today, equity
        s.peak_equity = max(s.peak_equity, equity)
        if not s.halted and s.peak_equity > 0 and equity < s.peak_equity * (1 - self.cfg.max_drawdown):
            s.halted = True
            s.halted_reason = (f"Drawdown max atteint : capital {equity:.2f} < {100 * (1 - self.cfg.max_drawdown):.0f} % "
                               f"du plus haut ({s.peak_equity:.2f}) le {now:%Y-%m-%d %H:%M} UTC")
            alerts.append("🛑 " + s.halted_reason + ". Le bot ferme tout et s'arrête. Redémarrage manuel : goldbot reset.")
        self.state.save(self.path)
        return alerts

    def daily_loss_hit(self, equity: float) -> bool:
        s = self.state
        return s.day_start_equity > 0 and equity < s.day_start_equity * (1 - self.cfg.max_daily_loss)

    def can_enter(self, equity: float, spread: float, now: datetime) -> tuple[bool, str]:
        if self.state.halted:
            return False, "bot arrêté (drawdown max) — " + self.state.halted_reason
        if self.daily_loss_hit(equity):
            return False, f"perte journalière max ({100 * self.cfg.max_daily_loss:.0f} %) atteinte"
        if spread > self.cfg.max_spread:
            return False, f"spread trop large ({spread:.2f} $ > {self.cfg.max_spread:.2f} $)"
        if now.weekday() == 4 and now.hour >= self.cfg.no_entry_friday_after_utc:
            return False, "vendredi soir : pas de nouvelle position avant le week-end"
        if self.in_news_blackout(now):
            return False, "fenêtre d'annonce économique (NFP / date listée)"
        return True, ""

    def in_news_blackout(self, now: datetime) -> bool:
        win = timedelta(minutes=self.cfg.news_blackout_minutes)
        events = [_first_friday_nfp(now)]
        for d in self.cfg.news_dates:
            try:
                events.append(datetime.strptime(d, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc))
            except ValueError:
                continue
        # une position H4 ouverte juste avant l'annonce la prendrait en plein, du coup on regarde aussi les 4 h qui viennent
        return any(e - win - timedelta(hours=4) <= now <= e + win for e in events)

    def reset(self) -> None:
        self.state.halted = False
        self.state.halted_reason = ""
        self.state.peak_equity = 0.0
        self.state.save(self.path)


def _first_friday_nfp(now: datetime) -> datetime:
    """L'emploi américain (NFP) : le 1er vendredi du mois, 12 h 30 UTC (13 h 30 en hiver US)."""
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    offset = (4 - first.weekday()) % 7
    friday = first + timedelta(days=offset)
    # l'heure d'été américaine, à peu près : de mi-mars à début novembre
    summer = 3 <= friday.month <= 10 or (friday.month == 11 and friday.day < 7)
    return friday.replace(hour=12 if summer else 13, minute=30, tzinfo=timezone.utc)
