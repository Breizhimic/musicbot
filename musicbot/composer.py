"""Compositeur procédural : MusicParams + graine -> événements de notes, mesure par mesure.

Règle d'or : en mode périodique (export en boucle), chaque mesure est une fonction pure de
(params, graine, position dans la boucle). La boucle se referme donc à l'identique.
En mode `evolve` (live/réactif), le numéro de cycle entre dans les graines : la musique varie dans le temps.
"""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass

from . import instruments as inst
from .params import MusicParams, TrackSpec
from .theory import PROGRESSIONS, Scale, chord_name, voice_lead


@dataclass(slots=True)
class NoteEvent:
    start: float   # beats depuis le début de la mesure
    dur: float     # beats
    pitch: int     # MIDI (pistes mélodiques) ; 0 pour la batterie
    vel: float     # 0..1
    track: int
    hit: str = ""  # coup de batterie ("kick", "snare"...)


def rng(*parts) -> random.Random:
    digest = hashlib.blake2b(repr(parts).encode(), digest_size=8).digest()
    return random.Random(int.from_bytes(digest, "little"))


def _clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


# --- Motifs rythmiques de batterie : 16 pas (4/4) ou 12 pas (3/4), 3 niveaux d'intensité ---
DRUM_PATTERNS: dict[str, list[dict[str, str]]] = {
    "straight": [
        {"kick": "x.......x.......", "snare": "....x.......x...", "hat": "x...x...x...x..."},
        {"kick": "x.......x.x.....", "snare": "....x.......x...", "hat": "x.x.x.x.x.x.x.x."},
        {"kick": "x.....x.x.x.....", "snare": "....x..x....x...", "hat": "xxxxxxxxxxxxxxxx", "ohat": "..............x."},
    ],
    "halftime": [
        {"kick": "x...............", "snare": "........x.......", "hat": "x...x...x...x..."},
        {"kick": "x.........x.....", "snare": "........x.......", "hat": "x.x.x.x.x.x.x.x."},
        {"kick": "x.....x...x.....", "snare": "........x.....x.", "hat": "x.xxx.x.x.xxx.x.", "rim": "...x.......x...."},
    ],
    "fourfloor": [
        {"kick": "x...x...x...x...", "hat": "..x...x...x...x."},
        {"kick": "x...x...x...x...", "clap": "....x.......x...", "hat": "..x...x...x...x."},
        {"kick": "x...x...x...x...", "clap": "....x.......x...", "hat": "xxxxxxxxxxxxxxxx", "ohat": "..x...x...x...x."},
    ],
    "breakbeat": [
        {"kick": "x.........x.....", "snare": "....x.......x...", "hat": "x.x.x.x.x.x.x.x."},
        {"kick": "x.x.......x.....", "snare": "....x..x.x..x...", "hat": "x.x.x.x.x.x.x.x."},
        {"kick": "x.x...x...xx....", "snare": "....x..x.x..x..x", "hat": "xxxxxxxxxxxxxxxx"},
    ],
    "march": [
        {"kick": "x.......x.......", "snare": "....x.......x..."},
        {"kick": "x.......x.......", "snare": "x..xx.x.x..xx.x."},
        {"kick": "x...x...x...x...", "snare": "x.xxx.xxx.xxx.xx"},
    ],
    "tribal": [
        {"taiko": "x.......x.......", "frame": "....x.......x..."},
        {"taiko": "x.....x.x.......", "tom_lo": "....x.......x...", "frame": "..x...x...x...x.", "shaker": "x.x.x.x.x.x.x.x."},
        {"taiko": "x..x..x.x..x..x.", "tom_lo": "....x..x....x.x.", "tom_hi": "..x...x...x...x.", "shaker": "xxxxxxxxxxxxxxxx"},
    ],
    "gallop": [
        {"kick": "x.......x.......", "snare": "....x.......x...", "hat": "x.xxx.xxx.xxx.xx"},
        {"kick": "x.xxx.xxx.xxx.xx", "snare": "....x.......x...", "hat": "x...x...x...x..."},
        {"kick": "xxxxxxxxxxxxxxxx", "snare": "....x.......x...", "hat": "x.x.x.x.x.x.x.x."},
    ],
    "waltz": [
        {"kick": "x...........", "hat": "....x...x..."},
        {"kick": "x...........", "snare": "....x...x...", "hat": "x.x.x.x.x.x."},
        {"kick": "x.....x.....", "snare": "....x...x...", "hat": "xxxxxxxxxxxx"},
    ],
    "jig": [
        {"frame": "x.....x.....", "shaker": "..x.x...x.x."},
        {"kick": "x.....x.....", "frame": "x..x..x..x..", "shaker": "x.xx.xx.xx.x"},
        {"kick": "x.....x.....", "snare": "...x.....x..", "frame": "x.xx.xx.xx.x", "shaker": "xxxxxxxxxxxx"},
    ],
}

