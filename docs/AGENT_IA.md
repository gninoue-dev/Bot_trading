# L'agent IA

Une IA (Claude par défaut) fait tourner un plan de trading écrit d'avance. Le code lui sert d'yeux, de bras et de freins.

```
prix de tout le marché → plan de trading → IA → contrôle → compte simulé ou MetaTrader 5
                                                      ↓
                                          journal et tableau de bord
```

> **Aucun bot ne peut faire grimper un compte indéfiniment.** Une IA peut se tromper, plusieurs fois de suite. Elle n'a pas pu être testée sur le passé : elle connaît déjà l'histoire des marchés, le résultat serait faussé. La seule preuve valable est une longue période en simulation puis en démo. Ne risque que l'argent que tu peux perdre.

## Le plan de trading

L'IA ne trade pas au feeling. Le plan est écrit d'avance dans `goldbot/agent/plan.py` et l'IA est le cerveau qui le fait tourner : elle lit les signaux, confirme ou écarte un trade, choisit la taille, explique. Elle ne peut pas ouvrir un trade hors du plan. Les stops et les sorties sont exécutés par le code, même si l'IA est en panne.

| Marché | Stratégie publique | Entrée | Sortie |
|---|---|---|---|
| Or, argent, BTC, ETH, SOL, XRP | Tortues (achat seul) | clôture au plus haut de 55 jours | plus bas de 20 jours |
| US500, NAS100, US30 | RSI-2 de Larry Connors | repli brutal (RSI 2 jours sous 10) au-dessus de la moyenne 200 jours | clôture au-dessus de la moyenne 5 jours, ou stop à 3 ATR |
| 28 paires de devises, pétrole | aucune | surveillés, non tradés | |

### Résultat du banc d'essai

`goldbot agent tester` rejoue le plan jour par jour, avec écart achat/vente, frais de nuit, trous de prix et les mêmes freins que l'agent (1 % de risque par trade).

| Période | Trades | Gagnants | Gains / pertes | Par an | Pire baisse |
|---|---|---|---|---|---|
| 2006 à 2019 (choix des stratégies) | 430 | 66 % | 2,16 | +5,5 % | -10,6 % |
| 2020 à décembre 2026 (vérification) | 240 | 62 % | 2,61 | +12,6 % | -11,2 % |

À lire avec prudence :
- Une grande partie du gain depuis 2020 vient des cryptos, qui ont énormément monté. Rien ne dit que ça recommencera.
- Ces cryptos ont été choisies parce qu'elles existent encore aujourd'hui, ce qui embellit le passé.
- 2022 a fini à -4 %. Les pertes de plusieurs mois sont normales.
- Seul le plan est rejoué, pas l'IA.
- Or, argent et cryptos donnent peu de trades (17 à 25 chacun depuis 2020), et ETH, SOL et XRP n'ont presque pas de passé avant 2020 : leur résultat est moins solide que celui des indices.

### Avec combien commencer ?

Un courtier impose un lot minimum. Si ce lot risque plus de 1 % du capital, le bot refuse le trade. Depuis 2020, avec les lots minimums habituels :

| Départ | Compte cent (lots 100 fois plus petits) | Compte standard |
|---|---|---|
| 50 $ | 149 trades, 50 $ -> 103 $, pire baisse -10,2 % | aucun trade possible |
| 100 $ | 237 trades, 100 $ -> 232 $, pire baisse -11,1 % | aucun trade possible |
| 500 $ | 242 trades, 500 $ -> 1 002 $, pire baisse -9,6 % | 13 trades seulement |
| 1 000 $ | 241 trades, 1 000 $ -> 2 018 $, pire baisse -10,8 % | 54 trades |

- **Petit capital = compte cent**, à demander au courtier. Vérifie qu'il y propose l'or, les indices et les cryptos : ce n'est pas toujours le cas.
- **Avec 50 $, le gain est de quelques dollars par an.** Un abonnement IA payant coûte plus que ça : prends une IA gratuite (DeepSeek par OpenCode, ou locale).
- L'interface affiche « Actifs à ta portée » d'après les vrais lots de ton compte.

### Ce qui a été testé et rejeté

