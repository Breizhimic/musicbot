# Architecture MusicBot

Principe : **un seul moteur de génération**, piloté par un contrat unique `MusicParams`.
Deux pipelines d'entrée produisent ce contrat ; aucune logique de composition ou de synthèse n'est dupliquée.

```mermaid
flowchart LR
    subgraph IN1["Mode 1 — réactif"]
        MIC["Micro USB<br/>capture.py"] --> FEAT["Analyse<br/>features.py<br/>niveau · onsets · voix · rythme"]
        FEAT --> AMB["Ambiance lissée<br/>ambience.py<br/>plancher · compensation fuite"]
        CAL[("calibration.json<br/>retard + gain enceinte→micro")] -.-> AMB
        AMB --> MAP["Mapper<br/>mapper.py<br/>mirror / compensate<br/>palettes.py"]
    end

    subgraph IN2["Mode 2 — prompt"]
        TXT["« boss fight épique »"] --> LLM["Interpréteur<br/>interpreter.py<br/>Ollama + schéma JSON"]
        LLM -. "Ollama absent" .-> HEU["Heuristique<br/>heuristic.py"]
        PRE[("presets/*.json<br/>+ variations")]
    end

    MAP --> P{{"MusicParams<br/>params.py<br/>validate()"}}
    LLM --> P
    HEU --> P
    PRE -- "rappel ~1 ms" --> P
    P -- "save / vary" --> PRE

    subgraph ENGINE["Moteur partagé"]
        P --> COMP["Compositeur<br/>composer.py<br/>harmonie · motifs · grooves"]
        COMP -- "NoteEvent / mesure" --> REND["StreamRenderer<br/>render.py"]
        REND --> NS["Synthé numpy<br/>numpy_synth.py · drums.py"]
        REND --> FS["FluidSynth GM<br/>fluid.py + GeneralUser GS"]
        NS --> FX["Bus : sidechain · réverbe · delay<br/>fx.py"]
        FS --> FX
    end

    FX --> EXP["Export fichier<br/>export.py<br/>WAV/OGG bouclé · MIDI"]
    FX --> LIVE["Lecteur live<br/>player.py<br/>crossfade · morph · stinger · ducking"]
    LIVE --> OUT["Enceinte / casque"]

    STY[("styles.py<br/>9 ambiances × 4 niveaux")] --> MAP
    SVC["MusicService<br/>service.py<br/>un seul lecteur"] --> LIVE
    SVC --> MAP
    SVC --> LLM
    API["API FastAPI /api<br/>api/server.py"] --> SVC
    API --> PRE
    API --> EXP
    WEB["App PWA (web/)<br/>iPhone via tailscale serve"] <--> API
    GAME["Jeu / animation<br/>(JS, Godot…)"] <--> API
```

## Modules

| Module | Rôle |
|---|---|
| `params.py` | `MusicParams` / `TrackSpec`, bornes, `validate()` (corrige et journalise), `lerp_params()` (morphing), schéma JSON pour le LLM |
| `theory.py` | Modes (13), accords diatoniques, progressions par style, voice leading |
| `instruments.py` | 64 instruments logiques → programme GM (FluidSynth) et/ou patch numpy de repli |
| `composer.py` | Événements par mesure : pad, basse, arpège, lead à motifs (phrases AABA…), cloches, texture, batterie/percussions (10 grooves × 3 intensités + roulements), stingers |
| `synth/numpy_synth.py` | Oscillateurs PolyBLEP, supersaw, FM, ADSR, balayage de filtre, cache LRU borné (256 Mo) |
| `synth/drums.py` | 6 kits synthétisés (808, 909, industriel, cinématique/taiko, tribal, chiptune) |
| `synth/fluid.py` | FluidSynth piloté à l'échantillon près, sortie float, pool d'instances |
| `synth/fx.py` | Réverbe par convolution (RI synthétique), delay ping-pong synchronisé, limiteur doux |
| `render.py` | `StreamRenderer` : état continu entre mesures (queues, effets), morphing, rendu boucle sans couture |
| `export.py` | WAV / OGG (tags `LOOPSTART`/`LOOPLENGTH`), MIDI type 1 |
| `player.py` | Flux temps réel, transitions sur la mesure, stingers, ducking, historique de sortie (pour la compensation micro), `render_timeline()` hors ligne |
| `presets.py` | Presets JSON, cache mémoire, variations reproductibles |
| `prompt/` | Prompt système (livre de recettes fantasy/cyberpunk + catalogue), client Ollama, repli heuristique, jeu de prompts de test |
| `reactive/` | Capture, caractéristiques, ambiance, palettes, mapper, calibration, contrôleur |
| `debug.py` | Tableaux `rich` : paramètres, aperçu de composition, tableau de bord réactif |
| `styles.py` | 9 ambiances (jazz, rock, pop, électro, lo-fi, classique, ambient, fantasy, cyberpunk) × 4 niveaux d'énergie ; métadonnées d'interface |
| `service.py` | Service central : un seul `LivePlayer` partagé par réactif / manuel / presets / créations ; tâches LLM et calibration en arrière-plan |
| `api/server.py` | API `/api` + fichiers de l'application web (voir [API.md](API.md)) |
| `web/` | PWA vanilla JS (aucune étape de build) : `index.html`, `app.css`, `app.js`, `manifest.webmanifest`, `sw.js`, icônes générées par `tools/make_icons.py` |
| `cli.py` | Commandes `musicbot …` (voir README) |

