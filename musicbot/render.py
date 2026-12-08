"""Rendu audio : événements du compositeur -> stéréo float32, mesure par mesure, en flux continu.

`StreamRenderer` conserve tout l'état (queues de notes, réverbe, FluidSynth) d'une mesure à l'autre :
c'est le même objet qui sert au temps réel (lecteur live / mode réactif) et à l'export fichier.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import instruments as inst
from .composer import Composer, NoteEvent
from .config import Settings
from .params import MusicParams, lerp_params
from .synth.drums import HIT_PAN, drum_hit
from .synth.fluid import FluidBackend, FluidPool
from .synth.fx import Convolver, delay_ir, pan_gains, reverb_ir, soft_limit
from .synth.numpy_synth import NumpySynth

ROLE_GAIN = {"pad": 0.85, "bass": 0.6, "arp": 0.75, "lead": 0.9, "bells": 0.65, "texture": 0.75, "drums": 0.85, "perc": 0.7}
SIDECHAIN_ROLES = ("pad", "bass", "arp", "texture")
WIDE_ROLES = ("pad", "texture", "arp")   # élargissement stéréo par effet Haas (canal droit retardé de quelques ms)
GM_GAIN = 2.2          # équilibre FluidSynth / synthé numpy
SYNTH_DRUM_GAIN = 0.35 # batteries synthétiques (normalisées en crête) vs pistes mélodiques : ~-9 dB
MIX_GAIN = 0.8

_POOLS: dict[tuple, FluidPool] = {}


def fluid_pool(settings: Settings) -> FluidPool:
    key = (settings.sample_rate, settings.soundfont, settings.fluidsynth_bin)
    if key not in _POOLS:
        _POOLS[key] = FluidPool(*key)
        if not settings.use_fluidsynth:
            _POOLS[key].available = False
            _POOLS[key].error = "FluidSynth désactivé dans les réglages"
    return _POOLS[key]


class FutureBuffer:
    """Tampon stéréo « à venir » : les notes qui débordent de la mesure y restent pour la suivante."""

    def __init__(self) -> None:
        self.buf = np.zeros((0, 2), dtype=np.float32)

    def _ensure(self, size: int) -> None:
        if self.buf.shape[0] < size:
            grown = np.zeros((max(size, self.buf.shape[0] * 2), 2), dtype=np.float32)
            grown[: self.buf.shape[0]] = self.buf
            self.buf = grown

    def add(self, offset: int, mono: np.ndarray, gl: float, gr: float) -> None:
        end = offset + mono.shape[0]
        self._ensure(end)
        self.buf[offset:end, 0] += mono * gl
        self.buf[offset:end, 1] += mono * gr

    def take(self, n: int) -> np.ndarray:
        self._ensure(n)
        out = self.buf[:n].copy()
        self.buf = self.buf[n:]
        return out


@dataclass
class TrackRuntime:
    role: str
    instrument: inst.Instrument
    engine: str          # "gm" | "synth"
    channel: int = -1
    aux_channel: int = -1


class StreamRenderer:
    def __init__(self, params: MusicParams, settings: Settings, evolve: bool = False):
        self.settings = settings
        self.sr = settings.sample_rate
        self.params = params
        self.composer = Composer(params, evolve=evolve)
        self.synth = NumpySynth(self.sr)
        self.pool = fluid_pool(settings)
        self.fluid: FluidBackend | None = None
        self.bar = 0
        self.buses = {"sc": FutureBuffer(), "dry": FutureBuffer(), "drums": FutureBuffer()}
        self.reverb, self.delay = Convolver(), Convolver()
        self._reverb_key = self._delay_key = None
        self._glide_from: MusicParams | None = None
        self._glide_to: MusicParams | None = None
        self._glide_total = self._glide_left = 0
        self.last_events: list[NoteEvent] = []
        self._setup_tracks()

    # --- pistes ---
    def _setup_tracks(self) -> None:
        wants_gm = any(inst.get(t.instrument).prefer == "gm" and inst.get(t.instrument).gm for t in self.params.tracks)
        if wants_gm and self.fluid is None:
            self.fluid = self.pool.acquire()
        self.tracks: list[TrackRuntime] = []
        for i, t in enumerate(self.params.tracks):
            ins = inst.get(t.instrument)
            engine = "gm" if (ins.prefer == "gm" and ins.gm and self.fluid) else "synth"
            rt = TrackRuntime(t.role, ins, engine)
            if engine == "gm":
                bank, prog = ins.gm
                rt.channel = self.fluid.channel((i, bank, prog), bank, prog)
            self.tracks.append(rt)
        self._apply_gm_mix(self.params)

    def _apply_gm_mix(self, p: MusicParams) -> None:
        for spec, rt in zip(p.tracks, self.tracks):
            if rt.engine == "gm":
                vol = spec.volume * ROLE_GAIN[spec.role]
                self.fluid.set_mix(rt.channel, vol, spec.pan)
                if rt.aux_channel >= 0:
                    self.fluid.set_mix(rt.aux_channel, vol, spec.pan)

    @property
    def engines(self) -> list[str]:
        return [f"{t.role}:{t.instrument.name}({t.engine})" for t in self.tracks]

    def close(self) -> None:
        self.pool.release(self.fluid)
        self.fluid = None

    # --- paramètres ---
    def set_params(self, params: MusicParams, glide_bars: int = 0) -> None:
        """Morphing : les champs continus glissent sur `glide_bars` mesures. La structure doit être identique."""
        if params.structure_key() != self.params.structure_key():
            raise ValueError("structure différente : utiliser un crossfade (nouveau StreamRenderer)")
        if glide_bars <= 0:
            self.params = params
            self.composer.set_params(params)
            self._glide_to = None
            self._apply_gm_mix(params)
            return
        self._glide_from = self.params.copy()
        self._glide_to = params
        self._glide_total = self._glide_left = glide_bars

    def _advance_glide(self) -> None:
        if self._glide_to is None:
            return
        self._glide_left -= 1
        t = 1.0 - self._glide_left / self._glide_total
        self.params = lerp_params(self._glide_from, self._glide_to, t) if t < 1 else self._glide_to
        self.composer.set_params(self.params)
        self._apply_gm_mix(self.params)
        if self._glide_left <= 0:
            self._glide_to = None

    # --- rendu ---
    def samples_per_beat(self) -> float:
        return 60.0 / self.params.tempo * self.sr

    def next_bar_length(self) -> int:
        block = FluidBackend.BLOCK
        return int(round(self.params.beats_per_bar * self.samples_per_beat() / block)) * block

    def render_bar(self, events: list[NoteEvent] | None = None) -> np.ndarray:
        self._advance_glide()
        p = self.params
        spb = self.samples_per_beat()
        n = self.next_bar_length()
        if events is None:
            events = self.composer.compose_bar(self.bar)
        self.last_events = events
        kicks: list[int] = []
        for ev in events:
            self._render_event(ev, spb, p, kicks)

        sc = self.buses["sc"].take(n)
        dry = self.buses["dry"].take(n)
        drums = self.buses["drums"].take(n)
        gm = self.fluid.render(n) * GM_GAIN if self.fluid else np.zeros((n, 2), dtype=np.float32)

        if p.sidechain > 0 and kicks:
            sc *= self._sidechain_env(n, kicks, p.sidechain)[:, None]
        melodic = sc + dry + gm
        mix = melodic + drums

        rkey = (round(p.reverb, 1), round(p.brightness, 1))
        if rkey != self._reverb_key:
            self.reverb.set_ir(reverb_ir(self.sr, *rkey))
            self._reverb_key = rkey
        out = mix + self.reverb.process(melodic + drums * 0.25) * (p.reverb * 0.55)
        if p.delay > 0.02 or self.delay.tail.shape[0]:
            dkey = (round(p.tempo), round(p.delay, 1), round(p.brightness, 1))
            if dkey != self._delay_key:
                self.delay.set_ir(delay_ir(self.sr, 60.0 / p.tempo, 0.2 + 0.45 * p.delay, p.brightness))
                self._delay_key = dkey
            out += self.delay.process(dry + sc * 0.4) * (p.delay * 0.6)
        self.bar += 1
        return (out * MIX_GAIN).astype(np.float32)

    def _render_event(self, ev: NoteEvent, spb: float, p: MusicParams, kicks: list[int]) -> None:
        rt = self.tracks[ev.track]
        spec = p.tracks[ev.track]
        offset = int(round(ev.start * spb))
        length = max(1, int(ev.dur * spb))
        vol = spec.volume * ROLE_GAIN[spec.role]
        if rt.role in inst.DRUM_ROLES:
            if ev.hit in ("kick", "taiko"):
                kicks.append(offset)
            if rt.engine == "gm":
                mapped = inst.GM_DRUM_MAP.get(ev.hit, 38)
                if isinstance(mapped, tuple):
                    _, prog, key = mapped
                    if rt.aux_channel < 0:
                        rt.aux_channel = self.fluid.channel((ev.track, 0, prog), 0, prog)
                        self.fluid.set_mix(rt.aux_channel, vol, spec.pan)
                    self.fluid.note(offset, rt.aux_channel, key, ev.vel, int(0.6 * self.sr))
                else:
                    self.fluid.note(offset, rt.channel, mapped, ev.vel, int(0.3 * self.sr))
                return
            wave = drum_hit(rt.instrument.synth, ev.hit, self.sr)
            gl, gr = pan_gains(max(-1.0, min(1.0, spec.pan + HIT_PAN.get(ev.hit, 0.0))))
            g = vol * ev.vel * SYNTH_DRUM_GAIN
            self.buses["drums"].add(offset, wave, gl * g, gr * g)
            return
        if rt.engine == "gm":
            self.fluid.note(offset, rt.channel, ev.pitch, ev.vel, length)
            return
        wave = self.synth.render(rt.instrument.synth, ev.pitch, length / self.sr, ev.vel, p.brightness)
        gl, gr = pan_gains(spec.pan)
        bus = self.buses["sc" if rt.role in SIDECHAIN_ROLES else "dry"]
        if rt.role in WIDE_ROLES:
            # 7 à 17 ms selon la hauteur : largeur perçue sans effet de phase marqué en mono.
            haas = int(self.sr * (0.007 + 0.01 * ((ev.pitch * 7) % 12) / 11))
            bus.add(offset, wave, gl * vol, 0.0)
            bus.add(offset + haas, wave, 0.0, gr * vol)
        else:
            bus.add(offset, wave, gl * vol, gr * vol)

    def _sidechain_env(self, n: int, kicks: list[int], depth: float) -> np.ndarray:
        env = np.ones(n, dtype=np.float32)
        rel = int(0.18 * self.sr)
        curve = 1.0 - depth * 0.85 * np.exp(-np.arange(rel) / (rel / 4.0))
        for k in kicks:
            if k >= n:
                continue
            seg = curve[: n - k]
            env[k:k + len(seg)] = np.minimum(env[k:k + len(seg)], seg)
        return env


# --- rendus hors ligne ---
def render_loop(params: MusicParams, settings: Settings, cycles: int = 1) -> np.ndarray:
    """Boucle sans couture : on joue la boucle une fois « à blanc » puis on garde la seconde passe.

    La seconde passe contient déjà les queues (réverbe, relâchements) venues de la première, exactement
    comme lorsqu'elle se répète à l'infini : fin et début s'enchaînent donc à l'échantillon près.
    """
    r = StreamRenderer(params, settings, evolve=False)
    try:
        for _ in range(params.loop_bars):
            r.render_bar()
        audio = np.concatenate([r.render_bar() for _ in range(params.loop_bars * cycles)])
        # Filet de sécurité : certaines combinaisons FluidSynth (ex. piano + contrebasse GM) ne sont pas
        # parfaitement périodiques (~-40 dB). On fond les 100 premières ms avec la vraie continuation
        # (début du cycle suivant) : l'échantillon qui suit la fin de boucle est alors exact par construction.
        continuation = r.render_bar()
        k = min(continuation.shape[0], audio.shape[0], int(0.1 * settings.sample_rate))
        w = np.linspace(0.0, 1.0, k, dtype=np.float32)[:, None]
        audio[:k] = continuation[:k] * (1 - w) + audio[:k] * w
        return audio
    finally:
        r.close()


def render_oneshot(params: MusicParams, settings: Settings, bars: int, tail_s: float = 3.0) -> np.ndarray:
    """Rendu linéaire (non bouclé) avec queue de réverbe finale."""
    r = StreamRenderer(params, settings, evolve=True)
    try:
        chunks = [r.render_bar() for _ in range(bars)]
        tail_samples = int(tail_s * settings.sample_rate)
        while sum(c.shape[0] for c in chunks) < bars * r.next_bar_length() + tail_samples:
            chunks.append(r.render_bar(events=[]))
        audio = np.concatenate(chunks)
        end = bars * r.next_bar_length() + tail_samples
        audio = audio[:end]
        fade = min(int(1.5 * settings.sample_rate), audio.shape[0])
        audio[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
        return audio
    finally:
        r.close()


def master(audio: np.ndarray, target_rms_db: float = -17.0, ceiling_db: float = -1.0) -> np.ndarray:
    """Normalisation (RMS visé, crête plafonnée) + limiteur doux. Même gain sur tout le fichier."""
    rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2))) or 1e-9
    gain = 10 ** (target_rms_db / 20) / rms
    out = soft_limit(audio * gain, 10 ** (ceiling_db / 20))
    peak = float(np.max(np.abs(out))) or 1.0
    ceiling = 10 ** (ceiling_db / 20)
    if peak > ceiling:
        out *= ceiling / peak
    return out.astype(np.float32)
