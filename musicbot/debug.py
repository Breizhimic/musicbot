"""Mode debug : affichage des paramètres musicaux générés (mode prompt et mode réactif)."""
from __future__ import annotations

from rich.console import Group
from rich.panel import Panel
from rich.table import Table

from . import instruments as inst
from .composer import Composer
from .params import CONTINUOUS, MusicParams
from .theory import note_name


def _bar(value: float, width: int = 12) -> str:
    filled = int(round(max(0.0, min(1.0, value)) * width))
    return "█" * filled + "·" * (width - filled)


def params_table(p: MusicParams, title: str = "Paramètres musicaux") -> Group:
    g = Table(title=title, show_header=False, box=None, padding=(0, 1))
    g.add_column(style="cyan")
    g.add_column()
    g.add_row("titre", p.title or "-")
    g.add_row("tempo / mesure", f"{p.tempo:.0f} BPM  {p.beats_per_bar}/4  ({p.bar_seconds():.2f} s/mesure)")
    g.add_row("tonalité", f"{p.key} {p.mode}")
    g.add_row("groove / progression", f"{p.groove} / {p.progression} (1 accord / {p.harmonic_rhythm} mes.)")
    g.add_row("boucle / dynamique", f"{p.loop_bars} mesures, {p.loop_bars * p.bar_seconds():.1f} s / {p.dynamics}")
    for name in ("energy", "tension", "brightness", "density", "swing", "reverb", "delay", "sidechain"):
        val = getattr(p, name)
        g.add_row(name, f"{_bar(val / (0.5 if name == 'swing' else 0.8 if name == 'delay' else 1.0))} {val:.2f}")
    g.add_row("graine", str(p.seed))
    t = Table(title="Pistes", header_style="bold")
    for col in ("rôle", "instrument", "moteur", "vol", "densité", "oct", "pan"):
        t.add_column(col)
    for tr in p.tracks:
        ins = inst.get(tr.instrument)
        engine = "GM" if ins.prefer == "gm" else "synthé"
        t.add_row(tr.role, tr.instrument, engine, f"{tr.volume:.2f}", f"{_bar(tr.density, 8)} {tr.density:.2f}",
                  f"{tr.octave:+d}", f"{tr.pan:+.1f}")
    parts = [g, t]
    if p.notes:
        parts.append(f"[dim]note : {p.notes}[/dim]")
    return Group(*parts)


def composition_view(p: MusicParams, bars: int = 8) -> Table:
    """Aperçu symbolique des premières mesures : accords et contenu de chaque piste."""
    comp = Composer(p, evolve=False)
    t = Table(title=f"Composition (mesures 1-{bars})", header_style="bold")
    t.add_column("mes.")
    t.add_column("accord")
    for tr in p.tracks:
        t.add_column(f"{tr.role}\n{tr.instrument}", overflow="fold")
    for bar in range(bars):
        events = comp.compose_bar(bar)
        row = [str(bar + 1), comp.describe_bar(bar)]
        for ti in range(len(p.tracks)):
            evs = [e for e in events if e.track == ti]
            if not evs:
                row.append("-")
            elif evs[0].hit:
                counts: dict[str, int] = {}
                for e in evs:
                    counts[e.hit] = counts.get(e.hit, 0) + 1
                row.append(" ".join(f"{h}×{c}" for h, c in counts.items()))
            else:
                pitches = sorted({e.pitch for e in evs})
                row.append(f"{len(evs)} n. {note_name(pitches[0])}-{note_name(pitches[-1])}")
        t.add_row(*row)
    return t


def interpretation_panel(interp) -> Panel:
    head = (f"source : [bold]{interp.source}[/bold]  modèle : {interp.model or '-'}  "
            f"durée : {interp.elapsed_s:.1f} s")
    parts = [head]
    if interp.stats:
        st = interp.stats
        tps = st["output_tokens"] / st["output_s"] if st.get("output_s") else 0
        parts.append(f"[dim]chargement {st['load_s']} s · prompt {st['prompt_tokens']} tok en {st['prompt_s']} s · "
                     f"sortie {st['output_tokens']} tok en {st['output_s']} s ({tps:.0f} tok/s)[/dim]")
    if interp.error:
        parts.append(f"[yellow]repli : {interp.error}[/yellow]")
    if interp.fixes:
        parts.append("[magenta]corrections :[/magenta] " + " ; ".join(interp.fixes))
    parts.append(params_table(interp.params))
    return Panel(Group(*parts), title=f"« {interp.prompt} »")


def diff_params(a: MusicParams, b: MusicParams) -> list[str]:
    out = []
    for name in ("key", "mode", "groove", "progression", "beats_per_bar", "harmonic_rhythm", "loop_bars") + CONTINUOUS:
        va, vb = getattr(a, name), getattr(b, name)
        if va != vb and not (isinstance(va, float) and abs(va - vb) < 0.01):
            out.append(f"{name}: {va} -> {vb}")
    ta = [(t.role, t.instrument) for t in a.tracks]
    tb = [(t.role, t.instrument) for t in b.tracks]
    if ta != tb:
        out.append(f"pistes: {ta} -> {tb}")
    return out


def reactive_panel(snap: dict) -> Group:
    if not snap:
        return Group("[dim]en attente du micro...[/dim]")
    f, a, d, pl = snap["features"], snap["ambience"], snap["decision"], snap["player"]
    left = Table(title="Micro (brut)", show_header=False, box=None)
    left.add_row("niveau", f"{f['rms_db']:.1f} dBFS")
    left.add_row("brillance", f"{f['centroid_hz']:.0f} Hz")
    left.add_row("onsets/s", f"{f['onset_rate']:.2f}")
    left.add_row("bande voix", f"{f['speech_ratio']:.2f}")
    left.add_row("platitude", f"{f['flatness']:.2f}")
    left.add_row("modul. syllab.", f"{f['voice_mod']:.2f}")
    left.add_row("périodicité", f"{f['periodicity']:.2f} ({f['bpm']:.0f} BPM)")
    mid = Table(title="Ambiance (lissée)", show_header=False, box=None)
    mid.add_row("scène", f"[bold]{a['scene']}[/bold]")
    mid.add_row("niveau/plancher", f"{a['level_db']:.1f} dB")
    mid.add_row("activité", f"{_bar(a['activity'])} {a['activity']:.2f}")
    mid.add_row("voix", f"{_bar(a['voice'])} {a['voice']:.2f}")
    mid.add_row("brillance", f"{_bar(a['brightness'])} {a['brightness']:.2f}")
    mid.add_row("part musique", f"{_bar(a['music_share'])} {a['music_share']:.2f}"
                + ("" if snap.get("calibrated") else " [yellow](non calibré)[/yellow]"))
    right = Table(title="Musique", show_header=False, box=None)
    right.add_row("niveau", f"[bold]{d.band}[/bold]  énergie visée {d.energy:.2f}")
    right.add_row("lecture", f"{pl['playing']}")
    right.add_row("tempo/ton", f"{pl['tempo']} BPM  {pl['key']}")
    right.add_row("ducking", f"{pl['duck_db']} dB")
    right.add_row("transition", f"{pl['last_transition']}")
    right.add_row("tampon", f"{pl['queue_s']} s  (sous-alim. {pl['underruns']})")
    grid = Table.grid(expand=True, padding=(0, 3))
    grid.add_row(left, mid, right)
    reasons = "\n".join(f"• {r}" for r in d.reasons)
    return Group(grid, f"[dim]{reasons}[/dim]", f"[green]{snap.get('action') or ''}[/green]")
