"""Calibration de la fuite enceinte -> micro (indispensable avec une enceinte Bluetooth dans la même pièce).

Joue des salves de bruit rose selon un motif pseudo-aléatoire, enregistre le micro, en déduit :
- delay_s   : retard total (tampons + Bluetooth + trajet dans l'air)
- leak_gain : combien de la puissance envoyée revient dans le micro
- floor_db  : bruit de fond de la pièce
À refaire si on change le volume de l'enceinte ou la position du micro.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict

import numpy as np

from ..config import Settings
from .ambience import CALIBRATION_FILE, Calibration
from .capture import MicCapture, SampleClock, resolve_device
from .features import SR

FRAME_S = 0.05
SLOT_S = 0.2


def pink_noise(n: int, seed: int = 1) -> np.ndarray:
    rs = np.random.default_rng(seed)
    spec = np.fft.rfft(rs.standard_normal(n))
    f = np.arange(len(spec))
    spec[1:] /= np.sqrt(f[1:])
    x = np.fft.irfft(spec, n)
    return (x / np.max(np.abs(x))).astype(np.float32)


def _gate(n: int, sr: int, seed: int = 7) -> np.ndarray:
    """Motif marche/arrêt pseudo-aléatoire par créneaux de 0,2 s : un seul pic de corrélation, pas d'ambiguïté."""
    slots = int(np.ceil(n / (SLOT_S * sr)))
    pattern = np.random.default_rng(seed).random(slots) < 0.5
    pattern[:2] = [True, False]
    gate = np.repeat(pattern, int(SLOT_S * sr))[:n].astype(np.float32)
    ramp = int(0.005 * sr)   # micro-rampes : pas de clics qui fausseraient la mesure
    return np.convolve(gate, np.ones(ramp) / ramp, mode="same").astype(np.float32)


def calibrate(settings: Settings, input_device=None, output_device=None, level: float = 0.6,
              seconds: float = 10.0, log=print) -> Calibration:
    import sounddevice as sd  # noqa: PLC0415

    sr_out = settings.sample_rate
    out_dev = resolve_device(output_device if output_device is not None else settings.output_device, "output")
    mic = MicCapture(input_device if input_device is not None else settings.input_device)
    log(f"micro : {mic.name} | sortie : {sd.query_devices(out_dev, 'output')['name']}")

    records: list[tuple[float, np.ndarray]] = []
    stop = threading.Event()

    def reader() -> None:
        while not stop.is_set():
            got = mic.read(timeout=0.3)
            if got:
                records.append(got)

    mic.start()
    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    log("Silence dans la pièce svp : mesure du bruit de fond (2 s)...")
    time.sleep(2.0)
    floor_blocks = [np.mean(b.astype(np.float64) ** 2) for _, b in records]
    floor_power = float(np.median(floor_blocks)) if floor_blocks else 1e-9

    n = int(sr_out * seconds)
    sig = pink_noise(n) * _gate(n, sr_out) * level * settings.master_gain
    pos = [0]
    first_start: list[float] = []
    clock = SampleClock(sr_out)
    done = threading.Event()

    def callback(outdata, frames, time_info, status) -> None:
        start = clock.advance(frames) - frames / sr_out
        chunk = sig[pos[0]:pos[0] + frames]
        if pos[0] == 0:
            first_start.append(start)
        outdata[:] = 0
        outdata[:len(chunk), 0] = chunk
        outdata[:len(chunk), 1] = chunk
        pos[0] += frames
        if pos[0] >= n + sr_out:
            done.set()

    log(f"Lecture des salves de bruit ({seconds:.0f} s, niveau {level})...")
    records.clear()
    with sd.OutputStream(samplerate=sr_out, channels=2, dtype="float32", device=out_dev,
                         latency=settings.output_latency, callback=callback) as stream:
        latency = stream.latency
        done.wait(seconds + 5)
    time.sleep(1.8)   # queue Bluetooth
    stop.set()
    thread.join(timeout=2)
    mic.stop()
    t_play = first_start[0] + latency if first_start else time.monotonic()

    # Enveloppes : micro (horodaté) et signal envoyé, trames de 50 ms.
    k = int(FRAME_S * SR)
    times, mic_pow = [], []
    for end, block in records:
        start = end - len(block) / SR
        for i in range(0, len(block) - k + 1, k):
            times.append(start + i / SR)
            mic_pow.append(np.mean(block[i:i + k].astype(np.float64) ** 2))
    times, mic_pow = np.array(times), np.array(mic_pow)
    ko = int(FRAME_S * sr_out)
    out_pow = np.array([np.mean(sig[i:i + ko].astype(np.float64) ** 2) for i in range(0, n - ko + 1, ko)])
    mic_db = 10 * np.log10(mic_pow + 1e-12)
    out_on = out_pow > out_pow.max() * 0.05

    best = (0.0, -1.0)
    for delay in np.arange(0.0, 1.5, 0.01):
        idx = np.round((times - t_play - delay) / FRAME_S).astype(int)
        valid = (idx >= 0) & (idx < len(out_pow))
        if valid.sum() < 40:
            continue
        x, y = out_on[idx[valid]].astype(float), mic_db[valid]
        corr = float(np.corrcoef(x, y)[0, 1]) if x.std() and y.std() else -1.0
        if corr > best[1]:
            best = (float(delay), corr)
    delay, corr = best
    idx = np.round((times - t_play - delay) / FRAME_S).astype(int)
    valid = (idx >= 0) & (idx < len(out_pow))
    x = out_pow[idx[valid]]
    y = np.maximum(mic_pow[valid] - floor_power, 0.0)
    gain = float(np.dot(x, y) / (np.dot(x, x) + 1e-18))
    on_db = 10 * np.log10(np.mean(mic_pow[valid][out_on[idx[valid]]]) + 1e-12)
    off_db = 10 * np.log10(np.mean(mic_pow[valid][~out_on[idx[valid]]]) + 1e-12)

    cal = Calibration(delay_s=round(delay, 3), leak_gain=gain, floor_db=round(10 * np.log10(floor_power), 1))
    CALIBRATION_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(cal) | {"correlation": round(corr, 3), "on_db": round(on_db, 1), "off_db": round(off_db, 1),
                          "level": level, "date": time.strftime("%Y-%m-%d %H:%M"), "input": mic.name,
                          "output": sd.query_devices(out_dev, "output")["name"], "output_latency_s": round(latency, 3)}
    CALIBRATION_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"retard {delay * 1000:.0f} ms (dont {latency * 1000:.0f} ms annoncés par le pilote) | gain de fuite {gain:.3g} | "
        f"plancher {cal.floor_db} dB | salves {on_db:.1f} dB vs pauses {off_db:.1f} dB | corrélation {corr:.2f}")
    if corr < 0.5:
        log("Corrélation faible : volume trop bas, micro trop loin, ou mauvais périphérique. Résultat peu fiable.")
    return cal
