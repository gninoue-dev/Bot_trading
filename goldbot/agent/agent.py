"""La boucle : regarder le marché, demander au cerveau, vérifier, agir, noter dans le journal."""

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
from .controle import verifier_ouverture, verifier_stop
from .marche import balayer
from .reglages import Reglages
from .tableau import ecrire, journal

log = logging.getLogger("goldbot")

CONSIGNE = """Tu es le moteur de décision d'un logiciel de trading automatique. Tu ne conseilles personne : tu renvoies des
actions structurées que le logiciel contrôle puis applique au compte ({compte}).

But : faire croître le capital sur la durée. Ne pas perdre passe avant gagner. Ne rien faire est une bonne décision,
et c'est la plus fréquente : n'ouvre que si plusieurs éléments concordent (tendance H4, force, niveau, momentum).

Règles appliquées par le logiciel, une action qui les viole est refusée :
- risque_pct entre 0 et {risque:g} (en % du capital), {total:g} % au total, {nb} positions au plus, une par actif, deux au plus sur la même devise dans le même sens ;
- stop obligatoire entre 0,5 et 6 ATR H4, objectif à au moins 1,5 fois la distance du stop ;
- un stop ne se déplace que vers le prix.

Actions : ouvrir (symbole, sens, stop, objectif, risque_pct), fermer (id), deplacer_stop (id, stop). Liste vide si rien à faire.
Tu n'as que les chiffres ci-dessous : pas d'actualités ni de calendrier économique, ne les invente pas.
Réponds uniquement avec un objet JSON conforme à ce schéma, « analyse » et « raison » en français, courtes :
{schema}
"""


def _n(x: float) -> str:
    return f"{x:.6g}"


def rediger(r: Reglages, bras, fiches: dict) -> str:
    """Le dossier complet donné à l'IA."""
    cap = bras.capital()
    t = [CONSIGNE.format(compte="simulation" if r.mode == "simulation" else "MetaTrader 5", risque=r.risque_max * 100,
                         total=r.risque_total_max * 100, nb=r.positions_max, schema=json.dumps(SCHEMA, ensure_ascii=False)),
         f"Heure : {maintenant():%A %Y-%m-%d %H:%M} UTC. Capital : {cap:.2f} {bras.monnaie}.", "", "POSITIONS OUVERTES"]
    t += [f"id {p.id} : {'achat' if p.sens > 0 else 'vente'} {p.symbole}, entrée {_n(p.entree)}, stop {_n(p.stop)}, "
          f"objectif {_n(p.objectif)}, résultat {p.profit:+.2f}, perte au stop {p.risque:.2f}" for p in bras.positions()] or ["aucune"]
    t += ["", "DERNIERS TRADES FERMÉS"]
    t += [f"{c['date']} {'achat' if c['sens'] > 0 else 'vente'} {c['symbole']} : {c['gain']:+.2f} ({c['raison']})" for c in bras.clos()[-10:]] or ["aucun"]
    t += ["", f"MARCHÉ : {len(fiches)} actifs ouverts, du plus au moins intéressant selon un tri simple",
          "tendance de -3 (baisse) à +3 (hausse) sur moyennes H4 20/50/200 ; pos20 = place dans la zone des 20 derniers jours, 0 bas, 100 haut",
          "actif | prix | atrH4 | tendance | adxH4 | rsiH1 | rsiH4 | pos20 | var1j% | var5j% | écart/atr"]
    t += [f"{s} | {_n(f['prix'])} | {_n(f['atr_h4'])} | {f['tendance']:+d} | {f['adx_h4']:.0f} | {f['rsi_h1']:.0f} | {f['rsi_h4']:.0f} | "
          f"{f['position_20j']:.0f} | {f['var_1j']:+.2f} | {f['var_5j']:+.2f} | {f['ecart_atr']:.2f}" for s, f in fiches.items()]
    suivis = {p.symbole for p in bras.positions()}
    t += ["", "DÉTAIL (plus haut et plus bas 20 jours, 16 dernières clôtures H4)"]
    t += [f"{s} : haut {_n(f['haut_20j'])}, bas {_n(f['bas_20j'])}, clôtures {' '.join(_n(x) for x in f['clotures_h4'])}"
          for i, (s, f) in enumerate(fiches.items()) if i < 12 or s in suivis]
    return "\n".join(t)


