"""Export : WAV/OGG bouclables (métadonnées LOOPSTART/LOOPLENGTH) et MIDI pour inspection dans un DAW."""
from __future__ import annotations

import re
import struct
import unicodedata
from pathlib import Path

import numpy as np
import soundfile as sf

from .composer import Composer
from .config import EXPORTS_DIR, Settings
from .params import MusicParams
from .render import master, render_loop, render_oneshot


def slug(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.lower()).strip("_")
    return s[:48] or "piste"


def export_audio(params: MusicParams, settings: Settings, path: Path | None = None, fmt: str = "wav",
                 loop: bool = True, cycles: int = 1, bars: int | None = None) -> list[Path]:
    """Rend et écrit la piste. fmt : wav | ogg | both. Retourne les fichiers écrits."""
    audio = render_loop(params, settings, cycles) if loop else render_oneshot(params, settings, bars or params.loop_bars)
    audio = master(audio)
    if path is None:
        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        path = EXPORTS_DIR / f"{slug(params.title or 'piste')}_s{params.seed}"
    path = Path(path)
    base = path.with_suffix("") if path.suffix.lower() in (".wav", ".ogg", ".mp3") else path
    if path.suffix.lower() in (".wav", ".ogg", ".mp3") and fmt == "wav":
        fmt = path.suffix.lower()[1:]
    base.parent.mkdir(parents=True, exist_ok=True)
    written = []
    for ext in (["wav", "ogg"] if fmt == "both" else [fmt]):
        out = base.with_suffix(f".{ext}")
        if ext == "wav":
            _write_chunked(out, audio, settings.sample_rate, "WAV", "PCM_16")
        elif ext == "mp3":   # lisible partout (iPhone), mais boucle moins nette (silence d'encodeur)
            _write_chunked(out, audio, settings.sample_rate, "MP3", "MPEG_LAYER_III")
        else:
            loop_tag = f"LOOPSTART=0 LOOPLENGTH={audio.shape[0]}" if loop else ""
            _write_chunked(out, audio, settings.sample_rate, "OGG", "VORBIS", loop_tag)
        written.append(out)
    return written


def _write_chunked(path: Path, audio: np.ndarray, sr: int, fmt: str, subtype: str, comment: str = "") -> None:
    """Écriture par blocs : l'encodeur Vorbis de libsndfile déborde la pile (Windows) sur un gros tampon unique."""
    with sf.SoundFile(path, "w", sr, audio.shape[1], subtype, format=fmt) as f:
        if comment:
            # Convention RPG Maker / Godot / Ren'Py : points de boucle en commentaire Vorbis.
            f.comment = comment
        for i in range(0, audio.shape[0], 16384):
            f.write(audio[i:i + 16384])


def loop_seam_error(audio: np.ndarray) -> float:
    """Écart à la jointure fin->début comparé à l'écart moyen entre échantillons voisins (≈1 = invisible)."""
    seam = np.abs(audio[0] - audio[-1]).max()
    typical = np.abs(np.diff(audio, axis=0)).mean() + 1e-9
    return float(seam / typical)


# --- MIDI (fichier type 1 minimal, sans dépendance) ---
def _vlq(value: int) -> bytes:
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.insert(0, (value & 0x7F) | 0x80)
        value >>= 7
    return bytes(out)


def export_midi(params: MusicParams, path: Path, cycles: int = 1) -> Path:
    from . import instruments as inst
    from .instruments import GM_DRUM_MAP

    ppq = 480
    comp = Composer(params, evolve=False)
    per_track: dict[int, list[tuple[int, int, int, int]]] = {i: [] for i in range(len(params.tracks))}
    bar_ticks = params.beats_per_bar * ppq
    for bar in range(params.loop_bars * cycles):
        for ev in comp.compose_bar(bar):
            start = bar * bar_ticks + int(ev.start * ppq)
            dur = max(1, int(ev.dur * ppq))
            if ev.hit:
                mapped = GM_DRUM_MAP.get(ev.hit, 38)
                key = mapped[2] if isinstance(mapped, tuple) else mapped
            else:
                key = ev.pitch
            vel = max(1, min(127, int(ev.vel * 127)))
            per_track[ev.track] += [(start, 1, key, vel), (start + dur, 0, key, 0)]
    tempo = int(60_000_000 / params.tempo)
    chunks = [b"\x00\xff\x51\x03" + struct.pack(">I", tempo)[1:] + b"\x00\xff\x2f\x00"]
    chan_iter = iter([c for c in range(16) if c != 9])
    for i, spec in enumerate(params.tracks):
        ins = inst.get(spec.instrument)
        chan = 9 if ins.kind == "drums" else next(chan_iter, 0)
        body = bytearray()
        name = f"{spec.role}:{spec.instrument}".encode()
        body += b"\x00\xff\x03" + _vlq(len(name)) + name
        if ins.kind != "drums" and ins.gm:
            body += bytes([0, 0xC0 | chan, ins.gm[1]])
        body += bytes([0, 0xB0 | chan, 7, int(127 * spec.volume ** 0.5)])
        now = 0
        for t, kind, key, vel in sorted(per_track[i], key=lambda e: (e[0], e[1])):
            body += _vlq(t - now) + bytes([(0x90 if kind else 0x80) | chan, key & 0x7F, vel])
            now = t
        body += b"\x00\xff\x2f\x00"
        chunks.append(bytes(body))
    data = b"MThd" + struct.pack(">IHHH", 6, 1, len(chunks), ppq)
    for c in chunks:
        data += b"MTrk" + struct.pack(">I", len(c)) + c
    path = Path(path).with_suffix(".mid")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path
