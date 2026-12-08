"""Analyse du signal micro : niveau, brillance, onsets, voix (heuristique), périodicité/tempo.

Tout est calculé en numpy sur des blocs de 0.25 s à 16 kHz : négligeable en CPU.
"""
from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass

import numpy as np

SR = 16000
FRAME = 512
HOP = 256
FRAME_RATE = SR / HOP   # 62.5 trames/s


@dataclass
class Features:
    t: float
    rms_db: float            # niveau brut (dBFS)
    power: float             # puissance moyenne (unités d'échantillon²)
    centroid_hz: float       # brillance du son ambiant
    onset_rate: float        # événements sonores par seconde
    speech_ratio: float      # part d'énergie 300-3400 Hz
    flatness: float          # 0 = tonal, 1 = bruit
    voice_mod: float         # modulation syllabique 3-8 Hz de la bande voix
    periodicity: float       # 0..1 : rythme régulier détecté (musique, pas)
    bpm: float

    def to_dict(self) -> dict:
        return {k: round(v, 3) if isinstance(v, float) else v for k, v in asdict(self).items()}


class FeatureExtractor:
    def __init__(self) -> None:
        self.window = np.hanning(FRAME).astype(np.float32)
        freqs = np.fft.rfftfreq(FRAME, 1 / SR)
        self.freqs = freqs
        self.band_speech = (freqs >= 300) & (freqs <= 3400)
        self.band_all = (freqs >= 50) & (freqs <= 7500)
        self.band_flat = (freqs >= 100) & (freqs <= 6000)
        self.prev_mag: np.ndarray | None = None
        self.tail = np.zeros(0, dtype=np.float32)
        self.flux_hist: deque[float] = deque(maxlen=int(FRAME_RATE * 8))
        self.speech_env: deque[float] = deque(maxlen=int(FRAME_RATE * 2.5))
        self.last_onset = -1.0
        self.frame_index = 0

    def process(self, block: np.ndarray, t: float) -> Features:
        x = np.concatenate([self.tail, block.astype(np.float32)])
        n_frames = max(0, (len(x) - FRAME) // HOP + 1)
        self.tail = x[n_frames * HOP:]
        power = float(np.mean(block.astype(np.float64) ** 2)) + 1e-12
        onsets = 0
        centroids, speech, flats, weights = [], [], [], []
        for i in range(n_frames):
            frame = x[i * HOP:i * HOP + FRAME] * self.window
            mag = np.abs(np.fft.rfft(frame))
            pw = mag ** 2
            total = pw[self.band_all].sum() + 1e-12
            weights.append(total)
            centroids.append(float((self.freqs[self.band_all] * pw[self.band_all]).sum() / total))
            sp = pw[self.band_speech].sum()
            speech.append(sp / total)
            band = pw[self.band_flat] + 1e-12
            flats.append(float(np.exp(np.mean(np.log(band))) / np.mean(band)))
            self.speech_env.append(float(np.log10(sp + 1e-10)))
            logmag = np.log1p(mag * 50)
            flux = float(np.maximum(0, logmag - self.prev_mag).sum()) if self.prev_mag is not None else 0.0
            self.prev_mag = logmag
            self.flux_hist.append(flux)
            self.frame_index += 1
            if len(self.flux_hist) > 30:
                hist = np.fromiter(self.flux_hist, dtype=np.float32)
                thresh = float(np.median(hist) + 2.5 * hist.std())
                now = self.frame_index / FRAME_RATE
                if flux > thresh and flux > 5 and now - self.last_onset > 0.1:
                    onsets += 1
                    self.last_onset = now
        dur = len(block) / SR
        periodicity, bpm = self._periodicity()
        # Moyennes pondérées par l'énergie : les trames quasi silencieuses (entre deux syllabes) ne comptent pas.
        w = np.asarray(weights) if weights else None

        def wmean(values: list[float], default: float) -> float:
            return float(np.average(values, weights=w)) if values and w is not None and w.sum() > 0 else default

        return Features(
            t=t, rms_db=10 * np.log10(power), power=power,
            centroid_hz=wmean(centroids, 0.0),
            onset_rate=onsets / dur if dur else 0.0,
            speech_ratio=wmean(speech, 0.0),
            flatness=wmean(flats, 1.0),
            voice_mod=self._voice_modulation(), periodicity=periodicity, bpm=bpm,
        )

    def _voice_modulation(self) -> float:
        if len(self.speech_env) < FRAME_RATE * 1.5:
            return 0.0
        env = np.fromiter(self.speech_env, dtype=np.float64)
        env = env - np.convolve(env, np.ones(25) / 25, mode="same")   # retire la tendance lente
        spec = np.abs(np.fft.rfft(env * np.hanning(len(env)))) ** 2
        f = np.fft.rfftfreq(len(env), 1 / FRAME_RATE)
        syll = spec[(f >= 3) & (f <= 8)].sum()
        allm = spec[(f >= 0.5) & (f <= 20)].sum() + 1e-12
        return float(syll / allm)

    def _periodicity(self) -> tuple[float, float]:
        if len(self.flux_hist) < FRAME_RATE * 4:
            return 0.0, 0.0
        env = np.fromiter(self.flux_hist, dtype=np.float64)
        env = env - env.mean()
        if not np.any(env):
            return 0.0, 0.0
        ac = np.correlate(env, env, mode="full")[len(env) - 1:]
        ac /= ac[0] + 1e-12
        lo, hi = int(FRAME_RATE * 60 / 180), int(FRAME_RATE * 60 / 60)
        seg = ac[lo:hi]
        if not len(seg):
            return 0.0, 0.0
        k = int(np.argmax(seg))
        return float(max(0.0, seg[k])), float(60 * FRAME_RATE / (lo + k))
