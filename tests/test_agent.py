"""Teste l'agent IA : les freins, le compte simulé, un faux MetaTrader et la lecture des réponses."""
import json
import sys
import time
from types import SimpleNamespace as N

import numpy as np
import pandas as pd
import pytest

from goldbot.agent.agent import Agent
from goldbot.agent.bras import MetaTrader, Simulation
from goldbot.agent.cerveau import COMMANDES, Cerveau, extraire
from goldbot.agent.controle import sante, verifier_stop
from goldbot.agent.epreuve import rejouer
from goldbot.agent.plan import lire, strategie
from goldbot.agent.reglages import Reglages, charger
from goldbot.config import MT5Config

BASE = {"EURUSD": 1.10, "GBPUSD": 1.30, "USDJPY": 150.0, "EURJPY": 165.0, "AUDUSD": 0.65, "BTCUSD": 50000.0,
        "XAUUSD": 3500.0, "US500": 6000.0, "ETHUSD": 3000.0, "SOLUSD": 150.0}


class Marche:
    """Un faux Yahoo : c'est le test qui choisit les prix."""
    def __init__(self): self.prix, self.fines, self.jour = dict(BASE), {}, {}
    def __call__(self, s, intervalle, periode):
        now = pd.Timestamp.now(tz="UTC")
        if intervalle == "5m":
            df = pd.DataFrame(self.fines.get(s, []), columns=["open", "high", "low", "close"], dtype=float)
            df.index = [now + pd.Timedelta(minutes=5 * i) for i in range(len(df))]
            return df, self.prix[s], now
        if intervalle == "1d":
            return jours(BASE[s] * np.array(self.jour.get(s, PLAT))), self.prix[s], now
        idx = pd.date_range(end=now.floor("h"), periods=1500, freq="1h")
        c = BASE[s] * (1 + 0.004 * np.sin(np.arange(1500) / 20))
        df = pd.DataFrame({"open": c, "high": c * 1.001, "low": c * .999, "close": c, "volume": 0.0}, index=idx)
        return df, self.prix[s], now


N_JOURS = 260
PLAT = 1 + .01 * np.sin((np.arange(N_JOURS) - N_JOURS + 1) / 5 + np.pi)   # ferme au milieu, en baisse
HAUSSE = np.linspace(.8, 1, N_JOURS)                       # ferme tout en haut : entrée des Tortues
REPLI = np.append(np.linspace(.8, 1.05, N_JOURS - 3), [1.03, 1.01, 1.0])   # grosse baisse au-dessus de la moyenne 200 : entrée RSI-2


def jours(c):
    idx = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("D") - pd.Timedelta("1D"), periods=len(c), freq="1D")
    return pd.DataFrame({"open": c, "high": c * 1.005, "low": c * .995, "close": c, "volume": 0.0}, index=idx)


class IA:
    nom = "fausse"
    def __init__(self, *actions): self.actions, self.vu, self.appels = list(actions), "", 0
    def decider(self, t): self.vu = t; self.appels += 1; return {"analyse": "<b>x</b>", "actions": self.actions}


def achat(s, r=1.0):
    return {"type": "ouvrir", "symbole": s, "risque_pct": r, "raison": "test"}


@pytest.fixture
def monde(tmp_path):
    def creer(*actions, signaux=("XAUUSD",), **k):
        m = Marche()
        m.jour = {s: REPLI if s == "US500" else HAUSSE for s in signaux}
        b = Simulation(tmp_path, 1000.0, list(BASE), m, lots=0)
        a = Agent(Reglages(**k), b, IA(*actions), tmp_path)
        b.actualiser()
        return a, b, m
    return creer


def test_plan_lit_les_deux_strategies(monde):
    a, b, m = monde(signaux=("XAUUSD", "US500"))
    b.actualiser(historique=True)
    p = lire(b.jours(), [])
    assert {s: e["strategie"] for s, e in p["entrees"].items()} == {"XAUUSD": "Tortues", "US500": "RSI-2"}
    assert p["entrees"]["XAUUSD"]["stop"] == pytest.approx(BASE["XAUUSD"] * HAUSSE[-20] * .995)
    assert set(p["suivi"]) == {"XAUUSD", "US500", "BTCUSD", "ETHUSD", "SOLUSD"} and p["suivi"]["XAUUSD"]["pret"] == 1


@pytest.mark.parametrize("s,nom", [("GOLD", "Tortues"), ("XAUUSDm", "Tortues"), ("BTCUSD.r", "Tortues"), ("USTEC", "RSI-2"), ("US500.cash", "RSI-2"), ("US30.cash", "RSI-2"),
                                   ("EURUSD", ""), ("XAUEUR", ""), ("WTI", ""), ("TESLA", "")])
