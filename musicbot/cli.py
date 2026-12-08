"""Ligne de commande MusicBot. `musicbot --help` ou `python -m musicbot --help`."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from rich.console import Console

from .config import EXPORTS_DIR, load_settings

console = Console()


def _settings(args):
    s = load_settings()
    if getattr(args, "no_fluidsynth", False):
        s.use_fluidsynth = False
    if getattr(args, "output", None) is not None:
        s.output_device = args.output
    if getattr(args, "input", None) is not None:
        s.input_device = args.input
    return s


def _export_opts(p: argparse.ArgumentParser) -> None:
    p.add_argument("--export", nargs="?", const="", metavar="CHEMIN", help="exporter (chemin optionnel, défaut exports/)")
    p.add_argument("--format", choices=("wav", "ogg", "both"), default="wav")
    p.add_argument("--cycles", type=int, default=1, help="nombre de répétitions de la boucle dans le fichier")
    p.add_argument("--oneshot", action="store_true", help="rendu non bouclé avec fin en fondu")
    p.add_argument("--midi", action="store_true", help="exporter aussi un .mid (inspection DAW)")


def _do_export(params, settings, args) -> None:
    from .export import export_audio, export_midi, slug

    if args.export is None:
        return
    t0 = time.perf_counter()
    path = Path(args.export) if args.export else None
    files = export_audio(params, settings, path, args.format, loop=not args.oneshot, cycles=args.cycles)
    console.print(f"[green]exporté[/green] en {time.perf_counter() - t0:.1f} s : " + ", ".join(str(f) for f in files))
    if args.midi:
        base = path or EXPORTS_DIR / f"{slug(params.title or 'piste')}_s{params.seed}"
        console.print(f"[green]MIDI[/green] : {export_midi(params, base, args.cycles)}")


def _play_blocking(params, settings, seconds: float | None) -> None:
    from .player import LivePlayer

    player = LivePlayer(settings)
    player.start()
    player.play(params, "cut", name=params.title)
    console.print(f"lecture de « {params.title} » — Ctrl+C pour arrêter")
    try:
        t0 = time.monotonic()
        while seconds is None or time.monotonic() - t0 < seconds:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        player.stop()


# --- commandes ---
def cmd_devices(args) -> None:
    import sounddevice as sd

    console.print(sd.query_devices())
    console.print(f"défauts (entrée, sortie) : {sd.default.device}")
    console.print("[dim]Désigner un périphérique par index ou sous-chaîne du nom : --input USB --output 3[/dim]")


def cmd_prompt(args) -> None:
    from .debug import composition_view, interpretation_panel
    from .presets import PresetStore
    from .prompt import PromptInterpreter

    settings = _settings(args)
    interp = PromptInterpreter(settings, model=args.model).interpret(
        args.text, seed=args.seed, temperature=args.temperature, use_llm=not args.no_llm)
    if args.json:
        print(json.dumps(interp.params.to_dict(), indent=2, ensure_ascii=False))
    else:
        console.print(interpretation_panel(interp))
        if args.debug:
            console.print(composition_view(interp.params))
            if interp.raw:
                console.print("[dim]JSON brut du LLM :[/dim]", json.dumps(interp.raw, ensure_ascii=False))
    if args.save:
        preset = PresetStore().save(args.save, interp.params, interp.source_info(), overwrite=args.overwrite)
        console.print(f"[green]preset sauvegardé[/green] : {preset.name}")
    _do_export(interp.params, settings, args)
    if args.play:
        _play_blocking(interp.params, settings, args.seconds)


def cmd_render(args) -> None:
    from .debug import params_table
    from .params import MusicParams, validate

    settings = _settings(args)
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    params, fixes = validate(MusicParams.from_dict(data.get("params", data)))
    console.print(params_table(params))
    if fixes:
        console.print("[magenta]corrections :[/magenta] " + " ; ".join(fixes))
    if args.export is None:
        args.export = ""
    _do_export(params, settings, args)


def cmd_preset(args) -> None:
    from .debug import composition_view, params_table
    from .export import export_audio
    from .params import MusicParams
    from .presets import PresetStore

    store = PresetStore()
    settings = _settings(args)
    if args.action == "list":
        for p in store.list():
            src = p.source.get("prompt", "")
            console.print(f"[bold]{p.name}[/bold]  {p.params.tempo:.0f} BPM {p.params.key} {p.params.mode} "
                          f"{p.params.groove}  variations={len(p.variations)}  [dim]{src}[/dim]")
    elif args.action == "show":
        t0 = time.perf_counter()
        preset = store.load(args.name)
        params = preset.get_params(args.variation)
        dt = (time.perf_counter() - t0) * 1000
        console.print(params_table(params, f"{preset.name} (variation {args.variation or 0}) — rappel {dt:.1f} ms"))
        if preset.source:
            console.print(f"[dim]source : {preset.source}[/dim]")
        if args.debug:
            console.print(composition_view(params))
    elif args.action == "save":
        if not args.from_json:
            sys.exit("preset save : --from-json FICHIER requis (ou `musicbot prompt ... --save NOM`)")
        data = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
        params = MusicParams.from_dict(data.get("params", data))
        store.save(args.name, params, {"from": args.from_json}, overwrite=args.overwrite)
        console.print(f"[green]preset sauvegardé[/green] : {args.name}")
    elif args.action == "delete":
        store.delete(args.name)
        console.print(f"preset supprimé : {args.name}")
    elif args.action == "vary":
        new = store.add_variations(args.name, args.count, args.strength)
        for v in new:
            console.print(f"[bold]variation {v['id']}[/bold] : " + " ; ".join(v["changes"]))
        if args.export_all:
            preset = store.load(args.name)
            for v in new:
                dest = EXPORTS_DIR / args.name / f"{args.name}_v{v['id']}"
                files = export_audio(preset.get_params(v["id"]), settings, dest, args.format)
                console.print(f"  -> {', '.join(map(str, files))}")
    elif args.action == "export":
        preset = store.load(args.name)
        ids = [0] + [v["id"] for v in preset.variations] if args.all else [args.variation or 0]
        for vid in ids:
            dest = EXPORTS_DIR / args.name / (f"{args.name}_v{vid}" if vid else args.name)
            files = export_audio(preset.get_params(vid), settings, dest, args.format, cycles=args.cycles)
            console.print(f"[green]exporté[/green] : {', '.join(map(str, files))}")


def cmd_play(args) -> None:
    from .presets import PresetStore

    settings = _settings(args)
    params = PresetStore().load(args.name).get_params(args.variation)
    _play_blocking(params, settings, args.seconds)


def cmd_live(args) -> None:
    """Console interactive pour tester les transitions événementielles comme le ferait un jeu."""
    from .player import LivePlayer
    from .presets import PresetStore

    settings = _settings(args)
    store = PresetStore()
    player = LivePlayer(settings)
    player.start()
    console.print("commandes : play NOM[:VARIATION] [auto|morph|crossfade|cut] [MESURES] | stinger KIND [NOM] | "
                  "fade [MESURES] | duck DB | state | list | quit")
    try:
        while True:
            try:
                line = input("live> ").strip()
            except EOFError:
                break
            if not line:
                continue
            parts = line.split()
            try:
                if parts[0] in ("quit", "exit", "q"):
                    break
                if parts[0] == "list":
                    console.print(", ".join(p.name for p in store.list()))
                elif parts[0] == "play":
                    name, _, var = parts[1].partition(":")
                    params = store.load(name).get_params(int(var) if var else None)
                    tr = parts[2] if len(parts) > 2 else "auto"
                    bars = int(parts[3]) if len(parts) > 3 else 2
                    t0 = time.perf_counter()
                    player.play(params, tr, bars, name=parts[1])
                    console.print(f"[dim]commande envoyée en {(time.perf_counter() - t0) * 1000:.1f} ms, "
                                  f"effective à la prochaine mesure[/dim]")
                elif parts[0] == "stinger":
                    then = store.load(parts[2]).get_params() if len(parts) > 2 else None
                    player.stinger(parts[1], then)
                elif parts[0] == "fade":
                    player.fade_out(int(parts[1]) if len(parts) > 1 else 2)
                elif parts[0] == "duck":
                    player.set_duck(float(parts[1]))
                elif parts[0] == "state":
                    console.print(player.state())
                else:
                    console.print("[red]commande inconnue[/red]")
            except (IndexError, ValueError, KeyError, FileNotFoundError) as exc:
                console.print(f"[red]{exc}[/red]")
    finally:
        player.stop()


def cmd_demo_transitions(args) -> None:
    import soundfile as sf

    from .player import render_timeline
    from .presets import PresetStore
    from .render import master

    settings = _settings(args)
    store = PresetStore()
    a = store.load(args.a).get_params()
    b = store.load(args.b).get_params()
    script = {
        0: [lambda pl: pl.play(a, "cut", name=args.a)],
        6: [lambda pl: pl.play(b, args.transition, args.bars, name=args.b)],
        14: [lambda pl: pl.stinger(args.stinger)],
        18: [lambda pl: pl.play(a, "crossfade", 2, name=args.a)],
    }
    audio = master(render_timeline(settings, script, 26))
    out = Path(args.out or EXPORTS_DIR / f"demo_{args.a}_{args.b}.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out, audio, settings.sample_rate)
    console.print(f"[green]démo écrite[/green] : {out}  (A 6 mes. -> {args.transition} vers B -> stinger "
                  f"{args.stinger} mes. 14 -> retour A mes. 18)")


def cmd_reactive(args) -> None:
    from rich.live import Live

    from .debug import reactive_panel
    from .player import LivePlayer
    from .reactive.controller import ReactiveController

    settings = _settings(args)
    player = LivePlayer(settings)
    player.start()
    ctl = ReactiveController(settings, player, args.style, args.strategy, args.input, args.hold,
                             voice_ducking=not args.no_duck)
    console.print(f"mode réactif — style {args.style}, stratégie {args.strategy}, micro « {ctl.mic.name} » — Ctrl+C pour arrêter")
    if ctl.calibration.leak_gain <= 0:
        console.print("[yellow]Pas de calibration : la musique captée par le micro sera prise pour de l'ambiance. "
                      "Lancer `musicbot calibrate`.[/yellow]")
    log_file = open(args.log, "a", encoding="utf-8") if args.log else None
    t_start = time.monotonic()
    last_log = [0.0]

    def write_log(snap) -> None:
        if log_file and time.monotonic() - last_log[0] >= 1.0:
            last_log[0] = time.monotonic()
            d = snap["decision"]
            row = {"t": round(time.monotonic() - t_start, 2), "features": snap["features"], "ambience": snap["ambience"],
                   "tracker": snap.get("tracker", {}),
                   "band": d.band, "energy": round(d.energy, 3), "duck_db": round(d.duck_db, 1),
                   "tempo": round(d.params.tempo, 1), "density": round(d.params.density, 3),
                   "player": snap["player"], "action": snap["action"]}
            log_file.write(json.dumps(row, ensure_ascii=False) + "\n")
            log_file.flush()

    try:
        if args.debug:
            with Live(reactive_panel({}), console=console, refresh_per_second=4) as live:
                def update(snap):
                    write_log(snap)
                    live.update(reactive_panel(snap))
                ctl.run(args.seconds, on_update=update)
        else:
            last = [0.0]

            def status(snap):
                write_log(snap)
                if time.monotonic() - last[0] > 5:
                    last[0] = time.monotonic()
                    a, d, pl = snap["ambience"], snap["decision"], snap["player"]
                    console.print(f"{time.monotonic() - t_start:5.0f}s scène={a['scene']} niveau={a['level_db']:.1f}dB "
                                  f"activité={a['activity']:.2f} voix={a['voice']:.2f} musique={a['music_share']:.2f} "
                                  f"-> {d.band} énergie={d.energy:.2f} duck={d.duck_db:.1f} | {pl['playing']} "
                                  f"tampon={pl['queue_s']}s sous-alim={pl['underruns']}")
            ctl.run(args.seconds, on_update=status)
    except KeyboardInterrupt:
        pass
    finally:
        player.stop()
        if log_file:
            log_file.close()


def cmd_calibrate(args) -> None:
    from .reactive.calibrate import calibrate

    settings = _settings(args)
    calibrate(settings, args.input, args.output, level=args.level, log=console.print)


def cmd_serve(args) -> None:
    import uvicorn

    from .api.server import create_app

    settings = _settings(args)
    uvicorn.run(create_app(settings, audio=not args.no_audio), host=args.host or settings.api_host,
                port=args.port or settings.api_port, log_level="warning")


def cmd_test_prompts(args) -> None:
    from .prompt.testset import run_testset

    settings = _settings(args)
    models = args.models.split(",") if args.models else [settings.ollama_model]
    out = run_testset(settings, models, render=args.render, out=Path(args.out), log=console.print, use_llm=not args.no_llm)
    console.print(f"[green]rapport[/green] : {out}")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="musicbot", description="Génération musicale procédurale locale")
    ap.add_argument("--no-fluidsynth", action="store_true", help="forcer le synthé numpy (sans soundfont)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("devices", help="lister les périphériques audio").set_defaults(func=cmd_devices)

    p = sub.add_parser("prompt", help="générer depuis une description texte (mode 2)")
    p.add_argument("text")
    p.add_argument("--model", help="modèle Ollama (défaut : réglages)")
    p.add_argument("--seed", type=int)
    p.add_argument("--temperature", type=float, default=0.35)
    p.add_argument("--no-llm", action="store_true", help="interprétation heuristique par mots-clés")
    p.add_argument("--save", metavar="NOM", help="sauvegarder comme preset")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--play", action="store_true", help="écouter en direct")
    p.add_argument("--seconds", type=float)
    p.add_argument("--output")
    p.add_argument("--json", action="store_true", help="n'afficher que le JSON des paramètres")
    p.add_argument("--debug", action="store_true", help="aperçu de composition + JSON brut du LLM")
    _export_opts(p)
    p.set_defaults(func=cmd_prompt)

    p = sub.add_parser("render", help="rendre un fichier JSON de paramètres")
    p.add_argument("file")
    _export_opts(p)
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("preset", help="gérer les presets")
    p.add_argument("action", choices=("list", "show", "save", "delete", "vary", "export"))
    p.add_argument("name", nargs="?")
    p.add_argument("--variation", type=int)
    p.add_argument("--all", action="store_true", help="export : preset + toutes ses variations")
    p.add_argument("--from-json")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("-n", "--count", type=int, default=3)
    p.add_argument("--strength", type=float, default=0.5)
    p.add_argument("--export-all", action="store_true", help="vary : exporter les nouvelles variations")
    p.add_argument("--format", choices=("wav", "ogg", "both"), default="wav")
    p.add_argument("--cycles", type=int, default=1)
    p.add_argument("--debug", action="store_true")
    p.set_defaults(func=cmd_preset)

    p = sub.add_parser("play", help="jouer un preset en direct")
    p.add_argument("name")
    p.add_argument("--variation", type=int)
    p.add_argument("--seconds", type=float)
    p.add_argument("--output")
    p.set_defaults(func=cmd_play)

    p = sub.add_parser("live", help="console de pilotage live (transitions, stingers)")
    p.add_argument("--output")
    p.set_defaults(func=cmd_live)

    p = sub.add_parser("demo-transitions", help="WAV de démonstration des transitions entre deux presets")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--transition", choices=("auto", "morph", "crossfade", "cut"), default="crossfade")
    p.add_argument("--bars", type=int, default=2)
    p.add_argument("--stinger", default="victory")
    p.add_argument("--out")
    p.set_defaults(func=cmd_demo_transitions)

    from .styles import STYLES

    p = sub.add_parser("reactive", help="mode réactif : écoute la pièce (mode 1)")
    p.add_argument("--style", choices=tuple(STYLES), default="fantasy")
    p.add_argument("--strategy", choices=("mirror", "compensate"), default="mirror")
    p.add_argument("--input")
    p.add_argument("--output")
    p.add_argument("--hold", type=float, default=10.0, help="secondes avant changement de palette")
    p.add_argument("--no-duck", action="store_true")
    p.add_argument("--seconds", type=float)
    p.add_argument("--debug", action="store_true", help="tableau de bord temps réel")
    p.add_argument("--log", metavar="FICHIER.jsonl", help="journal (1 ligne/s) pour ajuster le mapping")
    p.set_defaults(func=cmd_reactive)

    p = sub.add_parser("calibrate", help="mesurer la fuite enceinte -> micro")
    p.add_argument("--input")
    p.add_argument("--output")
    p.add_argument("--level", type=float, default=0.6)
    p.set_defaults(func=cmd_calibrate)

    p = sub.add_parser("serve", help="API locale HTTP/WebSocket")
    p.add_argument("--host")
    p.add_argument("--port", type=int)
    p.add_argument("--output")
    p.add_argument("--no-audio", action="store_true", help="pas de lecture live (export seulement)")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("test-prompts", help="évaluer l'interprétation sur le jeu de prompts de calibration")
    p.add_argument("--models", help="liste séparée par des virgules")
    p.add_argument("--render", action="store_true", help="rendre chaque résultat en OGG")
    p.add_argument("--no-llm", action="store_true", help="référence heuristique (sans GPU)")
    p.add_argument("--out", default="docs/PROMPT_TESTS.md")
    p.set_defaults(func=cmd_test_prompts)
    return ap


def main(argv: list[str] | None = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
