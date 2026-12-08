"""Service central : un seul lecteur audio, piloté par le mode réactif, le mode manuel, les presets ou les créations.

L'API web n'accède à la musique que via ce service (thread-safe) : impossible d'avoir deux flux qui se battent
pour la carte son.
"""
from __future__ import annotations

import threading
import time
import uuid
from collections import OrderedDict

from . import styles
from .composer import STINGERS
from .config import Settings, save_settings
from .params import MusicParams, validate
from .player import LivePlayer
from .presets import PresetStore
from .prompt import PromptInterpreter


class MusicService:
    def __init__(self, settings: Settings, audio: bool = True):
        self.settings = settings
        self.audio = audio
        self.store = PresetStore()
        self.interpreter = PromptInterpreter(settings)
        self.player: LivePlayer | None = None
        self.reactive = None
        self.mode = "idle"            # idle | reactive | manual | preset | creation
        self.source: dict = {}        # ce qui joue : style/énergie, preset, création...
        self.volume = settings.master_gain
        self.creations: OrderedDict[str, dict] = OrderedDict()
        self.jobs: dict[str, dict] = {}
        self.calibration_job: dict = {}
        self._lock = threading.RLock()

    # --- lecteur ---
    def _player(self) -> LivePlayer:
        if not self.audio:
            raise RuntimeError("serveur lancé sans audio (--no-audio)")
        with self._lock:
            if self.player is None:
                self.player = LivePlayer(self.settings)
                self.player.master = self.volume
                self.player.start()
            return self.player

    def shutdown(self) -> None:
        with self._lock:
            self._stop_reactive()
            if self.player is not None:
                self.player.stop()
                self.player = None

    def set_volume(self, volume: float) -> None:
        self.volume = max(0.0, min(1.5, float(volume)))
        if self.player is not None:
            self.player.master = self.volume

    def _stop_reactive(self) -> None:
        if self.reactive is not None:
            self.reactive.stop()
            self.reactive = None

    # --- modes ---
    def start_reactive(self, style: str, strategy: str = "mirror", hold_s: float = 10.0,
                       voice_ducking: bool = True) -> dict:
        from .reactive.controller import ReactiveController  # noqa: PLC0415 - charge PortAudio à la demande

        styles.get(style)
        with self._lock:
            if self.reactive is not None and self.reactive.running:
                self.reactive.configure(style=style, strategy=strategy, hold_s=hold_s, voice_ducking=voice_ducking)
            else:
                self._stop_reactive()
                ctl = ReactiveController(self.settings, self._player(), style, strategy, hold_s=hold_s,
                                         voice_ducking=voice_ducking)
                ctl.start()
                self.reactive = ctl
            self.mode = "reactive"
            self.source = {"style": style, "strategy": strategy}
        return self.status()

    def configure_reactive(self, **kwargs) -> dict:
        with self._lock:
            if self.reactive is None:
                raise RuntimeError("mode réactif arrêté")
            self.reactive.configure(**{k: v for k, v in kwargs.items() if v is not None})
            if kwargs.get("style"):
                self.source["style"] = kwargs["style"]
            if kwargs.get("strategy"):
                self.source["strategy"] = kwargs["strategy"]
        return self.status()

    def play_manual(self, style: str, energy: float, transition: str = "auto") -> dict:
        """Mode non réactif : ambiance + curseur d'énergie choisis à la main."""
        energy = max(0.0, min(1.0, float(energy)))
        band = styles.band_for(energy)
        params = styles.adjust_energy(styles.palette(style, band), energy)
        with self._lock:
            self._stop_reactive()
            previous = self.source if self.mode == "manual" else {}
            if previous.get("style") != style or previous.get("band") != band:
                transition = "crossfade" if self._player().primary is not None else "cut"
            self._player().play(params, transition, bars=2 if transition != "cut" else 0,
                                name=f"{style}:{params.title}")
            self.mode = "manual"
            self.source = {"style": style, "energy": energy, "band": band, "title": params.title}
        return self.status()

    def play_params(self, params: MusicParams, name: str, transition: str = "auto", bars: int = 2,
                    mode: str = "preset", extra: dict | None = None) -> dict:
        params, _ = validate(params)
        with self._lock:
            self._stop_reactive()
            player = self._player()
            if player.primary is None:
                transition = "cut"
            player.play(params, transition, bars, name=name)
            self.mode = mode
            self.source = {"name": name, "title": params.title, **(extra or {})}
        return self.status()

    def stinger(self, kind: str, then: MusicParams | None = None) -> None:
        if kind not in STINGERS:
            raise ValueError(f"stinger inconnu ({', '.join(STINGERS)})")
        self._player().stinger(kind, then)

    def stop(self, bars: int = 2) -> dict:
        with self._lock:
            self._stop_reactive()
            if self.player is not None:
                self.player.fade_out(bars)
            self.mode = "idle"
            self.source = {}
        return self.status()

    # --- créations (mode prompt) ---
    def create(self, prompt: str, model: str | None = None) -> dict:
        """Lance l'interprétation en arrière-plan (10-30 s) ; suivre via status()['jobs']."""
        job_id = uuid.uuid4().hex[:8]
        job = {"id": job_id, "prompt": prompt, "state": "running", "started": time.time(), "result": None,
               "error": ""}
        self.jobs[job_id] = job

        def work() -> None:
            try:
                it = PromptInterpreter(self.settings, model) if model else self.interpreter
                res = it.interpret(prompt)
                creation = {"id": job_id, "prompt": prompt, "params": res.params.to_dict(), **res.source_info(),
                            "error": res.error, "created": time.time()}
                self.creations[job_id] = creation
                while len(self.creations) > 30:
                    self.creations.popitem(last=False)
                job.update(state="done", result=creation)
            except Exception as exc:  # remonté tel quel à l'interface
                job.update(state="error", error=str(exc))
            job["elapsed_s"] = round(time.time() - job["started"], 1)

        threading.Thread(target=work, name=f"create-{job_id}", daemon=True).start()
        return job

    def creation_params(self, creation_id: str) -> MusicParams:
        if creation_id not in self.creations:
            raise KeyError(f"création introuvable : {creation_id}")
        return MusicParams.from_dict(self.creations[creation_id]["params"])

    # --- calibration ---
    def calibrate(self) -> dict:
        from .reactive.calibrate import calibrate  # noqa: PLC0415

        if self.calibration_job.get("state") == "running":
            return self.calibration_job
        job = {"state": "running", "log": [], "started": time.time()}
        self.calibration_job = job

        def work() -> None:
            was_reactive = self.reactive is not None
            try:
                self.stop(bars=1)
                if self.player is not None:   # libère la carte son pendant la mesure
                    time.sleep(2.5)
                    self.player.stop()
                    self.player = None
                cal = calibrate(self.settings, log=lambda msg: job["log"].append(str(msg)))
                job.update(state="done", result={"delay_s": cal.delay_s, "leak_gain": cal.leak_gain,
                                                 "floor_db": cal.floor_db})
            except Exception as exc:
                job.update(state="error", error=str(exc))
            job["was_reactive"] = was_reactive

        threading.Thread(target=work, name="calibrate", daemon=True).start()
        return job

    # --- périphériques ---
    def set_devices(self, input_device: str | None, output_device: str | None) -> dict:
        with self._lock:
            if input_device is not None:
                self.settings.input_device = input_device or None
            if output_device is not None:
                self.settings.output_device = output_device or None
            save_settings(self.settings)
            if self.player is not None:   # applique la nouvelle sortie
                self._stop_reactive()
                self.player.stop()
                self.player = None
                self.mode, self.source = "idle", {}
        return self.status()

    # --- état ---
    def status(self) -> dict:
        player = self.player.state() if self.player is not None else {"playing": None}
        reactive = self.reactive.snapshot() if self.reactive is not None else {"running": False}
        running_jobs = [{k: v for k, v in j.items() if k != "result"} for j in self.jobs.values()
                        if j["state"] == "running"]
        return {"mode": self.mode, "source": self.source, "volume": round(self.volume, 2), "audio": self.audio,
                "player": player, "reactive": reactive, "jobs": running_jobs,
                "calibration": {k: v for k, v in self.calibration_job.items() if k != "log"}
                | ({"log": self.calibration_job.get("log", [])[-6:]} if self.calibration_job else {})}