def test_noms_des_courtiers(s, nom):
    assert strategie(s) == nom


def test_risque_plafonne_et_stop(monde):
    a, b, m = monde(achat("XAUUSD", r=50))
    a.cycle()
    p, = b.positions()
    assert p.risque == pytest.approx(10, rel=.03) and p.objectif == 0            # 1 % de 1000 $, même si l'IA en demande 50 %
    m.fines["XAUUSD"] = [(p.stop * 1.01, p.stop * 1.5, p.stop * .99, p.stop)]     # sans objectif, une forte hausse ne ferme rien
    b.actualiser()
    assert b.clos()[0]["raison"] == "stop" and b.capital() == pytest.approx(990, abs=.5)
    assert "déjà fermé aujourd'hui" in a.cycle()


def test_trou_de_prix_execute_au_pire_prix(monde):
    a, b, m = monde(achat("XAUUSD")); a.cycle(); bas = b.positions()[0].stop * .9
    m.fines["XAUUSD"] = [(bas, bas, bas, bas)]
    b.actualiser()
    assert b.clos()[0]["sortie"] < bas and b.clos()[0]["gain"] < -40


@pytest.mark.parametrize("change,motif", [({"symbole": "EURUSD"}, "plan"), ({"symbole": "BTCUSD"}, "plan"), ({"symbole": "FAUX"}, "plan"), ({"symbole": None}, "plan"),
                                          ({"risque_pct": -1}, "nul"), ({"risque_pct": float("nan")}, "invalide"), ({"risque_pct": None}, "invalide"), ({"type": "fermer"}, "hors du plan")])
def test_l_ia_ne_sort_pas_du_plan(monde, change, motif):
    a, b, _ = monde({**achat("XAUUSD"), **change})
    assert "refusé" in (t := a.cycle()) and motif in t and not b.positions()


def test_limites_de_portefeuille(monde):
    s = ("XAUUSD", "BTCUSD", "ETHUSD", "SOLUSD", "US500")
    a, b, _ = monde(achat("XAUUSD"), achat("XAUUSD"), *(achat(x) for x in s[1:]), signaux=s)
    t = a.cycle()
    assert "déjà une position sur cet actif" in t and "parient sur CRYPTO" in t and "risque total" in t
    assert {p.symbole for p in b.positions()} == {"XAUUSD", "BTCUSD", "ETHUSD"} and sum(p.risque for p in b.positions()) <= 30.5


def test_sorties_et_stops_sans_l_ia(monde):
    a, b, m = monde(achat("XAUUSD"), achat("US500"), signaux=("XAUUSD", "US500")); a.cycle()
    assert len(b.positions()) == 2
    m.jour = {"XAUUSD": np.append(HAUSSE[25:], np.linspace(1.001, 1.02, 25)), "US500": np.append(REPLI[1:], 1.06)}
    m.prix["XAUUSD"] *= 1.02
    avant = b.positions()[0].stop
    class Panne(IA):
        def decider(self, t): raise RuntimeError("IA en panne")
    a.cerveau = Panne()
    with pytest.raises(RuntimeError):
        a.cycle()
    p, = b.positions()
    assert p.symbole == "XAUUSD" and p.stop > avant and b.clos()[0]["symbole"] == "US500" and "RSI-2" in b.clos()[0]["raison"]


def test_ia_reveillee_seulement_si_utile(monde):
    a, b, _ = monde(signaux=()); a.cycle()
    assert a.cerveau.appels == 1 and "aucun signal" in a.cycle(demande=False) and a.cerveau.appels == 1
    a.cycle(); assert a.cerveau.appels == 2


def test_stop_seulement_vers_le_prix(monde):
    a, b, _ = monde(achat("XAUUSD")); a.cycle(); p, = b.positions()
    for stop in (p.stop * .9, BASE["XAUUSD"] * 1.1, None):
        with pytest.raises(ValueError):
            verifier_stop({"id": p.id, "stop": stop}, b)


def test_perte_du_jour_et_arret_urgence(monde):
    a, b, m = monde(achat("XAUUSD")); a.cycle()
    b.etat["solde"] = 960
    assert "perte maximale du jour" in a.cycle() and not b.positions()
    b.etat["solde"] = 870; ia = a.cerveau = IA(achat("XAUUSD"))
    assert a.cycle() == "arrêté" and ia.vu == ""                 # on ne demande même plus à l'IA
    b.etat["solde"] = 5000
    assert a.cycle() == "arrêté"