def verrouiller() -> socket.socket:
    """Empêche deux agents de gérer le même compte."""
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
        self.bras = bras or (Simulation(self.dossier, r.capital_simulation, r.symboles) if r.mode == "simulation"
                             else MetaTrader(r.mt5, r.symboles, r.compte_reel))
        self.cerveau = cerveau or Cerveau(r.ia, r.modele, r.commande, r.delai_ia)
        self.garde = RiskGuard(r.garde(), self.dossier / "risque.json")
        self.notify = Notifier(r.notify)
        self.journal = self.dossier / "journal.jsonl"
        self.ordres = deque((n for n in journal(self.journal) if "ordre" in n), maxlen=40)
        self.fiches: dict = {}
        self.annuler = False
        self.suivre = lambda phase: None    # l'interface s'y branche pour montrer ce que fait l'agent
        self.pendant = lambda: None         # appelé pendant que l'IA réfléchit : freins et commandes restent actifs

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
        """Garde la trace de chaque ordre envoyé au compte, avec la réponse du courtier."""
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
        """Contrôle du capital. Renvoie la raison d'un blocage, ou une chaîne vide."""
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
        """Interroge l'IA sans bloquer le reste : on peut toujours fermer une position ou tout arrêter."""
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

    def cycle(self) -> str:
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
        self.suivre("réflexion")
        decision = self._penser(rediger(self.r, self.bras, fiches))
        if self.annuler:
            return "analyse annulée"
        self.suivre("ordres")
        self.bras.actualiser()   # l'IA a réfléchi : on contrôle avec les prix du moment
        resultats = []
        if bloque := self.freins():
            resultats.append(bloque)
        else:
            # Fermetures et stops d'abord : ils libèrent du risque
            actions = [a for a in decision["actions"] if isinstance(a, dict)][:12]
            for a in sorted(actions, key=lambda a: a.get("type") == "ouvrir"):
                resultats.append(self._appliquer(a, fiches))
        self._noter(capital=round(self.bras.capital(), 2), ia=self.cerveau.nom, actifs=len(fiches),
                    analyse=str(decision.get("analyse", ""))[:1000], resultats=resultats)
        ecrire(self)
        return " ; ".join(resultats) or "rien à faire"

    def _appliquer(self, a: dict, fiches: dict) -> str:
        raison = str(a.get("raison", ""))[:300]
        nom = f"{a.get('type')} {a.get('symbole') or a.get('id')}"
        try:
            if a.get("type") == "ouvrir":
                m = maintenant()
                s, sens, vol, stop, obj = verifier_ouverture(a, self.bras, fiches, self.r, m.weekday() == 4 and m.hour >= 18)
                res = self.bras.ouvrir(s, sens, vol, stop, obj, raison)
                nom = f"{'ACHAT' if sens > 0 else 'VENTE'} {s}, stop {_n(stop)}, objectif {_n(obj)}"
            elif a.get("type") == "fermer":
                p = next((p for p in self.bras.positions() if p.id == a.get("id")), None)
                if p is None:
                    raise ValueError("position inconnue")
                res = self.fermer(p, "décision de l'IA")
                nom = f"fermeture {p.symbole} {p.profit:+.2f}"
            elif a.get("type") == "deplacer_stop":
                res = self.bras.deplacer_stop(*verifier_stop(a, self.bras))
            else:
                raise ValueError("action inconnue")
        except ValueError as e:
            texte = f"refusé : {nom} ({e})"
            log.info(texte)
            return texte
        if a["type"] != "fermer":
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
                    log.info("Analyse : %s", self.cycle())
                else:   # entre deux analyses, les freins veillent toujours
                    self.bras.actualiser()
                    self.freins()
                if self.garde.state.halted and not self.bras.positions():
                    return   # tout est fermé ; sinon on réessaie au prochain passage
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
