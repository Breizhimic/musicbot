"""Jeu de prompts de calibration (fantasy / cyberpunk / états de jeu) et génération du rapport."""
from __future__ import annotations

import time
from pathlib import Path

from ..config import EXPORTS_DIR, Settings
from ..export import export_audio, slug
from ..params import MusicParams
from .interpreter import PromptInterpreter

PROMPTS = [
    # Fantasy
    "thème d'exploration calme et mystérieux façon RPG dans une forêt elfique",
    "boss fight épique orchestral contre un dragon",
    "taverne médiévale joyeuse, musique de fête",
    "donjon sombre et oppressant, on entend l'eau goutter",
    "village paisible au lever du soleil",
    "menu principal d'un RPG fantasy, majestueux mais calme",
    "tension croissante avant une embuscade dans les bois",
    "sanctuaire magique rempli de cristaux lumineux",
    # Cyberpunk
    "ville cyberpunk la nuit sous la pluie, néons, mélancolique",
    "course-poursuite en moto dans une mégalopole futuriste",
    "piratage d'un serveur de corporation, stress et concentration",
    "bar clandestin cyberpunk, ambiance lounge un peu louche",
    "combat contre un boss cyborg, industriel et agressif",
    "menu principal synthwave rétro-futuriste",
    # Transverse
    "zone dangereuse, tension croissante",
    "écran de game over, triste",
]


def summarize(p: MusicParams) -> str:
    tracks = ", ".join(f"{t.role}={t.instrument}" for t in p.tracks)
    return (f"`{p.tempo:.0f} BPM {p.beats_per_bar}/4` `{p.key} {p.mode}` `{p.groove}` `{p.progression}` "
            f"`{p.dynamics}` swing {p.swing:.2f} · "
            f"énergie {p.energy:.2f} · tension {p.tension:.2f} · brillance {p.brightness:.2f} · densité {p.density:.2f} "
            f"· reverb {p.reverb:.2f} · delay {p.delay:.2f} · sidechain {p.sidechain:.2f} · "
            f"{p.loop_bars} mes. ({p.loop_bars * p.bar_seconds():.0f} s)<br>pistes : {tracks}")


def run_testset(settings: Settings, models: list[str], render: bool = False, out: Path | None = None,
                prompts: list[str] | None = None, log=print, use_llm: bool = True) -> Path:
    prompts = prompts or PROMPTS
    out = out or Path("docs/PROMPT_TESTS.md")
    if not use_llm:
        models = ["heuristique"]
    lines = ["# Tests d'interprétation de prompts", "",
             f"Généré le {time.strftime('%Y-%m-%d %H:%M')} — modèles : {', '.join(models)}.", "",
             "Chaque ligne : paramètres obtenus après validation (`validate`). « corrections » = champs que le "
             "validateur a dû rectifier (0 = sortie LLM directement exploitable).", ""]
    stats: dict[str, list[float]] = {m: [] for m in models}
    for model in models:
        it = PromptInterpreter(settings, model=model)
        lines += [f"## Modèle `{model}`", "", "| # | prompt | résultat | corrections | durée |", "|---|---|---|---|---|"]
        for i, prompt in enumerate(prompts, 1):
            res = it.interpret(prompt, seed=1000 + i, use_llm=use_llm)
            stats[model].append(res.elapsed_s)
            fixes = "; ".join(res.fixes) if res.fixes else "0"
            src = "" if res.source == "llm" or not use_llm else f" **(repli heuristique : {res.error[:80]})**"
            title = res.params.title.replace("|", "/")
            lines.append(f"| {i} | {prompt} | **{title}**{src}<br>{summarize(res.params)}<br>_{res.params.notes}_ "
                         f"| {fixes} | {res.elapsed_s:.1f} s |")
            st = res.stats
            log(f"({res.model or model}) {i}/{len(prompts)} {res.elapsed_s:.1f}s {res.source} "
                f"out={st.get('output_tokens', '?')} tok/{st.get('output_s', '?')}s load={st.get('load_s', '?')}s - {prompt}")
            if render:
                dest = EXPORTS_DIR / "prompt_tests" / slug(model) / f"{i:02d}_{slug(prompt)}"
                export_audio(res.params, settings, dest, fmt="ogg")
        lines.append("")
    lines += ["## Latence", "", "| modèle | 1er appel (chargement) | médiane suivants |", "|---|---|---|"]
    for model, times in stats.items():
        rest = sorted(times[1:]) or [0.0]
        lines.append(f"| `{model}` | {times[0]:.1f} s | {rest[len(rest) // 2]:.1f} s |")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