def test_sante_de_la_strategie():
    assert sante([{"gain": 1}] * 10) is None
    assert sante([{"gain": 30}, {"gain": -10}] * 15) == pytest.approx(3 / 2.5) and sante([{"gain": 10}, {"gain": -10}] * 15) < 1


def test_epreuve_ne_voit_pas_l_avenir():
    j = {"XAUUSD": jours(100 * np.append(HAUSSE, np.linspace(1, 1.3, 60)))}
    a = rejouer(j); coupe = j["XAUUSD"].index[-20]
    b = rejouer({"XAUUSD": j["XAUUSD"][:-20]})
    assert a["courbe"][a["courbe"].index < coupe.normalize()].equals(b["courbe"]) and a["final"] > 1000
    j["XAUUSD"].iloc[-1, :4] = 50.                               # tout s'effondre : on sort au prix d'ouverture, pas au stop
    x = rejouer(j); assert x["liste"][0]["R"] < 0 and x["trades"] == 1


def test_reprise_apres_redemarrage_et_tableau(monde, tmp_path):
    a, b, m = monde(achat("XAUUSD")); a.cycle()
    assert Simulation(tmp_path, 1, list(BASE), m).etat["positions"][0]["symbole"] == "XAUUSD"
    page = (tmp_path / "tableau.html").read_text()
    assert "&lt;b&gt;x" in page and "<b>x" not in page
    assert "XAUUSD : achat, stratégie Tortues" in a.cerveau.vu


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
    """Les fonctions de MT5 que l'agent utilise."""
    TIMEFRAME_M15 = TIMEFRAME_M30 = TIMEFRAME_H1 = TIMEFRAME_H4 = 1
    TIMEFRAME_D1 = 1440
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
        m = Marche(); m.jour = {"XAUUSD": HAUSSE}
        df = m(s if s in BASE else "USDJPY", "1d" if tf == 1440 else "60m", "")[0]
        df = pd.concat([df, df.iloc[-1:]])                      # MT5 donne aussi la bougie pas finie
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
    mt.pos.append(N(ticket=1, magic=0, type=0, volume=1, price_open=1.3, sl=0, tp=0, time=0, profit=0, symbol="GBPUSD"))  # un trade fait à la main
    b = MetaTrader(MT5Config(symbol="EURUSD"), mt5_module=mt)
    a = Agent(Reglages(mode="mt5"), b, IA(achat("XAUUSD")), tmp_path)
    b.connecter()
    assert set(b.symboles()) == set(BASE) - {"EURJPY"} | {"GBPJPY.r"}   # on a ajouté les paires cachées et enlevé le marché fermé
    assert "capital trop petit" in a.cycle() and not mt.ordres   # le lot minimum dépasserait 1 % de risque
    mt.capital = 5e7
    a.cycle()
    p, = b.positions()
    assert p.symbole == "XAUUSD" and 0 < p.risque <= 5e5 and mt.ordres[0]["sl"] > 0 and mt.ordres[0]["tp"] == 0
    a._tout_fermer("test")
    assert [p.ticket for p in mt.pos] == [1]


def test_petit_compte_et_lot_minimum(tmp_path):
    m = Marche(); m.jour = {"XAUUSD": HAUSSE}
    b = Simulation(tmp_path, 1000.0, list(BASE), m, lots=1)
    a = Agent(Reglages(), b, IA(achat("XAUUSD")), tmp_path); b.actualiser()
    assert "capital trop petit" in a.cycle() and not b.positions()      # une once d'or risquerait plus de 1 %
    d = a.plan["suivi"]["XAUUSD"]["distance"]; mini = b.capital_min("XAUUSD", d, .01)
    assert Simulation(tmp_path, 1, list(BASE), m, lots=.01).capital_min("XAUUSD", d, .01) == pytest.approx(mini / 100)
    assert mini > 1000
    b.etat["solde"] = mini * 1.2; a.garde.reset(); a.cycle()
    p, = b.positions()
    assert p.volume == 1 and p.risque <= mini * 1.2 * .01


def test_epreuve_avec_lots():
    j = {"XAUUSD": jours(3500 * np.append(HAUSSE, np.linspace(1, 1.3, 60)))}
    assert rejouer(j, lots=1)["trades"] == 0 and rejouer(j, lots=1)["sautes"] > 0
    assert rejouer(j, lots=1, capital=1e6)["final"] == pytest.approx(rejouer(j, capital=1e6)["final"], rel=.001)
