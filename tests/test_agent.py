"""Agent IA : freins, compte simulé, MetaTrader simulé, lecture des réponses d'IA."""
import json
import sys
import time
from types import SimpleNamespace as N

import numpy as np
import pandas as pd
import pytest

from goldbot.agent.agent import Agent, rediger
from goldbot.agent.bras import MetaTrader, Simulation
from goldbot.agent.cerveau import COMMANDES, Cerveau, extraire
from goldbot.agent.controle import verifier_ouverture, verifier_stop
from goldbot.agent.marche import balayer
from goldbot.agent.reglages import Reglages, charger
from goldbot.config import MT5Config

BASE = {"EURUSD": 1.10, "GBPUSD": 1.30, "USDJPY": 150.0, "EURJPY": 165.0, "AUDUSD": 0.65, "BTCUSD": 50000.0}


class Marche:
    """Faux Yahoo : prix réglables, bougies de 5 minutes fournies par le test."""
    def __init__(self): self.prix, self.fines = dict(BASE), {}
    def __call__(self, s, intervalle, periode):
        now = pd.Timestamp.now(tz="UTC")
        if intervalle == "5m":
            df = pd.DataFrame(self.fines.get(s, []), columns=["open", "high", "low", "close"], dtype=float)
            df.index = [now + pd.Timedelta(minutes=5 * i) for i in range(len(df))]
            return df, self.prix[s], now
        idx = pd.date_range(end=now.floor("h"), periods=1500, freq="1h")
        c = BASE[s] * (1 + 0.004 * np.sin(np.arange(1500) / 20))
        df = pd.DataFrame({"open": c, "high": c * 1.001, "low": c * .999, "close": c, "volume": 0.0}, index=idx)
        return df, self.prix[s], now


class IA:
    nom = "fausse"
    def __init__(self, *actions): self.actions, self.vu = list(actions), ""
    def decider(self, t): self.vu = t; return {"analyse": "<b>x</b>", "actions": self.actions}


def achat(s, d=0.01, r=1.0, ratio=2, sens=1):
    p = BASE[s]
    return {"type": "ouvrir", "symbole": s, "sens": "achat" if sens > 0 else "vente", "stop": p * (1 - sens * d),
            "objectif": p * (1 + sens * d * ratio), "risque_pct": r, "raison": "test"}


@pytest.fixture
def monde(tmp_path):
    def creer(*actions, **k):
        m = Marche()
        r = Reglages(**k)
        b = Simulation(tmp_path, 1000.0, list(BASE), m)
        a = Agent(r, b, IA(*actions), tmp_path)
        b.actualiser()
        return a, b, m
    return creer


def test_risque_plafonne_meme_en_yens(monde):
    a, b, m = monde(achat("USDJPY", r=50))
    a.cycle()
    p, = b.positions()
    assert p.risque == pytest.approx(10, rel=.03)             # 1 % de 1000 $ malgré les 50 % demandés
    m.fines["USDJPY"] = [(149, 149, 148, 148.2)]
    b.actualiser()
    assert not b.positions() and b.capital() == pytest.approx(990, abs=.5)


def test_objectif_vente_et_ordre_stop_avant_objectif(monde):
    a, b, m = monde(achat("EURUSD", sens=-1))
    a.cycle()
    m.fines["EURUSD"] = [(1.10, 1.2, 1.0, 1.1)]               # touche les deux : on compte la perte
    b.actualiser()
    assert b.clos()[0]["raison"] == "stop" and b.clos()[0]["gain"] < 0
    a.cerveau = IA(achat("GBPUSD", sens=-1)); m.fines = {}
    a.cycle(); m.fines["GBPUSD"] = [(1.29, 1.291, 1.27, 1.27)]; b.actualiser()
    assert b.clos()[1]["raison"] == "objectif" and b.clos()[1]["gain"] == pytest.approx(19.5, rel=.05)


def test_trou_de_prix_execute_au_pire_prix(monde):
    a, b, m = monde(achat("EURUSD")); a.cycle()
    m.fines["EURUSD"] = [(1.05, 1.05, 1.04, 1.05)]
    b.actualiser()
    assert b.clos()[0]["sortie"] < 1.051 and b.clos()[0]["gain"] < -40


@pytest.mark.parametrize("change,motif", [
    ({"stop": 1.2}, "mauvais côté"), ({"stop": None}, "invalide"), ({"stop": float("nan")}, "invalide"), ({"stop": 1.0999}, "ATR"),
    ({"stop": 0.9, "objectif": 2}, "ATR"), ({"objectif": 1.105}, "minimum 1,5"), ({"risque_pct": -1}, "nul"),
    ({"symbole": "FAUX"}, "inconnu"), ({"sens": "x"}, "sens")])
