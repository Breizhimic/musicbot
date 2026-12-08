"""Lecteur temps réel : flux continu, transitions synchronisées sur la mesure, stingers, ducking.

Architecture :
  thread producteur -> rend mesure par mesure (avance ~1 s) -> file d'échantillons -> callback sounddevice
Les commandes (play/stinger) sont appliquées au début de la prochaine mesure rendue : le changement
tombe donc toujours sur un temps fort, jamais au milieu d'une mesure.
"""
from __future__ import annotations

import queue
import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np

from .composer import STINGERS, compose_stinger
from .config import Settings
from .params import MusicParams, validate
from .render import StreamRenderer
from .synth.fx import soft_limit

TRANSITIONS = ("auto", "morph", "crossfade", "cut")


class SampleQueue:
    def __init__(self) -> None:
        self._chunks: deque[np.ndarray] = deque()
        self._offset = 0
        self.frames = 0
        self._lock = threading.Lock()

    def push(self, chunk: np.ndarray) -> None:
        with self._lock:
            self._chunks.append(chunk)
            self.frames += chunk.shape[0]

    def pull(self, n: int) -> tuple[np.ndarray, int]:
        out = np.zeros((n, 2), dtype=np.float32)
        got = 0
        with self._lock:
            while got < n and self._chunks:
                head = self._chunks[0]
                take = min(n - got, head.shape[0] - self._offset)
                out[got:got + take] = head[self._offset:self._offset + take]
                got += take
                self._offset += take
                if self._offset >= head.shape[0]:
                    self._chunks.popleft()
                    self._offset = 0
            self.frames -= got
        return out, got

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._offset = 0
            self.frames = 0


class Voice:
    """Un flux musical (StreamRenderer) + tampon d'échantillons pour être tiré à n'importe quelle taille."""

    def __init__(self, params: MusicParams, settings: Settings, name: str, evolve: bool = True):
        self.name = name
        self.renderer = StreamRenderer(params, settings, evolve=evolve)
        self._buf = np.zeros((0, 2), dtype=np.float32)

    @property
    def params(self) -> MusicParams:
        return self.renderer.params

    def next_bar(self) -> np.ndarray:
        if self._buf.shape[0]:
            bar = self.renderer.render_bar()
            out = np.concatenate([self._buf, bar])
            self._buf = np.zeros((0, 2), dtype=np.float32)
            return out
        return self.renderer.render_bar()

    def pull(self, n: int, events_empty: bool = False) -> np.ndarray:
        while self._buf.shape[0] < n:
            bar = self.renderer.render_bar(events=[] if events_empty else None)
            self._buf = np.concatenate([self._buf, bar])
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def close(self) -> None:
        self.renderer.close()


@dataclass
class _Fade:
    voice: Voice
    total: int
    done: int = 0
    silent_tail: bool = False    # le flux sortant ne joue plus de nouvelles notes (queues seulement)


@dataclass
class _Overlay:
    voice: Voice
    bars: list
    remaining_tail: int


