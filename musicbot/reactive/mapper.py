"""Mapping ambiance -> paramètres musicaux (mode réactif).

Deux stratégies :
- mirror     : la musique suit la pièce (pièce animée -> musique énergique)
- compensate : la musique équilibre la pièce (silence -> musique qui remplit, brouhaha -> musique apaisante)

Deux échelles de temps :
- continu (morphing mesure à mesure) : énergie, densité, tempo ±, brillance, volume du lead, ducking voix
- structurel (crossfade 4 mesures) : changement de palette quand l'énergie visée change de niveau
  et y reste `hold_s` secondes (hystérésis, pas de va-et-vient).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..params import MusicParams, validate
from .ambience import Ambience
from .palettes import BAND_EDGES, BANDS, band_for, palette

STRATEGIES = ("mirror", "compensate")


def _clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


@dataclass
class Decision:
    params: MusicParams
    band: str
    energy: float
    band_changed: bool
    duck_db: float
    reasons: list[str] = field(default_factory=list)


class ReactiveMapper:
    def __init__(self, style: str = "fantasy", strategy: str = "mirror", hold_s: float = 10.0,
                 voice_ducking: bool = True, follow_rhythm: bool = True):
        if strategy not in STRATEGIES:
            raise ValueError(f"stratégie inconnue : {strategy}")
        self.style = style
        self.strategy = strategy
        self.hold_s = hold_s
        self.voice_ducking = voice_ducking
        self.follow_rhythm = follow_rhythm
        self.band = "ambient" if strategy == "mirror" else "gentle"
        self._candidate = self.band
        self._candidate_since = 0.0
        self._force_change = False
        self._palettes = {b: palette(style, b) for b in BANDS}

    def set_style(self, style: str) -> None:
        """Change d'ambiance à chaud : crossfade vers la même intensité dans le nouveau style."""
        if style != self.style:
            self._palettes = {b: palette(style, b) for b in BANDS}
            self.style = style
            self._force_change = True

    def set_strategy(self, strategy: str) -> None:
        if strategy not in STRATEGIES:
            raise ValueError(f"stratégie inconnue : {strategy}")
        self.strategy = strategy

    def target_energy(self, amb: Ambience) -> float:
        if self.strategy == "mirror":
            return _clip(0.1 + 0.85 * amb.activity)
        return _clip(0.65 - 0.5 * amb.activity)

    def _choose_band(self, energy: float, now: float) -> tuple[str, bool]:
        wanted = band_for(energy)
        cur_i, want_i = BANDS.index(self.band), BANDS.index(wanted)
        if want_i != cur_i:
            # Hystérésis : il faut dépasser la frontière d'au moins 0.05.
            edge = BAND_EDGES[min(cur_i, want_i)]
            if abs(energy - edge) < 0.05:
                wanted = self.band
        if wanted != self._candidate:
            self._candidate, self._candidate_since = wanted, now
        if wanted != self.band and now - self._candidate_since >= self.hold_s:
            self.band = wanted
            return wanted, True
        return self.band, False

    def update(self, amb: Ambience, now: float) -> Decision:
        energy = self.target_energy(amb)
        band, changed = self._choose_band(energy, now)
        if self._force_change:
            changed, self._force_change = True, False
        base = self._palettes[band]
        p = base.copy()
        reasons = [f"activité {amb.activity:.2f} -> énergie {energy:.2f} ({self.strategy})"]
        delta = energy - base.energy
        p.energy = _clip(base.energy + delta * 0.8)
        p.density = _clip(base.density + delta * 0.7)
        p.tempo = base.tempo * (1 + _clip(delta, -0.3, 0.3) * 0.15)
        if self.strategy == "mirror":
            p.brightness = _clip(base.brightness * 0.7 + amb.brightness * 0.3)
            if self.follow_rhythm and amb.periodicity > 0.5 and amb.bpm > 0:
                bpm = amb.bpm
                while bpm < base.tempo * 0.75:
                    bpm *= 2
                while bpm > base.tempo * 1.4:
                    bpm /= 2
                if abs(bpm - p.tempo) / p.tempo > 0.03:
                    p.tempo = bpm
                    reasons.append(f"rythme détecté {amb.bpm:.0f} BPM -> tempo {bpm:.0f}")
        duck = 0.0
        if self.voice_ducking and amb.voice > 0.15:
            duck = -9.0 * _clip((amb.voice - 0.15) / 0.6)
            for t in p.tracks:
                if t.role in ("lead", "bells"):
                    t.volume *= 1 - 0.7 * amb.voice
                    t.density *= 1 - 0.5 * amb.voice
            p.density = _clip(p.density - 0.2 * amb.voice)
            reasons.append(f"voix {amb.voice:.2f} -> ducking {duck:.1f} dB, lead atténué")
        p.notes = f"réactif {self.style}/{self.strategy} scène={amb.scene} niveau={band}"
        p, _ = validate(p)
        return Decision(p, band, energy, changed, duck, reasons)
