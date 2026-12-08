"""API locale (FastAPI) + application web PWA.

`musicbot serve` -> http://127.0.0.1:8790 (application) ; API sous /api (doc Swagger : /docs).
Accès iPhone : `tailscale serve --bg --https=8790 http://127.0.0.1:8790` -> https://<machine>.<tailnet>.ts.net:8790
"""
from __future__ import annotations

import asyncio
import json
import mimetypes
import time
import uuid
from pathlib import Path
from typing import Literal

import soundfile as sf
from fastapi import APIRouter, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__, styles
from .. import instruments as inst
from ..composer import STINGERS
from ..config import CONFIG_DIR, EXPORTS_DIR, Settings
from ..export import export_audio, slug
from ..params import DYNAMICS, GROOVES, MusicParams, validate
from ..reactive.ambience import CALIBRATION_FILE
from ..render import fluid_pool
from ..service import MusicService
from ..theory import MODES, PROGRESSIONS

mimetypes.add_type("application/manifest+json", ".webmanifest")   # absent du registre Windows
mimetypes.add_type("application/javascript", ".js")

EVENTS_FILE = CONFIG_DIR / "events.json"
API_EXPORTS = EXPORTS_DIR / "api"
WEB_DIR = Path(__file__).resolve().parent.parent / "web"

Transition = Literal["auto", "morph", "crossfade", "cut"]


class InterpretIn(BaseModel):
    prompt: str
    model: str | None = None
    seed: int | None = None
    no_llm: bool = False


class CreateIn(BaseModel):
    prompt: str = Field(min_length=3, max_length=500)
    model: str | None = None


class RenderIn(BaseModel):
    params: dict | None = None
    preset: str | None = None
    variation: int | None = None
    creation: str | None = None
    style: str | None = None
    energy: float = 0.5
    format: Literal["wav", "ogg", "mp3"] = "wav"
    loop: bool = True
    cycles: int = Field(1, ge=1, le=8)


class PresetIn(BaseModel):
    name: str
    params: dict | None = None
    creation: str | None = None
    prompt: str | None = None
    overwrite: bool = False
    tags: list[str] = []


class VariationsIn(BaseModel):
    count: int = Field(3, ge=1, le=16)
    strength: float = Field(0.5, ge=0.0, le=1.0)


class PlayIn(BaseModel):
    preset: str | None = None
    variation: int | None = None
    creation: str | None = None
    params: dict | None = None
    transition: Transition = "auto"
    bars: int = Field(2, ge=0, le=16)


class ManualIn(BaseModel):
    style: str
    energy: float = Field(0.5, ge=0.0, le=1.0)


class ReactiveIn(BaseModel):
    style: str = "fantasy"
    strategy: Literal["mirror", "compensate"] = "mirror"
    hold_s: float = Field(10.0, ge=2.0, le=60.0)
    voice_ducking: bool = True


class ReactiveConfigIn(BaseModel):
    style: str | None = None
    strategy: Literal["mirror", "compensate"] | None = None
    hold_s: float | None = Field(None, ge=2.0, le=60.0)
    voice_ducking: bool | None = None


class StingerIn(BaseModel):
    kind: str
    then: str | None = None


class EventIn(BaseModel):
    event: str


class VolumeIn(BaseModel):
    volume: float = Field(ge=0.0, le=1.5)


class DevicesIn(BaseModel):
    input: str | None = None
    output: str | None = None


def load_events() -> dict:
    return json.loads(EVENTS_FILE.read_text(encoding="utf-8")) if EVENTS_FILE.exists() else {}