## Décisions clés

**Boucle sans couture garantie par construction.** En mode export, chaque mesure est une fonction pure de
`(params, graine, position dans la boucle)`. Le rendu joue la boucle une fois « à blanc » puis garde la seconde
passe, qui contient déjà les queues de réverbe et de relâchement venues de la première : fin et début s'enchaînent
à l'échantillon près. Test : `test_seamless_loop_*` (écart entre deux cycles < 1e-5 en synthé numpy, ~1e-4 avec FluidSynth).

**FluidSynth aligné sur ses blocs de 64 échantillons.** FluidSynth applique les événements au bloc suivant ;
les mesures sont arrondies à un multiple de 64 (écart de tempo < 0,05 %) pour que la grille soit identique à chaque cycle.

**Transitions sur la mesure.** Les commandes live sont appliquées au début de la prochaine mesure rendue
(avance de ~1,2 s, confortable pour une enceinte Bluetooth) :
- `morph` : même structure (tonalité, mode, instruments) → les paramètres continus glissent sur N mesures ;
- `crossfade` : structure différente → nouveau flux démarré sur le temps fort, fondu à puissance constante sur N mesures ;
- `cut` : bascule sur la mesure avec micro-fondu de 50 ms (pas de clic) ;
- `auto` : `morph` si compatible, sinon `crossfade` ;
- stinger : phrase de 2 mesures superposée, musique atténuée de 4 dB avec rampe.

**Variations interchangeables.** Une variation conserve tempo, tonalité, mode, mesure, groove et longueur de boucle
(on peut enchaîner v1 → v3 sans rupture) et change graine, instruments de la même famille, densités, brillance.

**LLM = traducteur, pas compositeur.** Le LLM ne produit que ~40 champs JSON contraints par schéma (enums d'instruments,
de modes, de grooves). La musique elle-même est déterministe et instantanée. Rappel d'un preset : lecture JSON ~1 ms.

## Performances mesurées (Core Ultra 9 185H, sans GPU)

| Opération | Durée |
|---|---|
| Rendu d'une mesure (cache chaud) | 70 ms (synthé) — mesure de 2,1 à 3,9 s → 30× temps réel |
| Export boucle 16 mesures | 1 à 4,5 s |
| Rappel d'un preset | ~1 ms (API : 7 ms) |
| Interprétation LLM `qwen3.5:9b` (RTX 4080 Laptop) | médiane 16,7 s, 31 s au 1er appel (chargement) — voir PROMPT_TESTS.md |
| Mode réactif (BIRO UM1 + JBL Bluetooth) | 3 sessions, 0 sous-alimentation, tampon 1,2-4 s, transitions sur la mesure |

## Limites connues (V1)

- Détection de voix heuristique (bande 300-3400 Hz + modulation syllabique + platitude) : validée sur signaux
  synthétiques et en salon (voir MAPPING.md §5). Des instruments solistes proches de la voix (flûte, violon)
  peuvent encore la déclencher quand la compensation de fuite n'a pas fini de s'adapter.
- Pas de classification sémantique type YAMNet : non retenue en V1 (pas de runtime TFLite sous Windows, TensorFlow
  trop lourd). Point d'extension : `AmbienceTracker.update()` peut recevoir un score de classe supplémentaire.
- La compensation de fuite enceinte → micro est énergétique (pas d'annulation d'écho) : suffisante pour le niveau
  et l'activité, pas pour distinguer une voix chantée par la musique d'une vraie voix.
- Timbres GM limités à la soundfont GeneralUser GS (libre, 31 Mo) ; remplaçable via `soundfont` dans `config/settings.json`.
