"""Ambiances (styles) : métadonnées d'interface + 4 palettes par niveau d'énergie.

Utilisées par le mode réactif (micro), le mode manuel (curseur d'énergie) et l'application web.
Surcharge sans toucher au code : un preset nommé `reactive_<style>_<niveau>` remplace la palette intégrée.
"""
from __future__ import annotations

from dataclasses import dataclass

from .params import MusicParams, TrackSpec as T, validate

BANDS = ("ambient", "gentle", "active", "intense")
BAND_EDGES = (0.3, 0.52, 0.75)
BAND_LABELS = {"ambient": "Ambiance", "gentle": "Doux", "active": "Actif", "intense": "Intense"}


@dataclass(frozen=True)
class Style:
    key: str
    label: str
    emoji: str
    description: str
    colors: tuple[str, str]
    palettes: dict[str, MusicParams]


def P(title, tempo, key, mode, energy, groove, progression, tracks, **kw) -> MusicParams:
    return MusicParams(title=title, tempo=tempo, key=key, mode=mode, energy=energy, groove=groove,
                       progression=progression, tracks=tracks, **kw)


_STYLES = [
    Style("jazz", "Jazz", "🎷", "Club enfumé, lounge, swing et bebop", ("#f59e0b", "#7c2d12"), {
        "ambient": P("Ballade de minuit", 62, "D#", "ionian", 0.2, "swing", "jazz_251",
                     [T("pad", "electric_piano", 0.55, 0.3), T("bass", "upright_bass", 0.6, 0.25),
                      T("lead", "muted_trumpet", 0.5, 0.2, 0, 0.2), T("drums", "brush_kit", 0.45, 0.25)],
                     tension=0.6, brightness=0.4, density=0.3, swing=0.33, harmonic_rhythm=2, reverb=0.45, seed=31),
        "gentle": P("Club enfumé", 96, "F", "ionian", 0.42, "swing", "jazz_251",
                    [T("pad", "electric_piano", 0.5, 0.45), T("bass", "upright_bass", 0.65, 0.55),
                     T("lead", "tenor_sax", 0.6, 0.4, 0, 0.2), T("bells", "vibraphone", 0.35, 0.25, 0, -0.3),
                     T("drums", "brush_kit", 0.55, 0.45)],
                    tension=0.62, brightness=0.45, density=0.45, swing=0.33, harmonic_rhythm=2, reverb=0.4, seed=32),
        "active": P("Swing du Blue Note", 138, "A#", "ionian", 0.65, "swing", "jazz_251",
                    [T("pad", "piano", 0.5, 0.6), T("bass", "upright_bass", 0.7, 0.7),
                     T("lead", "alto_sax", 0.65, 0.6, 0, 0.2), T("drums", "jazz_kit", 0.65, 0.6)],
                    tension=0.66, brightness=0.55, density=0.6, swing=0.3, harmonic_rhythm=1, reverb=0.35, seed=33),
        "intense": P("Bebop express", 184, "C", "ionian", 0.88, "swing", "jazz_251",
                     [T("pad", "piano", 0.45, 0.7), T("bass", "upright_bass", 0.7, 0.9),
                      T("lead", "trumpet", 0.65, 0.8, 0, 0.2), T("drums", "jazz_kit", 0.75, 0.85)],
                     tension=0.82, brightness=0.6, density=0.8, swing=0.25, harmonic_rhythm=1, reverb=0.3, seed=34),
    }),
    Style("rock", "Rock", "🎸", "Guitares, riffs et batterie qui cogne", ("#ef4444", "#312e81"), {
        "ambient": P("Accords au coin du feu", 72, "E", "mixolydian", 0.2, "none", "rock_riff",
                     [T("arp", "clean_guitar", 0.55, 0.4), T("pad", "drawbar_organ", 0.35, 0.25),
                      T("bass", "electric_bass", 0.45, 0.25)],
                     tension=0.25, brightness=0.45, density=0.35, harmonic_rhythm=2, reverb=0.5, seed=41),
        "gentle": P("Route 66", 92, "A", "mixolydian", 0.42, "halftime", "rock_riff",
                    [T("pad", "steel_guitar", 0.55, 0.5), T("bass", "electric_bass", 0.6, 0.45),
                     T("lead", "overdrive_guitar", 0.45, 0.3, 0, 0.25), T("drums", "room_kit", 0.6, 0.4)],
                    tension=0.3, brightness=0.55, density=0.45, harmonic_rhythm=2, reverb=0.35, seed=42),
        "active": P("Garage électrique", 124, "E", "mixolydian", 0.66, "straight", "rock_riff",
                    [T("pad", "overdrive_guitar", 0.55, 0.8, 0, -0.3), T("bass", "pick_bass", 0.65, 0.6),
                     T("lead", "distortion_guitar", 0.5, 0.45, 0, 0.3), T("drums", "rock_kit", 0.75, 0.65)],
                    tension=0.4, brightness=0.6, density=0.6, harmonic_rhythm=1, reverb=0.3, seed=43),
        "intense": P("Stade en fusion", 152, "D", "aeolian", 0.9, "straight", "epic",
                     [T("pad", "distortion_guitar", 0.6, 0.9, 0, -0.4), T("pad", "distortion_guitar", 0.45, 0.9, 0, 0.4),
                      T("bass", "pick_bass", 0.7, 0.8), T("lead", "overdrive_guitar", 0.55, 0.6),
                      T("drums", "rock_kit", 0.8, 0.85)],
                     tension=0.55, brightness=0.6, density=0.8, harmonic_rhythm=1, dynamics="build", reverb=0.3,
                     loop_bars=8, seed=44),
    }),
    Style("pop", "Pop", "🎤", "Mélodies accrocheuses, refrains lumineux", ("#ec4899", "#7c3aed"), {
        "ambient": P("Piano sous la pluie", 70, "C", "ionian", 0.2, "none", "pop_axis",
                     [T("pad", "piano", 0.55, 0.45), T("texture", "synth_strings", 0.35, 0.3),
                      T("bells", "music_box", 0.3, 0.2, 0, 0.3)],
                     tension=0.3, brightness=0.55, density=0.35, harmonic_rhythm=2, reverb=0.55, seed=51),
        "gentle": P("Café en terrasse", 98, "G", "ionian", 0.42, "straight", "pop_axis",
                    [T("pad", "steel_guitar", 0.5, 0.55, 0, -0.25), T("arp", "electric_piano", 0.45, 0.4, 0, 0.25),
                     T("bass", "electric_bass", 0.6, 0.45), T("lead", "clean_guitar", 0.5, 0.35),
                     T("drums", "room_kit", 0.55, 0.4)],
                    tension=0.3, brightness=0.6, density=0.45, harmonic_rhythm=2, reverb=0.35, seed=52),
        "active": P("Refrain d'été", 116, "D", "ionian", 0.65, "straight", "pop_axis",
                    [T("pad", "synth_strings", 0.45, 0.4), T("arp", "pluck_synth", 0.45, 0.6, 0, 0.3),
                     T("bass", "electric_bass", 0.65, 0.6), T("lead", "saw_lead", 0.5, 0.5),
                     T("drums", "standard_kit", 0.7, 0.6)],
                    tension=0.3, brightness=0.7, density=0.6, harmonic_rhythm=1, reverb=0.35, delay=0.2, seed=53),
        "intense": P("Hymne des festivals", 128, "A", "ionian", 0.88, "fourfloor", "pop_axis",
                     [T("pad", "supersaw_pad", 0.5, 0.4), T("bass", "saw_bass", 0.65, 0.7),
                      T("lead", "saw_lead", 0.55, 0.6), T("arp", "pluck_synth", 0.45, 0.7, 0, -0.3),
                      T("drums", "909_kit", 0.75, 0.75)],
                     tension=0.35, brightness=0.75, density=0.75, harmonic_rhythm=1, sidechain=0.5, reverb=0.35,
                     delay=0.25, dynamics="build", seed=54),
    }),
    Style("electro", "Électro", "⚡", "House, techno, drum & bass", ("#22d3ee", "#4f46e5"), {
        "ambient": P("Veille numérique", 84, "D", "aeolian", 0.2, "none", "static_drone",
                     [T("pad", "glass_pad", 0.5, 0.3), T("texture", "drone", 0.35, 0.4, -1),
                      T("bells", "fm_bell", 0.35, 0.25, 0, 0.3), T("bass", "sub_bass", 0.4, 0.2)],
                     tension=0.35, brightness=0.45, density=0.3, harmonic_rhythm=4, reverb=0.7, delay=0.45, seed=61),
        "gentle": P("Deep house au crépuscule", 120, "A", "dorian", 0.42, "fourfloor", "modal_vamp",
                    [T("pad", "warm_pad", 0.5, 0.35), T("bass", "sub_bass", 0.6, 0.55),
                     T("arp", "fm_keys", 0.45, 0.4, 0, 0.25), T("drums", "808_kit", 0.6, 0.45)],
                    tension=0.4, brightness=0.5, density=0.45, swing=0.1, harmonic_rhythm=2, sidechain=0.5,
                    reverb=0.45, delay=0.3, seed=62),
        "active": P("Hangar techno", 128, "F", "phrygian", 0.68, "fourfloor", "chromatic_tension",
                    [T("bass", "acid_bass", 0.6, 0.75), T("pad", "dark_pad", 0.45, 0.3),
                     T("arp", "pluck_synth", 0.45, 0.6, 0, 0.3), T("drums", "909_kit", 0.8, 0.7),
                     T("texture", "noise_texture", 0.3, 0.5)],
                    tension=0.6, brightness=0.55, density=0.65, harmonic_rhythm=2, sidechain=0.6, reverb=0.35,
                    delay=0.3, seed=63),
        "intense": P("Drum & bass nocturne", 174, "E", "aeolian", 0.9, "breakbeat", "cyber_loop",
                     [T("bass", "reese_bass", 0.75, 0.8), T("pad", "supersaw_pad", 0.45, 0.35),
                      T("arp", "pluck_synth", 0.45, 0.8, 0, -0.3), T("lead", "saw_lead", 0.45, 0.4, 0, 0.3),
                      T("drums", "909_kit", 0.8, 0.9)],
                     tension=0.6, brightness=0.65, density=0.85, harmonic_rhythm=1, sidechain=0.3, reverb=0.3,
                     delay=0.3, loop_bars=8, seed=64),
    }),
    Style("lofi", "Lo-fi", "☕", "Beats cotonneux pour travailler ou se poser", ("#a78bfa", "#be185d"), {
        "ambient": P("Pluie sur la fenêtre", 66, "C", "ionian", 0.2, "none", "jazz_251",
                     [T("pad", "electric_piano", 0.55, 0.35), T("texture", "noise_texture", 0.3, 0.5),
                      T("bass", "sub_bass", 0.4, 0.2)],
                     tension=0.6, brightness=0.3, density=0.3, harmonic_rhythm=2, reverb=0.5, delay=0.2, seed=71),
        "gentle": P("Devoirs du soir", 78, "F", "ionian", 0.42, "halftime", "jazz_251",
                    [T("pad", "electric_piano", 0.55, 0.45), T("bass", "fretless_bass", 0.55, 0.4),
                     T("arp", "jazz_guitar", 0.4, 0.35, 0, 0.3), T("drums", "808_kit", 0.5, 0.4),
                     T("texture", "noise_texture", 0.25, 0.4)],
                    tension=0.62, brightness=0.35, density=0.45, swing=0.3, harmonic_rhythm=2, reverb=0.4, seed=72),
        "active": P("Chillhop du dimanche", 88, "A#", "ionian", 0.62, "halftime", "jazz_251",
                    [T("pad", "electric_piano", 0.5, 0.55), T("arp", "muted_guitar", 0.4, 0.5, 0, -0.3),
                     T("bass", "electric_bass", 0.6, 0.55), T("bells", "vibraphone", 0.35, 0.35, 0, 0.3),
                     T("drums", "808_kit", 0.6, 0.55)],
                    tension=0.62, brightness=0.4, density=0.55, swing=0.3, harmonic_rhythm=1, reverb=0.35, seed=73),
        "intense": P("Boom bap nostalgique", 94, "D", "dorian", 0.85, "breakbeat", "modal_vamp",
                     [T("pad", "fm_keys", 0.5, 0.5), T("bass", "electric_bass", 0.65, 0.7),
                      T("lead", "alto_sax", 0.45, 0.4, 0, 0.2), T("drums", "909_kit", 0.7, 0.7),
                      T("texture", "noise_texture", 0.25, 0.4)],
                     tension=0.5, brightness=0.45, density=0.7, swing=0.25, harmonic_rhythm=2, reverb=0.3, seed=74),
    }),
    Style("classique", "Classique", "🎻", "Cordes, piano et orchestre", ("#fde68a", "#92400e"), {
        "ambient": P("Nocturne", 60, "E", "aeolian", 0.2, "none", "melancholic",
                     [T("pad", "slow_strings", 0.5, 0.3), T("arp", "piano", 0.5, 0.35), T("bass", "cello", 0.4, 0.2)],
                     tension=0.35, brightness=0.45, density=0.3, harmonic_rhythm=2, reverb=0.65, seed=81),
        "gentle": P("Valse du salon", 96, "G", "ionian", 0.42, "waltz", "circle",
                    [T("arp", "piano", 0.55, 0.5), T("pad", "strings", 0.45, 0.35), T("lead", "oboe", 0.5, 0.4, 0, 0.2),
                     T("bass", "cello", 0.45, 0.45)],
                    beats_per_bar=3, tension=0.3, brightness=0.55, density=0.45, harmonic_rhythm=1, reverb=0.5, seed=82),
        "active": P("Allegro vivace", 132, "D", "ionian", 0.65, "march", "heroic",
                    [T("arp", "pizzicato", 0.5, 0.7, 0, -0.3), T("pad", "strings", 0.5, 0.5),
                     T("lead", "french_horn", 0.55, 0.55, 0, 0.2), T("bass", "contrabass", 0.55, 0.6),
                     T("perc", "orchestral_kit", 0.35, 0.3)],
                    tension=0.3, brightness=0.6, density=0.6, harmonic_rhythm=1, reverb=0.45, seed=83),
        "intense": P("Ouverture héroïque", 144, "C", "harmonic_minor", 0.9, "march", "epic",
                     [T("pad", "brass", 0.6, 0.6), T("texture", "choir", 0.45, 0.5), T("arp", "strings", 0.5, 0.8),
                      T("bass", "contrabass", 0.65, 0.7), T("drums", "orchestral_kit", 0.7, 0.7)],
                     tension=0.65, brightness=0.55, density=0.75, harmonic_rhythm=1, dynamics="build", reverb=0.5,
                     loop_bars=8, seed=84),
    }),
    Style("ambient", "Ambient", "🌌", "Nappes, drones et espace", ("#34d399", "#155e75"), {
        "ambient": P("Nébuleuse", 50, "C", "lydian", 0.15, "none", "static_drone",
                     [T("pad", "halo_pad", 0.5, 0.2), T("texture", "drone", 0.4, 0.4, -1),
                      T("bells", "celesta", 0.3, 0.15, 0, 0.3)],
                     tension=0.2, brightness=0.5, density=0.2, harmonic_rhythm=4, dynamics="swell", reverb=0.9,
                     delay=0.3, loop_bars=16, seed=91),
        "gentle": P("Brume océane", 64, "D", "dorian", 0.4, "none", "modal_vamp",
                    [T("pad", "warm_pad", 0.5, 0.3), T("arp", "kalimba", 0.4, 0.3, 0, -0.3),
                     T("texture", "rain_fx", 0.3, 0.4), T("bass", "sub_bass", 0.35, 0.2)],
                    tension=0.3, brightness=0.5, density=0.35, harmonic_rhythm=2, dynamics="swell", reverb=0.75,
                    delay=0.35, seed=92),
        "active": P("Aurore boréale", 78, "A", "lydian", 0.62, "none", "mysterious",
                    [T("pad", "glass_pad", 0.5, 0.35), T("arp", "harp", 0.45, 0.5, 0, -0.3),
                     T("bells", "glockenspiel", 0.3, 0.3, 0, 0.3), T("texture", "voice_oohs", 0.35, 0.4),
                     T("bass", "sub_bass", 0.4, 0.3)],
                    tension=0.35, brightness=0.7, density=0.45, harmonic_rhythm=2, reverb=0.8, delay=0.3, seed=93),
        "intense": P("Tempête lointaine", 92, "F", "aeolian", 0.85, "tribal", "epic",
                     [T("pad", "dark_pad", 0.5, 0.45), T("texture", "choir", 0.4, 0.5),
                      T("arp", "pluck_synth", 0.4, 0.5), T("perc", "tribal_kit", 0.5, 0.5),
                      T("bass", "reese_bass", 0.5, 0.4)],
                     tension=0.55, brightness=0.45, density=0.6, harmonic_rhythm=2, dynamics="build", reverb=0.7,
                     delay=0.25, seed=94),
    }),
    Style("fantasy", "Fantasy", "🐉", "Forêts elfiques, tavernes et batailles", ("#10b981", "#4c1d95"), {
        "ambient": P("Clairière endormie", 62, "D", "lydian", 0.18, "none", "static_drone",
                     [T("pad", "slow_strings", 0.55, 0.25), T("bells", "celesta", 0.4, 0.25, 0, 0.3),
                      T("texture", "voice_oohs", 0.35, 0.3, 0, -0.2), T("lead", "flute", 0.45, 0.3, 0, 0.1)],
                     tension=0.2, brightness=0.55, density=0.3, harmonic_rhythm=4, dynamics="swell", reverb=0.75,
                     delay=0.1, seed=11),
        "gentle": P("Sentier des fées", 80, "D", "dorian", 0.42, "none", "modal_vamp",
                    [T("pad", "strings", 0.5, 0.3), T("arp", "harp", 0.55, 0.45, 0, -0.35),
                     T("lead", "flute", 0.6, 0.4, 0, 0.2), T("bass", "cello", 0.5, 0.3)],
                    tension=0.3, brightness=0.55, density=0.45, harmonic_rhythm=2, dynamics="swell", reverb=0.6,
                    delay=0.1, seed=12),
        "active": P("Route des marchands", 108, "G", "mixolydian", 0.62, "jig", "heroic",
                    [T("arp", "nylon_guitar", 0.55, 0.55, 0, -0.3), T("lead", "fiddle", 0.6, 0.55, 0, 0.25),
                     T("bass", "pizzicato", 0.55, 0.5, -1), T("pad", "strings", 0.4, 0.3),
                     T("perc", "tribal_kit", 0.55, 0.5)],
                    beats_per_bar=3, tension=0.3, brightness=0.6, density=0.6, harmonic_rhythm=1, reverb=0.4,
                    delay=0.05, swing=0.15, seed=13),
        "intense": P("Charge des gardiens", 138, "A", "aeolian", 0.88, "tribal", "epic",
                     [T("pad", "brass", 0.6, 0.6), T("texture", "choir", 0.45, 0.5), T("arp", "pizzicato", 0.5, 0.75),
                      T("bass", "contrabass", 0.65, 0.7), T("drums", "cinematic_kit", 0.8, 0.8)],
                     tension=0.6, brightness=0.55, density=0.75, harmonic_rhythm=1, dynamics="build", reverb=0.5,
                     loop_bars=8, seed=14),
    }),
    Style("cyberpunk", "Cyberpunk", "🌃", "Néons, pluie et mégalopoles", ("#f0abfc", "#0e7490"), {
        "ambient": P("Néons sous la pluie", 70, "F", "aeolian", 0.2, "none", "static_drone",
                     [T("pad", "glass_pad", 0.5, 0.25), T("texture", "noise_texture", 0.35, 0.5),
                      T("bells", "fm_bell", 0.35, 0.2, 0, 0.3), T("bass", "sub_bass", 0.45, 0.2)],
                     tension=0.35, brightness=0.4, density=0.3, harmonic_rhythm=4, dynamics="swell", reverb=0.7,
                     delay=0.35, seed=21),
        "gentle": P("Bar du district 9", 84, "F", "dorian", 0.4, "halftime", "cyber_loop",
                    [T("pad", "fm_keys", 0.5, 0.4), T("bass", "sub_bass", 0.6, 0.4),
                     T("lead", "saw_lead", 0.45, 0.3, 0, 0.2), T("drums", "808_kit", 0.6, 0.35),
                     T("texture", "noise_texture", 0.25, 0.4)],
                    tension=0.35, brightness=0.45, density=0.45, swing=0.18, harmonic_rhythm=2, reverb=0.55,
                    delay=0.3, seed=22),
        "active": P("Autoroute holographique", 112, "E", "aeolian", 0.65, "fourfloor", "cyber_loop",
                    [T("pad", "supersaw_pad", 0.5, 0.3), T("bass", "saw_bass", 0.65, 0.65),
                     T("arp", "pluck_synth", 0.5, 0.65, 0, 0.3), T("lead", "saw_lead", 0.5, 0.4, 0, -0.2),
                     T("drums", "909_kit", 0.75, 0.6)],
                    tension=0.45, brightness=0.6, density=0.6, harmonic_rhythm=2, reverb=0.4, delay=0.3,
                    sidechain=0.6, seed=23),
        "intense": P("Intrusion ICE", 148, "F", "phrygian", 0.9, "breakbeat", "chromatic_tension",
                     [T("bass", "reese_bass", 0.75, 0.8), T("arp", "acid_bass", 0.45, 0.8, 1, 0.25),
                      T("pad", "dark_pad", 0.45, 0.3), T("drums", "industrial_kit", 0.8, 0.8),
                      T("texture", "noise_texture", 0.3, 0.6)],
                     tension=0.7, brightness=0.6, density=0.8, harmonic_rhythm=1, dynamics="build", reverb=0.3,
                     delay=0.35, sidechain=0.3, loop_bars=8, seed=24),
    }),
]

