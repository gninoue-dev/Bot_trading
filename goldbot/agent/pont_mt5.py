"""Un pont vers MetaTrader 5 pour Linux.
La bibliothèque MetaTrader5 n'existe que pour le Python de Windows, du coup ce fichier se lance dans Wine à côté du
terminal :  wine python pont_mt5.py state/pont.cle
Côté Linux, le bot utilise la classe Pont comme si c'était la bibliothèque. Tout reste sur ce PC (127.0.0.1), et une
clé secrète refaite à chaque lancement empêche un autre programme d'envoyer des ordres.
J'utilise seulement ce qui vient avec Python, pour qu'il marche seul dans Wine.
"""

from __future__ import annotations

import hmac
import json
import secrets
import socketserver
import sys
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

PORT = 18812
FONCTIONS = {"initialize", "shutdown", "last_error", "terminal_info", "account_info", "symbols_get", "symbol_select",
             "symbol_info", "symbol_info_tick", "copy_rates_from_pos", "positions_get", "order_calc_margin", "order_send",
             "history_deals_get"}


def coder(v):
    if hasattr(v, "_asdict") or isinstance(v, SimpleNamespace):
        d = v._asdict() if hasattr(v, "_asdict") else vars(v)
        return {"objet": {k: coder(x) for k, x in d.items() if k != "request"}}
    if hasattr(v, "dtype") and getattr(v.dtype, "names", None):       # un tableau de bougies
        return {"table": [dict(zip(v.dtype.names, ligne.tolist() if hasattr(ligne, "tolist") else ligne)) for ligne in v]}
    if isinstance(v, (list, tuple)):
        return [coder(x) for x in v]
    return v.item() if hasattr(v, "item") else v


def decoder(v):
    if isinstance(v, dict):
        return v["table"] if "table" in v else SimpleNamespace(**{k: decoder(x) for k, x in v["objet"].items()})
    return [decoder(x) for x in v] if isinstance(v, list) else v


def creer_serveur(mt5, cle: str, port: int = PORT):
    verrou = threading.Lock()   # MT5 ne supporte pas deux appels en même temps

    class Client(socketserver.StreamRequestHandler):
        def handle(self):
            if not hmac.compare_digest(self.rfile.readline(200).strip(), cle.encode()):
                return
            constantes = {k: getattr(mt5, k) for k in dir(mt5) if k.isupper() and isinstance(getattr(mt5, k), int)}
            self._dire(constantes)
            for ligne in self.rfile:
                try:
                    q = json.loads(ligne)
                    if q["f"] not in FONCTIONS:
                        raise ValueError("fonction interdite")
                    with verrou:
                        r = {"r": coder(getattr(mt5, q["f"])(*q["a"], **q["k"]))}
                except Exception as e:  # noqa: BLE001 - l'erreur est transmise au bot
                    r = {"e": f"{type(e).__name__} : {e}"}
                self._dire(r)

        def _dire(self, o):
            self.wfile.write(json.dumps(o).encode() + b"\n")

    class Serveur(socketserver.ThreadingTCPServer):
        allow_reuse_address = daemon_threads = True

    return Serveur(("127.0.0.1", port), Client)


class Pont:
    """S'utilise comme le module MetaTrader5, mais les appels passent par le pont."""

    def __init__(self, adresse: str, fichier_cle: str):
        self._adresse, self._cle, self._f = adresse, fichier_cle, None
        self._constantes: dict = {}

    def _ouvrir(self) -> None:
        import socket
        hote, port = self._adresse.rsplit(":", 1)
        if hote not in ("127.0.0.1", "localhost"):
            raise ConnectionError("Le pont MT5 doit être sur ce PC (127.0.0.1)")
        try:
            cle = Path(self._cle).read_text().strip()
            s = socket.create_connection((hote, int(port)), timeout=60)
        except OSError as e:
            raise ConnectionError(f"Le pont MT5 ne répond pas. Lance-le d'abord dans Wine ({e})") from None
        self._f = s.makefile("rwb")
        s.close()                     # c'est le fichier qui garde la connexion ouverte
        self._f.write(cle.encode() + b"\n")
        self._f.flush()
        accueil = self._f.readline()
        if not accueil:
            self._f = None
            raise ConnectionError("Le pont MT5 a refusé la clé : relance le pont")
        self._constantes = json.loads(accueil)

    def __getattr__(self, nom: str):
        if nom.startswith("_"):
            raise AttributeError(nom)
        if nom in FONCTIONS:
            return lambda *a, **k: self._appeler(nom, a, k)
        if self._f is None:
            self._ouvrir()
        if nom in self._constantes:
            return self._constantes[nom]
        raise AttributeError(nom)

    def _appeler(self, nom: str, a: tuple, k: dict):
        if self._f is None:
            self._ouvrir()
        a = [int(x.timestamp()) if isinstance(x, datetime) else x for x in a]
        try:
            self._f.write(json.dumps({"f": nom, "a": a, "k": k}).encode() + b"\n")
            self._f.flush()
            ligne = self._f.readline()
            if not ligne:
                raise OSError("connexion fermée")
        except OSError as e:
            # on ne renvoie jamais une demande : un ordre pourrait partir deux fois
            self._f = None
            raise ConnectionError(f"Pont MT5 coupé : {e}") from None
        r = json.loads(ligne)
        if "e" in r:
            raise RuntimeError(r["e"])
        return decoder(r["r"])


if __name__ == "__main__":
    import MetaTrader5
    chemin = Path(sys.argv[1] if len(sys.argv) > 1 else "state/pont.cle")
    chemin.parent.mkdir(parents=True, exist_ok=True)
    secret = secrets.token_hex(24)
    chemin.touch(mode=0o600)
    chemin.write_text(secret)
    print(f"Pont MT5 prêt sur 127.0.0.1:{PORT}. Laisse cette fenêtre ouverte.")
    creer_serveur(MetaTrader5, secret).serve_forever()
