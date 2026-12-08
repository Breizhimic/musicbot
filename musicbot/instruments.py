"""Registre des instruments : un nom logique -> moteur GM (FluidSynth) et/ou patch du synthé numpy.

Le LLM et les presets ne manipulent que les noms logiques. Si FluidSynth est indisponible, chaque
instrument GM retombe sur un patch numpy proche : le moteur fonctionne toujours.
"""
from __future__ import annotations

from dataclasses import dataclass

MELODIC_ROLES = ("pad", "bass", "arp", "lead", "bells", "texture")
DRUM_ROLES = ("drums", "perc")

# Coups de batterie logiques communs à tous les kits.
HITS = ("kick", "snare", "clap", "hat", "ohat", "tom_lo", "tom_mid", "tom_hi", "rim", "shaker", "crash", "ride",
        "taiko", "frame")

# Notes GM (canal batterie) par coup ; ("prog", programme, note) = coup joué par un instrument mélodique GM.
GM_DRUM_MAP: dict[str, int | tuple[str, int, int]] = {
    "kick": 36, "snare": 38, "clap": 39, "hat": 42, "ohat": 46, "tom_lo": 41, "tom_mid": 45,
    "tom_hi": 48, "rim": 37, "shaker": 70, "crash": 49, "ride": 51, "taiko": ("prog", 116, 40), "frame": 60,
}

# Instruments joués en quintes à vide (power chords) plutôt qu'en accords complets.
POWER_CHORD = ("distortion_guitar", "overdrive_guitar")


@dataclass(frozen=True)
class Instrument:
    name: str
    kind: str                      # "melodic" | "drums"
    family: str                    # regroupement pour les variations (échange dans la même famille)
    roles: tuple[str, ...]
    synth: str                     # patch numpy (moteur principal ou repli)
    gm: tuple[int, int] | None = None   # (banque, programme) GM
    prefer: str = "synth"          # "gm" | "synth"
    octave: int = 0                # décalage d'octave naturel de l'instrument
    desc: str = ""


def _m(name, family, roles, synth, gm=None, prefer=None, octave=0, desc=""):
    return Instrument(name, "melodic", family, tuple(roles), synth, (0, gm) if gm is not None else None,
                      prefer or ("gm" if gm is not None else "synth"), octave, desc)


def _k(name, synth, gm_kit=None, desc=""):
    return Instrument(name, "drums", "kits", DRUM_ROLES, synth, (128, gm_kit) if gm_kit is not None else None,
                      "gm" if gm_kit is not None else "synth", 0, desc)


