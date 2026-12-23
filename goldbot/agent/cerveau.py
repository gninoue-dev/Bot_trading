"""Le cerveau : n'importe quelle IA qui se lance dans un terminal, avec son propre abonnement et sans clé API.

L'IA reçoit un texte sur son entrée et répond par un objet JSON. Elle n'a aucun outil : elle ne touche jamais
au compte directement, elle propose, et controle.py vérifie chaque proposition.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

SCHEMA = {
    "type": "object", "required": ["analyse", "actions"], "additionalProperties": False,
    "properties": {
        "analyse": {"type": "string"},
        "actions": {"type": "array", "items": {
            "type": "object", "required": ["type", "symbole", "risque_pct", "raison"], "additionalProperties": False,
            "properties": {"type": {"type": "string", "enum": ["ouvrir"]}, "symbole": {"type": "string"},
                           "risque_pct": {"type": "number"}, "raison": {"type": "string"}}}}}}

# {modele} est retiré avec son option quand aucun modèle n'est choisi
COMMANDES = {
    "claude": ["claude", "-p", "--output-format", "json", "--tools", "", "--setting-sources", "", "--strict-mcp-config",
               "--no-session-persistence", "--json-schema", json.dumps(SCHEMA), "--model", "{modele}"],
    "gemini": ["gemini", "--output-format", "json", "-m", "{modele}"],
    "chatgpt": ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "-m", "{modele}", "-"],
    "opencode": ["opencode", "run", "-m", "{modele}"],
    "deepseek": ["opencode", "run", "-m", "{modele}"],
    "local": ["ollama", "run", "{modele}"],
}
# Pour connecter chaque IA : ce que l'utilisateur installe et tape une seule fois
CONNEXION = {"claude": "npm install -g @anthropic-ai/claude-code, puis : claude auth login",
             "chatgpt": "npm install -g @openai/codex, puis : codex login",
             "gemini": "npm install -g @google/gemini-cli, puis : gemini",
             "deepseek": "npm install -g opencode-ai (gratuit, sans compte)",
             "opencode": "npm install -g opencode-ai, puis : opencode auth login",
             "local": "Ollama (ollama.com), puis : ollama pull deepseek-r1"}
MODELES = {"deepseek": "opencode/deepseek-v4.1-flash-free", "local": "deepseek-r1"}


def extraire(texte: str) -> dict:
    """Dernier objet JSON contenant « actions », même entouré de texte ou dans l'enveloppe d'un outil."""
    lecteur, trouve, i = json.JSONDecoder(), None, 0
    while (i := texte.find("{", i)) >= 0:
        try:
            o, i = lecteur.raw_decode(texte, i)
        except json.JSONDecodeError:
            i += 1
            continue
        if isinstance(o, dict):
            if isinstance(o.get("actions"), list):
                trouve = o
            else:
                for cle in ("structured_output", "result", "response"):
                    v = o.get(cle)
                    if isinstance(v, dict) and isinstance(v.get("actions"), list):
                        return v
                    if isinstance(v, str) and '"actions"' in v:
                        return extraire(v)
    if trouve is None:
        raise ValueError("l'IA n'a pas répondu avec le JSON demandé")
    return trouve


class Cerveau:
    def __init__(self, ia: str = "claude", modele: str = "", commande: list[str] | None = None, delai: int = 300):
        if not commande and ia not in COMMANDES:
            raise ValueError(f"IA inconnue : {ia}. Choix : {', '.join(COMMANDES)}, ou écris ta propre commande.")
        self.nom, self.delai = ia, delai
        modele = modele or MODELES.get(ia, "")
        self.commande: list[str] = []
        self.processus: subprocess.Popen | None = None
        for mot in commande or COMMANDES[ia]:
            if mot == "{modele}" and not modele:
                self.commande.pop()   # l'option -m sans valeur
            else:
                self.commande.append(mot.replace("{modele}", modele))

    def decider(self, demande: str) -> dict:
        exe = shutil.which(self.commande[0])
        if not exe:
            raise FileNotFoundError(f"« {self.commande[0]} » n'est pas installé sur ce PC")
        # Pas de clé API : l'outil utilise le compte avec lequel tu es connecté
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and k != "CLAUDECODE"}
        env["PYTHONUTF8"] = "1"   # Windows : une IA écrite en Python doit répondre avec les bons accents
        with tempfile.TemporaryDirectory() as vide:   # dossier vide : l'IA ne voit aucun fichier du projet
            p = self.processus = subprocess.Popen([exe, *self._arguments(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                  stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", cwd=vide, env=env)
            try:
                sortie, erreur = p.communicate(demande, timeout=self.delai)
            except subprocess.TimeoutExpired:
                p.kill()
                p.communicate()
                raise TimeoutError(f"{self.nom} n'a pas répondu en {self.delai} s") from None
            finally:
                self.processus = None
        if p.returncode:
            raise RuntimeError(f"{self.nom} a échoué : {(erreur or sortie).strip()[-300:]}")
        return extraire(sortie)

    def arreter(self) -> None:
        """Coupe une réflexion en cours."""
        if p := self.processus:
            if os.name == "nt":   # sous Windows, l'outil peut être un script qui lance un autre programme
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                p.kill()

    def _arguments(self, exe: str) -> list[str]:
        """Un script .cmd de Windows abîme les guillemets du schéma : on le retire, il est déjà dans la demande."""
        a = self.commande[1:]
        if exe.lower().endswith((".cmd", ".bat")) and "--json-schema" in a:
            i = a.index("--json-schema")
            a = a[:i] + a[i + 2:]
        return a