- **16 marchés sur 17 candidats.** Pour entrer, un marché doit gagner avant 2020 et depuis (gains / pertes d'au moins 1,1, 20 trades par période), tenir avec des frais plus élevés et améliorer l'ensemble. Seul US30 a réussi. Refusés : indices européens et asiatiques, US2000 (pas assez de passé), platine, palladium, gaz, WTI, obligations. Cuivre et Brent gagnent sur les deux périodes, mais avec trop peu de trades.
- **Chaîne de Markov à 4 états avec seuil de confiance à 80 %** (vue sur TikTok, « 250 $ → 5 184 $ en 14 h ») : -10 % par an en H4 avec 41 % de baisse, -61 % par an en H1. Pas mieux que pile ou face.
- **Devises** : Tortues, momentum 12 mois, moyenne 200 jours, croisement 50/200, RSI-2 et Bollinger. Aucune ne gagne nettement après frais.
- **Plan du livre Forexagone** (moyenne 100 jours, RSI, SAR parabolique) : excellent en apparence sur les devises, mais c'était un défaut des clôtures journalières de Yahoo. Avec des jours refaits à partir des heures, il perd.

Du livre, l'agent garde la note de santé **TSSF** : calculée sur les 50 derniers trades (à partir de 20), elle divise le risque par deux quand elle passe sous 1.

## L'interface

Linux : `./lancer.sh`. Windows : double-clic sur `lancer.bat`. La première fois, le lanceur installe ce qu'il faut (Python 3.11 ou plus requis), puis la page s'ouvre sur `http://127.0.0.1:8777`. Elle n'est visible que depuis ce PC.

![La salle de trading](salle.png)

1. **Connecter mon IA** : choisis Claude, ChatGPT, Gemini, DeepSeek… Le bot lui pose une petite question pour vérifier que ton compte répond. Le personnage du centre change avec elle.
2. **Démarrer** : l'agent passe toutes les heures. Il ne réveille l'IA que s'il y a un signal, ou toutes les 6 heures.

- **Les pièces** : l'arc autour d'une pièce montre à quel point elle est proche d'un signal ; il devient jaune quand le signal est là. Un clic affiche ses bougies.
- **Les éclairs** relient les positions ouvertes, verts si elles gagnent, rouges sinon.
- **Le cercle vert** se remplit jusqu'au prochain passage.
- L'agent démarre **en pause**. Fermer une position ou tout arrêter marche aussi pendant que l'IA réfléchit.

Ferme la fenêtre du bot pour l'arrêter. En simulation, les stops touchés entre-temps sont comptés au prochain lancement ; sur MT5, c'est le courtier qui les garde.

## Commandes

| Commande | Effet |
|---|---|
| `goldbot agent interface` | ouvre l'interface |
| `goldbot agent tester` | rejoue le plan sur 20 ans de prix |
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
- Seulement les trades prévus par le plan. Stop obligatoire, qui ne peut que se rapprocher du prix.
- Deux positions au plus qui parient sur la même devise dans le même sens.
- -3 % dans la journée : tout est fermé jusqu'au lendemain. -12 % depuis le plus haut : tout est fermé et l'agent s'arrête.
- Si l'IA est en panne ou répond mal, aucun ordre ne part.

Un trou de prix (week-end, annonce) peut dépasser un stop : la perte peut alors être plus grande que prévu.

## Passer sur MetaTrader 5

Dans l'interface, choisis **Compte : MetaTrader 5**, ou écris `mode = "mt5"` dans les réglages. L'agent surveille tout ce que ton courtier propose, trade les actifs du plan qu'il y trouve, et ne touche jamais tes trades manuels.

**Windows** : ouvre MetaTrader 5, connecte-toi à ton compte démo et active « Algo Trading ». C'est tout.

**Linux** : MetaTrader 5 n'a pas de version Linux, il tourne dans Wine et le bot lui parle par un pont. Prévois environ 5 Go libres.

1. Installe Wine et MetaTrader 5 (script officiel : <https://www.metatrader5.com/en/terminal/help/start_advanced/install_linux>), puis connecte ton compte démo et active « Algo Trading ».
2. Installe le Python de Windows (<https://www.python.org/downloads/windows/>) dans le même Wine, puis : `wine python -m pip install MetaTrader5`
3. À chaque session, depuis le dossier du bot : `wine python goldbot/agent/pont_mt5.py state/pont.cle`
4. Dans `config/agent.toml`, section `[mt5]` : `pont = "127.0.0.1:18812"` et `pont_cle = "state/pont.cle"`

Le pont a été testé avec un faux terminal, pas encore avec un vrai MetaTrader sous Wine.

Il refuse tout compte qui n'est pas démo. Le compte réel demande `compte_reel = true` dans `config/agent.toml`, puis une confirmation au lancement : cette décision n'appartient qu'à toi. Avec un petit capital, beaucoup de trades seront refusés, car le lot minimum risquerait plus de 1 %.

## Limites de la simulation

Prix Yahoo Finance, parfois en retard de quelques minutes. L'écart achat/vente est estimé, et le compte fictif ne compte pas les frais de nuit (swaps), alors que le banc d'essai les compte.
