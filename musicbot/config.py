"""Chemins du projet et réglages globaux (surchargeables par config/settings.json et variables MUSICBOT_*)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRESETS_DIR = ROOT / "presets"
EXPORTS_DIR = ROOT / "exports"
CONFIG_DIR = ROOT / "config"
THIRD_PARTY = ROOT / "third_party"


def _find_fluidsynth_bin() -> str:
    hits = sorted((THIRD_PARTY / "fluidsynth").glob("*/bin/libfluidsynth*.dll"))
    return str(hits[-1].parent) if hits else ""


@dataclass
class Settings:
    sample_rate: int = 44100
    # LLM local (mode prompt)
    ollama_url: str = "http://127.0.0.1:11434"  # pas "localhost" : Windows tente IPv6 d'abord (+2 s par requête)
    ollama_model: str = "qwen3.5:9b"            # meilleur compromis pertinence/latence (docs/PROMPT_TESTS.md)
    ollama_fallback_model: str = "qwen2.5:7b"
    ollama_timeout_s: float = 180.0
    # Synthèse GM
    soundfont: str = str(THIRD_PARTY / "soundfonts" / "GeneralUser-GS.sf2")
    fluidsynth_bin: str = ""
    use_fluidsynth: bool = True
    # Périphériques audio (index ou sous-chaîne du nom, None = défaut système)
    input_device: int | str | None = None
    output_device: int | str | None = None
    output_latency: str = "high"   # "high" = robuste (Bluetooth), "low" = réactif
    master_gain: float = 0.9
    # API locale
    api_host: str = "127.0.0.1"
    api_port: int = 8790                        # 8765/8766 déjà pris par BudgetBot

    def __post_init__(self) -> None:
        if not self.fluidsynth_bin:
            self.fluidsynth_bin = _find_fluidsynth_bin()


def load_settings(path: Path | None = None) -> Settings:
    path = path or CONFIG_DIR / "settings.json"
    data: dict = {}
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
    names = {f.name: f for f in fields(Settings)}
    for name in names:
        env = os.environ.get(f"MUSICBOT_{name.upper()}")
        if env is not None:
            data[name] = env
    clean = {}
    for key, value in data.items():
        if key not in names:
            continue
        default = getattr(Settings(), key)
        if isinstance(default, bool) and isinstance(value, str):
            value = value.lower() in ("1", "true", "yes", "oui")
        elif isinstance(default, int) and not isinstance(default, bool) and isinstance(value, str):
            value = int(value)
        elif isinstance(default, float) and isinstance(value, str):
            value = float(value)
        clean[key] = value
    return Settings(**clean)


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    path = path or CONFIG_DIR / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), indent=2, ensure_ascii=False), encoding="utf-8")
    return path
