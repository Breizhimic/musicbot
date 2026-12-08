"""Synthé soustractif/FM en numpy : oscillateurs PolyBLEP, enveloppes ADSR, filtre à balayage.

Chaque note est rendue d'un bloc (vectorisé) puis mise en cache : les arpèges et motifs répétés
ne coûtent presque rien en temps réel.
"""
from __future__ import annotations

import threading
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.signal import butter, sosfilt


@dataclass(frozen=True)
class Patch:
    osc: str = "saw"          # sine | triangle | saw | square | pulse | noise | fm
    voices: int = 1           # voix désaccordées (supersaw)
    detune: float = 0.0       # écart total en cents
    osc2: str = ""            # second oscillateur optionnel
    osc2_level: float = 0.0
    osc2_semi: float = 0.0
    sub: float = 0.0          # sous-oscillateur sinus -1 octave
    noise: float = 0.0
    attack: float = 0.01
    decay: float = 0.2
    sustain: float = 0.7
    release: float = 0.3
    cutoff: float = 4000.0    # Hz (modulé par la brillance)
    cutoff_env: float = 0.0   # multiplicateur de coupure au pic de l'enveloppe de filtre
    filter_decay: float = 0.3
    fm_ratio: float = 2.0
    fm_index: float = 0.0
    fm_decay: float = 0.0     # 0 = indice constant
    vibrato: float = 0.0      # cents
    vibrato_rate: float = 5.0
    vibrato_delay: float = 0.3
    drive: float = 0.0
    gain: float = 0.35


PATCHES: dict[str, Patch] = {
    "warm_pad": Patch(voices=4, detune=14, attack=0.6, decay=0.8, sustain=0.8, release=1.4, cutoff=2300, cutoff_env=0.5, filter_decay=1.0, gain=0.16),
    "dark_pad": Patch(voices=5, detune=12, sub=0.3, attack=1.0, decay=1.0, sustain=0.85, release=2.0, cutoff=1400, cutoff_env=0.8, filter_decay=2.0, gain=0.17),
    "glass_pad": Patch(osc="fm", fm_ratio=3.0, fm_index=1.2, osc2="triangle", osc2_level=0.4, osc2_semi=12, attack=0.4, decay=1.0, sustain=0.7, release=1.6, cutoff=6000, vibrato=4, gain=0.16),
    "supersaw_pad": Patch(voices=7, detune=28, attack=0.25, decay=0.6, sustain=0.8, release=1.0, cutoff=4000, cutoff_env=1.0, filter_decay=0.6, gain=0.12),
    "string_pad": Patch(voices=3, detune=10, attack=0.35, decay=0.5, sustain=0.85, release=0.9, cutoff=3300, vibrato=6, vibrato_rate=5.2, gain=0.16),
    "choir_pad": Patch(osc="triangle", voices=3, detune=9, osc2="saw", osc2_level=0.15, attack=0.5, decay=0.6, sustain=0.85, release=1.2, cutoff=2200, vibrato=10, vibrato_rate=4.8, gain=0.22),
    "pluck": Patch(osc="saw", osc2="triangle", osc2_level=0.5, attack=0.002, decay=0.5, sustain=0.0, release=0.25, cutoff=1800, cutoff_env=3.0, filter_decay=0.12, gain=0.3),
    "pluck_arp": Patch(osc="square", voices=2, detune=8, attack=0.002, decay=0.28, sustain=0.0, release=0.18, cutoff=3200, cutoff_env=4.0, filter_decay=0.08, gain=0.22),
    "soft_lead": Patch(osc="triangle", osc2="sine", osc2_level=0.6, osc2_semi=12, noise=0.02, attack=0.06, decay=0.3, sustain=0.8, release=0.25, cutoff=5000, vibrato=14, vibrato_rate=5.5, gain=0.3),
    "saw_lead": Patch(voices=2, detune=9, attack=0.02, decay=0.3, sustain=0.75, release=0.3, cutoff=3200, cutoff_env=1.0, filter_decay=0.25, vibrato=10, gain=0.2),
    "square_lead": Patch(osc="square", attack=0.01, decay=0.2, sustain=0.7, release=0.2, cutoff=3000, vibrato=8, gain=0.2),
    "brass_synth": Patch(voices=3, detune=8, attack=0.08, decay=0.3, sustain=0.75, release=0.35, cutoff=1000, cutoff_env=2.5, filter_decay=0.25, gain=0.2),
    "saw_bass": Patch(sub=0.5, attack=0.005, decay=0.3, sustain=0.6, release=0.12, cutoff=600, cutoff_env=2.0, filter_decay=0.12, drive=0.3, gain=0.28),
    "sub_bass": Patch(osc="sine", osc2="triangle", osc2_level=0.25, attack=0.008, decay=0.2, sustain=0.9, release=0.15, cutoff=900, gain=0.4),
    "reese_bass": Patch(voices=2, detune=22, sub=0.6, attack=0.01, decay=0.4, sustain=0.85, release=0.2, cutoff=520, cutoff_env=0.6, filter_decay=0.5, drive=0.4, gain=0.24),
    "acid_bass": Patch(osc="square", attack=0.003, decay=0.25, sustain=0.4, release=0.1, cutoff=350, cutoff_env=7.0, filter_decay=0.1, drive=0.5, gain=0.25),
    "fm_bell": Patch(osc="fm", fm_ratio=3.5, fm_index=3.0, fm_decay=0.6, attack=0.002, decay=1.8, sustain=0.0, release=1.5, cutoff=9000, gain=0.22),
    "bell": Patch(osc="fm", fm_ratio=2.76, fm_index=1.8, fm_decay=1.0, osc2="sine", osc2_level=0.3, osc2_semi=12, attack=0.002, decay=2.2, sustain=0.0, release=1.8, cutoff=10000, gain=0.22),
    "keys": Patch(osc="fm", fm_ratio=1.0, fm_index=1.6, fm_decay=0.4, attack=0.004, decay=1.2, sustain=0.25, release=0.4, cutoff=5000, gain=0.26),
    "drone": Patch(voices=4, detune=7, sub=0.4, attack=2.0, decay=2.0, sustain=0.9, release=3.0, cutoff=450, cutoff_env=0.4, filter_decay=3.0, vibrato=3, vibrato_rate=0.3, vibrato_delay=0.0, gain=0.18),
    "noise_texture": Patch(osc="noise", attack=1.8, decay=1.0, sustain=0.8, release=2.5, cutoff=2800, cutoff_env=0.6, filter_decay=3.0, gain=0.1),
    "chip_square": Patch(osc="pulse", attack=0.002, decay=0.1, sustain=0.6, release=0.05, cutoff=14000, vibrato=12, vibrato_delay=0.2, gain=0.14),
    "chip_triangle": Patch(osc="triangle", attack=0.002, decay=0.05, sustain=0.9, release=0.04, cutoff=14000, gain=0.45),
}


