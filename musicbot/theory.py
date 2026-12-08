"""Théorie musicale minimale : gammes/modes, accords diatoniques, progressions, voice leading."""
from __future__ import annotations

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_ALIASES = {"DB": "C#", "EB": "D#", "GB": "F#", "AB": "G#", "BB": "A#", "CB": "B", "FB": "E", "E#": "F", "B#": "C"}

# Gammes heptatoniques servant à construire les accords (empilement de tierces).
HEPTATONIC: dict[str, tuple[int, ...]] = {
    "ionian": (0, 2, 4, 5, 7, 9, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "aeolian": (0, 2, 3, 5, 7, 8, 10),
    "locrian": (0, 1, 3, 5, 6, 8, 10),
    "harmonic_minor": (0, 2, 3, 5, 7, 8, 11),
    "phrygian_dominant": (0, 1, 4, 5, 7, 8, 10),
    "hungarian_minor": (0, 2, 3, 6, 7, 8, 11),
}

# mode -> (gamme mélodique, gamme parente pour l'harmonie)
MODES: dict[str, tuple[tuple[int, ...], str]] = {
    **{name: (iv, name) for name, iv in HEPTATONIC.items()},
    "pentatonic_minor": ((0, 3, 5, 7, 10), "aeolian"),
    "pentatonic_major": ((0, 2, 4, 7, 9), "ionian"),
    "hirajoshi": ((0, 2, 3, 7, 8), "aeolian"),
}

# Degrés (0 = tonique) relatifs au mode. Plusieurs variantes par style : la graine choisit.
PROGRESSIONS: dict[str, list[list[int]]] = {
    "static_drone": [[0], [0, 0, 0, 6]],
    "modal_vamp": [[0, 3], [0, 6], [0, 1], [0, 0, 3, 0]],
    "epic": [[0, 5, 2, 6], [0, 5, 3, 4], [0, 6, 5, 6], [0, 2, 5, 6]],
    "heroic": [[0, 4, 5, 3], [0, 3, 4, 0], [0, 5, 3, 4]],
    "melancholic": [[0, 3, 5, 4], [0, 5, 3, 4], [0, 2, 3, 0], [5, 3, 0, 4]],
    "mysterious": [[0, 1, 0, 6], [0, 5, 1, 0], [0, 3, 1, 0], [0, 6, 1, 0]],
    "chromatic_tension": [[0, 1], [0, 1, 0, 6], [0, 4, 1, 0]],
    "cyber_loop": [[0, 5, 6, 4], [0, 5, 3, 6], [0, 0, 5, 6], [0, 3, 5, 6]],
    "circle": [[0, 3, 6, 2, 5, 1, 4, 0]],
    # Degrés pensés pour le mode ionien (majeur) : ii-V-I, I-vi-ii-V...
    "jazz_251": [[1, 4, 0, 0], [0, 5, 1, 4], [2, 5, 1, 4], [1, 4, 0, 5]],
    "pop_axis": [[0, 4, 5, 3], [5, 3, 0, 4], [0, 5, 3, 4], [3, 0, 4, 5]],
    # Pensés pour mixolydien/éolien : I-bVII-IV, i-bVI-bVII...
    "rock_riff": [[0, 6, 3, 0], [0, 3, 4, 3], [0, 6, 5, 6], [0, 2, 3, 0]],
    "blues": [[0, 3, 0, 0, 3, 3, 0, 4], [0, 0, 3, 3, 0, 4, 3, 0]],
}


def pitch_class(key: str) -> int:
    k = key.strip().upper().replace("♯", "#").replace("♭", "B")
    k = _ALIASES.get(k, k)
    if k not in NOTE_NAMES:
        raise ValueError(f"tonalité inconnue : {key}")
    return NOTE_NAMES.index(k)


def note_name(midi: int) -> str:
    return f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"


class Scale:
    def __init__(self, key: str, mode: str):
        if mode not in MODES:
            raise ValueError(f"mode inconnu : {mode}")
        self.key = key
        self.mode = mode
        self.root = pitch_class(key)
        self.melodic, parent = MODES[mode]
        self.harmonic = HEPTATONIC[parent]

    def degree(self, deg: int, octave: int, melodic: bool = False) -> int:
        """Hauteur MIDI d'un degré (peut dépasser la gamme : change d'octave)."""
        iv = self.melodic if melodic else self.harmonic
        n = len(iv)
        return 12 * (octave + 1) + self.root + iv[deg % n] + 12 * (deg // n)

    def chord(self, deg: int, size: int = 3, octave: int = 4) -> list[int]:
        """Accord diatonique par empilement de tierces : 3 = triade, 4 = 7e, 5 = 9e."""
        return [self.degree(deg + 2 * i, octave) for i in range(size)]

    def pitches(self, lo: int, hi: int, melodic: bool = True) -> list[int]:
        iv = set((self.root + i) % 12 for i in (self.melodic if melodic else self.harmonic))
        return [p for p in range(lo, hi + 1) if p % 12 in iv]

    def snap(self, midi: int, melodic: bool = True) -> int:
        """Ramène une hauteur sur la note de gamme la plus proche."""
        iv = set((self.root + i) % 12 for i in (self.melodic if melodic else self.harmonic))
        for off in (0, -1, 1, -2, 2):
            if (midi + off) % 12 in iv:
                return midi + off
        return midi


def chord_name(pitches: list[int]) -> str:
    if not pitches:
        return "-"
    root = pitches[0]
    ivs = {(p - root) % 12 for p in pitches[1:]}
    third = "m" if 3 in ivs else ("" if 4 in ivs else "sus")
    if 6 in ivs and 3 in ivs:
        third = "dim"
    elif 8 in ivs and 4 in ivs:
        third = "aug"
    ext = "7" if 10 in ivs else ("maj7" if 11 in ivs else "")
    if 2 in ivs or 14 in ivs:
        ext += "add9"
    return f"{NOTE_NAMES[root % 12]}{third}{ext}"


def voice_lead(prev: list[int] | None, chord: list[int], center: int) -> list[int]:
    """Choisit le renversement/l'octave qui bouge le moins par rapport à l'accord précédent."""
    candidates = []
    n = len(chord)
    for inv in range(n):
        voiced = sorted(chord[inv:] + [p + 12 for p in chord[:inv]])
        for shift in (-24, -12, 0, 12):
            candidates.append([p + shift for p in voiced])
    if prev:
        ref = sorted(prev)

        def cost(c: list[int]) -> float:
            m = min(len(ref), len(c))
            return sum(abs(a - b) for a, b in zip(ref[:m], c[:m])) + abs(sum(c) / len(c) - center) * 0.3
    else:
        def cost(c: list[int]) -> float:
            return abs(sum(c) / len(c) - center)
    return min(candidates, key=cost)