PERC_PATTERNS: dict[str, list[dict[str, str]]] = {
    "orchestral": [
        {"taiko": "x...............", "tom_lo": "........x......."},
        {"taiko": "x.......x.......", "tom_lo": "......x.....x.x.", "tom_hi": "...x.......x...."},
        {"taiko": "x..x..x.x..x..x.", "tom_lo": "....x.x.....x.xx", "tom_hi": "..x...x...x...x."},
    ],
    "electronic": [
        {"shaker": "..x...x...x...x."},
        {"shaker": "x.xxx.xxx.xxx.xx", "rim": "...x.....x......"},
        {"shaker": "xxxxxxxxxxxxxxxx", "rim": "...x..x..x....x.", "tom_hi": "..............xx"},
    ],
    "folk": [
        {"frame": "x.....x....."},
        {"frame": "x..x..x..x..", "shaker": "..x...x...x."},
        {"frame": "x.xx.xx.xx.x", "shaker": "xxxxxxxxxxxx", "rim": "...x.....x.."},
    ],
    "latin": [
        {"shaker": "x.x.x.x.x.x.x.x."},
        {"shaker": "xxxxxxxxxxxxxxxx", "tom_hi": "...x.......x..x."},
        {"shaker": "xxxxxxxxxxxxxxxx", "tom_hi": "...x..x....x..x.", "tom_mid": "x.......x.....x.", "rim": "..x.....x..x...."},
    ],
}

# Jazz (ride « ding ding-a ding », charleston au pied sur 2 et 4) et bossa nova (clave au rim).
DRUM_PATTERNS["swing"] = [
    {"ride": "x...x.x.x...x.x.", "hat": "....x.......x..."},
    {"ride": "x...x.x.x...x.x.", "hat": "....x.......x...", "kick": "x.......x.......", "snare": "......x........x"},
    {"ride": "x...x.x.x...x.x.", "hat": "....x.......x...", "kick": "x.....x...x.....", "snare": "..x...x...x..x.."},
]
DRUM_PATTERNS["bossa"] = [
    {"rim": "x..x..x...x..x..", "hat": "x.x.x.x.x.x.x.x."},
    {"rim": "x..x..x...x..x..", "hat": "x.x.x.x.x.x.x.x.", "kick": "x.....x.x.....x."},
    {"rim": "x..x..x...x..x..", "hat": "xxxxxxxxxxxxxxxx", "kick": "x.....x.x.....x.", "shaker": "..x...x...x...x."},
]

HIT_VEL = {"kick": 1.0, "snare": 0.9, "clap": 0.85, "hat": 0.5, "ohat": 0.5, "tom_lo": 0.8, "tom_mid": 0.8,
           "tom_hi": 0.75, "rim": 0.55, "shaker": 0.4, "crash": 0.75, "ride": 0.55, "taiko": 1.0, "frame": 0.7}

# Rythmes d'accompagnement (début, durée en temps) par groove, pour pads/guitares/pianos.
COMPING = {
    "swing": [[(0, 0.9), (1.5, 0.45)], [(0.5, 0.4), (2.5, 0.4)], [(1.5, 0.4), (3, 0.9)], [(0, 1.4), (2.5, 0.45)]],
    "bossa": [[(0, 0.6), (0.75, 0.5), (1.5, 0.6), (2.5, 0.6), (3.25, 0.5)], [(0, 0.6), (1, 0.5), (1.75, 0.6), (3, 0.9)]],
}