STYLES: dict[str, Style] = {s.key: s for s in _STYLES}


def band_for(energy: float) -> str:
    for edge, band in zip(BAND_EDGES, BANDS):
        if energy < edge:
            return band
    return BANDS[-1]


def get(style: str) -> Style:
    if style not in STYLES:
        raise ValueError(f"style inconnu : {style} ({', '.join(STYLES)})")
    return STYLES[style]


def palette(style: str, band: str, store=None) -> MusicParams:
    """Palette validée ; un preset `reactive_<style>_<band>` la remplace s'il existe."""
    from .presets import PresetStore  # noqa: PLC0415 - évite un import circulaire

    base = get(style).palettes[band]
    store = store or PresetStore()
    name = f"reactive_{style}_{band}"
    if store.exists(name):
        return store.load(name).get_params()
    params = validate(base)[0]
    params.notes = f"{style}/{band}"
    return params


def adjust_energy(params: MusicParams, energy: float) -> MusicParams:
    """Module une palette vers une énergie précise (même règle que le mapper réactif)."""
    p = params.copy()
    delta = energy - params.energy
    p.energy = max(0.0, min(1.0, params.energy + delta * 0.8))
    p.density = max(0.0, min(1.0, params.density + delta * 0.7))
    p.tempo = params.tempo * (1 + max(-0.3, min(0.3, delta)) * 0.15)
    return validate(p)[0]


def catalog() -> list[dict]:
    """Description JSON pour l'interface web."""
    out = []
    for s in STYLES.values():
        bands = []
        for band in BANDS:
            p = s.palettes[band]
            bands.append({"band": band, "label": BAND_LABELS[band], "title": p.title, "tempo": p.tempo,
                          "key": p.key, "mode": p.mode, "groove": p.groove,
                          "instruments": [t.instrument for t in p.tracks]})
        out.append({"key": s.key, "label": s.label, "emoji": s.emoji, "description": s.description,
                    "colors": list(s.colors), "bands": bands})
    return out
