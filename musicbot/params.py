"""Paramètres musicaux : contrat unique entre les deux pipelines d'entrée et le moteur.

Mode réactif (analyse audio) et mode prompt (LLM) produisent tous deux un `MusicParams`.
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field

from . import instruments as inst
from .theory import MODES, NOTE_NAMES, PROGRESSIONS, pitch_class

ROLES = inst.MELODIC_ROLES + inst.DRUM_ROLES
GROOVES = ("none", "straight", "halftime", "fourfloor", "breakbeat", "march", "waltz", "tribal", "gallop", "jig",
           "swing", "bossa")
DYNAMICS = ("flat", "build", "swell", "pulse")

# Paramètres continus : interpolables sans rupture (morphing mesure par mesure).
CONTINUOUS = ("tempo", "energy", "tension", "brightness", "density", "swing", "reverb", "delay", "sidechain")
RANGES = {
    "tempo": (40.0, 190.0), "energy": (0.0, 1.0), "tension": (0.0, 1.0), "brightness": (0.0, 1.0),
    "density": (0.0, 1.0), "swing": (0.0, 0.5), "reverb": (0.0, 1.0), "delay": (0.0, 0.8), "sidechain": (0.0, 1.0),
}


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


@dataclass
class TrackSpec:
    role: str
    instrument: str
    volume: float = 0.7    # 0..1
    density: float = 0.5   # 0..1, densité de notes propre à la piste
    octave: int = 0        # décalage d'octave (-2..2)
    pan: float = 0.0       # -1 (gauche) .. 1 (droite)


@dataclass
class MusicParams:
    title: str = ""
    tempo: float = 90.0
    beats_per_bar: int = 4
    key: str = "A"
    mode: str = "aeolian"
    energy: float = 0.5
    tension: float = 0.3
    brightness: float = 0.5
    density: float = 0.5
    swing: float = 0.0
    groove: str = "straight"
    progression: str = "epic"
    harmonic_rhythm: int = 2   # mesures par accord
    dynamics: str = "flat"
    reverb: float = 0.35
    delay: float = 0.1
    sidechain: float = 0.0
    loop_bars: int = 16
    seed: int = 1
    tracks: list[TrackSpec] = field(default_factory=list)
    notes: str = ""            # justification (LLM) ou origine (réactif)

    # --- sérialisation ---
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "MusicParams":
        data = dict(data)
        tracks = [TrackSpec(**{k: v for k, v in t.items() if k in TrackSpec.__dataclass_fields__})
                  for t in data.pop("tracks", []) or []]
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known, tracks=tracks)

    def copy(self) -> "MusicParams":
        return copy.deepcopy(self)

    def structure_key(self) -> tuple:
        """Tout ce qui ne peut pas s'interpoler : si ça change, il faut un crossfade."""
        return (self.beats_per_bar, pitch_class(self.key), self.mode, self.groove, self.progression,
                self.harmonic_rhythm, self.loop_bars, self.seed,
                tuple((t.role, t.instrument, t.octave) for t in self.tracks))

    def bar_seconds(self) -> float:
        return self.beats_per_bar * 60.0 / self.tempo


