"""Les bras et les jambes de l'agent : soit un compte simulé avec les vrais prix, soit MetaTrader 5."""

from __future__ import annotations

import json
import math
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from ..broker.base import OrderResult
from .marche import LOT_MIN, YAHOO, ecart, en_parallele, yahoo
from .plan import strategie

LEVIER_MAX = 20   # en simulation, tout ce qu'on engage divisé par le capital


@dataclass
class Trade:
    id: int
    symbole: str
    sens: int            # +1 achat, -1 vente
    volume: float
    entree: float
    stop: float
    objectif: float
    ouvert: str          # heure UTC ISO
    profit: float = 0.0
    risque: float = 0.0  # ce qu'on perd si le stop est touché (0 si le stop protège déjà l'entrée)


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


class Simulation:
    """Un compte fictif en dollars. Aucun ordre ne part nulle part."""
    parallele = True
    monnaie = "USD"
    rythme = 90          # en secondes, entre deux relevés de prix

    def __init__(self, dossier: Path, capital: float, symboles: list[str] | None = None, source=yahoo, lots: float = 1.0):
        self.lots = {s: v * lots for s, v in LOT_MIN.items() if lots}   # le plus petit lot : 1 pour un compte standard, 0,01 pour un compte cent, 0 sans limite
        self.chemin = dossier / "compte.json"
        self.source = source
        self.choix = [s for s in (symboles or YAHOO) if s in YAHOO]
        self.etat = json.loads(self.chemin.read_text()) if self.chemin.exists() else {
            "solde": capital, "depart": capital, "suivant": 1, "positions": [], "clos": []}
        self.donnees: dict = {}
        self.quotidien: dict = {}

    def recommencer(self, capital: float) -> None:
        """Repart avec un nouveau compte fictif. L'ancien est gardé à côté avec la date."""
        if self.chemin.exists():
            self.chemin.rename(self.chemin.with_name(f"compte_{maintenant():%Y%m%d_%H%M%S}.json"))
        self.etat = {"solde": capital, "depart": capital, "suivant": 1, "positions": [], "clos": []}
        self._sauver()

    def connecter(self) -> None: ...

    def deconnecter(self) -> None: ...

    def actualiser(self, historique: bool = False) -> None:
        """Le prix du moment. L'historique est plus lourd, du coup on le reprend seulement pour une analyse."""
        if historique or not self.donnees:
            self.donnees = en_parallele(lambda s: self.source(s, "60m", "3mo"), self.choix)
            self.quotidien = en_parallele(lambda s: self.source(s, "1d", "2y")[0], [s for s in self.choix if strategie(s)])
        else:
            prix = en_parallele(lambda s: self.source(s, "5m", "1d")[1:], list(self.donnees))
            if not prix:
                raise ConnectionError("Prix indisponibles : vérifie la connexion internet")
            self.donnees.update({s: (self.donnees[s][0], *p) for s, p in prix.items()})
        if len(self.donnees) < len(self.choix) / 2:
            raise ConnectionError("Prix indisponibles : vérifie la connexion internet")
        self._stops()

    def _stops(self) -> None:
        """Rejoue les bougies de 5 minutes depuis le dernier passage. Si le stop et l'objectif sont dans la même bougie, on compte le stop."""
        ouvertes = self.positions()
        if not ouvertes:
            return
        fines = en_parallele(lambda s: self.source(s, "5m", "1mo")[0], {p.symbole for p in ouvertes})
        for p in ouvertes:
            df = fines.get(p.symbole)
            if df is None:
                continue
            demi = ecart(p.symbole) / 2
            for _, b in df[df.index >= pd.Timestamp(p.ouvert)].iterrows():
                # un achat se ferme au bid et une vente au ask, comme chez un vrai courtier
                o, h, l = (float(b[k]) * (1 - p.sens * demi) for k in ("open", "high", "low"))
                if (l <= p.stop) if p.sens > 0 else (h >= p.stop):
                    self._clore(p, min(o, p.stop) if p.sens > 0 else max(o, p.stop), "stop")
                    break
                if p.objectif and ((h >= p.objectif) if p.sens > 0 else (l <= p.objectif)):
                    self._clore(p, p.objectif, "objectif")
                    break
            else:
                if len(df):   # déjà vérifié : si on déplace un stop, il ne compte pas pour le passé
                    for x in self.etat["positions"]:
                        if x["id"] == p.id:
                            x["ouvert"] = max(x["ouvert"], (df.index[-1] + pd.Timedelta("5min")).isoformat())
        self._sauver()

    def courtier(self) -> dict:
        return {"nom": "Compte fictif", "type": "simulation", "serveur": "Prix réels, argent fictif", "numero": ""}

    def symboles(self) -> list[str]:
        limite = pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=1)
        return [s for s, d in self.donnees.items() if d[2] >= limite]   # si le prix est récent, le marché est ouvert

    def bougies(self, s: str) -> pd.DataFrame:
        return self.donnees[s][0]

    def jours(self) -> dict[str, pd.DataFrame]:
        """Les bougies du jour déjà fermées, pour les actifs du plan."""
        return self.quotidien

    def prix(self, s: str) -> tuple[float, float]:
        p, d = self.donnees[s][1], ecart(s) / 2
        return p * (1 - d), p * (1 + d)

    def _en_dollars(self, s: str) -> float:
        """Combien vaut en dollars une unité de la monnaie de l'actif."""
        m = s[-3:]
        if s not in YAHOO or not YAHOO[s].endswith("=X") or m == "USD":
            return 1.0
        if "USD" + m in self.donnees:
            return 1 / self.donnees["USD" + m][1]
        return self.donnees[m + "USD"][1]

    def positions(self) -> list[Trade]:
        out = []
        for d in self.etat["positions"]:
            p = Trade(**d)
            if p.symbole in self.donnees:
                bid, ask = self.prix(p.symbole)
                v = p.volume * self._en_dollars(p.symbole)
                p.profit = ((bid if p.sens > 0 else ask) - p.entree) * p.sens * v
                p.risque = max(0.0, (p.entree - p.stop) * p.sens * v)
            out.append(p)
        return out

    def capital(self) -> float:
        return self.etat["solde"] + sum(p.profit for p in self.positions())

    def volume(self, s: str, sens: int, distance: float, montant: float) -> float:
        taux = self._en_dollars(s)
        prix = self.prix(s)[1]
        engage = sum(p.volume * p.entree * self._en_dollars(p.symbole) for p in self.positions())
        libre = max(0.0, self.capital() * LEVIER_MAX - engage)
        v = min(montant / (distance * taux), libre / (prix * taux))
        lot = self.lots.get(s)
        return math.floor(v / lot + 1e-9) * lot if lot else v

    def capital_min(self, s: str, distance: float, risque: float) -> float:
        """Le capital qu'il faut pour que le plus petit lot respecte le risque."""
        return self.perte(s, distance, self.lots.get(s, 0)) / risque

    def perte(self, s: str, distance: float, volume: float) -> float:
        return distance * volume * self._en_dollars(s)

    def ouvrir(self, s: str, sens: int, volume: float, stop: float, objectif: float, raison: str = "") -> OrderResult:
        bid, ask = self.prix(s)
        t = Trade(self.etat["suivant"], s, sens, volume, ask if sens > 0 else bid, stop, objectif, maintenant().isoformat())
        self.etat["suivant"] += 1
        self.etat["positions"].append({k: v for k, v in asdict(t).items() if k not in ("profit", "risque")})
        self._sauver()
        return OrderResult(True, t.id, t.entree, "ok")

    def fermer(self, id_: int, raison: str = "") -> OrderResult:
        p = next((p for p in self.positions() if p.id == id_), None)
        if p is None or p.symbole not in self.donnees:
            return OrderResult(False, message="position ou prix introuvable")
        bid, ask = self.prix(p.symbole)
        self._clore(p, bid if p.sens > 0 else ask, raison or "décision")
        self._sauver()
        return OrderResult(True, p.id, bid if p.sens > 0 else ask, "ok")

    def deplacer_stop(self, id_: int, stop: float) -> OrderResult:
        for d in self.etat["positions"]:
            if d["id"] == id_:
                d["stop"] = stop
                self._sauver()
                return OrderResult(True, id_, stop, "ok")
        return OrderResult(False, message="position introuvable")

    def _clore(self, p: Trade, prix: float, raison: str) -> None:
        gain = (prix - p.entree) * p.sens * p.volume * self._en_dollars(p.symbole)
        self.etat["solde"] += gain
        self.etat["positions"] = [d for d in self.etat["positions"] if d["id"] != p.id]
        self.etat["clos"].append({"symbole": p.symbole, "sens": p.sens, "entree": p.entree, "sortie": prix,
                                  "gain": round(gain, 2), "raison": raison, "date": maintenant().isoformat(timespec="minutes")})

    def clos(self) -> list[dict]:
        return self.etat["clos"]

    def _sauver(self) -> None:
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.chemin.with_suffix(".tmp")   # on écrit à côté puis on remplace, comme ça le fichier n'est jamais à moitié écrit
        tmp.write_text(json.dumps(self.etat, indent=1))
        tmp.replace(self.chemin)


