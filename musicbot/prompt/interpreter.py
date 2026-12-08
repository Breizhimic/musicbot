"""Mode prompt : description en langage naturel -> MusicParams via un LLM local (Ollama, sortie JSON contrainte)."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field

from ..config import Settings
from ..params import MusicParams, json_schema, validate
from . import heuristic
from .system_prompt import build_messages


class OllamaError(RuntimeError):
    pass


@dataclass
class Interpretation:
    prompt: str
    params: MusicParams
    source: str                 # "llm" | "heuristic"
    model: str = ""
    elapsed_s: float = 0.0
    raw: dict = field(default_factory=dict)
    fixes: list[str] = field(default_factory=list)
    error: str = ""
    stats: dict = field(default_factory=dict)   # tokens / durées Ollama (debug latence)

    def source_info(self) -> dict:
        return {"prompt": self.prompt, "source": self.source, "model": self.model,
                "elapsed_s": round(self.elapsed_s, 2), "fixes": self.fixes, "stats": self.stats}


class OllamaClient:
    def __init__(self, url: str, timeout: float):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self._caps: dict[str, set[str]] = {}
        self.last_stats: dict = {}

    def _post(self, path: str, payload: dict, timeout: float | None = None) -> dict:
        req = urllib.request.Request(self.url + path, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            raise OllamaError(f"Ollama {exc.code} : {exc.read().decode(errors='replace')[:300]}") from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            raise OllamaError(f"Ollama injoignable ({self.url}) : {exc}") from exc

    def health(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/api/version", timeout=3) as resp:
                return resp.status == 200
        except Exception:
            return False

    def capabilities(self, model: str) -> set[str]:
        if model not in self._caps:
            data = self._post("/api/show", {"model": model}, timeout=10)
            self._caps[model] = set(data.get("capabilities") or [])
        return self._caps[model]

    def chat_json(self, model: str, messages: list[dict], schema: dict, seed: int, temperature: float) -> dict:
        payload = {
            "model": model, "messages": messages, "stream": False, "format": schema, "keep_alive": "15m",
            "options": {"temperature": temperature, "seed": seed, "num_ctx": 8192, "num_predict": 1200},
        }
        if "thinking" in self.capabilities(model):
            payload["think"] = False   # qwen3 : pas de raisonnement caché, sortie JSON directe
        data = self._post("/api/chat", payload)
        content = data.get("message", {}).get("content", "")
        ns = 1e9
        self.last_stats = {
            "load_s": round(data.get("load_duration", 0) / ns, 2),
            "prompt_tokens": data.get("prompt_eval_count", 0),
            "prompt_s": round(data.get("prompt_eval_duration", 0) / ns, 2),
            "output_tokens": data.get("eval_count", 0),
            "output_s": round(data.get("eval_duration", 0) / ns, 2),
            "done_reason": data.get("done_reason"),
        }
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise OllamaError(f"JSON invalide renvoyé par {model} : {content[:200]}") from exc


class PromptInterpreter:
    def __init__(self, settings: Settings, model: str | None = None):
        self.settings = settings
        self.model = model or settings.ollama_model
        self.client = OllamaClient(settings.ollama_url, settings.ollama_timeout_s)

    def interpret(self, prompt: str, seed: int | None = None, temperature: float = 0.35,
                  use_llm: bool = True) -> Interpretation:
        """Interprète le prompt. Repli : modèle de secours, puis heuristique par mots-clés."""
        seed = seed if seed is not None else zlib.crc32(prompt.encode()) & 0xFFFFFF
        errors = []
        if use_llm:
            for model in dict.fromkeys([self.model, self.settings.ollama_fallback_model]):
                t0 = time.perf_counter()
                try:
                    raw = self.client.chat_json(model, build_messages(prompt), json_schema(), seed, temperature)
                    params = MusicParams.from_dict(raw)
                    params.seed = seed
                    params, fixes = validate(params)
                    if len(fixes) > 6:
                        raise OllamaError(f"{model} : sortie trop incohérente ({len(fixes)} corrections)")
                    return Interpretation(prompt, params, "llm", model, time.perf_counter() - t0, raw, fixes,
                                          " | ".join(errors), dict(self.client.last_stats))
                except (OllamaError, TypeError, ValueError, KeyError) as exc:
                    errors.append(str(exc))
        params, fixes = heuristic.interpret(prompt, seed)
        return Interpretation(prompt, params, "heuristic", "", 0.0, {}, fixes, " | ".join(errors))