def create_app(settings: Settings, audio: bool = True) -> FastAPI:
    app = FastAPI(title="MusicBot", version=__version__)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    service = MusicService(settings, audio=audio)
    store = service.store
    api = APIRouter(prefix="/api")

    def guard(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPException(404, str(exc).strip("'")) from exc
        except (ValueError, FileExistsError) as exc:
            raise HTTPException(422, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc

    def resolve(preset=None, variation=None, params=None, creation=None, style=None, energy=0.5) -> MusicParams:
        if params is not None:
            return validate(MusicParams.from_dict(params))[0]
        if creation:
            return guard(service.creation_params, creation)
        if preset:
            return guard(lambda: store.load(preset).get_params(variation))
        if style:
            return guard(lambda: styles.adjust_energy(styles.palette(style, styles.band_for(energy)), energy))
        raise HTTPException(422, "fournir params, creation, preset ou style")

    @app.on_event("shutdown")
    def _shutdown() -> None:
        service.shutdown()

    # --- infos ---
    @api.get("/health")
    def health():
        pool = fluid_pool(settings)
        return {"ok": True, "version": __version__, "fluidsynth": pool.available or pool.error,
                "ollama": service.interpreter.client.health(), "model": settings.ollama_model, "audio": audio}

    @api.get("/styles")
    def list_styles():
        return {"styles": styles.catalog(), "bands": styles.BAND_LABELS, "edges": list(styles.BAND_EDGES)}

    @api.get("/vocab")
    def vocab():
        return {"modes": list(MODES), "grooves": list(GROOVES), "progressions": list(PROGRESSIONS),
                "dynamics": list(DYNAMICS), "stingers": list(STINGERS),
                "instruments": {n: {"roles": i.roles, "kind": i.kind, "desc": i.desc} for n, i in inst.INSTRUMENTS.items()}}

    @api.get("/status")
    def status():
        return service.status()

    # --- modes de lecture ---
    @api.post("/reactive/start")
    def reactive_start(body: ReactiveIn):
        return guard(service.start_reactive, body.style, body.strategy, body.hold_s, body.voice_ducking)

    @api.post("/reactive/config")
    def reactive_config(body: ReactiveConfigIn):
        if body.style:
            guard(styles.get, body.style)
        return guard(service.configure_reactive, **body.model_dump())

    @api.post("/reactive/stop")
    def reactive_stop(bars: int = 2):
        return service.stop(bars)

    @api.post("/manual/play")
    def manual_play(body: ManualIn):
        guard(styles.get, body.style)
        return guard(service.play_manual, body.style, body.energy)

    @api.post("/live/play")
    def live_play(body: PlayIn):
        params = resolve(body.preset, body.variation, body.params, body.creation)
        name = body.preset or params.title
        extra = {"preset": body.preset, "variation": body.variation, "creation": body.creation}
        mode = "creation" if body.creation else "preset"
        return guard(service.play_params, params, name, body.transition, body.bars, mode, extra)

    @api.post("/live/stinger")
    def live_stinger(body: StingerIn):
        then = resolve(preset=body.then) if body.then else None
        guard(service.stinger, body.kind, then)
        return {"queued": True}

    def dispatch_event(event: str) -> dict:
        mapping = load_events().get(event)
        if mapping is None:
            raise HTTPException(404, f"événement non configuré : {event} (voir config/events.json)")
        if "stinger" in mapping:
            then = resolve(preset=mapping["then"], variation=mapping.get("then_variation")) if mapping.get("then") else None
            guard(service.stinger, mapping["stinger"], then)
        elif mapping.get("stop"):
            service.stop(mapping.get("bars", 2))
        else:
            params = resolve(preset=mapping["preset"], variation=mapping.get("variation"))
            guard(service.play_params, params, mapping["preset"], mapping.get("transition", "auto"), mapping.get("bars", 2))
        return {"event": event, "action": mapping}

    @api.post("/live/event")
    def live_event(body: EventIn):
        return dispatch_event(body.event)

    @api.post("/live/stop")
    def live_stop(bars: int = 2):
        return service.stop(bars)

    @api.post("/live/volume")
    def live_volume(body: VolumeIn):
        service.set_volume(body.volume)
        return {"volume": service.volume}

    # --- création par prompt ---
    @api.post("/create")
    def create(body: CreateIn):
        return service.create(body.prompt.strip(), body.model)

    @api.get("/create/{job_id}")
    def create_job(job_id: str):
        if job_id not in service.jobs:
            raise HTTPException(404, "tâche inconnue")
        return service.jobs[job_id]

    @api.get("/creations")
    def creations():
        return list(reversed(service.creations.values()))

    @api.post("/interpret")
    def interpret(body: InterpretIn):
        res = service.interpreter.interpret(body.prompt, seed=body.seed, use_llm=not body.no_llm)
        return {"params": res.params.to_dict(), **res.source_info(), "error": res.error}

    # --- rendu / fichiers ---
    @api.post("/render")
    def render(body: RenderIn):
        params = resolve(body.preset, body.variation, body.params, body.creation, body.style, body.energy)
        API_EXPORTS.mkdir(parents=True, exist_ok=True)
        name = f"{slug(body.preset or params.title)}_{uuid.uuid4().hex[:6]}"
        t0 = time.perf_counter()
        files = export_audio(params, settings, API_EXPORTS / name, body.format, loop=body.loop, cycles=body.cycles)
        f = files[0]
        return {"file": f.name, "url": f"/api/files/{f.name}", "duration_s": round(sf.info(f).duration, 2),
                "render_s": round(time.perf_counter() - t0, 2), "loop": body.loop, "title": params.title}

    @api.get("/files/{name}")
    def download(name: str, download: bool = False):
        path = (API_EXPORTS / name).resolve()
        if path.parent != API_EXPORTS.resolve() or not path.exists():
            raise HTTPException(404, "fichier introuvable")
        return FileResponse(path, filename=name if download else None)

    # --- presets ---
    @api.get("/presets")
    def list_presets():
        return [{"name": p.name, "title": p.params.title, "tempo": p.params.tempo, "key": p.params.key,
                 "mode": p.params.mode, "groove": p.params.groove, "variations": [v["id"] for v in p.variations],
                 "tags": p.tags, "prompt": p.source.get("prompt", "")}
                for p in store.list() if not p.name.startswith("reactive_")]

    @api.get("/presets/{name}")
    def get_preset(name: str):
        return guard(lambda: store.load(name).to_dict())

    @api.post("/presets")
    def save_preset(body: PresetIn):
        source: dict = {}
        if body.creation:
            params = resolve(creation=body.creation)
            c = service.creations[body.creation]
            source = {k: c.get(k) for k in ("prompt", "model", "elapsed_s", "source")}
        elif body.params is not None:
            params = resolve(params=body.params)
        elif body.prompt:
            res = service.interpreter.interpret(body.prompt)
            params, source = res.params, res.source_info()
        else:
            raise HTTPException(422, "fournir creation, params ou prompt")
        return guard(lambda: store.save(body.name, params, source, body.overwrite, body.tags).to_dict())

    @api.delete("/presets/{name}")
    def delete_preset(name: str):
        guard(store.delete, name)
        return {"deleted": name}

    @api.post("/presets/{name}/variations")
    def variations(name: str, body: VariationsIn):
        return guard(store.add_variations, name, body.count, body.strength)

    # --- réglages ---
    @api.get("/devices")
    def devices():
        import sounddevice as sd  # noqa: PLC0415

        seen_in, seen_out = [], []
        for dev in sd.query_devices():
            host = sd.query_hostapis(dev["hostapi"])["name"]
            if host != "MME":   # une entrée par périphérique physique suffit
                continue
            name = dev["name"]
            if dev["max_input_channels"] > 0 and "Mappeur" not in name:
                seen_in.append(name)
            if dev["max_output_channels"] > 0 and "Mappeur" not in name:
                seen_out.append(name)
        return {"inputs": seen_in, "outputs": seen_out, "input": settings.input_device, "output": settings.output_device}

    @api.post("/devices")
    def set_devices(body: DevicesIn):
        return service.set_devices(body.input, body.output)

    @api.get("/calibration")
    def calibration():
        data = json.loads(CALIBRATION_FILE.read_text(encoding="utf-8")) if CALIBRATION_FILE.exists() else {}
        return {"calibration": data, "job": service.calibration_job}

    @api.post("/calibrate")
    def calibrate():
        return guard(service.calibrate)

    @api.websocket("/ws")
    async def ws(socket: WebSocket):
        """Pousse l'état 2 fois/s ; accepte {"type":"event","event":...} pour les jeux."""
        await socket.accept()

        async def push():
            while True:
                await socket.send_json({"type": "status", **service.status()})
                await asyncio.sleep(0.5)

        pusher = asyncio.create_task(push())
        try:
            while True:
                msg = await socket.receive_json()
                try:
                    if msg.get("type") == "event":
                        reply = await asyncio.to_thread(dispatch_event, msg["event"])
                    else:
                        reply = {"error": f"type inconnu : {msg.get('type')}"}
                except HTTPException as exc:
                    reply = {"error": exc.detail}
                await socket.send_json({"type": "ack", "request": msg, "reply": reply})
        except WebSocketDisconnect:
            pass
        finally:
            pusher.cancel()

    app.include_router(api)

    @app.get("/sw.js", include_in_schema=False)
    def service_worker():
        # Servi à la racine pour couvrir tout le site ; jamais mis en cache HTTP (mises à jour immédiates).
        return FileResponse(WEB_DIR / "sw.js", media_type="application/javascript",
                            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
