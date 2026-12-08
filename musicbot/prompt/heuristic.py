"""Interprétation de repli par mots-clés (sans LLM) : Ollama éteint, ou comparaison de référence."""
from __future__ import annotations

import unicodedata
import zlib

from ..params import MusicParams, TrackSpec, validate


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


# (mots-clés, modifications) appliquées dans l'ordre ; les suivantes l'emportent.
RULES: list[tuple[tuple[str, ...], dict]] = [
    (("calme", "calm", "paisible", "peaceful", "chill", "relax", "doux", "gentle"),
     {"energy": 0.25, "density": 0.35, "tempo": 72, "groove": "none"}),
    (("explor", "voyage", "journey", "aventure", "adventure", "balade"),
     {"energy": 0.4, "tempo": 88, "mode": "mixolydian", "progression": "heroic"}),
    (("mysteri", "mystic", "enigm", "brume", "mist"), {"mode": "dorian", "progression": "mysterious", "tension": 0.45, "reverb": 0.6}),
    (("combat", "battle", "fight", "bataille", "guerre", "war"),
     {"energy": 0.85, "density": 0.75, "tempo": 140, "groove": "gallop", "mode": "aeolian", "progression": "epic", "harmonic_rhythm": 1}),
    (("boss",), {"energy": 0.95, "tension": 0.7, "tempo": 158, "mode": "harmonic_minor", "loop_bars": 8}),
    (("epique", "epic", "heroi", "heroic"), {"progression": "epic", "reverb": 0.55}),
    (("tension", "danger", "stealth", "furtif", "infiltration", "suspense"),
     {"tension": 0.75, "progression": "chromatic_tension", "dynamics": "build", "mode": "phrygian"}),
    (("croissant", "rising", "monte", "build"), {"dynamics": "build"}),
    (("triste", "sad", "melanco", "deuil", "grief"), {"mode": "aeolian", "progression": "melancholic", "energy": 0.3, "tempo": 68}),
    (("magie", "magic", "feerique", "fairy", "enchant", "merveil", "wonder"), {"mode": "lydian", "brightness": 0.8}),
    (("donjon", "dungeon", "grotte", "cave", "crypte", "crypt", "sombre", "dark"),
     {"mode": "harmonic_minor", "brightness": 0.25, "reverb": 0.8, "progression": "static_drone"}),
    (("taverne", "tavern", "auberge", "inn", "fete", "celt"),
     {"groove": "jig", "beats_per_bar": 3, "mode": "mixolydian", "tempo": 120, "energy": 0.6, "swing": 0.2, "progression": "circle"}),
    (("menu", "titre", "title screen"), {"energy": 0.4, "loop_bars": 16}),
    (("horreur", "horror", "effroi", "terreur"), {"mode": "locrian", "tension": 0.9, "brightness": 0.2, "progression": "static_drone"}),
    (("desert", "orient"), {"mode": "phrygian_dominant"}),
    (("asiat", "japon", "japan", "zen"), {"mode": "hirajoshi"}),
    (("lo-fi", "lofi"), {"swing": 0.3, "tempo": 80, "groove": "halftime", "brightness": 0.35}),
    (("rapide", "fast", "course", "chase", "poursuite", "fuite"), {"tempo": 150, "groove": "breakbeat", "energy": 0.85}),
    (("pluie", "rain"), {"reverb": 0.6}),
]

FANTASY_TRACKS = [TrackSpec("pad", "strings", 0.55, 0.35), TrackSpec("arp", "harp", 0.55, 0.5, 0, -0.3),
                  TrackSpec("lead", "flute", 0.65, 0.45, 0, 0.2), TrackSpec("bass", "cello", 0.6, 0.4)]
CYBER_TRACKS = [TrackSpec("pad", "dark_pad", 0.5, 0.35), TrackSpec("bass", "reese_bass", 0.7, 0.6),
                TrackSpec("arp", "pluck_synth", 0.5, 0.65, 0, 0.3), TrackSpec("texture", "noise_texture", 0.3, 0.5)]


def interpret(prompt: str, seed: int | None = None) -> tuple[MusicParams, list[str]]:
    text = _norm(prompt)
    p = MusicParams(title=prompt[:40], seed=seed if seed is not None else zlib.crc32(text.encode()) & 0xFFFFFF)
    hits = []
    for keys, mods in RULES:
        if any(k in text for k in keys):
            hits.append(keys[0])
            for k, v in mods.items():
                setattr(p, k, v)
    cyber = any(k in text for k in ("cyber", "neon", "futur", "sci-fi", "scifi", "synthwave", "dystop", "hack", "robot", "techno"))
    chip = any(k in text for k in ("chiptune", "8-bit", "8 bit", "retro", "nes"))
    if chip:
        p.tracks = [TrackSpec("lead", "chip_square", 0.6, 0.6), TrackSpec("bass", "chip_triangle", 0.7, 0.6),
                    TrackSpec("arp", "chip_square", 0.35, 0.6, -1, 0.3)]
        drums_kit = "chip_kit"
    elif cyber:
        p.tracks = [t for t in CYBER_TRACKS]
        p.mode = p.mode if p.mode not in ("mixolydian", "ionian", "lydian") else "aeolian"
        p.delay = max(p.delay, 0.3)
        drums_kit = "909_kit" if p.groove != "halftime" else "808_kit"
        if p.groove in ("straight", "gallop"):
            p.groove = "fourfloor"
            p.sidechain = 0.6
        if p.progression in ("heroic", "circle"):
            p.progression = "cyber_loop"
        hits.append("cyberpunk")
    else:
        p.tracks = [t for t in FANTASY_TRACKS]
        drums_kit = "tribal_kit" if p.groove in ("jig", "tribal", "none") else "cinematic_kit"
        if p.groove == "jig":
            p.tracks[2] = TrackSpec("lead", "fiddle", 0.65, 0.6)
            p.tracks[1] = TrackSpec("arp", "nylon_guitar", 0.55, 0.6, 0, -0.3)
        hits.append("fantasy")
    if p.groove != "none":
        role = "perc" if drums_kit == "tribal_kit" else "drums"
        p.tracks.append(TrackSpec(role, drums_kit, 0.7, p.density))
    elif p.energy < 0.35:
        p.tracks = [t for t in p.tracks if t.role != "lead"] + [TrackSpec("texture", "drone", 0.35, 0.4, -1)]
    p.notes = "heuristique mots-clés : " + ", ".join(hits)
    return validate(p)
