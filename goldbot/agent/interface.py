"""L'interface : une page locale qui montre l'agent en direct et permet de le piloter.

Un seul fil parle au compte (le Pilote). Le serveur web ne fait que lire le dernier état et déposer des commandes.
La page n'est servie qu'à ce PC, et une commande demande un en-tête qu'un autre site ne peut pas envoyer.
"""

from __future__ import annotations

import json
import logging
import queue
import shutil
import threading
import time
import webbrowser
from collections import deque
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..data import resample
from ..risk import RiskGuard
from .agent import Agent, verrouiller
from .bras import maintenant
from .cerveau import COMMANDES, CONNEXION, Cerveau
from .controle import nombre, sante
from .marche import DEVISES, balayer
from .tableau import journal

log = logging.getLogger("goldbot")
WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".woff2": "font/woff2"}
PORT = 8777


def forces(fiches: dict) -> dict[str, float]:
    """Force de chaque devise : sa variation moyenne sur 5 jours contre les autres, en %."""
    v: dict[str, list[float]] = {}
    for s, f in fiches.items():
        a, b = s[:3], s[3:6]
        if a in DEVISES and b in DEVISES:
            v.setdefault(a, []).append(f["var_5j"])
            v.setdefault(b, []).append(-f["var_5j"])
    return {d: round(sum(x) / len(x), 3) for d, x in v.items()}