def validate(p: MusicParams) -> tuple[MusicParams, list[str]]:
    """Borne et corrige les paramètres. Retourne (params corrigés, liste des corrections)."""
    p = p.copy()
    fixes: list[str] = []

    def fix(msg: str) -> None:
        fixes.append(msg)

    for name, (lo, hi) in RANGES.items():
        val = getattr(p, name)
        try:
            val = float(val)
        except (TypeError, ValueError):
            fix(f"{name}={val!r} invalide -> {getattr(MusicParams(), name)}")
            val = getattr(MusicParams(), name)
        clamped = _clamp(val, lo, hi)
        if abs(clamped - val) > 1e-9:
            fix(f"{name} {val} borné à {clamped}")
        setattr(p, name, round(clamped, 3))

    if p.beats_per_bar not in (3, 4):
        fix(f"beats_per_bar {p.beats_per_bar} -> 4")
        p.beats_per_bar = 4
    try:
        p.key = NOTE_NAMES[pitch_class(str(p.key))]
    except ValueError:
        fix(f"key {p.key!r} -> A")
        p.key = "A"
    if p.mode not in MODES:
        fix(f"mode {p.mode!r} -> aeolian")
        p.mode = "aeolian"
    if p.groove not in GROOVES:
        fix(f"groove {p.groove!r} -> straight")
        p.groove = "straight"
    if p.groove == "waltz" and p.beats_per_bar != 3:
        fix("groove waltz -> beats_per_bar 3")
        p.beats_per_bar = 3
    if p.groove == "jig" and p.beats_per_bar != 3:
        fix("groove jig -> beats_per_bar 3")
        p.beats_per_bar = 3
    if p.progression not in PROGRESSIONS:
        fix(f"progression {p.progression!r} -> epic")
        p.progression = "epic"
    if p.dynamics not in DYNAMICS:
        fix(f"dynamics {p.dynamics!r} -> flat")
        p.dynamics = "flat"
    if p.loop_bars not in (4, 8, 16, 32):
        new = min((4, 8, 16, 32), key=lambda b: abs(b - int(p.loop_bars or 16)))
        fix(f"loop_bars {p.loop_bars} -> {new}")
        p.loop_bars = new
    if p.harmonic_rhythm not in (1, 2, 4):
        fix(f"harmonic_rhythm {p.harmonic_rhythm} -> 2")
        p.harmonic_rhythm = 2
    # Le cycle d'accords doit tomber juste sur la boucle, sinon la boucle ne se referme pas.
    longest = max(len(v) for v in PROGRESSIONS[p.progression])
    while p.harmonic_rhythm > 1 and p.loop_bars % (longest * p.harmonic_rhythm):
        p.harmonic_rhythm //= 2
        fix(f"harmonic_rhythm réduit à {p.harmonic_rhythm} pour boucler sur {p.loop_bars} mesures")
    if p.loop_bars % longest:
        p.loop_bars = 16 if longest <= 16 else 32
        fix(f"loop_bars -> {p.loop_bars} (progression de {longest} accords)")
    p.seed = int(p.seed) & 0x7FFFFFFF

    tracks: list[TrackSpec] = []
    seen: dict[str, int] = {}
    for t in p.tracks[:8]:
        if t.role not in ROLES:
            fix(f"piste rôle {t.role!r} inconnu : ignorée")
            continue
        if not inst.compatible(t.instrument, t.role):
            new = inst.DEFAULT_BY_ROLE[t.role]
            fix(f"piste {t.role}: instrument {t.instrument!r} incompatible -> {new}")
            t.instrument = new
        seen[t.role] = seen.get(t.role, 0) + 1
        if seen[t.role] > (2 if t.role in ("pad", "lead", "perc", "texture", "arp", "bells") else 1):
            fix(f"piste {t.role} en trop : ignorée")
            continue
        t.volume = round(_clamp(float(t.volume), 0.0, 1.0), 3)
        t.density = round(_clamp(float(t.density), 0.0, 1.0), 3)
        t.octave = int(_clamp(int(t.octave), -2, 2))
        t.pan = round(_clamp(float(t.pan), -1.0, 1.0), 3)
        tracks.append(t)
    if not any(t.role in ("pad", "arp", "texture", "lead", "bells") for t in tracks):
        fix("aucune piste harmonique : ajout d'un pad")
        tracks.insert(0, TrackSpec("pad", "warm_pad", 0.6, 0.3))
    if p.groove != "none" and not any(t.role in ("drums", "perc") for t in tracks) and p.energy > 0.55:
        fix("groove sans percussion à énergie élevée : groove conservé, pas de batterie ajoutée")
    # Cohérence de genre : kits jazz (ride, balais) sur un groove droit = swing voulu.
    if p.groove == "straight" and any(t.instrument in ("jazz_kit", "brush_kit") for t in tracks):
        fix("kit jazz sur groove straight -> swing")
        p.groove = "swing"
        if p.swing < 0.2:
            p.swing = 0.3
    p.tracks = tracks
    return p, fixes


def lerp_params(a: MusicParams, b: MusicParams, t: float) -> MusicParams:
    """Interpole les champs continus (et volumes/densités de pistes appariées par rôle+instrument)."""
    out = b.copy()
    for name in CONTINUOUS:
        setattr(out, name, getattr(a, name) + (getattr(b, name) - getattr(a, name)) * t)
    old = {(x.role, x.instrument): x for x in a.tracks}
    for tr in out.tracks:
        prev = old.get((tr.role, tr.instrument))
        if prev:
            tr.volume = prev.volume + (tr.volume - prev.volume) * t
            tr.density = prev.density + (tr.density - prev.density) * t
            tr.pan = prev.pan + (tr.pan - prev.pan) * t
    return out


def json_schema() -> dict:
    """Schéma JSON imposé au LLM (Ollama `format`)."""
    num = {"type": "number"}
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "tempo": num,
            "beats_per_bar": {"type": "integer", "enum": [3, 4]},
            "key": {"type": "string", "enum": NOTE_NAMES},
            "mode": {"type": "string", "enum": list(MODES)},
            "energy": num, "tension": num, "brightness": num, "density": num, "swing": num,
            "groove": {"type": "string", "enum": list(GROOVES)},
            "progression": {"type": "string", "enum": list(PROGRESSIONS)},
            "harmonic_rhythm": {"type": "integer", "enum": [1, 2, 4]},
            "dynamics": {"type": "string", "enum": list(DYNAMICS)},
            "reverb": num, "delay": num, "sidechain": num,
            "loop_bars": {"type": "integer", "enum": [8, 16, 32]},
            "tracks": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "role": {"type": "string", "enum": list(ROLES)},
                        "instrument": {"type": "string", "enum": list(inst.INSTRUMENTS)},
                        "volume": num, "density": num,
                        "octave": {"type": "integer", "enum": [-2, -1, 0, 1, 2]},
                        "pan": num,
                    },
                    "required": ["role", "instrument", "volume", "density", "octave", "pan"],
                },
            },
            "notes": {"type": "string"},
        },
        "required": ["title", "tempo", "beats_per_bar", "key", "mode", "energy", "tension", "brightness",
                     "density", "swing", "groove", "progression", "harmonic_rhythm", "dynamics", "reverb",
                     "delay", "sidechain", "loop_bars", "tracks", "notes"],
    }
