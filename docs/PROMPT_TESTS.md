# Tests d'interprétation de prompts

Jeu de 16 prompts (8 fantasy, 6 cyberpunk, 2 transverses) : `musicbot/prompt/testset.py`.
Rapport brut complet (paramètres obtenus pour chaque prompt × modèle) : [PROMPT_TESTS_llm.md](PROMPT_TESTS_llm.md).
Rendus audio de chaque résultat : `exports/prompt_tests/<modèle>/NN_<prompt>.ogg`.
Référence sans LLM : [PROMPT_TESTS_heuristique.md](PROMPT_TESTS_heuristique.md).

Mesuré le 15/09/2026, RTX 4080 Laptop 12 Go, GPU libre, prompt système corrigé (orchestral ≠ fourfloor).

## Synthèse

| Modèle | Réponses LLM valides | Instruments invalides corrigés | Pertinence (jugée) | Latence médiane | 1er appel |
|---|---|---|---|---|---|
| `qwen2.5:7b` | 16/16 | 3 | ~9/16 | 11,3 s | 16,6 s |
| **`qwen3.5:9b`** | 16/16 | 0 | **~15/16** | 16,7 s | 31,1 s |
| `qwen3:14b` | 16/16 | 0 | ~13/16 | 22,3 s | 35,3 s |

**Choix : `qwen3.5:9b` par défaut, `qwen2.5:7b` en secours** (`config.py`, `config/settings.json`).
Rappel : la latence LLM ne concerne que la création ; un preset sauvegardé se rappelle en ~1 ms.

La seule correction récurrente (`groove jig -> beats_per_bar 3`) est un ajustement automatique normal : la gigue est en 3 temps.

## Détail qualitatif

### `qwen3.5:9b` — retenu
- **Très justes** : dragon (145 BPM, marche, cuivres + chœur + kit orchestral), taverne (mixolydien, gigue, violon/guitare), donjon (60 BPM, harmonique mineur, drone + bruit pour l'eau, reverb 0,9, boucle 32 mesures), sanctuaire (lydien, glockenspiel, halo pad), pluie néon (halftime, glass pad, cloche FM, delay 0,4), poursuite (165 BPM breakbeat, supersaw), piratage (breakbeat, reese, tension chromatique), boss cyborg (kits industriels), menu synthwave (fourfloor, supersaw, delay 0,5), game over (65 BPM, violoncelle, piano).
- **Petits écarts** : pluie ajoutée à la forêt elfique ; basse reese un peu agressive pour le « lounge louche » ; mélange cordes/synthé pour « zone dangereuse » (défendable).

### `qwen3:14b`
- Bon dans l'ensemble, mais : gigue avec tambours pour « village paisible au lever du soleil », sitar sur la pluie cyberpunk, fourfloor 909 pour un lounge, halftime sans batterie.
- 30 % plus lent que `qwen3.5:9b` pour une pertinence inférieure.

### `qwen2.5:7b`
- Rapide, schéma respecté, mais peu varié : quasi la même formation (warm_pad_gm, sub_bass, fm_keys, saw_lead) sur tous les prompts cyberpunk.
- Erreurs nettes : gamme japonaise hirajoshi pour du synthwave, groove tribal pour un lounge, kit rock pour un menu « majestueux et calme », instruments invalides en percussion (timbale, chip_triangle).
- Utile en secours rapide seulement.

### Rappel : premier essai sur GPU partagé (avant correctif du prompt système)
« boss fight épique orchestral dans une cathédrale en ruines » → `qwen2.5:7b` avait choisi `fourfloor` (beat de club) et oublié le chœur.
Après correctif, les 3 modèles choisissent `march` pour le dragon orchestral, et aucun ne met de fourfloor sur un prompt orchestral.

## Relancer

```
musicbot test-prompts --models qwen3.5:9b --render
```
Les nouveaux rapports incluent aussi la mesure (3/4), la dynamique (`build` pour « tension croissante ») et le swing.
