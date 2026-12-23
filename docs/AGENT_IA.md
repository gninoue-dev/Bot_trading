# L'agent IA

Une IA (Claude par défaut) prend les décisions d'un compte de trading : quoi ouvrir, quand fermer, où placer le stop. Le code lui sert d'yeux, de bras et de freins.

```
prix de tout le marché → fiches techniques → IA → contrôle → compte simulé ou MetaTrader 5
                                                      ↓
                                          journal et tableau de bord
```

> **Aucun bot ne peut faire grimper un compte indéfiniment.** Une IA peut se tromper, plusieurs fois de suite. Elle n'a pas pu être testée sur le passé : elle connaît déjà l'histoire des marchés, le résultat serait faussé. La seule preuve valable est une longue période en simulation puis en démo. Ne risque que l'argent que tu peux perdre.

## L'interface

Linux : `./lancer.sh`. Windows : double-clic sur `lancer.bat`. La première fois, le lanceur installe ce qu'il faut (Python 3.11 ou plus requis), puis la page s'ouvre sur `http://127.0.0.1:8777`. Elle n'est visible que depuis ce PC.

![La pieuvre et les devises](pieuvre.png)

- **La pieuvre** parcourt le marché avec ses tentacules pendant une analyse. Ensuite, deux tentacules tiennent chaque position, une par devise : vert si elle gagne, corail si elle perd.
- **Les pièces** montent ou descendent selon leur variation moyenne sur 5 jours. Clique sur une pièce pour voir ses paires.
- **À gauche**, le capital, les gains et les pertes. **À droite**, les positions, la réflexion de l'IA et les ordres envoyés au courtier.
- L'agent démarre **en pause**. Fermer une position ou tout arrêter marche aussi pendant que l'IA réfléchit.

Ferme la fenêtre du bot pour l'arrêter. En simulation, les stops touchés entre-temps sont comptés au prochain lancement ; sur MT5, c'est le courtier qui les garde.

## Commandes

| Commande | Effet |
|---|---|
| `goldbot agent interface` | ouvre l'interface |
| `goldbot agent scan` | affiche tous les actifs ouverts, du plus au moins intéressant |
| `goldbot agent une-fois` | une analyse complète, avec décisions |
| `goldbot agent tourner` | tourne sans arrêt : une analyse par heure, freins vérifiés toutes les 5 minutes |
| `goldbot agent statut` | capital, bilan et tableau de bord |
| `goldbot agent reprendre` | relance après un arrêt d'urgence |

Le PC doit rester allumé et connecté. Réglages : copier `config/agent.example.toml` en `config/agent.toml`.

## Choisir le cerveau

Pas de clé API : l'agent lance l'outil de l'IA avec le compte auquel tu es déjà connecté.

| `ia =` | Outil à installer | Essayé |
|---|---|---|
| `claude` | Claude Code | oui |
| `deepseek`, `opencode` | opencode | oui |
| `gemini` | Gemini CLI | non |
| `chatgpt` | Codex CLI | non |
| `local` | Ollama, tout reste sur le PC | non |

Une autre IA : `commande = ["programme", "option"]`. Elle lit la demande sur son entrée et répond en JSON. Chaque analyse consomme le quota de ton abonnement.

## Les freins

L'IA propose, `controle.py` décide si c'est permis. Elle ne peut pas changer ces règles.

- 1 % du capital risqué par trade, 3 % en tout, 4 positions au plus.
- Stop obligatoire, qui ne peut que se rapprocher du prix. Gain visé d'au moins 1,5 fois le risque.
- Deux positions au plus qui parient sur la même devise dans le même sens.
- -3 % dans la journée : tout est fermé jusqu'au lendemain. -12 % depuis le plus haut : tout est fermé et l'agent s'arrête.
- Si l'IA est en panne ou répond mal, aucun ordre ne part.

Un trou de prix (week-end, annonce) peut dépasser un stop : la perte peut alors être plus grande que prévu.

## Passer sur MetaTrader 5

Dans l'interface, choisis **Compte : MetaTrader 5**, ou écris `mode = "mt5"` dans les réglages. L'agent prend toutes les paires de devises, métaux, indices et cryptos que ton courtier propose, et ne touche jamais tes trades manuels.

**Windows** : ouvre MetaTrader 5, connecte-toi à ton compte démo et active « Algo Trading ». C'est tout.

**Linux** : MetaTrader 5 n'a pas de version Linux, il tourne dans Wine et le bot lui parle par un pont. Prévois environ 5 Go libres.

1. Installe Wine et MetaTrader 5 (script officiel : <https://www.metatrader5.com/en/terminal/help/start_advanced/install_linux>), puis connecte ton compte démo et active « Algo Trading ».
2. Installe le Python de Windows (<https://www.python.org/downloads/windows/>) dans le même Wine, puis : `wine python -m pip install MetaTrader5`
3. À chaque session, depuis le dossier du bot : `wine python goldbot/agent/pont_mt5.py state/pont.cle`
4. Dans `config/agent.toml`, section `[mt5]` : `pont = "127.0.0.1:18812"` et `pont_cle = "state/pont.cle"`

Le pont a été testé avec un faux terminal, pas encore avec un vrai MetaTrader sous Wine.

Il refuse tout compte qui n'est pas démo. Le compte réel demande `compte_reel = true` dans `config/agent.toml`, puis une confirmation au lancement : cette décision n'appartient qu'à toi. Avec un petit capital, beaucoup de trades seront refusés, car le lot minimum risquerait plus de 1 %.

## Limites de la simulation

Prix Yahoo Finance, parfois en retard de quelques minutes. L'écart achat/vente est estimé, et les frais de nuit (swaps) ne sont pas comptés.
