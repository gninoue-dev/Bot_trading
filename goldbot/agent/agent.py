"""Ce code permet de faire tourner l'agent en boucle : on regarde le marché, on demande à l'IA, on vérifie, on agit et on note tout."""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from collections import deque
from pathlib import Path

from ..config import ROOT
from ..notify import Notifier
from ..risk import RiskGuard
from .bras import MetaTrader, Simulation, maintenant
from .cerveau import SCHEMA, Cerveau
from .controle import sante, verifier_ouverture, verifier_stop
from .marche import balayer
from .plan import lire
from .reglages import Reglages
from .tableau import ecrire, journal

log = logging.getLogger("goldbot")

CONSIGNE = """Tu es le cerveau d'un logiciel de trading automatique ({compte}). Le plan de trading est écrit d'avance et testé :
tu le suis, tu n'improvises pas. Le logiciel calcule les signaux, place les stops et gère les sorties tout seul.

Ton travail à chaque passage :
1. Lis les ENTRÉES PERMISES. Ce sont les seuls trades possibles aujourd'hui. Par défaut, prends-les.
2. Écarte une entrée seulement si les chiffres montrent un vrai problème : capital en forte baisse, plusieurs entrées qui sont le
   même pari (garde la plus nette), risque total presque atteint. Dis pourquoi dans « analyse ».
3. Choisis risque_pct entre 0 et {risque:g}. Normal : {risque:g}. Moitié si la situation est moins nette.
4. Dans « analyse », explique en français simple, en 3 phrases au plus, ce que tu vois et ce que tu fais.

Limites vérifiées par le logiciel : {total:g} % de risque au total, {nb} positions au plus, une par actif, deux au plus sur le même pari.
Le plan : « Tortues » achète un plus haut de 55 jours et sort sous le plus bas de 20 jours. « RSI-2 » achète un repli brutal
au-dessus de la moyenne 200 jours et sort au rebond. Aucune entrée permise = liste d'actions vide, c'est normal et fréquent.
Tu n'as pas les actualités : n'en invente pas. Réponds uniquement avec un objet JSON conforme à ce schéma :
{schema}
"""


def _n(x: float) -> str:
    return f"{x:.6g}"


def rediger(r: Reglages, bras, fiches: dict, plan: dict) -> str:
    """Tout ce qu'on donne à l'IA pour qu'elle décide."""
    note = sante(bras.clos())
    t = [CONSIGNE.format(compte="simulation" if r.mode == "simulation" else "MetaTrader 5", risque=r.risque_max * 100,
                         total=r.risque_total_max * 100, nb=r.positions_max, schema=json.dumps(SCHEMA, ensure_ascii=False)),
         f"Heure : {maintenant():%A %Y-%m-%d %H:%M} UTC. Capital : {bras.capital():.2f} {bras.monnaie}. "
         f"Santé de la stratégie (TSSF) : {'pas assez de trades' if note is None else note}.", "", "ENTRÉES PERMISES"]
    t += [f"{s} : achat, stratégie {e['strategie']}, prix {_n(bras.prix(s)[1])}, stop {_n(e['stop'])}" if s in bras.symboles() else f"{s} : marché fermé, attendre"
          for s, e in plan["entrees"].items()] or ["aucune"]
    t += ["", "POSITIONS OUVERTES (sorties gérées par le logiciel)"]
    t += [f"{'achat' if p.sens > 0 else 'vente'} {p.symbole}, entrée {_n(p.entree)}, stop {_n(p.stop)}, résultat {p.profit:+.2f}, "
          f"perte au stop {p.risque:.2f}" for p in bras.positions()] or ["aucune"]
    t += ["", "ACTIFS SUIVIS PAR LE PLAN (proche = part du chemin vers une entrée)"]
    t += [f"{s} : {x['strategie']}, proche {x['pret']:.0%}" for s, x in plan["suivi"].items()]
    t += ["", "DERNIERS TRADES FERMÉS"]
    t += [f"{c['date']} {c['symbole']} : {c['gain']:+.2f} ({c['raison']})" for c in bras.clos()[-10:]] or ["aucun"]
    t += ["", f"CONTEXTE : {len(fiches)} actifs ouverts, pour information", "actif | prix | tendance -3 à +3 | adxH4 | rsiH4 | var1j% | var5j%"]
    t += [f"{s} | {_n(f['prix'])} | {f['tendance']:+d} | {f['adx_h4']:.0f} | {f['rsi_h4']:.0f} | {f['var_1j']:+.2f} | {f['var_5j']:+.2f}" for s, f in fiches.items()]
    return "\n".join(t)


def verrouiller() -> socket.socket:
    """Empêche de lancer deux agents sur le même compte, sinon les ordres partiraient en double."""
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 47707))
    except OSError:
        raise SystemExit("Un agent tourne déjà sur ce PC.") from None
    return s


