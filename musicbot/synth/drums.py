"""Batteries synthétisées (808, 909, industrielle, cinématique/taiko, tribale, chiptune)."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy.signal import butter, sosfilt

HIT_PAN = {"hat": 0.25, "ohat": 0.25, "shaker": -0.3, "tom_hi": 0.35, "tom_mid": 0.0, "tom_lo": -0.3,
           "rim": 0.2, "frame": -0.2, "crash": -0.15, "ride": 0.3}


def _t(sr: int, seconds: float) -> np.ndarray:
    return np.arange(int(sr * seconds)) / sr


def _filt(x: np.ndarray, sr: int, kind: str, f) -> np.ndarray:
    return sosfilt(butter(2, f, btype=kind, fs=sr, output="sos"), x)


def _nz(n: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).uniform(-1, 1, n)


def kick(sr, f0=160.0, f1=48.0, sweep=0.04, decay=0.35, click=0.3, drive=0.0, seed=1):
    t = _t(sr, decay * 4.5)
    f = f1 + (f0 - f1) * np.exp(-t / sweep)
    body = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t / decay)
    y = body + click * _nz(len(t), seed) * np.exp(-t / 0.004)
    if drive:
        y = np.tanh(y * (1 + 4 * drive)) / np.tanh(1 + 4 * drive)
    return y


def snare(sr, tone=190.0, tone_decay=0.08, noise_decay=0.16, hp=1200.0, tone_mix=0.5, drive=0.0, seed=2):
    t = _t(sr, max(tone_decay, noise_decay) * 5)
    body = np.sin(2 * np.pi * tone * t) * np.exp(-t / tone_decay) * tone_mix
    nz = _filt(_nz(len(t), seed), sr, "high", hp) * np.exp(-t / noise_decay)
    y = body + nz
    if drive:
        y = np.tanh(y * (1 + 5 * drive))
    return y


def hat(sr, decay=0.05, metallic=True, hp=7000.0, seed=3):
    t = _t(sr, decay * 6)
    if metallic:
        freqs = (205.3, 304.4, 369.6, 522.7, 540.0, 800.0)
        src = sum(np.sign(np.sin(2 * np.pi * f * t)) for f in freqs) / 6
        src = 0.6 * src + 0.4 * _nz(len(t), seed)
    else:
        src = _nz(len(t), seed)
    return _filt(src, sr, "high", hp) * np.exp(-t / decay)


def clap(sr, decay=0.18, seed=4):
    t = _t(sr, decay * 5)
    nz = _filt(_nz(len(t), seed), sr, "band", (900, 2600))
    env = np.exp(-t / decay) * 0.6
    for k in range(3):
        env += np.where(t >= k * 0.011, np.exp(-(t - k * 0.011) / 0.006), 0) * (t >= k * 0.011)
    return nz * env


def tom(sr, f=110.0, decay=0.3, sweep=0.08, seed=5):
    t = _t(sr, decay * 4)
    freq = f * (1 + 0.6 * np.exp(-t / sweep))
    body = np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-t / decay)
    nz = _filt(_nz(len(t), seed), sr, "low", 2000) * np.exp(-t / 0.02) * 0.3
    return body + nz


def taiko(sr, f=62.0, decay=0.75, seed=6):
    t = _t(sr, decay * 4)
    freq = f * (1 + 0.5 * np.exp(-t / 0.05))
    body = np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-t / decay)
    skin = _filt(_nz(len(t), seed), sr, "low", 700) * np.exp(-t / 0.18) * 0.8
    slap = _filt(_nz(len(t), seed + 1), sr, "band", (1500, 5000)) * np.exp(-t / 0.008) * 0.5
    return np.tanh((body + skin + slap) * 1.4)


def frame(sr, f=180.0, decay=0.22, seed=7):
    t = _t(sr, decay * 4)
    body = np.sin(2 * np.pi * f * (1 + 0.15 * np.exp(-t / 0.03)) * t) * np.exp(-t / decay)
    jingle = _filt(_nz(len(t), seed), sr, "band", (600, 2500)) * np.exp(-t / 0.06) * 0.5
    return body + jingle


def shaker(sr, decay=0.07, seed=8):
    t = _t(sr, decay * 5)
    env = np.minimum(t / 0.015, 1.0) * np.exp(-t / decay)
    return _filt(_nz(len(t), seed), sr, "band", (4000, 11000)) * env


def rim(sr, seed=9):
    t = _t(sr, 0.08)
    return (np.sin(2 * np.pi * 1700 * t) * 0.6 + _filt(_nz(len(t), seed), sr, "high", 3000)) * np.exp(-t / 0.012)


def crash(sr, decay=1.3, seed=10):
    t = _t(sr, decay * 3)
    freqs = (296.0, 457.0, 612.0, 845.0, 1063.0, 1370.0)
    metal = sum(np.sign(np.sin(2 * np.pi * f * t)) for f in freqs) / 6
    src = 0.35 * metal + 0.65 * _nz(len(t), seed)
    return _filt(src, sr, "high", 4000) * np.exp(-t / decay) * np.minimum(t / 0.004, 1.0)


def ride(sr, decay=0.9, seed=12):
    """Cymbale ride : cloche métallique + souffle, attaque nette (swing jazz)."""
    t = _t(sr, decay * 3)
    freqs = (401.0, 609.0, 873.0, 1231.0, 1587.0, 2303.0)
    metal = sum(np.sin(2 * np.pi * f * t) for f in freqs) / 6
    wash = _filt(_nz(len(t), seed), sr, "high", 6000) * 0.5
    ping = np.sin(2 * np.pi * 3150 * t) * np.exp(-t / 0.08) * 0.4
    return (_filt(metal, sr, "high", 2500) * 0.6 + wash + ping) * np.exp(-t / decay)


def _bitcrush(x: np.ndarray, steps: int = 8, hold: int = 4) -> np.ndarray:
    held = np.repeat(x[::hold], hold)[: len(x)]
    return np.round(held * steps) / steps


def _decaying_noise(sr: int, seconds: float, decay: float, seed: int) -> np.ndarray:
    t = _t(sr, seconds)
    return _nz(len(t), seed) * np.exp(-t / decay)


def _chip(y: np.ndarray, sr: int, decay: float) -> np.ndarray:
    """Version 1 bit d'un son tonal : signe de l'onde, enveloppe recalculée."""
    return np.sign(y) * np.exp(-np.arange(len(y)) / sr / decay)


KITS: dict[str, dict] = {
    "808_kit": {
        "kick": lambda sr: kick(sr, f0=120, f1=45, sweep=0.06, decay=0.55, click=0.15),
        "snare": lambda sr: snare(sr, tone=220, tone_decay=0.06, noise_decay=0.12, hp=2000, tone_mix=0.7),
        "clap": lambda sr: clap(sr, decay=0.2),
        "hat": lambda sr: hat(sr, decay=0.04),
        "ohat": lambda sr: hat(sr, decay=0.3),
        "tom_lo": lambda sr: tom(sr, 90, 0.35), "tom_mid": lambda sr: tom(sr, 130, 0.3), "tom_hi": lambda sr: tom(sr, 180, 0.25),
        "rim": rim, "shaker": shaker, "crash": crash,
        "taiko": lambda sr: taiko(sr, 55, 0.6), "frame": frame,
    },
    "909_kit": {
        "kick": lambda sr: kick(sr, f0=230, f1=52, sweep=0.03, decay=0.28, click=0.5, drive=0.35),
        "snare": lambda sr: snare(sr, tone=180, tone_decay=0.07, noise_decay=0.18, hp=1500, tone_mix=0.45, drive=0.1),
        "clap": lambda sr: clap(sr, decay=0.16),
        "hat": lambda sr: hat(sr, decay=0.035, metallic=False, hp=8000),
        "ohat": lambda sr: hat(sr, decay=0.22, metallic=False, hp=7000),
        "tom_lo": lambda sr: tom(sr, 100, 0.3), "tom_mid": lambda sr: tom(sr, 140, 0.25), "tom_hi": lambda sr: tom(sr, 200, 0.22),
        "rim": rim, "shaker": shaker, "crash": crash, "ride": ride,
        "taiko": lambda sr: taiko(sr, 60, 0.6), "frame": frame,
    },
    "industrial_kit": {
        "kick": lambda sr: kick(sr, f0=200, f1=42, sweep=0.03, decay=0.4, click=0.8, drive=0.9),
        "snare": lambda sr: snare(sr, tone=160, tone_decay=0.1, noise_decay=0.25, hp=900, tone_mix=0.4, drive=0.8),
        "clap": lambda sr: np.tanh(clap(sr, decay=0.25) * 4),
        "hat": lambda sr: _bitcrush(hat(sr, decay=0.05), 6, 3),
        "ohat": lambda sr: _bitcrush(hat(sr, decay=0.25), 6, 3),
        "tom_lo": lambda sr: np.tanh(tom(sr, 80, 0.4) * 3), "tom_mid": lambda sr: np.tanh(tom(sr, 110, 0.35) * 3),
        "tom_hi": lambda sr: np.tanh(tom(sr, 150, 0.3) * 3),
        "rim": lambda sr: np.tanh(rim(sr) * 3), "shaker": shaker, "crash": lambda sr: crash(sr, 1.0),
        "taiko": lambda sr: taiko(sr, 50, 0.7), "frame": frame,
    },
    "cinematic_kit": {
        "kick": lambda sr: kick(sr, f0=90, f1=38, sweep=0.08, decay=0.7, click=0.2, drive=0.2),
        "snare": lambda sr: snare(sr, tone=150, tone_decay=0.12, noise_decay=0.3, hp=800, tone_mix=0.5),
        "clap": lambda sr: clap(sr, decay=0.3),
        "hat": lambda sr: hat(sr, decay=0.05), "ohat": lambda sr: hat(sr, decay=0.4),
        "tom_lo": lambda sr: tom(sr, 70, 0.6), "tom_mid": lambda sr: tom(sr, 95, 0.5), "tom_hi": lambda sr: tom(sr, 130, 0.4),
        "rim": rim, "shaker": shaker, "crash": lambda sr: crash(sr, 2.0),
        "taiko": lambda sr: taiko(sr, 58, 0.9), "frame": lambda sr: frame(sr, 150, 0.3),
    },
    "tribal_kit": {
        "kick": lambda sr: taiko(sr, 70, 0.4),
        "snare": lambda sr: frame(sr, 220, 0.15),
        "clap": lambda sr: clap(sr, decay=0.12),
        "hat": lambda sr: shaker(sr, 0.04), "ohat": lambda sr: shaker(sr, 0.15),
        "tom_lo": lambda sr: tom(sr, 85, 0.4), "tom_mid": lambda sr: tom(sr, 120, 0.3), "tom_hi": lambda sr: tom(sr, 170, 0.22),
        "rim": rim, "shaker": shaker, "crash": lambda sr: crash(sr, 1.2),
        "taiko": lambda sr: taiko(sr, 62, 0.75), "frame": frame,
    },
    "chip_kit": {
        "kick": lambda sr: _chip(kick(sr, f0=300, f1=50, sweep=0.02, decay=0.12, click=0), sr, 0.08),
        "snare": lambda sr: _bitcrush(_decaying_noise(sr, 0.2, 0.05, 11), 4, 6),
        "clap": lambda sr: _bitcrush(_decaying_noise(sr, 0.2, 0.06, 12), 4, 4),
        "hat": lambda sr: _bitcrush(_decaying_noise(sr, 0.05, 0.012, 13), 4, 1),
        "ohat": lambda sr: _bitcrush(_decaying_noise(sr, 0.2, 0.06, 14), 4, 1),
        "tom_lo": lambda sr: _chip(tom(sr, 100, 0.15), sr, 0.12),
        "tom_mid": lambda sr: _chip(tom(sr, 150, 0.12), sr, 0.1),
        "tom_hi": lambda sr: _chip(tom(sr, 220, 0.1), sr, 0.08),
        "rim": lambda sr: _bitcrush(rim(sr), 4, 2),
        "shaker": lambda sr: _bitcrush(shaker(sr), 4, 1),
        "crash": lambda sr: _bitcrush(_decaying_noise(sr, 0.8, 0.25, 15), 4, 2),
        "taiko": lambda sr: _chip(taiko(sr, 60, 0.3), sr, 0.2),
        "frame": lambda sr: _bitcrush(frame(sr), 4, 2),
    },
}

GAIN = {"kick": 0.55, "snare": 0.55, "clap": 0.5, "hat": 0.28, "ohat": 0.24, "tom_lo": 0.55, "tom_mid": 0.5,
        "tom_hi": 0.45, "rim": 0.3, "shaker": 0.25, "crash": 0.28, "ride": 0.2, "taiko": 0.6, "frame": 0.45}


@lru_cache(maxsize=256)
def drum_hit(kit: str, hit: str, sr: int) -> np.ndarray:
    fn = KITS.get(kit, KITS["909_kit"]).get(hit) or KITS["909_kit"].get(hit) or crash
    y = np.asarray(fn(sr), dtype=np.float64)
    peak = float(np.max(np.abs(y))) or 1.0
    out = (y / peak * GAIN.get(hit, 0.5)).astype(np.float32)
    out.setflags(write=False)
    return out
