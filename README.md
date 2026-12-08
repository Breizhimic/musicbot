# MusicBot

Génération musicale procédurale, entièrement locale. Deux modes partagent le
même moteur :

1. **Réactif** : le bot écoute la pièce au micro et adapte la musique en temps réel.
2. **Prompt** : une description (« thème d'exploration mystérieux façon RPG »)
   est traduite en paramètres musicaux par un LLM local, puis jouée en flux
   adaptatif ou exportée en boucle sans couture.

<img src="docs/apercu.png" alt="Application web, choix de l'ambiance" width="420">

## Fonctionnalités

- Neuf styles : jazz, rock, pop, électro, lo-fi, classique, ambient, fantasy, cyberpunk.
- Compositeur à règles (accords, structure, pistes) et synthèse par NumPy ou
  FluidSynth avec une banque de sons General MIDI.
- Presets rappelables instantanément, sans LLM, et variations.
- Musique adaptative : transitions déclenchées par des événements (combat, exploration...).
- Validation des paramètres produits par le LLM, avec repli par mots-clés sans Ollama.
- Application web pilotable depuis le téléphone, état poussé par WebSocket.
- API locale pour piloter la musique depuis un autre programme, un jeu par exemple.

## Architecture

```
prompt ─► LLM local (Ollama) ─► paramètres validés ─┐
                                                     ├─► compositeur ─► synthé (NumPy / FluidSynth) ─► sortie audio ou export
micro ─► analyse du niveau sonore ─► intensité ─────┘
```

## Stack

Python, NumPy, SciPy, sounddevice, FluidSynth, Ollama, FastAPI, WebSocket.

## Installation

```powershell
py -3.11 -m venv .venv
.venv\Scripts\pip install -e .[api]
```

FluidSynth et la banque de sons GeneralUser GS sont optionnels, à placer dans
`third_party/` (liens dans [docs/GUIDE.md](docs/GUIDE.md)). Sans eux, le synthé
NumPy prend le relais.

## Utilisation

```powershell
musicbot prompt "ville cyberpunk la nuit sous la pluie" --export --format both
musicbot prompt "taverne médiévale joyeuse" --no-llm --play
```

## Tests

```powershell
.venv\Scripts\python -m pytest tests
```

## Documentation

- [docs/GUIDE.md](docs/GUIDE.md) : utilisation complète
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/API.md](docs/API.md),
  [docs/MAPPING.md](docs/MAPPING.md) : moteur, API, mode réactif
