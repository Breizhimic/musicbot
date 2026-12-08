"""Boucle du mode réactif : micro -> caractéristiques -> ambiance -> mapper -> lecteur.

Le contrôleur ne possède pas le lecteur : il pilote un `LivePlayer` partagé (CLI, API web).
"""
from __future__ import annotations

import threading
import time

from ..config import Settings
from ..player import LivePlayer
from .ambience import AmbienceTracker, Calibration
from .capture import MicCapture
from .features import FeatureExtractor
from .mapper import ReactiveMapper


def decision_summary(d) -> dict:
    p = d.params
    return {"band": d.band, "energy": round(d.energy, 3), "duck_db": round(d.duck_db, 1), "reasons": d.reasons,
            "title": p.title, "tempo": round(p.tempo, 1), "key": p.key, "mode": p.mode, "groove": p.groove}


class ReactiveController:
    def __init__(self, settings: Settings, player: LivePlayer, style: str = "fantasy", strategy: str = "mirror",
                 input_device=None, hold_s: float = 10.0, voice_ducking: bool = True):
        self.settings = settings
        self.player = player
        self.calibration = Calibration.load()
        self.mic = MicCapture(input_device if input_device is not None else settings.input_device)
        self.extractor = FeatureExtractor()
        self.tracker = AmbienceTracker(self.calibration)
        self.mapper = ReactiveMapper(style, strategy, hold_s=hold_s, voice_ducking=voice_ducking)
        self.last: dict = {}
        self.started_at = 0.0
        self.error = ""
        self._last_sent = 0.0
        self._last_energy = -1.0
        self._last_duck = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # --- réglages à chaud ---
    def configure(self, style: str | None = None, strategy: str | None = None, hold_s: float | None = None,
                  voice_ducking: bool | None = None) -> None:
        with self._lock:
            if style:
                self.mapper.set_style(style)
            if strategy:
                self.mapper.set_strategy(strategy)
            if hold_s is not None:
                self.mapper.hold_s = float(hold_s)
            if voice_ducking is not None:
                self.mapper.voice_ducking = bool(voice_ducking)
                if not voice_ducking:
                    self.player.set_duck(0.0)

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # --- cycle de vie ---
    def start(self, on_update=None, duration_s: float | None = None) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self.run, args=(duration_s, on_update), name="musicbot-reactive",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=5)
        self.player.set_duck(0.0)

    def run(self, duration_s: float | None = None, on_update=None) -> None:
        """Bloquant (utilisé tel quel par la CLI, dans un thread par l'API)."""
        first = self.mapper.update(self.tracker.state, time.monotonic())
        transition = "cut" if self.player.primary is None else "crossfade"
        self.player.play(first.params, transition, bars=2, name=f"{self.mapper.style}:{first.params.title}")
        self._last_sent = time.monotonic()
        self.started_at = time.monotonic()
        try:
            self.mic.start()
        except Exception as exc:
            self.error = f"micro indisponible : {exc}"
            return
        prev = time.monotonic()
        try:
            while not self._stop.is_set() and (duration_s is None or time.monotonic() - self.started_at < duration_s):
                got = self.mic.read(timeout=1.0)
                if got is None:
                    continue
                stamp, block = got
                now = time.monotonic()
                dt, prev = now - prev, now
                feats = self.extractor.process(block, stamp)
                delay = self.calibration.delay_s
                music = self.player.output_energy(stamp - 0.25 - delay, stamp - delay)
                with self._lock:
                    amb = self.tracker.update(feats, max(dt, 0.05), music)
                    decision = self.mapper.update(amb, now)
                    self.player.set_duck(decision.duck_db)
                    action = self._send(decision, now)
                self.last = {"features": feats.to_dict(), "ambience": amb.to_dict(), "decision": decision,
                             "tracker": dict(self.tracker.last_debug), "player": self.player.state(),
                             "action": action, "calibrated": self.calibration.leak_gain > 0,
                             "style": self.mapper.style, "strategy": self.mapper.strategy}
                if on_update:
                    on_update(self.last)
        finally:
            try:
                self.mic.stop()
            except Exception:
                pass

    def snapshot(self) -> dict:
        """Version JSON de l'état (pour l'interface web)."""
        if not self.last:
            return {"running": self.running, "style": self.mapper.style, "strategy": self.mapper.strategy,
                    "error": self.error}
        s = self.last
        return {"running": self.running, "style": self.mapper.style, "strategy": self.mapper.strategy,
                "hold_s": self.mapper.hold_s, "voice_ducking": self.mapper.voice_ducking,
                "ambience": s["ambience"], "features": s["features"], "tracker": s["tracker"],
                "decision": decision_summary(s["decision"]), "calibrated": s["calibrated"], "action": s["action"],
                "uptime_s": round(time.monotonic() - self.started_at, 1), "error": self.error}

    def _send(self, d, now: float) -> str:
        name = f"{self.mapper.style}:{d.params.title}"
        if d.band_changed:
            self.player.play(d.params, "crossfade", bars=4, name=name)
            self._last_sent, self._last_energy, self._last_duck = now, d.energy, d.duck_db
            return f"crossfade -> {d.band}"
        # Morphing limité : au plus toutes les 2 s, et seulement si le changement est perceptible.
        changed = abs(d.energy - self._last_energy) > 0.03 or abs(d.duck_db - self._last_duck) > 2.0
        if now - self._last_sent >= 2.0 and changed:
            self.player.play(d.params, "auto", bars=2, name=name)
            self._last_sent, self._last_energy, self._last_duck = now, d.energy, d.duck_db
            return "morph"
        return ""