def test_ouvertures_refusees(monde, change, motif):
    a, b, _ = monde({**achat("EURUSD"), **change})
    assert "refusé" in (t := a.cycle()) and motif in t and not b.positions()


def test_limites_de_portefeuille(monde):
    a, b, _ = monde(achat("EURUSD"), achat("EURUSD"), achat("GBPUSD"), achat("AUDUSD"), achat("BTCUSD", d=.01), achat("USDJPY"))
    t = a.cycle()
    assert "déjà une position sur cet actif" in t and "parient sur USD" in t   # AUDUSD : 3e pari contre le dollar
    assert "risque total" in t
    assert {p.symbole for p in b.positions()} == {"EURUSD", "GBPUSD", "BTCUSD"}
    assert sum(p.risque for p in b.positions()) <= 30.5


def test_vendredi_soir(monde):
    a, b, _ = monde()
    f = balayer(b)
    with pytest.raises(ValueError, match="vendredi"):
        verifier_ouverture(achat("EURUSD"), b, f, a.r, True)
    assert verifier_ouverture(achat("BTCUSD"), b, f, a.r, True)[0] == "BTCUSD"


def test_stop_seulement_vers_le_prix(monde):
    a, b, _ = monde(achat("EURUSD")); a.cycle(); i = b.positions()[0].id
    for stop in (1.05, 1.2, None):
        with pytest.raises(ValueError):
            verifier_stop({"id": i, "stop": stop}, b)
    a.cerveau = IA({"type": "deplacer_stop", "id": i, "stop": 1.095, "raison": ""}); a.cycle()
    assert b.positions()[0].stop == 1.095


def test_perte_du_jour_et_arret_urgence(monde):
    a, b, m = monde(achat("EURUSD")); a.cycle()
    b.etat["solde"] = 960
    assert "perte maximale du jour" in a.cycle() and not b.positions()
    b.etat["solde"] = 870; ia = a.cerveau = IA(achat("EURUSD"))
    assert a.cycle() == "arrêté" and ia.vu == ""                 # l'IA n'est même plus consultée
    b.etat["solde"] = 5000
    assert a.cycle() == "arrêté"


def test_reprise_apres_redemarrage_et_tableau(monde, tmp_path):
    a, b, m = monde(achat("EURUSD")); a.cycle()
    assert Simulation(tmp_path, 1, list(BASE), m).etat["positions"][0]["symbole"] == "EURUSD"
    page = (tmp_path / "tableau.html").read_text()
    assert "&lt;b&gt;x" in page and "<b>x" not in page
    assert "EURUSD" in rediger(a.r, b, balayer(b)) and "id 1" in rediger(a.r, b, balayer(b))


def test_ia_en_panne_ne_touche_a_rien(monde):
    a, b, _ = monde()
    a.cerveau = Cerveau(commande=[sys.executable, "-c", "print('je ne sais pas')"])
    with pytest.raises(ValueError):
        a.cycle()
    assert not b.positions()


def test_lecture_des_reponses():
    d = {"analyse": "ok", "actions": []}
    j = json.dumps(d)
    for t in (j, f"<think>{{bof}}</think>\n```json\n{j}\n```", json.dumps({"type": "result", "result": "", "structured_output": d}),
              json.dumps({"response": f"voici {j}"}), json.dumps({"result": j})):
        assert extraire(t) == d
    with pytest.raises(ValueError):
        extraire('{"actions": "non"}')


