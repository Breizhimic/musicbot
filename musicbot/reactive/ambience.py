"""Suivi d'ambiance : lissage, plancher de bruit, compensation de la musique captée par le micro, scène."""
from __future__ import annotations

import json
from collections import deque
from dataclasses import asdict, dataclass

import numpy as np

from ..config import CONFIG_DIR
from .features import Features

CALIBRATION_FILE = CONFIG_DIR / "calibration.json"


def _clip01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


@dataclass
class Calibration:
    delay_s: float = 0.35       # enceinte Bluetooth : ~150-300 ms de plus que la latence annoncée
    leak_gain: float = 0.0      # puissance micro / puissance envoyée (0 = pas de compensation)
    floor_db: float = -60.0

    @classmethod
    def load(cls) -> "Calibration":
        if CALIBRATION_FILE.exists():
            data = json.loads(CALIBRATION_FILE.read_text(encoding="utf-8"))
            return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        return cls()


@dataclass
class Ambience:
    level_db: float = 0.0       # niveau ambiant au-dessus du plancher (dB), musique déduite
    activity: float = 0.0       # 0..1 lissé
    voice: float = 0.0          # 0..1 lissé (rapide)
    brightness: float = 0.5
    periodicity: float = 0.0
    bpm: float = 0.0
    music_share: float = 0.0    # part du signal micro expliquée par notre propre musique
    scene: str = "silence"

    def to_dict(self) -> dict:
        return {k: round(v, 3) if isinstance(v, float) else v for k, v in asdict(self).items()}


class AmbienceTracker:
    def __init__(self, calibration: Calibration | None = None):
        self.cal = calibration or Calibration.load()
        self.floor_db = self.cal.floor_db
        self.state = Ambience()
        self.raw_voice = 0.0
        self._started = False
        self.blocks = 0
        self.leak_gain = self.cal.leak_gain
        self._ratios: deque[float] = deque(maxlen=120)   # 30 s de blocs de 0,25 s
        self.last_debug: dict = {}

    @staticmethod
    def _ema(old: float, new: float, dt: float, tau: float) -> float:
        a = 1 - np.exp(-dt / tau)
        return old + (new - old) * a

    def _leak_gain(self, excess_power: float, music_power: float, floor_power: float) -> float:
        """Gain de fuite adaptatif (statistique de minimum).

        Sur 30 s, le bas percentile du rapport (micro - fond) / musique correspond aux instants où seule notre
        musique sonne : c'est le vrai gain de fuite pour le spectre de la musique jouée (le bruit rose de la
        calibration le sous-estime souvent). Borné entre 0.5x et 8x la calibration.
        """
        base = self.cal.leak_gain
        # N'apprend que si la musique devrait s'entendre au-dessus du fond (sinon rapport ~0 non informatif).
        if music_power > 1e-7 and base * music_power > 0.3 * floor_power:
            self._ratios.append(excess_power / music_power)
        if len(self._ratios) < 20 or base <= 0:
            return base
        est = float(np.percentile(np.fromiter(self._ratios, dtype=float), 20))
        return min(max(est, base * 0.5), base * 8.0)

    def update(self, f: Features, dt: float, music_power: float = 0.0) -> Ambience:
        """`music_power` : puissance envoyée aux haut-parleurs il y a `delay_s` (voir LivePlayer.output_energy)."""
        raw_db = 10 * np.log10(max(f.power, 1e-12))
        self.blocks += 1
        if not self._started:
            # Les premiers blocs d'un flux micro sont souvent vides (-80 dB et moins) : on les ignore.
            if self.blocks <= 4 or raw_db < -75:
                return self.state
            calibrated = self.cal.leak_gain > 0
            self.floor_db = self.cal.floor_db if calibrated else raw_db
            self._started = True
        floor_power = 10 ** (self.floor_db / 10)
        self.leak_gain = self._leak_gain(max(f.power - floor_power, 0.0), music_power, floor_power)
        # Sur-soustraction (x1.3) : les erreurs d'estimation ne doivent pas passer pour de l'ambiance.
        leak = self.leak_gain * music_power * 1.3
        excess = max(f.power - floor_power, 1e-12)
        music_share = _clip01(leak / excess)
        # Plancher : descend vite, remonte lentement (~3 dB/min) -> suit le bruit de fond (frigo, ventilation).
        # Mis à jour seulement quand notre musique ne domine pas le micro, jamais sous calibration - 6 dB.
        if music_share < 0.5:
            if raw_db < self.floor_db:
                self.floor_db = self._ema(self.floor_db, raw_db, dt, 1.5)
            else:
                self.floor_db += 0.05 * dt
            if self.cal.leak_gain > 0:
                self.floor_db = max(self.floor_db, self.cal.floor_db - 6)
        ambient_power = max(f.power - leak, floor_power)
        amb_db = 10 * np.log10(ambient_power)
        level = max(0.0, amb_db - self.floor_db)
        own = 1.0 - music_share   # ce qui ne vient pas de notre musique

        onsets = f.onset_rate * own
        rhythm = f.periodicity * _clip01(level / 12) * own
        activity = 0.55 * _clip01(level / 25) + 0.3 * _clip01(onsets / 3) + 0.15 * rhythm
        voice = (_clip01((f.speech_ratio - 0.4) / 0.35) * _clip01((f.voice_mod - 0.2) / 0.3)
                 * _clip01((0.55 - f.flatness) / 0.35) * _clip01((level - 6) / 10) * _clip01(1 - 1.6 * music_share))
        self.raw_voice = voice
        self.last_debug = {"raw_db": round(raw_db, 1), "floor_db": round(self.floor_db, 1),
                           "leak_gain": float(f"{self.leak_gain:.3g}"), "music_power": float(f"{music_power:.3g}"),
                           "level_inst": round(level, 1), "voice_inst": round(voice, 2), "activity_inst": round(activity, 2)}
        brightness = _clip01((f.centroid_hz - 400) / 2600)

        s = self.state
        s.level_db = self._ema(s.level_db, level, dt, 2.0)
        s.activity = self._ema(s.activity, activity, dt, 6.0)
        s.voice = self._ema(s.voice, voice, dt, 0.8 if voice > s.voice else 3.0)
        s.brightness = self._ema(s.brightness, brightness, dt, 8.0)
        s.periodicity = self._ema(s.periodicity, rhythm, dt, 4.0)
        if f.periodicity > 0.35:
            s.bpm = f.bpm
        s.music_share = self._ema(s.music_share, music_share, dt, 2.0)
        s.scene = self._scene(s, onsets)
        return s

    @staticmethod
    def _scene(s: Ambience, onsets: float) -> str:
        if s.level_db < 4 and onsets < 0.3:
            return "silence"
        if s.voice > 0.45:
            return "conversation"
        if s.periodicity > 0.45 and s.level_db > 15:
            return "fete"
        if s.activity > 0.55:
            return "anime"
        return "calme"
