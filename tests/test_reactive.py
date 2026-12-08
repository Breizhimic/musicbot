"""Tests du pipeline réactif sur signaux synthétiques (aucun micro requis)."""
from __future__ import annotations

import unittest

import numpy as np

from musicbot.reactive.ambience import AmbienceTracker, Calibration
from musicbot.reactive.features import SR, FeatureExtractor
from musicbot.reactive.mapper import ReactiveMapper

BLOCK = int(SR * 0.25)


def feed(signal: np.ndarray, music_power: float = 0.0, cal: Calibration | None = None):
    ex, tr = FeatureExtractor(), AmbienceTracker(cal or Calibration(floor_db=-70))
    feats = amb = None
    for i in range(0, len(signal) - BLOCK + 1, BLOCK):
        feats = ex.process(signal[i:i + BLOCK], i / SR)
        amb = tr.update(feats, 0.25, music_power)
    return feats, amb


def noise(seconds: float, level: float, seed: int = 0) -> np.ndarray:
    return (np.random.default_rng(seed).standard_normal(int(SR * seconds)) * level).astype(np.float32)


def clicks(seconds: float, bpm: float, level: float = 0.5) -> np.ndarray:
    x = noise(seconds, 0.001)
    step = int(SR * 60 / bpm)
    for k in range(0, len(x) - 400, step):
        x[k:k + 400] += (np.random.default_rng(k).standard_normal(400) * level * np.exp(-np.arange(400) / 60)).astype(np.float32)
    return x


def speech_like(seconds: float) -> np.ndarray:
    """Bruit filtré dans la bande voix, modulé à ~4.5 Hz (rythme syllabique) avec formants."""
    from scipy.signal import butter, sosfilt

    t = np.arange(int(SR * seconds)) / SR
    src = sum(np.sin(2 * np.pi * f * t) for f in (140, 280, 420, 560, 700, 840, 1100, 1400, 2200)) / 9
    src = src + 0.3 * sosfilt(butter(2, (300, 3400), btype="band", fs=SR, output="sos"), noise(seconds, 1.0, 3))
    env = np.clip(np.sin(2 * np.pi * 4.5 * t), 0, None) ** 1.5
    return (src * env * 0.3).astype(np.float32)


class TestFeatures(unittest.TestCase):
    def test_silence(self):
        _, amb = feed(noise(6, 0.0005))
        self.assertEqual(amb.scene, "silence")
        self.assertLess(amb.activity, 0.15)

    def test_rhythm_detection(self):
        feats, amb = feed(clicks(10, 120))
        self.assertGreater(feats.periodicity, 0.3)
        self.assertTrue(abs(feats.bpm - 120) < 6 or abs(feats.bpm - 60) < 3, feats.bpm)
        self.assertGreater(amb.activity, 0.2)

    def test_voice_beats_steady_noise(self):
        _, a_speech = feed(np.concatenate([noise(2, 0.0005), speech_like(8)]))
        _, a_noise = feed(np.concatenate([noise(2, 0.0005), noise(8, 0.05, 9)]))
        self.assertGreater(a_speech.voice, a_noise.voice + 0.2)

    def test_leak_compensation_removes_own_music(self):
        loud = noise(8, 0.05, 4)
        power = float(np.mean(loud.astype(np.float64) ** 2))
        _, raw = feed(np.concatenate([noise(2, 0.0005), loud]))
        _, comp = feed(np.concatenate([noise(2, 0.0005), loud]), music_power=power,
                       cal=Calibration(leak_gain=1.0, floor_db=-70))
        self.assertGreater(raw.level_db, 20)
        self.assertLess(comp.level_db, raw.level_db - 10)
        self.assertGreater(comp.music_share, 0.8)


class TestMapper(unittest.TestCase):
    def test_strategies_and_hysteresis(self):
        from musicbot.reactive.ambience import Ambience

        loud = Ambience(activity=0.95, scene="anime")
        mirror = ReactiveMapper("cyberpunk", "mirror", hold_s=5)
        comp = ReactiveMapper("fantasy", "compensate", hold_s=5)
        self.assertGreater(mirror.update(loud, 0).energy, 0.8)
        self.assertLess(comp.update(loud, 0).energy, 0.3)
        # Pas de changement de palette avant hold_s...
        self.assertFalse(mirror.update(loud, 2).band_changed)
        self.assertEqual(mirror.band, "ambient")
        # ...puis bascule.
        self.assertTrue(mirror.update(loud, 6).band_changed)
        self.assertEqual(mirror.band, "intense")

    def test_voice_ducking(self):
        from musicbot.reactive.ambience import Ambience

        d = ReactiveMapper("fantasy", "mirror").update(Ambience(activity=0.3, voice=0.8, scene="conversation"), 0)
        self.assertLess(d.duck_db, -6)


if __name__ == "__main__":
    unittest.main()