class Pilote:
    def __init__(self, agent: Agent, reel_confirme: bool = False):
        self.agent, self.reel_confirme = agent, reel_confirme
        self.commandes: queue.Queue = queue.Queue()
        self.avis: deque = deque(maxlen=20)
        self.numero = 0
        self.actif = self.connecte = False
        self.phase, self.prochaine, self.releve = "connexion", 0.0, 0.0
        self.etat: dict = {"phase": "connexion", "avis": []}
        self.ia_prete: bool | None = None    # None : pas encore vérifiée ou vérification en cours
        self.graphiques: dict[str, list] = {}
        f = Path(__file__).with_name("epreuve.json")
        self.epreuve = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        self._brancher()

    def _brancher(self) -> None:
        self.agent.suivre = self._phase
        self.agent.pendant = self._pendant

    # ── ce que voit la page ───────────────────────────────
    def dire(self, texte: str, ok: bool = True) -> None:
        self.numero += 1
        self.avis.append({"id": self.numero, "texte": texte, "ok": ok})
        log.info(texte)

    def _phase(self, phase: str) -> None:
        self.phase = phase
        self.publier()

    def publier(self) -> None:
        a, b = self.agent, self.agent.bras
        e = {"phase": self.phase, "actif": self.actif, "connecte": self.connecte, "avis": list(self.avis),
             "arret": a.garde.state.halted_reason if a.garde.state.halted else "", "prochaine": self.prochaine if self.actif else 0,
             "ia": a.cerveau.nom, "ia_prete": self.ia_prete, "epreuve": self.epreuve, "compte_cent": a.r.compte_cent, "depart": b.etat.get("depart", a.r.capital_simulation) if a.r.mode == "simulation" else None,
             "ias": [{"nom": n, "installee": bool(shutil.which(c[0])), "aide": CONNEXION[n]} for n, c in COMMANDES.items()], "mode": a.r.mode,
             "minutes": a.r.minutes, "limites": {"trade": a.r.risque_max, "total": a.r.risque_total_max, "positions": a.r.positions_max,
                                                 "jour": a.r.perte_jour_max, "baisse": a.r.baisse_max}}
        if self.connecte:
            clos, pos, cap = b.clos(), b.positions(), b.capital()
            notes = [n for n in journal(a.journal) if "ordre" not in n]
            debut = a.garde.state.day_start_equity or cap
            prix = {}
            for s in a.fiches:
                try:
                    prix[s] = sum(b.prix(s)) / 2
                except Exception:  # noqa: BLE001 - marché fermé entre-temps
                    prix[s] = a.fiches[s]["prix"]
            pensee = next((n for n in reversed(notes) if n.get("analyse")), {})
            e |= {"courtier": b.courtier(), "monnaie": b.monnaie, "capital": cap, "jour": cap - debut,
                  "gains": sum(c["gain"] for c in clos if c["gain"] > 0), "pertes": -sum(c["gain"] for c in clos if c["gain"] < 0),
                  "latent": sum(p.profit for p in pos), "clos": clos[-30:], "nb_clos": len(clos),
                  "nb_gagnes": sum(c["gain"] > 0 for c in clos), "sante": sante(clos), "plan": {s: {**x, "capital_min": self._capital_min(s, x["distance"])} for s, x in a.plan["suivi"].items()}, "signaux": list(a.plan["entrees"]),
                  "courbe": [n["capital"] for n in notes if "capital" in n][-300:] + [cap],
                  "positions": [{"id": p.id, "symbole": p.symbole, "sens": p.sens, "entree": p.entree, "stop": p.stop, "objectif": p.objectif,
                                 "profit": p.profit, "risque": p.risque if p.risque != float("inf") else None,
                                 "prix": b.prix(p.symbole)[0 if p.sens > 0 else 1] if p.symbole in b.symboles() or a.r.mode == "mt5" else p.entree}
                                for p in pos],
                  "ordres": list(a.ordres), "analyse": {"texte": pensee.get("analyse", ""), "date": pensee.get("date", ""),
                                                        "ia": pensee.get("ia", ""), "resultats": pensee.get("resultats", [])},
                  "actifs": {s: {"prix": prix[s], **{k: f[k] for k in ("tendance", "adx_h4", "var_1j", "var_5j", "interet")}}
                             for s, f in a.fiches.items()}, "forces": forces(a.fiches)}
        self.etat = e

    def _capital_min(self, s: str, distance: float) -> float | None:
        try:
            return round(self.agent.bras.capital_min(s, distance, self.agent.r.risque_max), 2)
        except Exception:  # noqa: BLE001 - actif retiré par le courtier
            return None

    # ── commandes ─────────────────────────────────────────
    def executer(self, c: dict) -> None:
        a, quoi = self.agent, c.get("quoi")
        if quoi == "demarrer":
            if a.garde.state.halted:
                self.dire("Arrêt d'urgence en cours. Lève-le d'abord.", False)
            else:
                self.actif, self.prochaine = True, 0.0
                self.dire("Agent démarré")
        elif quoi == "pause":
            self.actif, a.annuler = False, True
            self.dire("Agent en pause. Les positions gardent leur stop, les freins veillent toujours.")
        elif quoi == "analyser":
            self.prochaine, self.forcer = 0.0, True
        elif quoi == "fermer":
            p = next((p for p in a.bras.positions() if p.id == c.get("id")), None)
            res = a.fermer(p, "fermé par toi") if p else None
            self.dire(f"{p.symbole} fermé : {p.profit:+.2f}" if res and res.ok else f"Fermeture impossible : {res.message if res else 'position déjà fermée'}", bool(res and res.ok))
        elif quoi == "tout_fermer":
            self.actif, a.annuler = False, True   # sinon l'IA pourrait rouvrir aussitôt
            a._tout_fermer("fermé par toi")
            reste = len(a.bras.positions())
            self.dire(f"{reste} position(s) n'ont pas pu être fermées" if reste else "Tout est fermé, agent en pause", not reste)
        elif quoi == "reprendre":
            a.garde.reset()
            self.dire("Arrêt d'urgence levé. L'agent reste en pause.")
        elif quoi == "ia" and c.get("nom") in COMMANDES:
            a.annuler = True
            a.r = replace(a.r, ia=c["nom"], modele="", commande=[])
            a.cerveau = Cerveau(c["nom"], delai=a.r.delai_ia)
            self.verifier_ia()
        elif quoi == "capital" and a.r.mode == "simulation":
            c = nombre(c.get("montant"))
            if not 10 <= c <= 1e6:
                raise ValueError("choisis entre 10 et 1 000 000 $")
            self.actif, a.annuler = False, True
            a.bras.recommencer(c)
            for f in (a.journal, a.garde.path):
                if f.exists():
                    f.rename(f.with_name(f"{f.stem}_{maintenant():%Y%m%d_%H%M%S}{f.suffix}"))
            a.ordres.clear()
            a.garde = RiskGuard(a.r.garde(), a.garde.path)
            a.freins()
            self.dire(f"Nouveau compte fictif de {c:g} $. L'ancien est gardé dans le dossier state.")
        elif quoi == "compte" and c.get("mode") in ("simulation", "mt5") and c["mode"] != a.r.mode:
            self._changer_compte(c["mode"])

    def verifier_ia(self) -> None:
        """Pose une question minuscule à l'IA choisie : seule façon sûre de savoir si le compte est connecté."""
        cerveau, self.ia_prete = self.agent.cerveau, None
        essai = Cerveau(cerveau.nom, self.agent.r.modele, self.agent.r.commande, 90) if isinstance(cerveau, Cerveau) else cerveau

        def travail() -> None:
            try:
                essai.decider('Réponds exactement : {"analyse": "prêt", "actions": []}')
                ok, texte = True, f"{cerveau.nom} est connecté"
            except Exception as e:  # noqa: BLE001 - affichée dans la page
                ok, texte = False, f"{cerveau.nom} n'est pas connecté : {e}"
            if self.agent.cerveau is cerveau:     # sinon l'utilisateur a déjà choisi une autre IA
                self.ia_prete = ok
                self.dire(texte, ok)
                self.etat = {**self.etat, "ia_prete": ok, "avis": list(self.avis)}
        threading.Thread(target=travail, daemon=True).start()

    def dessiner(self) -> None:
        """Bougies journalières pour les graphiques de la page."""
        jours = self.agent.bras.jours()
        for s in self.agent.fiches:
            d = jours.get(s)
            d = resample(self.agent.bras.bougies(s), "D1") if d is None else d
            self.graphiques[s] = [[int(t.timestamp()), *(float(f"{x:.7g}") for x in v)] for t, v in zip(d.index[-140:], d[["open", "high", "low", "close"]].to_numpy()[-140:], strict=True)]

    def _changer_compte(self, mode: str) -> None:
        self.agent.annuler = True
        ancien = self.agent
        try:
            r = replace(ancien.r, mode=mode, compte_reel=ancien.r.compte_reel and self.reel_confirme)
            nouveau = Agent(r)
            nouveau.bras.connecter()
            nouveau.bras.actualiser()
        except Exception as e:  # noqa: BLE001 - on reste sur l'ancien compte
            self.dire(str(e), False)
            return
        self.agent, self.actif, self.releve = nouveau, False, time.time()
        nouveau.fiches = ancien.fiches if mode == ancien.r.mode else {}
        self._brancher()
        ancien.bras.deconnecter()
        self.dire("Compte MetaTrader 5 connecté" if mode == "mt5" else "Retour au compte fictif")

    def _vider(self, attente: float = 0) -> None:
        """Traite les commandes reçues, en attendant la première si demandé."""
        try:
            c = self.commandes.get(timeout=attente) if attente else self.commandes.get_nowait()
        except queue.Empty:
            return
        while True:
            try:
                if c.get("quoi") == "compte" and self.phase in ("réflexion", "ordres"):
                    self.agent.annuler = True     # on finit d'abord d'annuler l'analyse en cours
                    self.apres = c
                else:
                    self.executer(c)
            except Exception as e:  # noqa: BLE001
                self.dire(f"Commande impossible : {e}", False)
            self.publier()
            try:
                c = self.commandes.get_nowait()
            except queue.Empty:
                return

    def _relever(self) -> None:
        self.releve = time.time()
        self.agent.bras.actualiser()
        self.agent.freins()
        self.publier()

    def _pendant(self) -> None:
        self._vider()
        if time.time() - self.releve >= self.agent.bras.rythme:
            try:
                self._relever()
            except Exception as e:  # noqa: BLE001 - nouvel essai au prochain relevé
                log.warning("Relevé des prix : %s", e)

    # ── boucle ────────────────────────────────────────────
    forcer = False
    apres: dict | None = None

    def pas(self, attente: float = 1.0) -> None:
        a = self.agent
        try:
            if not self.connecte:
                self._phase("connexion")
                a.bras.connecter()
                a.bras.actualiser()
                a.freins()
                self.connecte, self.releve = True, time.time()
                self._phase("balayage")
                a.fiches = balayer(a.bras)
                a.lire_plan()
                self.dessiner()
                self._phase("repos")
            if self.apres:
                c, self.apres = self.apres, None
                self.executer(c)
                self.publier()
            a = self.agent
            if a.garde.state.halted:
                self.actif = False
            elif (self.actif and time.time() >= self.prochaine) or self.forcer:
                demande, self.forcer, self.prochaine = self.forcer, False, time.time() + a.r.minutes * 60
                self.dire("Analyse : " + a.cycle(demande))
                self.dessiner()
                self.releve = time.time()
            if self.phase != "repos":
                self._phase("repos")
            if not a.fiches:    # nouveau compte : on remplit la scène
                a.fiches = balayer(a.bras)
                a.lire_plan()
                self.dessiner()
                self.publier()
            if time.time() - self.releve >= a.bras.rythme:
                self._relever()
        except Exception as e:  # noqa: BLE001 - une panne ne ferme pas l'interface
            self.dire(f"Erreur : {e}", False)
            self.agent._noter(erreur=str(e)[:300])
            if isinstance(e, (ConnectionError, PermissionError)):
                self.connecte = False
                self._phase("panne")
                attente = max(attente, 10)
            else:
                self._phase("repos")
        self._vider(attente)

    def tourner(self) -> None:
        while True:
            self.pas()


