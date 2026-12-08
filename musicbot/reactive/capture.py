"""Capture micro continue : fréquence native du périphérique, conversion mono 16 kHz, blocs de 0.25 s."""
from __future__ import annotations

import queue
import time
from math import gcd

import numpy as np
from scipy.signal import resample_poly

from .features import SR

BLOCK_S = 0.25


class SampleClock:
    """Horodatage au compteur d'échantillons.

    Les pilotes Windows (MME surtout) livrent les blocs par rafales : l'heure d'arrivée d'un callback est
    fausse de plusieurs centaines de ms. On date donc chaque échantillon par comptage, ancré sur l'estimation
    la moins retardée observée, avec recalage si l'horloge de la carte dérive de plus de 0,3 s.
    """

    def __init__(self, sr: int):
        self.sr = sr
        self.count = 0
        self.t0: float | None = None

    def advance(self, frames: int) -> float:
        """Enregistre `frames` échantillons et retourne l'instant (time.monotonic) du dernier."""
        now = time.monotonic()
        self.count += frames
        estimate = now - self.count / self.sr
        if self.t0 is None or estimate < self.t0 or estimate - self.t0 > 0.3:
            self.t0 = estimate
        return self.t0 + self.count / self.sr


def resolve_device(device, kind: str):
    """Accepte un index ou une sous-chaîne du nom (ex. "USB")."""
    import sounddevice as sd  # noqa: PLC0415

    if device is None or isinstance(device, int):
        return device
    if isinstance(device, str) and device.isdigit():
        return int(device)
    channels_key = "max_input_channels" if kind == "input" else "max_output_channels"
    for i, dev in enumerate(sd.query_devices()):
        if device.lower() in dev["name"].lower() and dev[channels_key] > 0:
            return i
    raise ValueError(f"périphérique {kind} introuvable : {device!r} (voir `musicbot devices`)")


class MicCapture:
    def __init__(self, device=None):
        import sounddevice as sd  # noqa: PLC0415

        self.sd = sd
        self.device = resolve_device(device, "input")
        info = sd.query_devices(self.device, "input")
        self.name = info["name"]
        self.native_sr = int(info["default_samplerate"])
        g = gcd(SR, self.native_sr)
        self.up, self.down = SR // g, self.native_sr // g
        self.blocks: queue.Queue = queue.Queue(maxsize=64)
        self._pending = np.zeros(0, dtype=np.float32)
        self._pending_end = 0.0
        self.clock = SampleClock(self.native_sr)
        self.overflows = 0
        self.stream = sd.InputStream(samplerate=self.native_sr, channels=1, dtype="float32", device=self.device,
                                     blocksize=int(self.native_sr * 0.05), callback=self._callback)

    def _callback(self, indata, frames, time_info, status) -> None:
        if status.input_overflow:
            self.overflows += 1
        end = self.clock.advance(frames)
        try:
            self.blocks.put_nowait((end, indata[:, 0].copy()))
        except queue.Full:
            self.overflows += 1

    def start(self) -> None:
        self.stream.start()

    def stop(self) -> None:
        self.stream.stop()
        self.stream.close()

    def read(self, timeout: float = 1.0):
        """Retourne (instant de fin du bloc, bloc mono 16 kHz de 0.25 s) ou None."""
        need = int(SR * BLOCK_S)
        deadline = time.monotonic() + timeout
        while self._pending.shape[0] < need:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                self._pending_end, raw = self.blocks.get(timeout=remaining)
            except queue.Empty:
                return None
            conv = resample_poly(raw, self.up, self.down).astype(np.float32) if self.up != self.down else raw
            self._pending = np.concatenate([self._pending, conv])
        block, self._pending = self._pending[:need], self._pending[need:]
        return self._pending_end - self._pending.shape[0] / SR, block
