"""Teste l'interface : les commandes, le serveur et le pont MetaTrader 5."""
import json
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest
from test_agent import BASE, HAUSSE, IA, FauxMT5, Marche, achat

from goldbot.agent.agent import Agent
from goldbot.agent.bras import MetaTrader, Simulation
from goldbot.agent.cerveau import Cerveau
from goldbot.agent.interface import Pilote, creer_serveur, forces
from goldbot.agent.pont_mt5 import Pont
from goldbot.agent.pont_mt5 import creer_serveur as creer_pont
from goldbot.agent.reglages import Reglages
from goldbot.config import MT5Config


@pytest.fixture
def pilote(tmp_path):
    m = Marche(); m.jour = {"XAUUSD": HAUSSE, "BTCUSD": HAUSSE}
    a = Agent(Reglages(), Simulation(tmp_path, 1000.0, list(BASE), m, lots=0), IA(achat("XAUUSD")), tmp_path)
    p = Pilote(a)
    p.pas(0)
    return p


def faire(p, **c):
    p.commandes.put(c)
    p.pas(0)
    p.pas(0)


def test_demarre_en_pause_puis_trade(pilote):
    assert pilote.etat["phase"] == "repos" and not pilote.etat["positions"] and len(pilote.etat["actifs"]) == 10 and set(pilote.etat["signaux"]) == {"XAUUSD", "BTCUSD"}
    faire(pilote, quoi="demarrer")
    e = pilote.etat
    assert e["actif"] and e["positions"][0]["symbole"] == "XAUUSD" and e["ordres"][0]["ok"] and e["prochaine"] > time.time()
    json.dumps(e)
    faire(pilote, quoi="fermer", id=e["positions"][0]["id"])
    e = pilote.etat
    assert not e["positions"] and e["nb_clos"] == 1 and e["pertes"] > 0 and len(e["ordres"]) == 2
    assert e["capital"] == pytest.approx(1000 - e["pertes"], abs=.02)


def test_tout_fermer_met_en_pause(pilote):
    faire(pilote, quoi="demarrer")
    faire(pilote, quoi="tout_fermer")
    assert not pilote.etat["positions"] and not pilote.etat["actif"]


class Lente:
    nom, coupee = "lente", False
    def decider(self, t):
        for _ in range(100):
            time.sleep(.1)
            if self.coupee:
                raise RuntimeError
        return {"analyse": "", "actions": [achat("BTCUSD")]}
    def arreter(self): self.coupee = True


def test_on_peut_agir_pendant_la_reflexion(pilote):
    faire(pilote, quoi="analyser")
    ident = pilote.etat["positions"][0]["id"]
    ia = pilote.agent.cerveau = Lente()
    pilote.commandes.put({"quoi": "analyser"})
    pilote._vider()
    t = threading.Thread(target=pilote.pas, args=(0,)); t.start()
    limite = time.time() + 20
    while pilote.etat["phase"] != "réflexion" and time.time() < limite:
        time.sleep(.02)
    assert pilote.etat["phase"] == "réflexion"
    debut = time.time()
    pilote.commandes.put({"quoi": "fermer", "id": ident}); pilote.commandes.put({"quoi": "pause"})
    t.join(5)
    assert not t.is_alive() and time.time() - debut < 4 and ia.coupee and not pilote.agent.bras.positions()


def test_freins_actifs_pendant_la_reflexion(pilote):
    faire(pilote, quoi="analyser")
    pilote.agent.bras.rythme = 0
    pilote.agent.bras.etat["solde"] = 800
    pilote.agent.cerveau = Lente()
    pilote._pendant()
    assert pilote.etat["arret"] and not pilote.etat["positions"]
    faire(pilote, quoi="demarrer")
    assert not pilote.etat["actif"]
    faire(pilote, quoi="reprendre")
    assert not pilote.etat["arret"]


def test_mt5_injoignable_garde_le_compte_fictif(pilote, monkeypatch):
    monkeypatch.setitem(sys.modules, "MetaTrader5", None)
    faire(pilote, quoi="compte", mode="mt5")
    assert pilote.etat["mode"] == "simulation" and not pilote.etat["avis"][-1]["ok"] and "MetaTrader 5" in pilote.etat["avis"][-1]["texte"]


def test_commandes_inconnues_sans_effet(pilote):
    for c in ({}, {"quoi": "ia", "nom": "rm -rf"}, {"quoi": "compte", "mode": "reel"}, {"quoi": "fermer", "id": "x"}):
        faire(pilote, **c)
    assert pilote.etat["phase"] == "repos" and pilote.etat["mode"] == "simulation"


