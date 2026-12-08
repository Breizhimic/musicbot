# API locale MusicBot

Lancement : `tools\start_musicbot.ps1` (ou `musicbot serve`) → `http://127.0.0.1:8790`.
- Application web : `/`. API : `/api/...`. Doc Swagger : `/docs`.
- Tailnet : `https://mon-pc.tailnet-xxxx.ts.net:8790` (`tailscale serve`, accès réservé aux appareils du tailnet).
- `musicbot serve --no-audio` : génération et export seulement, sans lecture live.

Toute la lecture passe par un **service unique** (`musicbot/service.py`) : un seul flux audio, que la musique vienne
du mode réactif, du mode manuel, d'un preset ou d'une création. Démarrer un mode arrête proprement le précédent.

## État

| Méthode | Chemin | Réponse |
|---|---|---|
| GET | `/api/health` | `{ok, fluidsynth, ollama, model, audio}` |
| GET | `/api/status` | `{mode, source, volume, player{playing, tempo, key, bar, fading, underruns…}, reactive{running, ambience, decision…}, jobs, calibration}` |
| GET | `/api/styles` | 9 ambiances × 4 niveaux (`key, label, emoji, description, colors, bands[]`) |
| GET | `/api/vocab` | modes, grooves, progressions, stingers, instruments |
| WS | `/api/ws` | pousse `/api/status` 2×/s (aussi en `wss://` via Tailscale) ; accepte `{"type":"event","event":"combat_start"}` et répond `{"type":"ack"}`. Paquet `websockets` requis (extra `api`). Si le serveur redémarre, l'application interroge `/api/status` chaque seconde et retente le WebSocket toutes les 30 s. |

## Modes de lecture

| Méthode | Chemin | Corps | Effet |
|---|---|---|---|
| POST | `/api/reactive/start` | `{style, strategy: mirror\|compensate, hold_s, voice_ducking}` | micro → musique adaptative |
| POST | `/api/reactive/config` | mêmes champs, tous optionnels | changement à chaud (nouveau style = fondu) |
| POST | `/api/reactive/stop?bars=2` | – | arrêt + fondu de sortie |
| POST | `/api/manual/play` | `{style, energy: 0..1}` | mode non réactif ; appelé à chaque mouvement du curseur (morph ou fondu) |
| POST | `/api/live/play` | `{preset? + variation? \| creation? \| params?, transition: auto\|morph\|crossfade\|cut, bars}` | joue sur l'enceinte à la prochaine mesure |
| POST | `/api/live/stinger` | `{kind: victory\|defeat\|danger\|discovery\|impact, then?}` | phrase ponctuelle, puis preset `then` |
| POST | `/api/live/event` | `{event}` | action définie dans `config/events.json` |
| POST | `/api/live/stop?bars=2` | – | fondu de sortie |
| POST | `/api/live/volume` | `{volume: 0..1.3}` | volume de l'enceinte |

## Création par description (LLM local)

| Méthode | Chemin | Corps | Réponse |
|---|---|---|---|
| POST | `/api/create` | `{prompt, model?}` | tâche `{id, state: running}` (10-30 s) |
| GET | `/api/create/{id}` | – | `{state: running\|done\|error, result: {id, prompt, params, model, elapsed_s, fixes}}` |
| GET | `/api/creations` | – | 30 dernières créations (session du serveur) |
| POST | `/api/interpret` | `{prompt, model?, seed?, no_llm?}` | interprétation synchrone (usage script) |

## Fichiers, presets, réglages

| Méthode | Chemin | Corps | Réponse |
|---|---|---|---|
| POST | `/api/render` | `{preset?+variation? \| creation? \| style+energy? \| params?, format: wav\|mp3\|ogg, loop, cycles}` | `{file, url, duration_s, render_s}` |
| GET | `/api/files/{name}?download=true` | – | fichier audio |
| GET/POST | `/api/presets` | `{name, creation? \| params? \| prompt?, overwrite, tags}` | liste / preset créé |
| GET/DELETE | `/api/presets/{name}` | – | preset / suppression |
| POST | `/api/presets/{name}/variations` | `{count, strength}` | nouvelles variations |
| GET/POST | `/api/devices` | `{input, output}` (sous-chaîne du nom) | périphériques MME disponibles / enregistrement |
| GET | `/api/calibration` | – | dernière calibration |
| POST | `/api/calibrate` | – | lance la calibration (arrête la musique, ~12 s de bruit) ; suivi dans `/api/status` |

## Intégration jeu / animation (JS)

```js
const MUSIC = "https://mon-pc.tailnet-xxxx.ts.net:8790";   // ou http://127.0.0.1:8790 sur le PC

// Musique de fond exportée (boucle exacte avec Web Audio)
const r = await fetch(`${MUSIC}/api/render`, { method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ preset: "fantasy_exploration", format: "wav" }) }).then((res) => res.json());
const ctx = new AudioContext();
const buf = await ctx.decodeAudioData(await fetch(MUSIC + r.url).then((res) => res.arrayBuffer()));
const src = Object.assign(ctx.createBufferSource(), { buffer: buf, loop: true });
src.connect(ctx.destination); src.start();

// Musique adaptative jouée par le PC : le jeu n'envoie que des événements
const event = (name) => fetch(`${MUSIC}/api/live/event`, { method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ event: name }) });
event("combat_start");
```

`config/events.json` associe un nom d'événement à une action (preset + transition, stinger, arrêt) : changer l'ambiance
d'un jeu ne demande pas de toucher à son code.