class Agent:
    def __init__(self, r: Reglages, bras=None, cerveau=None, dossier: Path | None = None):
        self.r = r
        self.dossier = dossier or ROOT / "state" / ("agent_" + r.mode)
        self.bras = bras or (Simulation(self.dossier, r.capital_simulation, r.symboles, lots=0.01 if r.compte_cent else 1.0) if r.mode == "simulation"
                             else MetaTrader(r.mt5, r.symboles, r.compte_reel))
        self.cerveau = cerveau or Cerveau(r.ia, r.modele, r.commande, r.delai_ia)
        self.garde = RiskGuard(r.garde(), self.dossier / "risque.json")
        self.notify = Notifier(r.notify)
        self.journal = self.dossier / "journal.jsonl"
        self.ordres = deque((n for n in journal(self.journal) if "ordre" in n), maxlen=40)
        self.fiches: dict = {}
        self.plan: dict = {"entrees": {}, "sorties": {}, "stops": {}, "suivi": {}}
        self.reflexion = 0.0                # quand l'IA a répondu pour la dernière fois
        self.annuler = False
        self.suivre = lambda phase: None    # l'interface se branche ici pour montrer ce que fait l'agent
        self.pendant = lambda: None         # on l'appelle pendant que l'IA réfléchit, du coup les freins marchent toujours

    def _dire(self, texte: str) -> None:
        log.info(texte)
        self.notify.send(texte)

    def _noter(self, **d) -> dict:
        self.dossier.mkdir(parents=True, exist_ok=True)
        note = {"date": maintenant().isoformat(timespec="seconds"), **d}
        with self.journal.open("a", encoding="utf-8") as f:
            f.write(json.dumps(note, ensure_ascii=False) + "\n")
        return note

    def _ordre(self, texte: str, res) -> None:
        """Garde une trace de chaque ordre envoyé, avec la réponse du courtier."""
        self.ordres.append(self._noter(ordre=texte, ok=res.ok, ticket=res.ticket, reponse=res.message))

    def fermer(self, p, raison: str):
        res = self.bras.fermer(p.id, raison)
        self._ordre(f"Fermer {p.symbole} {p.profit:+.2f}", res)
        return res

    def _tout_fermer(self, raison: str) -> None:
        for p in self.bras.positions():
            res = self.fermer(p, raison)
            self._dire(f"{'Fermé' if res.ok else 'ÉCHEC de fermeture'} {p.symbole} ({raison}) {p.profit:+.2f} {'' if res.ok else res.message}")

    def freins(self) -> str:
        """Surveille le capital. Rend la raison si on doit s'arrêter, sinon une chaîne vide."""
        cap = self.bras.capital()
        for alerte in self.garde.update(cap, maintenant()):
            self._dire(alerte.replace("goldbot reset", "goldbot agent reprendre"))
        if self.garde.state.halted:
            self._tout_fermer("arrêt d'urgence")
            return "arrêté"
        if self.garde.daily_loss_hit(cap):
            self._tout_fermer("perte du jour")
            return "perte maximale du jour atteinte, reprise demain"
        return ""

    def _penser(self, demande: str) -> dict:
        """Demande à l'IA sans bloquer le reste, comme ça on peut toujours fermer une position ou tout arrêter."""
        boite: list = []

        def travail() -> None:
            try:
                boite.append(self.cerveau.decider(demande))
            except Exception as e:  # noqa: BLE001 - relancée dans le fil principal
                boite.append(e)
        t = threading.Thread(target=travail, daemon=True)
        t.start()
        while t.is_alive() and not self.annuler:
            t.join(0.5)
            self.pendant()
        if self.annuler:
            getattr(self.cerveau, "arreter", lambda: None)()
            return {}
        if isinstance(boite[0], Exception):
            raise boite[0]
        return boite[0]

    def lire_plan(self) -> dict:
        self.plan = lire(self.bras.jours(), self.bras.positions())
        return self.plan

    def proteger(self) -> list[str]:
        """Les sorties et les stops du plan. Je n'attends pas l'IA pour ça : si elle est en panne, les positions restent protégées."""
        faits, plan = [], self.lire_plan()
        for p in self.bras.positions():
            if p.symbole not in self.bras.symboles():
                continue     # le marché est fermé, on verra au prochain passage
            if raison := plan["sorties"].get(p.id):
                res = self.fermer(p, raison)
                faits.append(f"{'fermé' if res.ok else 'ÉCHEC de fermeture'} {p.symbole} {p.profit:+.2f} ({raison})")
            elif p.id in plan["stops"]:
                try:
                    id_, stop = verifier_stop({"id": p.id, "stop": plan["stops"][p.id]}, self.bras)
                    res = self.bras.deplacer_stop(id_, stop)
                except ValueError:
                    res = self.fermer(p, "stop du plan dépassé")
                    faits.append(f"fermé {p.symbole} {p.profit:+.2f} (stop du plan dépassé)")
                    continue
                self._ordre(f"Remonter le stop de {p.symbole} à {_n(stop)}", res)
                faits.append(f"stop de {p.symbole} remonté à {_n(stop)}")
        for x in faits:
            self._dire(x)
        return faits

    def cycle(self, demande: bool = True) -> str:
        """Une analyse complète. Avec demande=False c'est automatique, et on ne réveille l'IA que s'il y a une décision à prendre."""
        self.annuler = False
        self.suivre("balayage")
        self.bras.actualiser(historique=True)
        if bloque := self.freins():
            self._noter(capital=self.bras.capital(), blocage=bloque)
            ecrire(self)
            return bloque
        fiches = self.fiches = balayer(self.bras)
        if not fiches:
            return "marchés fermés"
        resultats = self.proteger()
        plan = self.lire_plan()
        prises = {p.symbole for p in self.bras.positions()}
        possibles = [s for s in plan["entrees"] if s not in prises and s in self.bras.symboles()]
        if not demande and not possibles and time.time() - self.reflexion < 6 * 3600:
            self._noter(capital=round(self.bras.capital(), 2), resultats=resultats)
            ecrire(self)
            return " ; ".join(resultats) or "aucun signal, on attend"
        self.suivre("réflexion")
        decision = self._penser(rediger(self.r, self.bras, fiches, plan))
        if self.annuler:
            return "analyse annulée"
        self.reflexion = time.time()
        self.suivre("ordres")
        self.bras.actualiser()   # l'IA a mis du temps, du coup on revérifie avec les prix de maintenant
        if bloque := self.freins():
            resultats.append(bloque)
        else:
            resultats += [self._appliquer(a) for a in decision["actions"][:12] if isinstance(a, dict)]
        self._noter(capital=round(self.bras.capital(), 2), ia=self.cerveau.nom, actifs=len(fiches),
                    analyse=str(decision.get("analyse", ""))[:1000], resultats=resultats)
        ecrire(self)
        return " ; ".join(resultats) or "rien à faire"

    def _appliquer(self, a: dict) -> str:
        raison = str(a.get("raison", ""))[:300]
        try:
            if a.get("type") != "ouvrir":
                raise ValueError("action hors du plan")
            note = sante(self.bras.clos())
            s, sens, vol, stop = verifier_ouverture(a, self.bras, self.plan, self.r, 0.5 if note is not None and note < 1 else 1.0)
        except ValueError as e:
            texte = f"refusé : {a.get('type')} {a.get('symbole')} ({e})"
            log.info(texte)
            return texte
        nom = f"{'ACHAT' if sens > 0 else 'VENTE'} {s}, stop {_n(stop)}"
        res = self.bras.ouvrir(s, sens, vol, stop, 0.0, raison)
        self._ordre(nom, res)
        texte = f"{nom} : {raison}" if res.ok else f"ordre rejeté : {nom} ({res.message})"
        self._dire(texte)
        return texte

    def tourner(self) -> None:
        verrou = verrouiller()  # noqa: F841 - gardé ouvert tant que l'agent tourne
        self._dire(f"Agent démarré : cerveau {self.cerveau.nom}, compte {self.r.mode}, une analyse toutes les {self.r.minutes} min")
        prochaine, connecte = 0.0, False
        while True:
            try:
                if not connecte:
                    self.bras.connecter()
                    connecte = True
                if time.time() >= prochaine:
                    prochaine = time.time() + self.r.minutes * 60
                    log.info("Analyse : %s", self.cycle(demande=False))
                else:   # entre deux analyses, les freins surveillent encore
                    self.bras.actualiser()
                    self.freins()
                if self.garde.state.halted and not self.bras.positions():
                    return   # tout est fermé, sinon on réessaie au prochain passage
            except KeyboardInterrupt:
                self._dire("Agent arrêté. Les positions ouvertes gardent leur stop.")
                return
            except PermissionError as e:
                raise SystemExit(str(e)) from None
            except Exception as e:  # noqa: BLE001 - une panne réseau ou d'IA ne doit pas arrêter la surveillance
                log.error("Erreur : %s", e)
                self._noter(erreur=str(e)[:300])
                connecte = connecte and not isinstance(e, ConnectionError)
            try:
                time.sleep(min(300, self.r.minutes * 60))
            except KeyboardInterrupt:
                self._dire("Agent arrêté. Les positions ouvertes gardent leur stop.")
                return
