# MusicBot

Génération musicale procédurale **100 % locale et gratuite**, avec deux modes :

1. **Réactif** : écoute la pièce au micro et adapte la musique en temps réel.
2. **Prompt** : « thème d'exploration mystérieux façon RPG » → paramètres musicaux (LLM local Ollama) → piste
   exportée en boucle sans couture ou jouée en flux adaptatif.

Un seul moteur (compositeur à règles + synthé numpy + FluidSynth/soundfont) sert les deux modes.
Architecture : [docs/ARCHITECTURE.md](ARCHITECTURE.md) · API : [docs/API.md](API.md) ·
Mapping réactif : [docs/MAPPING.md](MAPPING.md) · Tests de prompts : [docs/PROMPT_TESTS.md](PROMPT_TESTS.md)

## Installation (Windows, déjà faite sur ce PC)

```
py -3.11 -m venv .venv
.venv\Scripts\pip install -e .[api]
```
Binaires locaux dans `third_party/` (non versionnés) :
- FluidSynth 2.6.0 win10-x64 → `third_party/fluidsynth/` ([releases](https://github.com/FluidSynth/fluidsynth/releases))
- GeneralUser GS → `third_party/soundfonts/GeneralUser-GS.sf2` ([dépôt](https://github.com/mrbumpy409/GeneralUser-GS))

Sans eux, tout fonctionne avec le synthé numpy (repli automatique, ou `--no-fluidsynth`).
Ollama : `qwen3.5:9b` par défaut (~12-15 s par prompt), `qwen2.5:7b` en secours. Sans Ollama : interprétation par mots-clés.
Matériel testé : micro USB BIRO UM1 + enceinte Bluetooth JBL Charge 5 (`config/settings.json` : `"input_device": "BIRO"`, `"output_device": "JBL"`).

Réglages : `config/settings.json` (optionnel) ou variables `MUSICBOT_<CHAMP>`, par exemple `MUSICBOT_OLLAMA_MODEL=qwen3:14b`.

## Application web (iPhone via Tailscale)

```
powershell -ExecutionPolicy Bypass -File tools\start_musicbot.ps1   # serveur sans fenêtre + publication Tailscale
powershell -ExecutionPolicy Bypass -File tools\stop_musicbot.ps1
```
- iPhone (Tailscale connecté) : **https://mon-pc.tailnet-xxxx.ts.net:8790**. Dans Safari : Partager → *Sur l'écran d'accueil*.
- Sur le PC : http://127.0.0.1:8790 ; journaux : `exports/server.err.log`.
- Publication tailnet uniquement (pas Funnel) ; retrait : `tailscale serve --https=8790 off`.
- **Démarrage automatique** : raccourci `MusicBot.lnk` dans le dossier Démarrage de Windows
  (`shell:startup`) → `tools\MusicBot en arriere-plan.vbs /demarrage` → attend 20 s puis lance `start_musicbot.ps1`
  sans fenêtre. Pour désactiver : supprimer ce raccourci.
- État poussé en temps réel par WebSocket (`wss://` via Tailscale).

Onglets :
- **Ambiance** : 9 styles (jazz, rock, pop, électro, lo-fi, classique, ambient, fantasy, cyberpunk).
  - *Réactif* : le micro règle l'intensité, en miroir ou en compensation, avec tableau de bord en direct.
  - *Manuel* : curseur d'intensité.
- **Créer** : description → `qwen3.5:9b` → écoute sur l'enceinte ou sur l'iPhone, enregistrement en preset, téléchargement WAV/MP3/OGG.
- **Bibliothèque** : presets et variations, effets ponctuels (victoire, danger…).
- **Réglages** : périphériques audio, calibration, état du système.

« Enceinte » joue sur le PC ; « iPhone » rend la boucle en WAV et la joue sur le téléphone (Web Audio, boucle exacte, écran allumé).

## Démarrage rapide (ligne de commande)

```
musicbot devices                                   # index/noms des micros et sorties
```

### Mode prompt

```
musicbot prompt "boss fight épique orchestral contre un dragon" --debug
musicbot prompt "ville cyberpunk la nuit sous la pluie" --export --format both --save cyber_pluie
musicbot prompt "taverne médiévale joyeuse" --no-llm --play           # sans LLM, écoute directe
musicbot render params.json --export exports/ma_piste.ogg              # rejouer un JSON de paramètres
```
`--debug` affiche la source, le modèle, la durée, les tokens, les corrections du validateur, tous les paramètres,
l'aperçu de composition (accords + contenu de chaque piste par mesure) et le JSON brut du LLM.

### Presets et variations (rappel instantané, sans LLM)

```
musicbot preset list
musicbot preset show fantasy_combat --debug        # affiche le temps de rappel (~1 ms)
musicbot preset vary fantasy_exploration -n 4 --strength 0.6 --export-all
musicbot preset export cyber_club --all --format ogg
musicbot play cyber_club --variation 2
```

### Musique adaptative (transitions événementielles)

```
musicbot live
live> play fantasy_exploration
live> play fantasy_combat crossfade 1
live> stinger victory fantasy_exploration
live> fade 4
musicbot demo-transitions fantasy_exploration fantasy_combat     # même chose rendue en WAV, sans carte son
```

### Mode réactif

```
musicbot calibrate --input USB --output "Nom enceinte BT"         # une fois, volume d'écoute réglé
musicbot reactive --style fantasy --strategy mirror --input USB --debug
musicbot reactive --style jazz --strategy compensate --hold 15 --log exports/reactive_logs/jazz.jsonl
```

### API locale

```
musicbot serve                  # http://127.0.0.1:8765/docs
musicbot serve --no-audio       # export et presets seulement
```

## Presets et extraits fournis

`presets/` : 8 presets (4 fantasy, 4 cyberpunk, qui sont aussi les palettes du mode réactif), plus des variations
pour `fantasy_exploration` et `cyber_club`. Extraits rendus dans `exports/samples/` (OGG bouclables, démos de transitions en WAV).

| Preset | Ambiance |
|---|---|
| `fantasy_sanctuary` | sanctuaire paisible, lydien, célesta |
| `fantasy_exploration` | forêt mystérieuse, dorien, harpe et flûte |
| `fantasy_tavern` | route/taverne, gigue 3/4, violon |
| `fantasy_combat` | combat épique, cuivres, chœur, taikos |
| `cyber_city_rain` | néons sous la pluie, ambient |
| `cyber_bar` | bar lounge louche, 808 halftime |
| `cyber_club` | autoroute holographique, four-on-the-floor |
| `cyber_hacking` | intrusion, breakbeat, kit industriel |

## Tests

```
.venv\Scripts\python -m unittest discover -s tests -v
musicbot test-prompts --models qwen2.5:7b,qwen3:14b --render
```
21 tests : validation, déterminisme, périodicité exacte de la boucle (synthé et FluidSynth), transitions sans clic,
presets/variations, heuristique, analyse audio sur signaux synthétiques (silence, rythme 120 BPM, voix, compensation
de fuite), hystérésis et ducking du mapper.

## Arborescence

```
musicbot/
  params.py theory.py instruments.py composer.py render.py export.py player.py presets.py debug.py cli.py
  synth/     numpy_synth.py drums.py fluid.py fx.py
  prompt/    interpreter.py system_prompt.py heuristic.py testset.py
  reactive/  capture.py features.py ambience.py palettes.py mapper.py calibrate.py controller.py
  api/       server.py
config/      events.json (événements de jeu → actions musicales), settings.json, calibration.json
presets/     *.json
docs/        ARCHITECTURE.md API.md MAPPING.md PROMPT_TESTS.md
tests/       test_engine.py test_reactive.py
tools/       make_samples.py
```