PHRASE_PLANS = ("AAAB", "ABAC", "AABA", "ABAB")
ARP_PATTERNS = ("up", "down", "updown", "alberti", "pinky")


def dynamics_arc(kind: str, x: float) -> float:
    """Multiplicateur d'intensité (0.5..1) selon la position x (0..1) dans la boucle."""
    if kind == "build":
        return 0.55 + 0.45 * x
    if kind == "swell":
        return 0.65 + 0.35 * (0.5 - 0.5 * math.cos(2 * math.pi * x))
    if kind == "pulse":
        return 1.0 if int(x * 8) % 2 == 0 else 0.78
    return 1.0


@dataclass(slots=True)
class BarContext:
    bar: int
    loop_pos: int
    cycle: int
    beats: int
    chord_index: int
    degree: int
    next_degree: int
    chord_start: bool
    arc: float


class Composer:
    def __init__(self, params: MusicParams, evolve: bool = False):
        self.evolve = evolve
        self.p = params
        self._rebuild()

    # --- état dérivé ---
    def set_params(self, params: MusicParams) -> None:
        """Change les paramètres ; recalcule l'harmonie seulement si la structure change."""
        rebuild = params.structure_key() != self.p.structure_key()
        self.p = params
        if rebuild:
            self._rebuild()

    def _rebuild(self) -> None:
        p = self.p
        self.scale = Scale(p.key, p.mode)
        self._templates: dict[int, list[int]] = {}
        self._voicings: dict[tuple[int, int], list[list[int]]] = {}

    def _cycle_seed(self, cycle: int) -> int:
        return cycle if self.evolve else 0

    def template(self, cycle: int) -> list[int]:
        key = self._cycle_seed(cycle)
        if key not in self._templates:
            variants = PROGRESSIONS[self.p.progression]
            self._templates[key] = variants[rng(self.p.seed, "prog", key).randrange(len(variants))]
        return self._templates[key]

    def chord_size(self) -> int:
        return 3 + (self.p.tension > 0.45) + (self.p.tension > 0.78)

    def context(self, bar: int) -> BarContext:
        p = self.p
        loop_pos = bar % p.loop_bars
        cycle = bar // p.loop_bars
        tpl = self.template(cycle)
        hr = p.harmonic_rhythm
        ci = (loop_pos // hr) % len(tpl)
        return BarContext(
            bar=bar, loop_pos=loop_pos, cycle=cycle, beats=p.beats_per_bar, chord_index=ci,
            degree=tpl[ci], next_degree=tpl[(ci + 1) % len(tpl)], chord_start=loop_pos % hr == 0,
            arc=dynamics_arc(p.dynamics, loop_pos / p.loop_bars),
        )

    def voicings(self, ti: int, cycle: int, center: int) -> list[list[int]]:
        """Voicings de pad précalculés pour tout le cycle (garantit une boucle identique)."""
        key = (ti, self._cycle_seed(cycle))
        if key not in self._voicings:
            tpl = self.template(cycle)
            size = self.chord_size()
            prev = None
            if self.evolve and (ti, key[1] - 1) in self._voicings:
                prev = self._voicings[(ti, key[1] - 1)][-1]
            table: list[list[int]] = []
            for _ in range(2):   # 2 passes : la seconde démarre depuis la fin de la première
                table = []
                for deg in tpl:
                    prev = voice_lead(prev, self.scale.chord(deg, size, 4), center)
                    table.append(prev)
            self._voicings[key] = table
        return self._voicings[key]

    def track_density(self, tr: TrackSpec, ctx: BarContext) -> float:
        return _clamp01(tr.density * (0.4 + 1.2 * self.p.density) * ctx.arc)

    def base_velocity(self, ctx: BarContext) -> float:
        return (0.45 + 0.45 * self.p.energy) * (0.75 + 0.25 * ctx.arc)

    # --- API principale ---
    def compose_bar(self, bar: int) -> list[NoteEvent]:
        ctx = self.context(bar)
        events: list[NoteEvent] = []
        for ti, tr in enumerate(self.p.tracks):
            eff = self.track_density(tr, ctx)
            gen = getattr(self, f"_gen_{tr.role}")
            events.extend(gen(ti, tr, ctx, eff))
        self._swing(events)
        return events

    def describe_bar(self, bar: int) -> str:
        ctx = self.context(bar)
        return chord_name(self.scale.chord(ctx.degree, self.chord_size(), 3))

    # --- générateurs par rôle ---
    def _octave_shift(self, tr: TrackSpec) -> int:
        return 12 * (tr.octave + inst.get(tr.instrument).octave)

    def _gen_pad(self, ti, tr, ctx, eff):
        p = self.p
        table = self.voicings(ti, ctx.cycle, 60)
        voiced = [n + self._octave_shift(tr) for n in table[ctx.chord_index]]
        power = tr.instrument in inst.POWER_CHORD
        if power:   # guitare saturée : quinte + octave, un accord complet sature en bouillie
            root = self.scale.degree(ctx.degree, 3) + self._octave_shift(tr)
            voiced = [root, root + 7, root + 12]
        elif p.brightness > 0.72 and eff > 0.5:
            voiced = voiced + [voiced[-1] + 12]
        vel = self.base_velocity(ctx) * 0.8
        beats = ctx.beats
        out = []
        if p.groove in COMPING and eff >= 0.35:
            options = COMPING[p.groove]
            hits = options[rng(p.seed, ti, "comp", ctx.loop_pos, self._cycle_seed(ctx.cycle)).randrange(len(options))]
            for start, dur in hits:
                if start < beats:
                    out.extend(NoteEvent(start, dur, n, vel * (1.0 if start == 0 else 0.85), ti) for n in voiced)
        elif eff < 0.35:
            if ctx.chord_start:
                length = p.harmonic_rhythm * beats - 0.05
                out = [NoteEvent(0.0, length, n, vel, ti) for n in voiced]
        elif eff < 0.72:
            out = [NoteEvent(0.0, beats - 0.05, n, vel, ti) for n in voiced]
        else:
            if power and p.groove in ("straight", "gallop", "halftime") and eff > 0.85:
                hits = [(i * 0.5, 0.42) for i in range(beats * 2)]   # croches « chug »
            elif p.groove in ("fourfloor", "breakbeat"):
                hits = [(0.5, 0.4), (1.5, 0.4), (2.5, 0.4), (3.5, 0.4)] if p.groove == "fourfloor" else [(0, 1.4), (1.5, 1.4), (3, 0.9)]
            elif p.groove in ("march", "gallop"):
                hits = [(b, 0.8) for b in range(beats)]
            elif beats == 3:
                hits = [(0, 0.9), (1, 0.9), (2, 0.9)]
            else:
                hits = [(0, 1.4), (1.5, 1.4), (3, 0.9)]
            for start, dur in hits:
                if start < beats:
                    accent = 1.0 if start == 0 else 0.85
                    out.extend(NoteEvent(start, dur, n, vel * accent, ti) for n in voiced)
        return out

    def _gen_bass(self, ti, tr, ctx, eff):
        p, sc = self.p, self.scale
        octv = 2 + tr.octave + inst.get(tr.instrument).octave
        root = sc.degree(ctx.degree, octv)
        fifth = root + 7
        nxt = sc.degree(ctx.next_degree, octv)
        g, beats = p.groove, ctx.beats
        vel = self.base_velocity(ctx)
        if eff < 0.3 or g in ("none",):
            pat = [(0, beats, root)]
        elif g == "straight":
            pat = [(0, 2, root), (2, 2, root)] if eff < 0.6 else [(0, 1.5, root), (1.5, 0.5, root), (2, 1, fifth), (3, 1, root)]
        elif g == "fourfloor":
            pat = ([(b + 0.5, 0.45, root) for b in range(4)] if eff < 0.7
                   else [(b + s, 0.22, root if s != 0.5 else root + 12) for b in range(4) for s in (0.25, 0.5, 0.75)])
        elif g == "breakbeat":
            pat = [(0, 0.7, root), (0.75, 0.7, root), (2.5, 0.45, fifth), (3, 0.9, root)]
        elif g == "halftime":
            pat = [(0, 2.5, root), (3, 1, fifth)]
        elif g == "march":
            pat = [(b, 0.8, root if b % 2 == 0 else fifth) for b in range(beats)]
        elif g == "gallop":
            pat = [(b + s, d, root) for b in range(beats) for s, d in ((0, 0.45), (0.5, 0.22), (0.75, 0.22))]
        elif g == "tribal":
            pat = [(0, 2.8, root), (3, 1, fifth)]
        elif g == "waltz":
            pat = [(0, 0.95, root)] + ([(1, 0.9, fifth), (2, 0.9, fifth)] if eff > 0.55 else [])
        elif g == "jig":
            pat = [(0, 0.95, root), (1.5, 0.45, fifth), (2, 0.95, root)]
        elif g == "swing":
            pat = self._walking_bass(ti, ctx, octv, root, eff)
        elif g == "bossa":
            pat = [(0, 1.4, root), (1.5, 0.45, fifth - 12 if fifth - 12 >= 28 else fifth), (2, 1.4, fifth), (3.5, 0.45, root)]
        else:
            pat = [(0, beats, root)]
        out = [NoteEvent(s, min(d, beats - s), n, vel * (1.0 if s == 0 else 0.85), ti) for s, d, n in pat if s < beats]
        # Note d'approche vers l'accord suivant (plus de tension = approche chromatique).
        if (g not in ("swing",) and p.tension > 0.5 and eff > 0.4 and ctx.next_degree != ctx.degree and out
                and self._chord_ends(ctx)):
            target = nxt - 1 if p.tension > 0.72 else sc.snap(nxt - 2, melodic=False)
            last = out[-1]
            if last.start < beats - 0.5:
                last.dur = beats - 0.5 - last.start
            else:
                out.pop()
            out.append(NoteEvent(beats - 0.5, 0.45, target, vel * 0.8, ti))
        return out

    def _walking_bass(self, ti: int, ctx: BarContext, octv: int, root: int, eff: float):
        """Basse walking jazz : noires fondamentale -> note de l'accord -> note de l'accord -> approche chromatique."""
        sc = self.scale
        if eff < 0.35:   # « two-feel » des ballades : blanches fondamentale / quinte
            return [(0, 1.9, root), (2, 1.9, root + 7)][: 1 if ctx.beats == 3 else 2]
        r = rng(self.p.seed, ti, "walk", ctx.loop_pos, self._cycle_seed(ctx.cycle))
        third, fifth, second, sixth = (sc.degree(ctx.degree + k, octv) for k in (2, 4, 1, 5))
        target = sc.degree(self.context(ctx.bar + 1).degree, octv)
        approach = target + r.choice((-1, 1))            # demi-ton au-dessus ou en dessous de la prochaine fondamentale
        middle = [r.choice((third, second, fifth)), r.choice((fifth, sixth, third))]
        seq = [root] + middle[: ctx.beats - 2] + [approach]
        return [(i, 0.92, n) for i, n in enumerate(seq)]

    def _chord_ends(self, ctx: BarContext) -> bool:
        return (ctx.loop_pos + 1) % self.p.harmonic_rhythm == 0

    def _swing(self, events: list[NoteEvent]) -> None:
        """Décale les croches/doubles-croches du temps faible, comme la batterie (feeling swing/lo-fi)."""
        s = self.p.swing
        if s <= 0:
            return
        for ev in events:
            if ev.hit:
                continue   # la batterie est déjà swinguée dans _pattern_events
            frac = ev.start % 1.0
            if abs(frac - 0.5) < 1e-6:
                shift = s * 0.5
            elif abs(frac - 0.25) < 1e-6 or abs(frac - 0.75) < 1e-6:
                shift = s * 0.25
            else:
                continue
            ev.start += shift
            if ev.dur <= 0.5:
                ev.dur = max(0.1, ev.dur - shift)

    def _gen_arp(self, ti, tr, ctx, eff):
        p, sc = self.p, self.scale
        if eff < 0.08:
            return []
        base_oct = 4 + tr.octave + inst.get(tr.instrument).octave
        chord = sc.chord(ctx.degree, 4 if p.tension > 0.4 else 3, base_oct)
        span = 1 + int(p.brightness * 1.5 + eff * 0.8)
        tones = sorted({n + 12 * o for o in range(span) for n in chord})
        if p.groove == "jig":
            rate = 1 / 3 if eff > 0.4 else 0.5
        else:
            rate = 1.0 if eff < 0.3 else 0.5 if eff < 0.62 else 0.25
        steps = int(round(ctx.beats / rate))
        kind = ARP_PATTERNS[rng(p.seed, ti, "arp", self._cycle_seed(ctx.cycle)).randrange(len(ARP_PATTERNS))]
        n = len(tones)
        vel = self.base_velocity(ctx) * 0.75
        out = []
        for i in range(steps):
            k = ctx.loop_pos * steps + i
            if kind == "up":
                idx = k % n
            elif kind == "down":
                idx = n - 1 - k % n
            elif kind == "updown":
                period = max(1, 2 * n - 2)
                ph = k % period
                idx = ph if ph < n else period - ph
            elif kind == "alberti":
                idx = (0, 2, 1, 2)[k % 4] % n
            else:  # pinky : alterne la basse de l'accord et une note aiguë qui monte
                idx = 0 if k % 2 == 0 else (1 + (k // 2) % (n - 1)) if n > 1 else 0
            if eff < 0.2 and i % 2:
                continue
            start = i * rate
            accent = 1.0 if abs(start - round(start)) < 1e-6 else 0.8
            out.append(NoteEvent(start, rate * 0.85, tones[idx], vel * accent, ti))
        return out

    def _motif(self, ti: int, letter: str, eff: float, beats: int, cycle: int):
        r = rng(self.p.seed, ti, "motif", letter, self._cycle_seed(cycle))
        grid = 0.5 if eff < 0.75 else 0.25
        slots = int(round(beats / grid))
        count = max(1, min(slots, round(slots * (0.18 + 0.45 * eff))))
        weights = []
        for s in range(slots):
            pos = s * grid
            weights.append(3.0 if s == 0 else 2.0 if abs(pos - round(pos)) < 1e-6 else 1.0)
        chosen: set[int] = set()
        if r.random() < 0.85:
            chosen.add(0)
        while len(chosen) < count:
            chosen.add(r.choices(range(slots), weights)[0])
        onsets = sorted(chosen)
        leap_p = 0.08 + 0.3 * self.p.tension
        deg, notes = 0, []
        for j, s in enumerate(onsets):
            end = onsets[j + 1] * grid if j + 1 < len(onsets) else beats
            if j > 0:
                step = r.choice((-3, 3, -4, 4)) if r.random() < leap_p else r.choice((-2, -1, -1, 0, 1, 1, 2))
                deg = max(-5, min(7, deg + step))
            notes.append((s * grid, (end - s * grid) * 0.92, deg))
        return notes

    def _gen_lead(self, ti, tr, ctx, eff):
        p, sc = self.p, self.scale
        if eff < 0.12:
            return []
        plan = PHRASE_PLANS[rng(p.seed, ti, "plan", self._cycle_seed(ctx.cycle)).randrange(len(PHRASE_PLANS))]
        phrase_pos = ctx.loop_pos % 4
        letter = plan[phrase_pos]
        if phrase_pos == 3 and (ctx.loop_pos // 4) % 2 == 1:
            letter = "D"   # cadence en fin de période de 8 mesures
        if eff < 0.25 and phrase_pos in (1, 3):
            return []
        shift = self._octave_shift(tr)
        lo, hi = 57 + shift, 88 + shift          # tessiture ~2.5 octaves centrée sur A4-E5
        mel = sc.pitches(lo, hi, melodic=True)
        chord = sc.chord(ctx.degree, 3, 4)
        chord_pcs = {n % 12 for n in chord}
        pick = rng(p.seed, ti, "anchor", letter, ctx.loop_pos, self._cycle_seed(ctx.cycle)).choice(chord)
        anchor_pitch = pick + shift
        anchor = min(range(len(mel)), key=lambda i: abs(mel[i] - anchor_pitch))
        vel = self.base_velocity(ctx) * 0.9
        out = []
        motif = self._motif(ti, letter, eff, ctx.beats, ctx.cycle)
        for j, (start, dur, deg) in enumerate(motif):
            idx = max(0, min(len(mel) - 1, anchor + deg))
            pitch = mel[idx]
            if start == 0 or dur >= 0.9:   # temps fort ou note longue : note de l'accord ; sinon notes de passage
                cands = [m for m in mel if m % 12 in chord_pcs]
                if cands:
                    pitch = min(cands, key=lambda m: (abs(m - pitch), m))
            if phrase_pos == 3 and j == len(motif) - 1:
                roots = [m for m in mel if m % 12 == chord[0] % 12]
                if roots:
                    pitch = min(roots, key=lambda m: abs(m - pitch))
            accent = 1.0 if start == 0 else 0.85
            out.append(NoteEvent(start, max(0.2, dur), pitch, vel * accent, ti))
        return out

    def _gen_bells(self, ti, tr, ctx, eff):
        p, sc = self.p, self.scale
        r = rng(p.seed, ti, "bells", ctx.loop_pos, self._cycle_seed(ctx.cycle))
        count = int(eff * 5 + r.random() * 0.999)
        if count == 0:
            return []
        octv = 5 + tr.octave + inst.get(tr.instrument).octave
        tones = sc.chord(ctx.degree, 3, octv) + sc.chord(ctx.degree, 3, octv + 1)
        slots = sorted(r.sample(range(ctx.beats * 2), min(count, ctx.beats * 2)))
        vel = self.base_velocity(ctx) * 0.6
        return [NoteEvent(s * 0.5, 1.5, r.choice(tones), vel * r.uniform(0.7, 1.0), ti) for s in slots]

    def _gen_texture(self, ti, tr, ctx, eff):
        p, sc = self.p, self.scale
        span = max(p.harmonic_rhythm, 2)
        if ctx.loop_pos % span:
            return []
        octv = 3 + tr.octave + inst.get(tr.instrument).octave
        root = sc.degree(ctx.degree, octv)
        vel = self.base_velocity(ctx) * 0.7
        length = span * ctx.beats - 0.05
        notes = [root] if inst.get(tr.instrument).synth == "noise_texture" else [root, root + 7]
        return [NoteEvent(0.0, length, n, vel, ti) for n in notes]

    def _pattern_events(self, ti, patterns, ctx, eff, fills: bool):
        p = self.p
        level = 0 if eff < 0.34 else 1 if eff < 0.67 else 2
        pat = dict(patterns[level])
        steps_per_beat = 4
        total = ctx.beats * steps_per_beat
        r = rng(p.seed, ti, "drum", ctx.loop_pos, self._cycle_seed(ctx.cycle))
        # Roulement en fin de phrase.
        phrase_end = ctx.loop_pos % 4 == 3
        if fills and phrase_end and level >= 1 and (ctx.loop_pos % 8 == 7 or r.random() < 0.3 + 0.4 * p.energy):
            fill_hit = "tom_lo" if "taiko" in pat else "snare"
            for name in list(pat):
                if name in ("snare", "tom_lo", "tom_hi", "clap"):
                    pat[name] = pat[name][: total - 4] + "...."
            line = list(pat.get(fill_hit, "." * total).ljust(total, "."))
            for s in range(total - 4, total):
                line[s] = "x"
            pat[fill_hit] = "".join(line)
        if fills and ctx.loop_pos % 8 == 0 and p.energy > 0.6 and level >= 1:
            pat["crash"] = "x"
        base = self.base_velocity(ctx)
        out = []
        for hit, line in pat.items():
            for s, ch in enumerate(line[:total]):
                if ch != "x":
                    continue
                start = s / steps_per_beat
                if s % 4 == 2:
                    start += p.swing * 0.5
                elif s % 2 == 1:
                    start += p.swing * 0.25
                vel = HIT_VEL.get(hit, 0.7) * base
                if hit in ("hat", "shaker") and s % 4 != 0:
                    vel *= 0.75
                if phrase_end and s >= total - 4 and hit in ("snare", "tom_lo"):
                    vel *= 0.6 + 0.1 * (s - total + 4)
                vel *= 0.94 + 0.12 * r.random()
                out.append(NoteEvent(start, 0.25, 0, _clamp01(vel), ti, hit))
        return out

    def _gen_drums(self, ti, tr, ctx, eff):
        if self.p.groove == "none" or eff < 0.05:
            return []
        return self._pattern_events(ti, DRUM_PATTERNS[self.p.groove], ctx, eff, fills=True)

    def _gen_perc(self, ti, tr, ctx, eff):
        g = self.p.groove
        if eff < 0.05:
            return []
        family = ("folk" if g in ("jig", "waltz") else "latin" if g in ("swing", "bossa")
                  else "electronic" if g in ("fourfloor", "breakbeat", "straight") else "orchestral")
        return self._pattern_events(ti, PERC_PATTERNS[family], ctx, eff, fills=False)


# --- Stingers : courtes phrases ponctuelles (victoire, danger...) superposées au flux ---
STINGERS = ("victory", "defeat", "danger", "discovery", "impact")


def compose_stinger(params: MusicParams, kind: str) -> list[list[NoteEvent]]:
    """Retourne les événements de 2 mesures, indexés sur les pistes existantes des params."""
    sc_major = Scale(params.key, "lydian" if kind == "discovery" else "ionian")
    sc_minor = Scale(params.key, "aeolian")
    beats = params.beats_per_bar
    roles = {t.role: i for i, t in reversed(list(enumerate(params.tracks)))}
    melodic = next((roles[r] for r in ("lead", "arp", "bells", "pad") if r in roles), 0)
    harmony = next((roles[r] for r in ("pad", "texture", "arp", "lead") if r in roles), melodic)
    bass = roles.get("bass", harmony)
    drums = roles.get("drums", roles.get("perc"))
    bars: list[list[NoteEvent]] = [[], []]
    if kind == "victory":
        for i, deg in enumerate((0, 2, 4, 7)):
            bars[0].append(NoteEvent(i * beats / 4, beats / 4, sc_major.degree(deg, 5), 0.85, melodic))
        bars[1] += [NoteEvent(0, beats * 1.5, n, 0.8, harmony) for n in sc_major.chord(0, 3, 4) + [sc_major.degree(7, 4)]]
        bars[1].append(NoteEvent(0, beats, sc_major.degree(0, 2), 0.9, bass))
        if drums is not None:
            bars[1] += [NoteEvent(0, 0.25, 0, 1.0, drums, "kick"), NoteEvent(0, 0.25, 0, 0.9, drums, "crash")]
    elif kind == "defeat":
        for i, deg in enumerate((4, 2, 1, 0)):
            bars[i // 2].append(NoteEvent((i % 2) * beats / 2, beats / 2, sc_minor.degree(deg, 4), 0.7, melodic))
        bars[1] += [NoteEvent(beats / 2, beats * 1.5, n, 0.6, harmony) for n in sc_minor.chord(0, 3, 3)]
    elif kind == "danger":
        root = sc_minor.degree(0, 2)
        for s in (0, 0.75, 1.5):
            bars[0] += [NoteEvent(s, 0.5, root, 1.0, bass), NoteEvent(s, 0.5, root + 18, 0.8, harmony)]
            if drums is not None:
                bars[0].append(NoteEvent(s, 0.25, 0, 1.0, drums, "taiko"))
        bars[1].append(NoteEvent(0, beats * 1.5, root + 6, 0.7, harmony))
    elif kind == "discovery":
        for i in range(12):
            bars[0].append(NoteEvent(i * beats / 12, 0.6, sc_major.degree(i, 5), 0.55 + 0.03 * i, melodic))
        bars[1] += [NoteEvent(0, beats * 1.5, n, 0.6, harmony) for n in sc_major.chord(0, 4, 4)]
    else:  # impact
        root = sc_minor.degree(0, 2)
        bars[0] += [NoteEvent(0, beats, root, 1.0, bass)] + [NoteEvent(0, beats, n, 0.9, harmony) for n in sc_minor.chord(0, 3, 4)]
        if drums is not None:
            bars[0] += [NoteEvent(0, 0.25, 0, 1.0, drums, "taiko"), NoteEvent(0, 0.25, 0, 1.0, drums, "crash")]
    return bars