def _polyblep(t: np.ndarray, dt: np.ndarray | float) -> np.ndarray:
    out = np.zeros_like(t)
    m = t < dt
    x = t[m] / (dt[m] if isinstance(dt, np.ndarray) else dt)
    out[m] = x + x - x * x - 1.0
    m = t > 1.0 - dt
    x = (t[m] - 1.0) / (dt[m] if isinstance(dt, np.ndarray) else dt)
    out[m] = x * x + x + x + 1.0
    return out


def _osc(kind: str, phase: np.ndarray, dt: np.ndarray | float, rs: np.random.Generator) -> np.ndarray:
    t = phase % 1.0
    if kind == "sine":
        return np.sin(2 * np.pi * t)
    if kind == "triangle":
        return 4.0 * np.abs(t - 0.5) - 1.0
    if kind == "saw":
        return 2.0 * t - 1.0 - _polyblep(t, dt)
    if kind in ("square", "pulse"):
        # Impulsion = différence de deux dents de scie décalées (chacune anti-repliement PolyBLEP).
        width = 0.5 if kind == "square" else 0.25
        t2 = (t + width) % 1.0
        return (2.0 * t - 1.0 - _polyblep(t, dt)) - (2.0 * t2 - 1.0 - _polyblep(t2, dt))
    if kind == "noise":
        return rs.uniform(-1.0, 1.0, phase.shape[0])
    return np.sin(2 * np.pi * t)


def adsr(n_on: int, n_total: int, sr: int, a: float, d: float, s: float, r: float) -> np.ndarray:
    """Enveloppe ADSR : n_on échantillons tenus, puis relâchement jusqu'à n_total."""
    env = np.empty(n_total, dtype=np.float64)
    na, nd = max(1, int(a * sr)), max(1, int(d * sr))
    idx = np.arange(n_on, dtype=np.float64)
    on = np.where(idx < na, idx / na, s + (1.0 - s) * np.exp(-(idx - na) / (nd / 4.0)))
    env[:n_on] = on
    level = on[-1] if n_on else 0.0
    nr = n_total - n_on
    if nr > 0:
        env[n_on:] = level * np.exp(-np.arange(nr) / max(1.0, r * sr / 5.0))
    return env


@lru_cache(maxsize=64)
def _lowpass_sos(cutoff: float, sr: int):
    fc = min(max(cutoff, 30.0), sr * 0.45)
    return butter(2, fc, btype="low", fs=sr, output="sos")


def _lowpass(x: np.ndarray, cutoff: float, sr: int) -> np.ndarray:
    if cutoff >= sr * 0.44:
        return x
    return sosfilt(_lowpass_sos(round(cutoff, -1), sr), x)