INSTRUMENTS: dict[str, Instrument] = {i.name: i for i in [
    # --- Orchestral / fantasy (GM) ---
    _m("strings", "strings", ["pad", "lead"], "string_pad", 48, desc="string ensemble, warm sustained"),
    _m("slow_strings", "strings", ["pad", "texture"], "string_pad", 49, desc="slow soft strings, ambient"),
    _m("tremolo_strings", "strings", ["pad", "texture"], "string_pad", 44, desc="tremolo strings, suspense"),
    _m("cello", "strings", ["bass", "lead", "pad"], "string_pad", 42, octave=-1, desc="solo cello, melancholic"),
    _m("contrabass", "strings", ["bass"], "sub_bass", 43, desc="orchestral double bass"),
    _m("pizzicato", "plucked", ["arp", "bass", "lead"], "pluck", 45, desc="pizzicato strings, playful/sneaky"),
    _m("harp", "plucked", ["arp", "lead", "bells"], "pluck", 46, desc="orchestral harp, magical/fairy"),
    _m("nylon_guitar", "plucked", ["arp", "lead"], "pluck", 24, desc="acoustic guitar, lute-like, tavern/folk"),
    _m("dulcimer", "plucked", ["arp", "lead"], "pluck", 15, desc="hammered dulcimer, medieval"),
    _m("koto", "plucked", ["arp", "lead"], "pluck", 107, desc="koto, eastern/asian fantasy"),
    _m("sitar", "plucked", ["lead", "arp"], "pluck", 104, desc="sitar, desert/oriental"),
    _m("kalimba", "plucked", ["arp", "bells"], "pluck", 108, desc="kalimba, gentle/cute"),
    _m("choir", "voices", ["pad", "texture"], "choir_pad", 52, desc="choir aahs, epic/sacred"),
    _m("voice_oohs", "voices", ["pad", "texture"], "choir_pad", 53, desc="soft ooh voices, ethereal"),
    _m("flute", "winds", ["lead"], "soft_lead", 73, desc="flute, pastoral/elven"),
    _m("pan_flute", "winds", ["lead"], "soft_lead", 75, desc="pan flute, ancient/mystic"),
    _m("ocarina", "winds", ["lead"], "soft_lead", 79, desc="ocarina, adventure/nostalgic"),
    _m("shakuhachi", "winds", ["lead", "texture"], "soft_lead", 77, desc="breathy bamboo flute, zen/mysterious"),
    _m("oboe", "winds", ["lead"], "soft_lead", 68, desc="oboe, pastoral/sad"),
    _m("clarinet", "winds", ["lead"], "soft_lead", 71, desc="clarinet, mellow"),
    _m("bagpipe", "winds", ["lead"], "saw_lead", 109, desc="bagpipe, highlands/celtic"),
    _m("fiddle", "strings", ["lead"], "saw_lead", 110, desc="fiddle, celtic/tavern jig"),
    _m("french_horn", "brass", ["lead", "pad"], "brass_synth", 60, desc="french horn, heroic/noble"),
    _m("brass", "brass", ["pad", "lead"], "brass_synth", 61, desc="brass section, epic/battle"),
    _m("trombone", "brass", ["bass", "lead"], "brass_synth", 57, octave=-1, desc="trombone, heavy/ominous"),
    _m("tuba", "brass", ["bass"], "saw_bass", 58, desc="tuba, low heavy"),
    _m("timpani", "orchestral_perc", ["bass"], "sub_bass", 47, desc="timpani rolls/hits, dramatic"),
    _m("celesta", "bells", ["bells", "arp"], "bell", 8, desc="celesta, magic/sparkle"),
    _m("glockenspiel", "bells", ["bells", "arp"], "bell", 9, desc="glockenspiel, bright sparkle"),
    _m("music_box", "bells", ["bells", "arp", "lead"], "bell", 10, desc="music box, dreamy/creepy"),
    _m("tubular_bells", "bells", ["bells"], "fm_bell", 14, desc="church/tubular bells, solemn"),
    _m("piano", "keys", ["pad", "arp", "lead"], "keys", 0, desc="acoustic piano"),
    _m("church_organ", "keys", ["pad"], "warm_pad", 19, desc="church organ, dark cathedral"),
    _m("warm_pad_gm", "pads", ["pad", "texture"], "warm_pad", 89, desc="warm analog pad"),
    _m("halo_pad", "pads", ["pad", "texture"], "glass_pad", 94, desc="halo pad, dreamy"),
    _m("sweep_pad", "pads", ["pad", "texture"], "dark_pad", 95, desc="sweeping pad, sci-fi"),
    _m("atmosphere_fx", "textures", ["texture"], "noise_texture", 99, desc="atmospheric FX pad"),
    _m("goblins_fx", "textures", ["texture"], "noise_texture", 101, desc="eerie goblin FX, dark forest"),
    _m("rain_fx", "textures", ["texture"], "noise_texture", 96, desc="rain FX texture"),
    # --- Jazz / pop / rock (GM) ---
    _m("electric_piano", "keys", ["pad", "arp", "lead"], "keys", 4, desc="Rhodes electric piano, jazz/soul/lo-fi comping"),
    _m("drawbar_organ", "keys", ["pad", "texture"], "warm_pad", 16, desc="Hammond organ, rock/soul/gospel"),
    _m("vibraphone", "bells", ["bells", "arp", "lead"], "bell", 11, desc="vibraphone, cool jazz/lounge"),
    _m("marimba", "bells", ["arp", "bells"], "pluck", 12, desc="marimba, tropical/playful"),
    _m("steel_guitar", "guitars", ["pad", "arp", "lead"], "pluck", 25, desc="steel-string acoustic guitar, pop/folk strumming"),
    _m("jazz_guitar", "guitars", ["pad", "arp", "lead"], "pluck", 26, desc="hollow-body jazz guitar, comping/melody"),
    _m("clean_guitar", "guitars", ["pad", "arp", "lead"], "pluck", 27, desc="clean electric guitar, pop/funk/indie"),
    _m("muted_guitar", "guitars", ["arp", "bass"], "pluck", 28, desc="palm-muted guitar, funk/chillhop riffs"),
    _m("overdrive_guitar", "guitars", ["pad", "lead", "arp"], "saw_lead", 29, desc="overdriven guitar, classic rock (power chords as pad)"),
    _m("distortion_guitar", "guitars", ["pad", "lead"], "saw_lead", 30, desc="distorted guitar, hard rock/metal (power chords as pad)"),
    _m("upright_bass", "bass", ["bass"], "sub_bass", 32, desc="acoustic upright bass, jazz walking bass"),
    _m("electric_bass", "bass", ["bass"], "saw_bass", 33, desc="fingered electric bass, pop/funk/soul"),
    _m("pick_bass", "bass", ["bass"], "saw_bass", 34, desc="picked electric bass, rock"),
    _m("fretless_bass", "bass", ["bass"], "sub_bass", 35, desc="fretless bass, smooth jazz/lo-fi"),
    _m("synth_strings", "strings", ["pad", "texture"], "string_pad", 50, desc="80s synth strings, pop/synthwave"),
    _m("trumpet", "brass", ["lead"], "brass_synth", 56, desc="trumpet, jazz/latin/fanfare"),
    _m("muted_trumpet", "brass", ["lead"], "soft_lead", 59, desc="muted trumpet, cool jazz/noir"),
    _m("synth_brass", "brass", ["pad", "lead"], "brass_synth", 62, desc="synth brass stabs, 80s pop/funk"),
    _m("alto_sax", "winds", ["lead"], "saw_lead", 65, desc="alto sax, jazz/pop solo"),
    _m("tenor_sax", "winds", ["lead"], "saw_lead", 66, desc="tenor sax, smoky jazz/soul"),
    # --- Synthés (numpy) : cyberpunk / électro / chiptune ---
    _m("supersaw_pad", "pads", ["pad"], "supersaw_pad", desc="wide detuned supersaw pad, synthwave/cyberpunk"),
    _m("dark_pad", "pads", ["pad", "texture"], "dark_pad", desc="dark filtered analog pad, noir/dystopia"),
    _m("glass_pad", "pads", ["pad", "texture"], "glass_pad", desc="glassy FM pad, cold/futuristic"),
    _m("warm_pad", "pads", ["pad"], "warm_pad", desc="soft warm synth pad"),
    _m("saw_bass", "bass", ["bass"], "saw_bass", desc="filtered saw bass, driving"),
    _m("sub_bass", "bass", ["bass"], "sub_bass", desc="deep sine sub bass"),
    _m("reese_bass", "bass", ["bass"], "reese_bass", desc="detuned reese bass, menacing"),
    _m("acid_bass", "bass", ["bass", "arp"], "acid_bass", desc="squelchy acid bass, techno"),
    _m("pluck_synth", "synth_plucks", ["arp", "lead"], "pluck_arp", desc="bright synth pluck for arpeggios"),
    _m("saw_lead", "leads", ["lead"], "saw_lead", desc="saw lead, synthwave hero"),
    _m("square_lead", "leads", ["lead", "arp"], "square_lead", desc="hollow square lead"),
    _m("fm_bell", "bells", ["bells", "arp"], "fm_bell", desc="FM bell, digital/neon"),
    _m("fm_keys", "keys", ["pad", "arp", "lead"], "keys", desc="FM electric piano, lo-fi/noir bar"),
    _m("drone", "textures", ["texture", "pad"], "drone", desc="low evolving drone, dread/mystery"),
    _m("noise_texture", "textures", ["texture"], "noise_texture", desc="filtered noise swells (wind/rain/city hum)"),
    _m("chip_square", "chip", ["lead", "arp"], "chip_square", desc="chiptune square"),
    _m("chip_triangle", "chip", ["bass"], "chip_triangle", desc="chiptune triangle bass"),
    # --- Kits ---
    _k("orchestral_kit", "cinematic_kit", 48, desc="concert drums/cymbals, orchestral"),
    _k("cinematic_kit", "cinematic_kit", desc="synth taiko/toms/big hits, trailer battle"),
    _k("tribal_kit", "tribal_kit", desc="frame drums, hand toms, shaker, fantasy/tavern"),
    _k("standard_kit", "909_kit", 0, desc="acoustic pop kit"),
    _k("room_kit", "909_kit", 8, desc="natural room kit, indie/pop"),
    _k("rock_kit", "909_kit", 16, desc="powerful rock kit"),
    _k("jazz_kit", "909_kit", 32, desc="jazz kit with ride cymbal (use groove swing)"),
    _k("brush_kit", "909_kit", 40, desc="brushes, soft jazz/lounge/bossa"),
    _k("808_kit", "808_kit", desc="TR-808 synth kit, trap/synthwave"),
    _k("909_kit", "909_kit", desc="TR-909 synth kit, techno/cyberpunk club"),
    _k("industrial_kit", "industrial_kit", desc="distorted metallic kit, dystopian/industrial"),
    _k("chip_kit", "chip_kit", desc="8-bit noise drums"),
]}


DEFAULT_BY_ROLE = {
    "pad": "warm_pad", "bass": "sub_bass", "arp": "pluck_synth", "lead": "saw_lead",
    "bells": "fm_bell", "texture": "noise_texture", "drums": "909_kit", "perc": "tribal_kit",
}


def get(name: str) -> Instrument:
    return INSTRUMENTS[name]


def compatible(name: str, role: str) -> bool:
    inst = INSTRUMENTS.get(name)
    if inst is None:
        return False
    if role in DRUM_ROLES:
        return inst.kind == "drums"
    return inst.kind == "melodic"


def same_family(name: str, role: str) -> list[str]:
    inst = INSTRUMENTS[name]
    return [i.name for i in INSTRUMENTS.values()
            if i.family == inst.family and i.name != name and compatible(i.name, role)]


def catalog_text() -> str:
    """Catalogue compact pour le prompt système du LLM."""
    lines = []
    for inst in INSTRUMENTS.values():
        roles = "/".join(inst.roles)
        lines.append(f"- {inst.name} [{roles}]: {inst.desc}")
    return "\n".join(lines)