def test_cerveau_sans_cle_api(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    prog = "import os,sys,json;print(json.dumps({'analyse':sys.stdin.read()+str('ANTHROPIC_API_KEY' in os.environ)+str(os.listdir('.')),'actions':[]}))"
    assert Cerveau(commande=[sys.executable, "-c", prog]).decider("é")["analyse"] == "éFalse[]"
    for ia in COMMANDES:
        assert "{modele}" not in Cerveau(ia).commande and "m1" in Cerveau(ia, "m1").commande
    assert "-m" not in Cerveau("gemini").commande


def test_reglages(tmp_path):
    assert charger().mode in ("simulation", "mt5")
    p = tmp_path / "a.toml"
    for mauvais in ("risque_max = 0.5", 'mode = "live"', "baisse_max = 0.9", "minutes = 1"):
        p.write_text(mauvais)
        with pytest.raises(ValueError):
            charger(p)


class FauxMT5:
    """Les fonctions MT5 utilisées par l'agent."""
    TIMEFRAME_M15 = TIMEFRAME_M30 = TIMEFRAME_H1 = TIMEFRAME_H4 = TIMEFRAME_D1 = 1
    ACCOUNT_TRADE_MODE_DEMO, SYMBOL_TRADE_MODE_FULL, POSITION_TYPE_BUY, DEAL_TYPE_BUY, DEAL_ENTRY_OUT = 0, 4, 0, 0, 1
    ORDER_TYPE_BUY, ORDER_TYPE_SELL, ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN, ORDER_TIME_GTC = 0, 1, 0, 1, 2, 0
    TRADE_ACTION_DEAL, TRADE_ACTION_SLTP, TRADE_RETCODE_DONE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_PRICE_CHANGED = 1, 6, 10009, 1, 2
    def __init__(self, reel=False): self.reel, self.pos, self.ordres, self.capital = reel, [], [], 1000.0
    def initialize(self, **k): return True
    def shutdown(self): ...
    def last_error(self): return ""
    def terminal_info(self): return N(trade_allowed=True)
    def account_info(self): return N(trade_mode=2 if self.reel else 0, currency="USD", equity=self.capital, balance=self.capital, margin_free=self.capital)
    def symbols_get(self, *a): return [N(name=s, visible=s != "AUDUSD") for s in BASE] + [N(name=n, visible=False) for n in ("GBPJPY.r", "GBPJPY.raw", "TESLA")]
    def symbol_select(self, *a): return True
    def symbol_info(self, s):
        return N(name=s, trade_tick_size=1e-5, trade_tick_value=1.0, volume_min=.01, volume_step=.01, volume_max=50, digits=5,
                 trade_stops_level=0, point=1e-5, filling_mode=1, trade_mode=4) if s in BASE or s == "GBPJPY.r" else None
    def symbol_info_tick(self, s): return N(time=int(time.time()) + 3 * 3600 - (90000 if s == "EURJPY" else 0), bid=BASE.get(s, 195.0), ask=BASE.get(s, 195.0) * 1.0001)
    def copy_rates_from_pos(self, s, tf, d, n):
        df = Marche()(s if s in BASE else "USDJPY", "60m", "")[0]
        return pd.DataFrame({"time": [int(t.timestamp()) + 3 * 3600 for t in df.index], **{k: df[k].values for k in ("open", "high", "low", "close")}, "tick_volume": 1}).to_records(index=False)
    def positions_get(self, symbol): return [p for p in self.pos if p.symbol == symbol]
    def order_calc_margin(self, k, s, v, p): return v * 1000
    def history_deals_get(self, *a): return ()
    def order_send(self, q):
        self.ordres.append(q)
        if q["action"] == 6: next(p for p in self.pos if p.ticket == q["position"]).sl = q["sl"]
        elif "position" in q: self.pos = [p for p in self.pos if p.ticket != q["position"]]
        else: self.pos.append(N(ticket=7, magic=q["magic"], type=q["type"], volume=q["volume"], price_open=q["price"], sl=q["sl"], tp=q["tp"], time=int(time.time()), profit=0.0, symbol=q["symbol"]))
        return N(retcode=10009, order=7, deal=7, price=q.get("price", 0), comment="")


def test_mt5_refuse_un_compte_reel():
    with pytest.raises(PermissionError):
        MetaTrader(MT5Config(symbol="EURUSD"), mt5_module=FauxMT5(reel=True)).connecter()
    MetaTrader(MT5Config(symbol="EURUSD"), reel=True, mt5_module=FauxMT5(reel=True)).connecter()


def test_mt5_parcours_complet(tmp_path):
    mt = FauxMT5()
    mt.pos.append(N(ticket=1, magic=0, type=0, volume=1, price_open=1.3, sl=0, tp=0, time=0, profit=0, symbol="GBPUSD"))  # trade manuel
    b = MetaTrader(MT5Config(symbol="EURUSD"), mt5_module=mt)
    a = Agent(Reglages(mode="mt5"), b, IA(achat("EURUSD")), tmp_path)
    b.connecter()
    assert set(b.symboles()) == {"EURUSD", "GBPUSD", "USDJPY", "BTCUSD", "AUDUSD", "GBPJPY.r"}   # paires masquées ajoutées, marché fermé exclu
    assert "capital trop petit" in a.cycle() and not mt.ordres   # le lot minimum dépasserait 1 % de risque
    mt.capital = 5000.0
    a.cycle()
    p, = b.positions()
    assert p.volume == .01 * round(p.volume / .01) and 0 < p.risque <= 50 and mt.ordres[0]["sl"] > 0
    a.cerveau = IA({"type": "deplacer_stop", "id": 7, "stop": 1.095, "raison": ""}); a.cycle()
    assert b.positions()[0].stop == 1.095
    a.cerveau = IA({"type": "fermer", "id": 7, "raison": ""}, {"type": "fermer", "id": 1, "raison": ""})
    assert "position inconnue" in a.cycle() and [p.ticket for p in mt.pos] == [1]