class ByteBudgetCache:
    """Cache LRU borné en mémoire (les nappes longues pèsent plusieurs centaines de Ko)."""

    def __init__(self, max_bytes: int):
        self.max_bytes = max_bytes
        self.used = 0
        self.data: OrderedDict = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key):
        with self.lock:
            val = self.data.get(key)
            if val is not None:
                self.data.move_to_end(key)
            return val

    def put(self, key, val: np.ndarray) -> None:
        with self.lock:
            if key in self.data:
                return
            self.data[key] = val
            self.used += val.nbytes
            while self.used > self.max_bytes and self.data:
                _, old = self.data.popitem(last=False)
                self.used -= old.nbytes


NOTE_CACHE = ByteBudgetCache(256 * 1024 * 1024)


class NumpySynth:
    def __init__(self, sr: int):
        self.sr = sr

    def render(self, patch_name: str, midi: int, dur_s: float, vel: float, brightness: float) -> np.ndarray:
        """Note mono float32 (tenue + relâchement). Cache sur durée quantifiée et brillance arrondie."""
        n_on = max(64, int(round(dur_s * self.sr / 128.0)) * 128)
        bq = round(brightness * 10) / 10
        vq = round(min(1.0, max(0.0, vel)) * 4) / 4   # 5 paliers de vélocité -> timbre
        key = (self.sr, patch_name, midi, n_on, bq, vq)
        wave = NOTE_CACHE.get(key)
        if wave is None:
            wave = _render(*key)
            NOTE_CACHE.put(key, wave)
        return wave * (0.35 + 0.65 * vel)


def _render(sr: int, patch_name: str, midi: int, n_on: int, brightness: float, velq: float) -> np.ndarray:
    pt = PATCHES[patch_name]
    n_total = n_on + int(pt.release * sr * 1.2)
    rs = np.random.default_rng(midi * 7919 + zlib.crc32(patch_name.encode()))
    t = np.arange(n_total) / sr
    freq = 440.0 * 2 ** ((midi - 69) / 12)
    vib = None
    if pt.vibrato:
        ramp = np.clip((t - pt.vibrato_delay) / 0.4, 0, 1) if pt.vibrato_delay else 1.0
        vib = 2 ** (pt.vibrato / 1200 * ramp * np.sin(2 * np.pi * pt.vibrato_rate * t))

    def phase_for(f: float, offset: float) -> tuple[np.ndarray, np.ndarray | float]:
        if vib is None:
            return offset + f * t, f / sr
        inst_f = f * vib
        return offset + np.cumsum(inst_f) / sr, inst_f / sr

    sig = np.zeros(n_total)
    if pt.osc == "fm":
        index = pt.fm_index * (0.6 + 0.4 * velq) * (0.7 + 0.6 * brightness)
        if pt.fm_decay:
            index = index * np.exp(-t / pt.fm_decay)
        ph, _ = phase_for(freq, 0.0)
        mod_ph, _ = phase_for(freq * pt.fm_ratio, 0.0)
        sig += np.sin(2 * np.pi * ph + index * np.sin(2 * np.pi * mod_ph))
    else:
        voices = max(1, pt.voices)
        for v in range(voices):
            cents = 0.0 if voices == 1 else (v / (voices - 1) - 0.5) * pt.detune
            f = freq * 2 ** (cents / 1200)
            ph, dt = phase_for(f, rs.random() if voices > 1 else 0.0)
            sig += _osc(pt.osc, ph, dt, rs)
        sig /= np.sqrt(voices)
    if pt.osc2 and pt.osc2_level:
        f2 = freq * 2 ** (pt.osc2_semi / 12)
        ph, dt = phase_for(f2, 0.0)
        sig += pt.osc2_level * _osc(pt.osc2, ph, dt, rs)
    if pt.sub:
        sig += pt.sub * np.sin(2 * np.pi * freq * 0.5 * t)
    if pt.noise:
        sig += pt.noise * rs.uniform(-1, 1, n_total)

    # Filtre : la brillance décale la coupure de ±1.5 octave ; balayage par fondu entre deux versions filtrées.
    cutoff = pt.cutoff * 2 ** ((brightness - 0.5) * 3.0) * (0.8 + 0.4 * velq)
    if pt.osc == "noise":
        cutoff = max(cutoff, freq * 2)
    low = _lowpass(sig, cutoff, sr)
    if pt.cutoff_env > 0:
        high = _lowpass(sig, cutoff * (1 + pt.cutoff_env), sr)
        fenv = np.exp(-t / max(pt.filter_decay, 1e-3))
        sig = low + (high - low) * fenv
    else:
        sig = low
    if pt.drive:
        sig = np.tanh(sig * (1 + 3 * pt.drive)) / np.tanh(1 + 3 * pt.drive)
    env = adsr(n_on, n_total, sr, pt.attack, pt.decay, pt.sustain, pt.release)
    out = (sig * env * pt.gain).astype(np.float32)
    out.setflags(write=False)
    return out