class MetaTrader:
    """Le compte MetaTrader 5 (Windows, terminal ouvert). On touche seulement aux trades de l'agent."""
    rythme = 5
    parallele = False   # MT5 ne supporte pas deux appels en même temps

    def __init__(self, cfg, symboles: list[str] | None = None, reel: bool = False, mt5_module=None):
        from ..broker.mt5 import MT5Broker
        self.cfg, self.choix, self.reel = cfg, symboles or [], reel
        if mt5_module is None and cfg.pont:
            from .pont_mt5 import Pont
            mt5_module = Pont(cfg.pont, cfg.pont_cle)
        try:
            self.premier = MT5Broker(cfg, mt5_module)
        except ModuleNotFoundError:
            raise ConnectionError("MetaTrader 5 n'est pas joignable depuis ce PC. Lance le bot sous Windows, "
                                  "ou installe le pont Linux (docs/AGENT_IA.md).") from None
        self.mt5 = self.premier.mt5
        self.brokers: dict = {}

    def connecter(self) -> None:
        from ..broker.mt5 import MT5Broker
        # aucun actif n'est obligatoire, alors que l'ancien bot ne marchait pas sans l'or
        self.premier._detect_symbol = lambda: next(iter(self._noms()), "EURUSD")
        self.premier.connect()
        c = self.mt5.account_info()
        if c.trade_mode != self.mt5.ACCOUNT_TRADE_MODE_DEMO and not self.reel:
            self.mt5.shutdown()
            raise PermissionError("Ce compte MT5 n'est pas un compte démo. L'agent refuse d'y trader "
                                  "tant que compte_reel = true n'est pas écrit dans config/agent.toml.")
        self.monnaie = str(c.currency)
        self.compte = {"nom": str(getattr(c, "company", "") or "MetaTrader 5"), "serveur": str(getattr(c, "server", "")),
                       "type": "démo" if c.trade_mode == self.mt5.ACCOUNT_TRADE_MODE_DEMO else "réel",
                       "numero": "…" + str(getattr(c, "login", ""))[-3:]}
        noms = self.choix or self._noms()
        self.brokers = {}
        for n in noms:
            if self.mt5.symbol_select(n, True):
                self.brokers[n] = MT5Broker(replace(self.cfg, symbol=n), self.mt5)
        self.actualiser()

    def _noms(self) -> list[str]:
        """Tout le marché : ce qui est affiché dans MT5, plus chaque paire, métal, indice ou crypto
        que le courtier propose sous un nom proche (EURUSD, EURUSDm, EURUSD.r...).
        """
        tous = [(s.name, s.visible) for s in self.mt5.symbols_get() or ()]
        noms = [n for n, visible in tous if visible]
        for base in YAHOO:
            if not any(n.upper().startswith(base) for n in noms):
                proches = [n for n, _ in tous if n.upper().startswith(base)]
                noms += [min(proches, key=len)] if proches else []
        return noms

    def deconnecter(self) -> None:
        self.mt5.shutdown()

    def courtier(self) -> dict:
        return self.compte

    def actualiser(self, historique: bool = False) -> None:
        self.ticks = {n: t for n in self.brokers if (t := self.mt5.symbol_info_tick(n)) and t.time and t.bid > 0}
        if not self.ticks:
            raise ConnectionError("MT5 ne donne aucun prix")
        # pour connaître l'heure du serveur, on regarde le prix le plus récent de tout le marché
        self.recent = max(t.time for t in self.ticks.values())
        decalage = round((self.recent - time.time()) / 3600)
        for b in self.brokers.values():
            b.offset_h = decalage if abs(decalage) < 14 else 0

    def symboles(self) -> list[str]:
        plein = self.mt5.SYMBOL_TRADE_MODE_FULL
        return [n for n, t in self.ticks.items() if self.recent - t.time < 3600 and self.mt5.symbol_info(n).trade_mode == plein]

    def bougies(self, s: str) -> pd.DataFrame:
        return self.brokers[s].bars("H1", 1500)

    def jours(self) -> dict[str, pd.DataFrame]:
        return {s: self.brokers[s].bars("D1", 400) for s in self.symboles() if strategie(s)}

    def prix(self, s: str) -> tuple[float, float]:
        return self.brokers[s].bid_ask()

    def positions(self) -> list[Trade]:
        out = []
        for n, b in self.brokers.items():
            for p in b.positions():
                r = self.perte(n, max(0.0, (p.price_open - p.sl) * p.direction), p.volume) if p.sl else float("inf")
                out.append(Trade(p.ticket, n, p.direction, p.volume, p.price_open, p.sl, p.tp,
                                 (p.time_open - timedelta(hours=b.offset_h)).isoformat(), p.profit, r))
        return out

    def capital(self) -> float:
        return self.premier.equity()

    def volume(self, s: str, sens: int, distance: float, montant: float) -> float:
        b = self.brokers[s]
        spec = b.spec()
        prix = b.bid_ask()[0 if sens < 0 else 1]
        n = math.floor(montant / spec.loss_per_lot(distance) / spec.volume_step + 1e-9)
        libre = b.free_margin() * 0.5
        # on arrondit toujours en dessous. Si on passe sous le lot minimum, on ne prend pas le trade
        while n * spec.volume_step >= spec.volume_min - 1e-9:
            v = min(round(n * spec.volume_step, 8), spec.volume_max)
            if b.margin_required(sens, v, prix) <= libre:
                return v
            n = int(n * 0.8)
        return 0.0

    def perte(self, s: str, distance: float, volume: float) -> float:
        return self.brokers[s].spec().loss_per_lot(distance) * volume

    def capital_min(self, s: str, distance: float, risque: float) -> float:
        return self.perte(s, distance, self.brokers[s].spec().volume_min) / risque

    def ouvrir(self, s: str, sens: int, volume: float, stop: float, objectif: float, raison: str = "") -> OrderResult:
        d = self.brokers[s].spec().digits
        return self.brokers[s].open(sens, volume, round(stop, d), round(objectif, d) if objectif else None, "agent IA")

    def _de(self, id_: int):
        s = next((p.symbole for p in self.positions() if p.id == id_), None)
        return self.brokers.get(s), next((p for p in self.positions() if p.id == id_), None)

    def fermer(self, id_: int, raison: str = "") -> OrderResult:
        b, p = self._de(id_)
        return b.close(id_, "agent IA") if p else OrderResult(False, message="position introuvable")

    def deplacer_stop(self, id_: int, stop: float) -> OrderResult:
        b, p = self._de(id_)
        return b.modify_sl(id_, stop, p.objectif or None) if p else OrderResult(False, message="position introuvable")

    def clos(self) -> list[dict]:
        """Les trades fermés par l'agent depuis 60 jours, c'est le serveur qui garde l'historique."""
        fin = maintenant() + timedelta(days=1)
        deals = self.mt5.history_deals_get(fin - timedelta(days=61), fin) or ()
        miens = {d.position_id for d in deals if d.magic == self.cfg.magic}
        return [{"symbole": d.symbol, "sens": -1 if d.type == self.mt5.DEAL_TYPE_BUY else 1, "sortie": d.price,
                 "gain": round(d.profit + d.swap + d.commission, 2), "raison": d.comment,
                 "date": datetime.fromtimestamp(d.time, timezone.utc).isoformat(timespec="minutes")}
                for d in deals if d.position_id in miens and d.entry == self.mt5.DEAL_ENTRY_OUT]
