"""Crée les presets d'exemple (palettes réactives), des variations et les extraits audio de exports/samples."""
from __future__ import annotations

import time

import soundfile as sf

from musicbot.config import EXPORTS_DIR, load_settings
from musicbot.export import export_audio
from musicbot.params import validate
from musicbot.presets import PresetStore
from musicbot.styles import STYLES

NAMES = {
    ("fantasy", "ambient"): "fantasy_sanctuary", ("fantasy", "gentle"): "fantasy_exploration",
    ("fantasy", "active"): "fantasy_tavern", ("fantasy", "intense"): "fantasy_combat",
    ("cyberpunk", "ambient"): "cyber_city_rain", ("cyberpunk", "gentle"): "cyber_bar",
    ("cyberpunk", "active"): "cyber_club", ("cyberpunk", "intense"): "cyber_hacking",
}


def main() -> None:
    settings = load_settings()
    store = PresetStore()
    out = EXPORTS_DIR / "samples"
    for (style, band), name in NAMES.items():
        params = validate(STYLES[style].palettes[band])[0]
        store.save(name, params, {"from": f"palette réactive {style}/{band}"}, overwrite=True, tags=[style, band])
        t0 = time.perf_counter()
        files = export_audio(params, settings, out / name, fmt="ogg")
        dur = sf.info(files[0]).duration
        print(f"{name:22s} {params.tempo:>4.0f} BPM {params.key:2s} {params.mode:10s} {dur:5.1f} s  rendu {time.perf_counter() - t0:4.1f} s")
    for name in ("fantasy_exploration", "cyber_club"):
        for v in store.add_variations(name, 3, 0.6, seed=42):
            export_audio(store.load(name).get_params(v["id"]), settings, out / f"{name}_v{v['id']}", fmt="ogg")
            print(f"  {name} v{v['id']} : " + " ; ".join(v["changes"][:5]))


if __name__ == "__main__":
    main()