def creer_serveur(pilote: Pilote, port: int = PORT) -> ThreadingHTTPServer:
    class Page(BaseHTTPRequestHandler):
        def log_message(self, *a): ...

        def _local(self) -> bool:
            """Refuse un autre site qui se ferait passer pour cette adresse."""
            p = self.server.server_address[1]
            if self.headers.get("Host") in (f"127.0.0.1:{p}", f"localhost:{p}"):
                return True
            self._rendre(403, b"", "text/plain")
            return False

        def _rendre(self, code: int, corps: bytes, type_: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", type_ + "; charset=utf-8" if type_.startswith(("text", "application")) else type_)
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(corps)

        def do_GET(self):
            if not self._local():
                return
            nom = self.path.split("?")[0].lstrip("/") or "index.html"
            if nom == "etat":
                self._rendre(200, json.dumps({**pilote.etat, "heure": time.time()}, ensure_ascii=False).encode(), "application/json")
            elif nom.startswith("bougies/"):
                self._rendre(200, json.dumps(pilote.graphiques.get(nom[8:], [])).encode(), "application/json")
            elif nom in {f.name for f in WEB.iterdir()}:
                self._rendre(200, (WEB / nom).read_bytes(), TYPES.get(Path(nom).suffix, "text/plain"))
            else:
                self._rendre(404, b"", "text/plain")

        def do_POST(self):
            if not self._local():
                return
            n = int(self.headers.get("Content-Length") or 0)
            if self.path != "/commande" or self.headers.get("X-Agent") != "1" or not 0 < n < 2000:
                self._rendre(403, b"", "text/plain")
                return
            try:
                c = json.loads(self.rfile.read(n))
            except ValueError:
                c = None
            if not isinstance(c, dict):
                self._rendre(400, b"", "text/plain")
                return
            pilote.commandes.put(c)
            self._rendre(202, b"{}", "application/json")

    class Serveur(ThreadingHTTPServer):
        daemon_threads = True

    return Serveur(("127.0.0.1", port), Page)


def servir(agent: Agent, ouvrir: bool = True) -> None:
    verrou = verrouiller()  # noqa: F841
    pilote = Pilote(agent, reel_confirme=agent.r.mode == "mt5" and agent.r.compte_reel)
    serveur = creer_serveur(pilote)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    adresse = f"http://127.0.0.1:{PORT}/"
    print(f"Interface ouverte sur {adresse} ({maintenant():%H:%M} UTC). Ctrl+C pour arrêter.")
    pilote.verifier_ia()
    if ouvrir:
        webbrowser.open(adresse)
    try:
        pilote.tourner()
    except KeyboardInterrupt:
        agent.annuler = True
        pilote.agent.cerveau.arreter()
        print("\nInterface arrêtée. Les positions ouvertes gardent leur stop.")
