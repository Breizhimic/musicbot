# Mapping ambiance → musique (mode réactif) — à ajuster ensemble

Tous les réglages ci-dessous sont visibles en direct avec `musicbot reactive --debug`.

## 1. Mesures extraites du micro (`reactive/features.py`, blocs de 0,25 s)

| Mesure | Calcul | Sert à |
|---|---|---|
| niveau | RMS dBFS, moins la musique captée (calibration), moins le plancher de bruit | activité |
| onsets/s | pics de flux spectral (seuil adaptatif, 100 ms réfractaire) | activité (pas, portes, vaisselle, rires) |
| bande voix | part d'énergie 300-3400 Hz (pondérée par trame) | voix |
| modulation syllabique | énergie 3-8 Hz de l'enveloppe de la bande voix | voix |
| platitude | bruit (1) vs tonal (0) | voix (écarte ventilation, pluie) |
| périodicité / BPM | autocorrélation des onsets sur 8 s (60-180 BPM) | rythme dans la pièce |
| brillance | centroïde spectral | brillance musicale (miroir) |

## 2. Ambiance lissée (`reactive/ambience.py`)

| Grandeur | Formule | Lissage |
|---|---|---|
| activité | 0,55·niveau/25 dB + 0,30·onsets/3 + 0,15·rythme | 6 s |
| voix | bande voix × modulation × (1 − platitude) × niveau × (1 − part musique) | montée 0,8 s / descente 3 s |
| scène | silence · calme · conversation · animé · fête | affichage/debug |

Plancher de bruit : descend en 1,5 s, remonte de 3 dB/min, gelé quand la musique domine le micro.

## 3. Énergie visée (`reactive/mapper.py`)

| Stratégie | Formule | Silence | Pièce très animée |
|---|---|---|---|
| `mirror` | 0,10 + 0,85 × activité | 0,10 (ambient) | 0,95 (intense) |
| `compensate` | 0,65 − 0,50 × activité | 0,65 (active, « remplit ») | 0,15 (ambient, apaise) |

## 4. Deux échelles de temps

**Structurel : palettes** (`reactive/palettes.py`). Changement par crossfade de 4 mesures.
Il faut dépasser la frontière d'au moins 0,05 et y rester `--hold` secondes (10 par défaut).

| Énergie | fantasy | cyberpunk |
|---|---|---|
| < 0,30 ambient | Clairière endormie — 62 BPM, D lydien, cordes lentes, célesta, voix | Néons sous la pluie — 70 BPM, F éolien, glass pad, pluie, cloche FM |
| 0,30-0,52 gentle | Sentier des fées — 80 BPM, D dorien, harpe, flûte, violoncelle | Bar du district 9 — 84 BPM, F dorien, FM keys, 808 halftime swing |
| 0,52-0,75 active | Route des marchands — 108 BPM, G mixolydien, gigue 3/4, guitare, violon | Autoroute holographique — 112 BPM, E éolien, four-on-the-floor, sidechain |
| ≥ 0,75 intense | Charge des gardiens — 138 BPM, A éolien, cuivres, chœur, taikos | Intrusion ICE — 148 BPM, F phrygien, breakbeat, reese, kit industriel |

Remplacer une palette sans toucher au code : `musicbot preset save reactive_fantasy_gentle --from-json ...`
(ou générer par prompt puis `--save reactive_cyberpunk_intense`).

**Continu : morphing** (au plus toutes les 2 s, si l'énergie bouge de plus de 0,03).

| Paramètre | Règle |
|---|---|
| energy | palette + 0,8 × écart |
| density | palette + 0,7 × écart |
| tempo | palette × (1 ± 4,5 %) ; en `mirror`, se cale sur le BPM détecté si périodicité > 0,5 |
| brightness | 70 % palette + 30 % brillance de la pièce (`mirror`) |
| voix détectée | ducking jusqu'à −9 dB (immédiat), lead et cloches jusqu'à −70 % de volume et −50 % de densité, densité globale −0,2 |

## 5. Essais réels (15/09/2026) : micro BIRO UM1, enceinte JBL Charge 5 en Bluetooth

**Calibration** : retard total 530 ms (180 ms annoncées par le pilote MME + 350 ms Bluetooth et air).
Gain de fuite 0,0018. Salves −45 dB au micro contre −54 dB de fond. Corrélation 0,77.

| Session | Réglage | Observé |
|---|---|---|
| 1 | fantasy / mirror (avant corrections) | Plancher faussé par le 1er bloc micro vide (−84 dB), la pièce calme paraissait « animée ». Musique bloquée en `active`, voix fantôme 0,3-0,6 (harpe/flûte prises pour de la parole). |
| 2 | fantasy / mirror (corrigé) | Calme : activité 0,06-0,19, `ambient`, pas de ducking. Activité (pics −25 dB) : activité 0,45, voix 0,35, ducking −6 dB, crossfade vers `gentle` à 115 s, retour `ambient` à 155 s. Parole finale : voix 0,70. 0 sous-alimentation. |
| 3 | cyberpunk / compensate | Pièce calme : la musique « remplit » (`gentle` → `active` à 45 s). Bruit : énergie en baisse. 0 sous-alimentation. |

Corrections issues de ces essais :
- **Horodatage** au compteur d'échantillons (micro et sortie), car MME livre les blocs par rafales.
- **Plancher** initialisé depuis la calibration ; les blocs de démarrage vides sont ignorés.
- **Gain de fuite adaptatif** : bas percentile sur 30 s, borné entre 0,5× et 8× la calibration. Le bruit rose de calibration sous-estime la fuite d'une vraie musique, surtout riche en kick.
- **Voix** : il faut au moins 6 dB au-dessus du fond, et le score est pénalisé quand la musique domine le micro.

Journaux JSONL (1 ligne/s) : `exports/reactive_logs/`, via `musicbot reactive --log fichier.jsonl`.

Limite restante : en session 3, après un passage vers une palette plus chargée en basses, il a fallu environ 60 s pour réapprendre la fuite.
Pendant ce temps, une partie de la musique a compté comme activité. La fenêtre d'apprentissage est passée de 60 à 30 s depuis, **non re-mesuré**.

## 6. Enceinte Bluetooth dans la même pièce : calibration obligatoire

Sans calibration, le micro entend la musique et la prend pour de l'ambiance. En `mirror`, ça fait une boucle de rétroaction : musique forte → pièce « animée » → musique encore plus forte.
`musicbot calibrate --input USB --output <enceinte>` : salves de bruit rose, mesure du retard (Bluetooth ≈ 150-300 ms) et du gain de fuite.
À refaire si le volume de l'enceinte ou la place du micro change.

## Questions ouvertes pour le prochain réglage

1. En `mirror`, faut-il que la musique **baisse** quand on parle (ducking actuel) ou garde son niveau ?
2. Seuil `--hold` : 10 s pour changer de palette, trop réactif ou trop lent pour ton salon ?
3. Une conversation calme doit-elle compter comme « activité » (aujourd'hui oui, via le niveau) ?
4. Faut-il un couvre-feu (plafond d'énergie selon l'heure) ?