class LivePlayer:
    def __init__(self, settings: Settings, device=None, lookahead_s: float = 1.2, on_bar=None):
        self.settings = settings
        self.sr = settings.sample_rate
        self.device = device if device is not None else settings.output_device
        self.lookahead = int(lookahead_s * self.sr)
        self.on_bar = on_bar
        self.queue = SampleQueue()
        self.commands: queue.Queue = queue.Queue()
        self.primary: Voice | None = None
        self.fades: list[_Fade] = []
        self.overlays: list[_Overlay] = []
        self._fade_in: tuple[int, int] | None = None
        self._stinger_gain = 1.0
        self.auto_level = True
        self._level = 1.0
        self._deferred: list[list] = []   # [mesures restantes, commande]
        from .reactive.capture import SampleClock  # noqa: PLC0415

        self._out_clock = SampleClock(self.sr)
        self.master = settings.master_gain
        self.duck_target = 1.0
        self._duck = 1.0
        self._overlay_duck = 1.0
        self.underruns = 0
        self.bars_played = 0
        self.last_transition = ""
        self.output_history: deque[tuple[float, float]] = deque(maxlen=2000)
        self._running = False
        self._thread: threading.Thread | None = None
        self._stream = None
        self._lock = threading.Lock()

    # --- cycle de vie ---
    def start(self, audio: bool = True) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._producer, name="musicbot-producer", daemon=True)
        self._thread.start()
        if audio:
            import sounddevice as sd  # noqa: PLC0415 - évite de charger PortAudio pour l'export seul

            from .reactive.capture import resolve_device  # noqa: PLC0415

            device = resolve_device(self.device, "output")   # "JBL" -> 1er index correspondant (MME)
            self._stream = sd.OutputStream(samplerate=self.sr, channels=2, dtype="float32", device=device,
                                           latency=self.settings.output_latency, callback=self._callback)
            self._stream.start()

    def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        if self._thread:
            self._thread.join(timeout=5)
        for v in [self.primary] + [f.voice for f in self.fades] + [o.voice for o in self.overlays]:
            if v:
                v.close()
        self.primary, self.fades, self.overlays = None, [], []
        self.queue.clear()

    # --- commandes publiques (thread-safe) ---
    def play(self, params: MusicParams, transition: str = "auto", bars: int = 2, name: str = "") -> None:
        if transition not in TRANSITIONS:
            raise ValueError(f"transition inconnue : {transition} ({', '.join(TRANSITIONS)})")
        params, _ = validate(params)
        self.commands.put(("play", params, transition, max(0, bars), name or params.title))

    def stinger(self, kind: str, then: MusicParams | None = None, then_transition: str = "crossfade") -> None:
        if kind not in STINGERS:
            raise ValueError(f"stinger inconnu : {kind} ({', '.join(STINGERS)})")
        self.commands.put(("stinger", kind, then, then_transition))

    def set_duck(self, db: float) -> None:
        """Atténuation immédiate (lissée) ; 0 dB = pas de ducking."""
        self.duck_target = 10 ** (min(0.0, db) / 20)

    def fade_out(self, bars: int = 2) -> None:
        self.commands.put(("stop_music", bars))

    def state(self) -> dict:
        p = self.primary.params if self.primary else None
        return {
            "playing": self.primary.name if self.primary else None,
            "bar": self.primary.renderer.bar if self.primary else 0,
            "tempo": round(p.tempo, 1) if p else None,
            "key": f"{p.key} {p.mode}" if p else None,
            "energy": round(p.energy, 2) if p else None,
            "fading": [f.voice.name for f in self.fades],
            "stingers": len(self.overlays),
            "queue_s": round(self.queue.frames / self.sr, 2),
            "duck_db": round(float(20 * np.log10(max(self._duck, 1e-4))), 1),
            "underruns": self.underruns,
            "last_transition": self.last_transition,
        }

    def output_energy(self, since_s: float, until_s: float) -> float:
        """Énergie moyenne envoyée à la carte son entre deux instants (time.monotonic)."""
        vals = [e for t, e in list(self.output_history) if since_s <= t <= until_s]
        return float(np.mean(vals)) if vals else 0.0

    # --- audio ---
    def _callback(self, outdata, frames, time_info, status) -> None:
        chunk, got = self.queue.pull(frames)
        if got < frames and self._running and self.primary is not None:
            self.underruns += 1
        target = self.duck_target
        rate = 1 - np.exp(-frames / (self.sr * (0.15 if target < self._duck else 1.5)))
        new = self._duck + (target - self._duck) * rate
        ramp = np.linspace(self._duck, new, frames, dtype=np.float32)[:, None]
        self._duck = new
        out = soft_limit(chunk * ramp * self.master)
        outdata[:] = out
        latency = self._stream.latency if self._stream is not None else 0.0
        # Instant où ce bloc sort du haut-parleur (hors retard Bluetooth, mesuré par la calibration).
        start = self._out_clock.advance(frames) - frames / self.sr
        self.output_history.append((start + latency, float(np.mean(out ** 2))))

    # --- producteur ---
    def _producer(self) -> None:
        while self._running:
            if self.queue.frames >= self.lookahead:
                time.sleep(0.01)
                continue
            try:
                chunk = self._produce_bar()
            except Exception as exc:  # une erreur de rendu ne doit pas tuer le flux audio
                self.last_transition = f"erreur rendu : {exc}"
                chunk = np.zeros((self.sr // 4, 2), dtype=np.float32)
            self.queue.push(chunk)

    def _apply_commands(self) -> None:
        for item in list(self._deferred):
            item[0] -= 1
            if item[0] <= 0:
                self._deferred.remove(item)
                self.commands.put(item[1])
        while True:
            try:
                cmd = self.commands.get_nowait()
            except queue.Empty:
                return
            if cmd[0] == "play":
                _, params, transition, bars, name = cmd
                self._transition(params, transition, bars, name)
            elif cmd[0] == "stinger":
                _, kind, then, then_tr = cmd
                self._start_stinger(kind, then, then_tr)
            elif cmd[0] == "stop_music" and self.primary is not None:
                self.fades.append(_Fade(self.primary, max(1, cmd[1]) * self.primary.renderer.next_bar_length(), silent_tail=True))
                self.primary = None
                self.last_transition = "fondu de sortie"

    def _transition(self, params: MusicParams, transition: str, bars: int, name: str) -> None:
        cur = self.primary
        if cur is None:
            self.primary = Voice(params, self.settings, name)
            self.last_transition = f"démarrage {name}"
            return
        compatible = params.structure_key() == cur.params.structure_key()
        if transition == "auto":
            transition = "morph" if compatible else "crossfade"
        if transition == "morph" and compatible:
            cur.renderer.set_params(params, glide_bars=bars)
            cur.name = name
            self.last_transition = f"morph -> {name} ({bars} mes.)"
            return
        new = Voice(params, self.settings, name)
        length = new.renderer.next_bar_length()
        total = int(0.05 * self.sr) if transition == "cut" else max(1, bars) * length
        self.fades.append(_Fade(cur, total))
        self.primary = new
        self._fade_in = (0, total)
        self.last_transition = f"{transition} -> {name} ({bars} mes.)"

    def _start_stinger(self, kind: str, then: MusicParams | None, then_tr: str) -> None:
        base = self.primary.params if self.primary else (then or MusicParams())
        voice = Voice(base, self.settings, f"stinger:{kind}", evolve=False)
        voice.renderer.params.reverb = max(base.reverb, 0.4)
        self.overlays.append(_Overlay(voice, compose_stinger(base, kind), remaining_tail=2))
        if then is not None:
            # Le morceau suivant entre sur la 2e mesure du stinger (accord final), pas en même temps que la fanfare.
            self._deferred.append([1, ("play", validate(then)[0], then_tr, 2, then.title)])
        self.last_transition = f"stinger {kind}"

    def _produce_bar(self) -> np.ndarray:
        self._apply_commands()
        if self.primary is not None:
            bar = self.primary.next_bar()
            n = bar.shape[0]
            if self._fade_in:
                done, total = self._fade_in
                x = np.clip((done + np.arange(n)) / total, 0, 1)
                bar = bar * np.sin(x * np.pi / 2).astype(np.float32)[:, None]
                self._fade_in = None if done + n >= total else (done + n, total)
            self.bars_played += 1
        else:
            n = int(self.sr * 0.5)
            bar = np.zeros((n, 2), dtype=np.float32)

        for fade in list(self.fades):
            part = fade.voice.pull(n, events_empty=fade.silent_tail)
            x = np.clip((fade.done + np.arange(n)) / fade.total, 0, 1)
            bar = bar + part * np.cos(x * np.pi / 2).astype(np.float32)[:, None]
            fade.done += n
            if fade.done >= fade.total:
                self.fades.remove(fade)
                fade.voice.close()

        overlay_sum = np.zeros_like(bar)
        stinger_active = False
        for ov in list(self.overlays):
            events = ov.bars.pop(0) if ov.bars else []
            stinger_active |= bool(events)
            if not ov.bars and not events:
                ov.remaining_tail -= 1
            overlay_sum += _fit(ov.voice.renderer.render_bar(events=events), n)
            if ov.remaining_tail <= 0:
                self.overlays.remove(ov)
                ov.voice.close()
        # La musique s'efface (-4.4 dB) pendant le stinger, avec une rampe de 50 ms (pas de marche de gain).
        target = 0.6 if stinger_active else 1.0
        if target != self._stinger_gain or target != 1.0:
            gain = np.full(n, target, dtype=np.float32)
            k = min(n, int(0.05 * self.sr))
            gain[:k] = np.linspace(self._stinger_gain, target, k, dtype=np.float32)
            bar = bar * gain[:, None]
            self._stinger_gain = target
        bar = bar + overlay_sum
        bar = self._auto_level(bar)
        if self.on_bar and self.primary is not None:
            try:
                self.on_bar(self)
            except Exception:
                pass
        return bar.astype(np.float32)

    def _auto_level(self, bar: np.ndarray) -> np.ndarray:
        """Nivellement lent : une palette « ambient » et une « intense » gardent un volume comparable
        (cible -26 dB à -16 dB RMS selon l'énergie), sans pomper : +/- 35 % du chemin par mesure, rampe continue."""
        if not self.auto_level:
            return bar
        rms = float(np.sqrt(np.mean(bar.astype(np.float64) ** 2)))
        target = self._level
        if rms > 1e-4 and self.primary is not None:
            energy = self.primary.params.energy
            target_db = -26.0 + 10.0 * energy
            desired = min(6.0, max(0.25, 10 ** ((target_db - 20 * np.log10(rms)) / 20)))
            target = self._level + (desired - self._level) * 0.35
        ramp = np.linspace(self._level, target, bar.shape[0], dtype=np.float32)[:, None]
        self._level = target
        return bar * ramp


def render_timeline(settings: Settings, script: dict[int, list], total_bars: int, auto_level: bool = True) -> np.ndarray:
    """Rendu hors ligne d'une session live scriptée (pour écouter les transitions sans carte son).

    script : {numéro de mesure: [fonction(player), ...]} ; ex. {8: [lambda pl: pl.play(p2, "crossfade", 2)]}
    """
    player = LivePlayer(settings)
    player.auto_level = auto_level
    chunks = []
    try:
        for bar in range(total_bars):
            for action in script.get(bar, []):
                action(player)
            chunks.append(player._produce_bar())
    finally:
        player.stop()
    return np.concatenate(chunks)


def _fit(x: np.ndarray, n: int) -> np.ndarray:
    if x.shape[0] >= n:
        return x[:n]
    return np.vstack([x, np.zeros((n - x.shape[0], 2), dtype=np.float32)])
