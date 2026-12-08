"""Moteur GM via FluidSynth (soundfont), piloté à l'échantillon près, sans pilote audio propre."""
from __future__ import annotations

import ctypes
import heapq
import os
import threading
from itertools import count

import numpy as np

_lib_lock = threading.Lock()
_fluidsynth = None


def load_library(dll_dir: str):
    """Charge pyfluidsynth en exposant la DLL embarquée (third_party) avant l'import."""
    global _fluidsynth
    with _lib_lock:
        if _fluidsynth is None:
            if dll_dir and os.path.isdir(dll_dir):
                if hasattr(os, "add_dll_directory"):
                    os.add_dll_directory(dll_dir)
                os.environ["PATH"] = dll_dir + os.pathsep + os.environ.get("PATH", "")
            import fluidsynth  # noqa: PLC0415 - import tardif volontaire
            _fluidsynth = fluidsynth
    return _fluidsynth


class FluidBackend:
    # FluidSynth calcule par blocs de 64 échantillons : les événements prennent effet au bloc suivant.
    # Les mesures sont alignées sur ce multiple pour que chaque cycle de boucle soit identique.
    BLOCK = 64

    def __init__(self, sr: int, soundfont: str, dll_dir: str):
        fs_mod = load_library(dll_dir)
        self._write_float = fs_mod._fl.fluid_synth_write_float
        self._write_float.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        self._write_float.restype = ctypes.c_int
        self.sr = sr
        self.fs = fs_mod.Synth(gain=0.4, samplerate=float(sr), channels=64,
                               **{"synth.reverb.active": 0, "synth.chorus.active": 0, "synth.polyphony": 512})
        self.sfid = self.fs.sfload(soundfont)
        if self.sfid < 0:
            raise RuntimeError(f"soundfont illisible : {soundfont}")
        self.pos = 0
        self._heap: list = []
        self._ids = count()
        self._last_on: dict[tuple[int, int], int] = {}
        self._channels: dict[tuple, int] = {}

    # --- canaux ---
    def reset(self) -> None:
        for ch in range(64):
            self.fs.cc(ch, 120, 0)   # all sound off
            self.fs.cc(ch, 121, 0)   # reset controllers
        self.pos = 0
        self._heap.clear()
        self._last_on.clear()
        self._channels.clear()

    def channel(self, key: tuple, bank: int, program: int) -> int:
        """Un canal par (piste, programme) : volume/pan indépendants."""
        if key not in self._channels:
            ch = len(self._channels)
            if ch >= 9:
                ch += 1   # garde le canal 9 libre (convention GM)
            if ch >= 64:
                raise RuntimeError("trop de canaux GM")
            self.fs.program_select(ch, self.sfid, bank, program)
            self._channels[key] = ch
        return self._channels[key]

    def set_mix(self, ch: int, volume: float, pan: float) -> None:
        self.fs.cc(ch, 7, int(round(127 * max(0.0, min(1.0, volume)) ** 0.5)))
        self.fs.cc(ch, 10, int(round((pan + 1) / 2 * 127)))

    # --- ordonnancement ---
    def note(self, offset: int, ch: int, key: int, vel: float, length: int) -> None:
        start = self.pos + max(0, offset)
        nid = next(self._ids)
        v = int(max(1, min(127, round(vel * 127))))
        heapq.heappush(self._heap, (start, 1, nid, ch, key, v))
        heapq.heappush(self._heap, (start + max(1, length), 0, nid, ch, key, 0))

    def _write(self, out: np.ndarray, start: int, count: int) -> None:
        """Sortie float directe (pas de quantification int16 ni de dither aléatoire)."""
        view = out[start:start + count]
        ptr = view.ctypes.data
        self._write_float(self.fs.synth, count, ptr, 0, 2, ptr, 1, 2)

    def render(self, n: int) -> np.ndarray:
        end = self.pos + n
        out = np.zeros((n, 2), dtype=np.float32)
        t = self.pos
        while self._heap and self._heap[0][0] < end:
            when, kind, nid, ch, key, vel = heapq.heappop(self._heap)
            if when > t:
                self._write(out, t - self.pos, when - t)
                t = when
            if kind == 1:
                self._last_on[(ch, key)] = nid
                self.fs.noteon(ch, key, vel)
            elif self._last_on.get((ch, key)) == nid:
                self.fs.noteoff(ch, key)
        if end > t:
            self._write(out, t - self.pos, end - t)
        self.pos = end
        return out

    def close(self) -> None:
        self.fs.delete()


class FluidPool:
    """Réutilise les instances (charger la soundfont coûte ~100 ms et ~35 Mo)."""

    def __init__(self, sr: int, soundfont: str, dll_dir: str):
        self.args = (sr, soundfont, dll_dir)
        self._free: list[FluidBackend] = []
        self._lock = threading.Lock()
        self.available = bool(soundfont and os.path.isfile(soundfont))
        self.error = "" if self.available else f"soundfont absente : {soundfont}"

    def acquire(self) -> FluidBackend | None:
        if not self.available:
            return None
        with self._lock:
            if self._free:
                backend = self._free.pop()
                backend.reset()
                return backend
        try:
            return FluidBackend(*self.args)
        except Exception as exc:  # DLL absente, soundfont corrompue... -> repli synthé numpy
            self.available = False
            self.error = f"FluidSynth indisponible : {exc}"
            return None

    def release(self, backend: FluidBackend | None) -> None:
        if backend is None:
            return
        with self._lock:
            self._free.append(backend)
