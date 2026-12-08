"""Effets de bus en flux continu : réverbe (réponse impulsionnelle synthétique), delay synchronisé, limiteur."""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt


class Convolver:
    """Convolution stéréo par blocs, avec conservation de la queue entre les blocs (aucune coupure)."""

    def __init__(self) -> None:
        self.ir: np.ndarray | None = None
        self.tail = np.zeros((0, 2), dtype=np.float32)

    def set_ir(self, ir: np.ndarray) -> None:
        self.ir = ir.astype(np.float32)

    def process(self, x: np.ndarray) -> np.ndarray:
        n = x.shape[0]
        if self.ir is None:
            return np.zeros_like(x)
        wet_len = n + self.ir.shape[0] - 1
        y = np.zeros((max(wet_len, self.tail.shape[0]), 2), dtype=np.float32)
        if np.any(x):
            for c in range(2):
                y[:wet_len, c] = fftconvolve(x[:, c], self.ir[:, c])
        y[: self.tail.shape[0]] += self.tail
        self.tail = y[n:].copy()
        return y[:n]

    def reset(self) -> None:
        self.tail = np.zeros((0, 2), dtype=np.float32)


def reverb_ir(sr: int, size: float, brightness: float, seed: int = 7) -> np.ndarray:
    """Réponse impulsionnelle : bruit décorrélé L/R, aigus qui s'éteignent plus vite que les graves."""
    t60 = 0.7 + 3.8 * size
    n = int(sr * t60)
    t = np.arange(n) / sr
    rs = np.random.default_rng(seed)
    ir = np.zeros((n, 2))
    split = 1500 + 3500 * brightness
    lo_sos = butter(2, split, btype="low", fs=sr, output="sos")
    hi_sos = butter(2, split, btype="high", fs=sr, output="sos")
    for c in range(2):
        nz = rs.standard_normal(n)
        low = sosfilt(lo_sos, nz) * np.exp(-6.9 * t / t60)
        high = sosfilt(hi_sos, nz) * np.exp(-6.9 * t / (t60 * (0.35 + 0.4 * brightness)))
        ir[:, c] = low + high
    ir *= np.minimum(t / 0.03, 1.0)[:, None]          # attaque douce (pré-délai perçu)
    pre = int(0.018 * sr)
    ir = np.vstack([np.zeros((pre, 2)), ir])
    ir /= np.sqrt(np.sum(ir ** 2) / 2) + 1e-9           # énergie normalisée
    return ir * 0.9


def delay_ir(sr: int, beat_s: float, feedback: float, brightness: float) -> np.ndarray:
    """Delay ping-pong en croche pointée, répétitions de plus en plus sombres."""
    step = int(0.75 * beat_s * sr)
    repeats = 6
    ir = np.zeros((step * repeats + 1, 2))
    for k in range(1, repeats + 1):
        ir[k * step, (k + 1) % 2] = feedback ** (k - 1)
    cutoff = 2500 + 5000 * brightness
    return sosfilt(butter(1, cutoff, btype="low", fs=sr, output="sos"), ir, axis=0)


def soft_limit(x: np.ndarray, ceiling: float = 0.98) -> np.ndarray:
    """Saturation douce au-dessus de 0.6 ; linéaire en dessous (pas de coloration aux volumes normaux)."""
    knee = 0.6
    a = np.abs(x)
    over = a > knee
    if not np.any(over):
        return x
    out = x.copy()
    room = ceiling - knee
    out[over] = np.sign(x[over]) * (knee + room * np.tanh((a[over] - knee) / room))
    return out


def pan_gains(pan: float) -> tuple[float, float]:
    angle = (pan + 1) * np.pi / 4
    return float(np.cos(angle)), float(np.sin(angle))