def test_forces():
    f = forces({"EURUSD": {"var_5j": 2.0}, "USDJPY": {"var_5j": 1.0}, "XAUUSD": {"var_5j": 9.0}})
    assert f == {"EUR": 2.0, "USD": -.5, "JPY": -1.0}


def test_serveur_ferme_aux_autres_sites(pilote):
    s = creer_serveur(pilote, 0); port = s.server_address[1]; threading.Thread(target=s.serve_forever, daemon=True).start()
    def appel(chemin, corps=None, **entetes):
        r = urllib.request.Request(f"http://127.0.0.1:{port}/{chemin}", corps, entetes)
        try:
            with urllib.request.urlopen(r) as x:
                return x.status, x.read()
        except urllib.error.HTTPError as x:
            return x.code, b""
    assert appel("etat")[0] == 200 and b"roue" in appel("")[1] and appel("roue.js")[0] == 200
    assert appel("../agent.py")[0] == 404 and appel("%2e%2e/agent.py")[0] == 404
    assert len(json.loads(appel("bougies/XAUUSD")[1])) == 140 and appel("bougies/../x")[1] == b"[]"
    assert appel("etat", Host="pirate.com")[0] == 403
    assert appel("commande", b'{"quoi":"demarrer"}')[0] == 403                 # il manque l'en-tête
    assert appel("commande", b"[]", **{"X-Agent": "1"})[0] == 400
    assert pilote.commandes.empty()
    assert appel("commande", b'{"quoi":"pause"}', **{"X-Agent": "1"})[0] == 202 and pilote.commandes.get()["quoi"] == "pause"
    s.shutdown()


def test_pont_mt5(tmp_path):
    mt = FauxMT5(); mt.capital = 5e7
    s = creer_pont(mt, "secret", 0); port = s.server_address[1]; threading.Thread(target=s.serve_forever, daemon=True).start()
    cle = tmp_path / "cle"; cle.write_text("secret")
    b = MetaTrader(MT5Config(symbol="EURUSD", pont=f"127.0.0.1:{port}", pont_cle=str(cle)))
    a = Agent(Reglages(mode="mt5"), b, IA(achat("XAUUSD")), tmp_path)
    p = Pilote(a); p.pas(0)
    faire(p, quoi="analyser")
    e = p.etat
    assert e["courtier"]["type"] == "démo" and e["positions"][0]["id"] == 7 and mt.ordres[0]["sl"] > 0 and e["ordres"][0]["ticket"] == 7
    faire(p, quoi="tout_fermer")
    assert not mt.pos
    cle.write_text("faux")
    with pytest.raises(ConnectionError):
        Pont(f"127.0.0.1:{port}", str(cle)).account_info()
    cle.write_text("secret")
    with pytest.raises(RuntimeError, match="interdite"):
        Pont(f"127.0.0.1:{port}", str(cle))._appeler("__class__", (), {})
    s.shutdown(); s.server_close()
    with pytest.raises(ConnectionError):
        Pont(f"127.0.0.1:{port}", str(cle)).account_info()


def test_script_windows_sans_schema():
    c = Cerveau("claude")
    assert "--json-schema" in c._arguments("/usr/bin/claude")
    a = c._arguments("C:\\npm\\claude.CMD")
    assert "--json-schema" not in a and not any('"' in x for x in a) and a[-1] != "{modele}"


def test_connexion_de_l_ia(pilote):
    pilote.verifier_ia(); time.sleep(.3)
    assert pilote.etat["ia_prete"] is True
    class Deconnectee(IA):
        def decider(self, t): raise RuntimeError("Not logged in")
    pilote.agent.cerveau = Deconnectee(); pilote.verifier_ia(); time.sleep(.3)
    assert pilote.etat["ia_prete"] is False and "Not logged in" in pilote.avis[-1]["texte"]
    assert all(i["aide"] for i in pilote.etat["ias"])


def test_recommencer_avec_50_dollars(pilote, tmp_path):
    faire(pilote, quoi="analyser")
    assert pilote.etat["positions"]
    for faux in (5, "x", None, float("nan")):
        faire(pilote, quoi="capital", montant=faux)
        assert pilote.etat["positions"] and not pilote.avis[-1]["ok"]
    faire(pilote, quoi="capital", montant=50)
    e = pilote.etat
    assert e["capital"] == 50 == e["depart"] and not e["positions"] and not e["ordres"] and not e["arret"] and not e["actif"]
    assert list(tmp_path.glob("compte_*.json")) and list(tmp_path.glob("journal_*.jsonl"))   # rien n'est perdu
    faire(pilote, quoi="analyser")
    assert pilote.etat["positions"] and sum(p["risque"] for p in pilote.etat["positions"]) <= 1.51
