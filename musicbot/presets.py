"""Presets nommés (rappel instantané, sans LLM) et bibliothèque de variations.

Fichier presets/<nom>.json :
{
  "name": "...", "created": "...",
  "source": {"prompt": "...", "model": "...", "elapsed_s": 2.1},
  "params": {...MusicParams...},
  "variations": [{"id": 1, "seed": 123, "changes": [...], "params": {...}}]
}
Chaque variation stocke ses params complets : rappel direct, aucun calcul.
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import instruments as inst
from .config import PRESETS_DIR
from .params import MusicParams, validate

NAME_RE = re.compile(r"^[a-zA-Z0-9_\-]{1,64}$")


@dataclass
class Preset:
    name: str
    params: MusicParams
    created: str = ""
    source: dict = field(default_factory=dict)
    variations: list[dict] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"name": self.name, "created": self.created, "tags": self.tags, "source": self.source,
                "params": self.params.to_dict(), "variations": self.variations}

    @classmethod
    def from_dict(cls, data: dict) -> "Preset":
        return cls(name=data["name"], params=MusicParams.from_dict(data["params"]), created=data.get("created", ""),
                   source=data.get("source", {}), variations=data.get("variations", []), tags=data.get("tags", []))

    def get_params(self, variation: int | None = None) -> MusicParams:
        if not variation:
            return self.params.copy()
        for v in self.variations:
            if v["id"] == variation:
                return MusicParams.from_dict(v["params"])
        raise KeyError(f"variation {variation} absente du preset {self.name}")


class PresetStore:
    def __init__(self, root: Path = PRESETS_DIR):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, tuple[float, Preset]] = {}

    def path(self, name: str) -> Path:
        if not NAME_RE.match(name):
            raise ValueError(f"nom de preset invalide : {name!r} (lettres, chiffres, _ et -)")
        return self.root / f"{name}.json"

    def exists(self, name: str) -> bool:
        return self.path(name).exists()

    def save(self, name: str, params: MusicParams, source: dict | None = None, overwrite: bool = False,
             tags: list[str] | None = None) -> Preset:
        path = self.path(name)
        if path.exists() and not overwrite:
            raise FileExistsError(f"preset {name} existe déjà (overwrite=True pour remplacer)")
        params, _ = validate(params)
        if not params.title:
            params.title = name
        preset = Preset(name, params, datetime.now().isoformat(timespec="seconds"), source or {}, [], tags or [])
        self._write(preset)
        return preset

    def _write(self, preset: Preset) -> None:
        path = self.path(preset.name)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(preset.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        self._cache.pop(preset.name, None)

    def load(self, name: str) -> Preset:
        """Lecture JSON avec cache mémoire invalidé sur mtime : rappel en ~0.1 ms."""
        path = self.path(name)
        if not path.exists():
            raise FileNotFoundError(f"preset introuvable : {name}")
        mtime = path.stat().st_mtime
        hit = self._cache.get(name)
        if hit and hit[0] == mtime:
            return hit[1]
        preset = Preset.from_dict(json.loads(path.read_text(encoding="utf-8")))
        self._cache[name] = (mtime, preset)
        return preset

    def list(self) -> list[Preset]:
        out = []
        for p in sorted(self.root.glob("*.json")):
            try:
                out.append(self.load(p.stem))
            except (ValueError, KeyError, json.JSONDecodeError):
                continue
        return out

    def delete(self, name: str) -> None:
        self.path(name).unlink()
        self._cache.pop(name, None)

    def add_variations(self, name: str, count: int = 3, strength: float = 0.5, seed: int | None = None) -> list[dict]:
        preset = self.load(name)
        rs = random.Random(seed if seed is not None else random.randrange(1 << 30))
        start = max((v["id"] for v in preset.variations), default=0)
        new = []
        for i in range(count):
            params, changes = make_variation(preset.params, rs, strength)
            new.append({"id": start + i + 1, "seed": params.seed, "strength": strength, "changes": changes,
                        "params": params.to_dict()})
        preset.variations.extend(new)
        self._write(preset)
        return new


def make_variation(base: MusicParams, rs: random.Random, strength: float = 0.5) -> tuple[MusicParams, list[str]]:
    """Même ambiance, autres motifs.

    Invariants (pour enchaîner les variations en jeu sans rupture) : tempo, tonalité, mode, mesure,
    groove, longueur de boucle. Varient : graine (motifs, rythmes, arpèges, progression), instruments
    de la même famille, densités, brillance, tension légère.
    """
    p = base.copy()
    changes: list[str] = []
    p.seed = rs.randrange(1, 1 << 30)
    changes.append(f"seed {base.seed} -> {p.seed}")

    def jitter(name: str, amount: float, lo: float = 0.0, hi: float = 1.0) -> None:
        old = getattr(p, name)
        new = round(max(lo, min(hi, old + rs.uniform(-amount, amount) * strength)), 3)
        if abs(new - old) > 0.01:
            setattr(p, name, new)
            changes.append(f"{name} {old} -> {new}")

    jitter("density", 0.2)
    jitter("brightness", 0.2)
    jitter("tension", 0.15)
    jitter("energy", 0.08)
    for t in p.tracks:
        if rs.random() < 0.6 * strength:
            options = inst.same_family(t.instrument, t.role)
            if options:
                new = rs.choice(options)
                changes.append(f"{t.role}: {t.instrument} -> {new}")
                t.instrument = new
        old = t.density
        t.density = round(max(0.0, min(1.0, t.density + rs.uniform(-0.2, 0.2) * strength)), 3)
        if abs(t.density - old) > 0.05:
            changes.append(f"{t.role}.density {old} -> {t.density}")
    if rs.random() < 0.3 * strength and p.harmonic_rhythm in (1, 2):
        alt = 2 if p.harmonic_rhythm == 1 else 1
        changes.append(f"harmonic_rhythm {p.harmonic_rhythm} -> {alt}")
        p.harmonic_rhythm = alt
    p, fixes = validate(p)
    return p, changes + fixes
