import json
import platform
import re
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from gpu_utils import detect_hardware_profile, get_gpu_stats
from model_catalog import find_catalog_item, get_catalog_with_status, get_local_generation_models
from providers import (
    generate_via_external_api,
    has_arabic,
    load_config,
    save_config,
    translate_ar_to_en,
    verify_provider_key,
)

BASE_DIR = Path(__file__).resolve().parent
BIN_NAME = "sd-cli.exe" if platform.system() == "Windows" else "sd-cli"
SD_CLI = BASE_DIR / "bin" / BIN_NAME
MODELS_DIR = BASE_DIR / "models"
OUTPUTS_DIR = BASE_DIR / "outputs"
STATIC_DIR = BASE_DIR / "static"
CONFIG_PATH = BASE_DIR / "config.json"
UPSCALE_MODEL = MODELS_DIR / "4x-UltraSharp.pth"

MODELS_DIR.mkdir(exist_ok=True)
OUTPUTS_DIR.mkdir(exist_ok=True)
STATIC_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Local & Cloud AI Image Generator")
app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

STEP_RE = re.compile(r"\|\s*(\d+)/(\d+)\s*-\s*([^\r\n]+)")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
SAMPLING_DONE_RE = re.compile(r"sampling completed, taking ([\d.]+)s")
VAE_DONE_RE = re.compile(r"computing vae decode graph completed, taking ([\d.]+)s")
UPSCALE_DONE_RE = re.compile(r"input_image_tensor upscaled, taking ([\d.]+)s")


class GenerateRequest(BaseModel):
    prompt: str
    negative_prompt: str = "ugly, blurry, low quality, deformed, bad anatomy, watermark, text"
    engine: str = "local"  # "local" or external provider id
    model: str = "DreamShaper_8_pruned.safetensors"
    width: int = 512
    height: int = 512
    steps: int = 20
    cfg_scale: float = 7.0
    sampler: str = "euler_a"
    scheduler: str = "karras"
    seed: int = -1
    vae_tiling: bool = True
    auto_translate: bool = True


class UpscaleRequest(BaseModel):
    filename: str


class TranslateRequest(BaseModel):
    text: str


class DownloadModelRequest(BaseModel):
    model_id: str


class ProviderCreateRequest(BaseModel):
    name: str
    type: str = "pollinations"  # pollinations | huggingface | openai_compatible
    endpoint: str
    model: str
    api_key: str = ""


class ConfigUpdateRequest(BaseModel):
    language: Optional[str] = None
    auto_translate: Optional[bool] = None
    active_engine: Optional[str] = None
    provider_updates: Optional[List[dict]] = None


def sse_event(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def iter_process_lines(cmd: List[str]):
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
    buf = ""
    assert proc.stdout is not None
    while True:
        chunk = proc.stdout.read(128)
        if not chunk:
            break
        buf += chunk.decode("utf-8", errors="replace")
        while "\r" in buf or "\n" in buf:
            idx_r = buf.find("\r")
            idx_n = buf.find("\n")
            cut = min(i for i in (idx_r, idx_n) if i != -1)
            line = ANSI_RE.sub("", buf[:cut]).strip()
            buf = buf[cut + 1:]
            if line:
                yield ("line", line)
    yield ("exit", proc.wait())


@app.get("/", response_class=HTMLResponse)
def index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.is_file():
        return HTMLResponse("<h1>Missing static/index.html</h1>", status_code=500)
    return HTMLResponse(index_file.read_text(encoding="utf-8"))


@app.get("/api/system")
def api_system():
    return detect_hardware_profile(SD_CLI)


@app.get("/api/gpu")
def api_gpu():
    return get_gpu_stats()


@app.get("/api/models")
def api_models():
    return {
        "models": get_local_generation_models(MODELS_DIR),
        "catalog": get_catalog_with_status(MODELS_DIR),
    }


@app.post("/api/models/download")
def api_download_model(req: DownloadModelRequest):
    item = find_catalog_item(req.model_id)
    if not item:
        raise HTTPException(status_code=404, detail="Model not found in catalog")

    dest = MODELS_DIR / item["filename"]
    tmp_dest = MODELS_DIR / f"{item['filename']}.part"

    def stream():
        yield sse_event({
            "type": "progress",
            "percent": 1,
            "message": f"جاري بدء تحميل {item['name']}...",
        })
        try:
            request = urllib.request.Request(
                item["url"],
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(request, timeout=30) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                last_emit = 0.0
                with open(tmp_dest, "wb") as f:
                    while True:
                        chunk = resp.read(1024 * 256)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        now = time.time()
                        if now - last_emit >= 0.35:
                            last_emit = now
                            pct = int(downloaded / total * 100) if total else 0
                            mb_done = round(downloaded / (1024 * 1024), 1)
                            mb_tot = round(total / (1024 * 1024), 1) if total else "?"
                            yield sse_event({
                                "type": "progress",
                                "percent": min(99, pct),
                                "message": f"{mb_done} / {mb_tot} MB ({pct}%)",
                            })
            tmp_dest.replace(dest)
            yield sse_event({
                "type": "done",
                "filename": item["filename"],
                "message": f"تم تحميل {item['name']} بنجاح",
            })
        except Exception as exc:
            if tmp_dest.exists():
                tmp_dest.unlink(missing_ok=True)
            yield sse_event({"type": "error", "message": f"فشل التحميل: {exc}"})

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/api/config")
def api_get_config():
    return load_config(CONFIG_PATH)


@app.post("/api/config")
def api_update_config(req: ConfigUpdateRequest):
    cfg = load_config(CONFIG_PATH)
    if req.language in ("ar", "en"):
        cfg["language"] = req.language
    if req.auto_translate is not None:
        cfg["auto_translate"] = req.auto_translate
    if req.active_engine is not None:
        cfg["active_engine"] = req.active_engine
    if req.provider_updates is not None:
        by_id = {p["id"]: p for p in cfg.get("providers", [])}
        for upd in req.provider_updates:
            pid = upd.get("id")
            if pid and pid in by_id:
                if "api_key" in upd:
                    by_id[pid]["api_key"] = upd["api_key"]
                if "enabled" in upd:
                    by_id[pid]["enabled"] = bool(upd["enabled"])
                if "endpoint" in upd:
                    by_id[pid]["endpoint"] = upd["endpoint"]
                if "model" in upd:
                    by_id[pid]["model"] = upd["model"]
    save_config(CONFIG_PATH, cfg)
    return cfg


@app.post("/api/providers")
def api_add_provider(req: ProviderCreateRequest):
    cfg = load_config(CONFIG_PATH)
    pid = f"custom_{uuid.uuid4().hex[:6]}"
    provider = {
        "id": pid,
        "name": req.name.strip(),
        "name_en": req.name.strip(),
        "type": req.type,
        "endpoint": req.endpoint.strip(),
        "model": req.model.strip(),
        "api_key": req.api_key.strip(),
        "enabled": True,
        "builtin": False,
    }
    cfg.setdefault("providers", []).append(provider)
    save_config(CONFIG_PATH, cfg)
    return {"provider": provider, "config": cfg}


@app.delete("/api/providers/{provider_id}")
def api_delete_provider(provider_id: str):
    cfg = load_config(CONFIG_PATH)
    cfg["providers"] = [
        p for p in cfg.get("providers", [])
        if p["id"] != provider_id or p.get("builtin", False)
    ]
    if cfg.get("active_engine") == provider_id:
        cfg["active_engine"] = "local"
    save_config(CONFIG_PATH, cfg)
    return cfg


@app.post("/api/providers/{provider_id}/verify")
def api_verify_provider(provider_id: str):
    cfg = load_config(CONFIG_PATH)
    provider = next((p for p in cfg.get("providers", []) if p["id"] == provider_id), None)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    return verify_provider_key(provider)


@app.post("/api/transcribe")
async def api_transcribe(audio: UploadFile = File(...), lang_code: str = Form("ar-SA")):
    import shutil
    import tempfile
    import speech_recognition as sr

    if not shutil.which("ffmpeg"):
        raise HTTPException(status_code=500, detail="ffmpeg is not installed")

    with tempfile.TemporaryDirectory() as tmpdir:
        raw_path = Path(tmpdir) / "input.webm"
        wav_path = Path(tmpdir) / "input.wav"
        raw_path.write_bytes(await audio.read())

        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_path), "-ar", "16000", "-ac", "1", str(wav_path)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0 or not wav_path.is_file():
            raise HTTPException(status_code=400, detail="تعذر معالجة الملف الصوتي")

        recognizer = sr.Recognizer()
        with sr.AudioFile(str(wav_path)) as source:
            audio_data = recognizer.record(source)

        try:
            text = recognizer.recognize_google(audio_data, language=lang_code)
            return {"text": text}
        except sr.UnknownValueError:
            raise HTTPException(status_code=400, detail="لم يتم التعرف على كلام واضح، حاول التحدث بوضوح")
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"خطأ في خدمة التعرف الصوتي: {exc}")


@app.post("/api/translate")
def api_translate(req: TranslateRequest):
    try:
        translated = translate_ar_to_en(req.text)
        return {"original": req.text, "translated": translated}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/gallery")
def api_gallery():
    imgs = sorted(OUTPUTS_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
    return {"images": [f"/outputs/{p.name}" for p in imgs[:24]]}


@app.delete("/api/gallery/{filename}")
def api_delete_gallery_image(filename: str):
    safe_name = Path(filename).name
    target = OUTPUTS_DIR / safe_name
    if not target.is_file() or target.suffix.lower() != ".png":
        raise HTTPException(status_code=404, detail="Image not found")
    target.unlink()
    return {"deleted": safe_name}


@app.post("/api/generate_stream")
def generate_image_stream(req: GenerateRequest):
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")

    cfg = load_config(CONFIG_PATH)
    filename = f"img_{int(time.time())}_{uuid.uuid4().hex[:6]}.png"
    out_path = OUTPUTS_DIR / filename

    def event_stream():
        t0 = time.time()
        used_prompt = req.prompt.strip()
        translated_from = None

        if req.auto_translate and has_arabic(used_prompt):
            yield sse_event({
                "type": "progress", "stage": "translate",
                "message": "جاري ترجمة الوصف من العربية إلى الإنجليزية...",
                "percent": 2,
            })
            try:
                translated_from = used_prompt
                used_prompt = translate_ar_to_en(used_prompt)
            except Exception as exc:
                yield sse_event({"type": "error", "message": str(exc)})
                return

        # External API mode
        if req.engine != "local":
            provider = next((p for p in cfg.get("providers", []) if p["id"] == req.engine), None)
            if not provider:
                yield sse_event({"type": "error", "message": "مزود API المحدد غير موجود"})
                return
            yield sse_event({
                "type": "progress", "stage": "api",
                "message": f"جاري التوليد عبر {provider['name']}...",
                "percent": 35,
            })
            try:
                generate_via_external_api(
                    provider=provider,
                    prompt=used_prompt,
                    width=req.width,
                    height=req.height,
                    seed=req.seed,
                    out_path=out_path,
                )
            except Exception as exc:
                yield sse_event({"type": "error", "message": f"خطأ من API الخارجي: {exc}"})
                return

            elapsed = round(time.time() - t0, 2)
            yield sse_event({
                "type": "done",
                "image_url": f"/outputs/{filename}",
                "filename": filename,
                "elapsed_seconds": elapsed,
                "sampling_seconds": None,
                "vae_seconds": None,
                "translated_prompt": used_prompt if translated_from else None,
                "engine_label": provider["name"],
            })
            return

        # Local GPU/CPU mode via sd-cli
        if not SD_CLI.is_file():
            yield sse_event({"type": "error", "message": f"لم يتم العثور على المحرك المحلي: {SD_CLI}"})
            return

        model_path = MODELS_DIR / req.model
        if not model_path.is_file():
            yield sse_event({"type": "error", "message": f"النموذج غير موجود محلياً: {req.model}. يمكنك تحميله من قسم النماذج."})
            return

        hw = detect_hardware_profile(SD_CLI)
        cmd = [
            str(SD_CLI),
            "-m", str(model_path),
            "-p", used_prompt,
            "-n", req.negative_prompt,
            "-W", str(req.width),
            "-H", str(req.height),
            "--steps", str(req.steps),
            "--cfg-scale", str(req.cfg_scale),
            "--sampling-method", req.sampler,
            "--scheduler", req.scheduler,
            "-s", str(req.seed),
            "-o", str(out_path),
        ]
        if req.vae_tiling or hw["recommended"]["vae_tiling"]:
            cmd.append("--vae-tiling")
        if hw["recommended"]["offload_to_cpu"]:
            cmd.append("--offload-to-cpu")

        stage = "loading"
        sampling_time = None
        vae_time = None
        tail_lines: List[str] = []
        ret = 1

        yield sse_event({
            "type": "progress", "stage": "loading",
            "message": f"جاري تحميل النموذج ({hw['gpu_name']})...",
            "percent": 4,
        })

        for kind, val in iter_process_lines(cmd):
            if kind == "exit":
                ret = int(val)
                break
            line = str(val)
            tail_lines.append(line)
            if len(tail_lines) > 30:
                tail_lines.pop(0)

            if "sampling started:" in line:
                stage = "sampling"
                yield sse_event({
                    "type": "progress", "stage": "sampling",
                    "message": f"جاري توليد الصورة (0 / {req.steps})...",
                    "percent": 6,
                })
                continue

            m_samp_done = SAMPLING_DONE_RE.search(line)
            if m_samp_done:
                sampling_time = float(m_samp_done.group(1))
                stage = "vae"
                yield sse_event({
                    "type": "progress", "stage": "vae",
                    "message": "جاري المعالجة النهائية للصورة (VAE Decode)...",
                    "percent": 92,
                })
                continue

            m_vae_done = VAE_DONE_RE.search(line)
            if m_vae_done:
                vae_time = float(m_vae_done.group(1))
                continue

            m_step = STEP_RE.search(line)
            if m_step:
                cur = int(m_step.group(1))
                tot = int(m_step.group(2))
                info = m_step.group(3).strip()
                if "B/s" in info:
                    continue
                if stage == "sampling" and tot > 0:
                    pct = min(90, max(6, int(6 + (cur / tot) * 84)))
                    yield sse_event({
                        "type": "progress", "stage": "sampling",
                        "message": f"توليد الصورة: الخطوة {cur} / {tot} ({info})",
                        "percent": pct,
                    })
                elif stage == "vae" and tot > 0:
                    pct = min(99, 92 + int((cur / tot) * 7))
                    yield sse_event({
                        "type": "progress", "stage": "vae",
                        "message": f"معالجة نهائية (VAE): {cur} / {tot}",
                        "percent": pct,
                    })

        elapsed = round(time.time() - t0, 2)
        if ret != 0 or not out_path.is_file():
            yield sse_event({"type": "error", "message": "فشل التوليد:\n" + "\n".join(tail_lines[-10:])})
            return

        yield sse_event({
            "type": "done",
            "image_url": f"/outputs/{filename}",
            "filename": filename,
            "elapsed_seconds": elapsed,
            "sampling_seconds": sampling_time,
            "vae_seconds": vae_time,
            "translated_prompt": used_prompt if translated_from else None,
            "engine_label": f"Local ({hw['backend']})",
        })

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/api/upscale_stream")
def upscale_image_stream(req: UpscaleRequest):
    safe_name = Path(req.filename).name
    in_path = OUTPUTS_DIR / safe_name
    if not in_path.is_file():
        raise HTTPException(status_code=404, detail="الصورة غير موجودة")
    if not UPSCALE_MODEL.is_file():
        raise HTTPException(status_code=404, detail="نموذج التكبير 4x-UltraSharp غير موجود. قم بتحميله من قسم النماذج.")

    stem = in_path.stem
    out_name = f"{stem}_4x_{uuid.uuid4().hex[:4]}.png"
    out_path = OUTPUTS_DIR / out_name
    cmd = [
        str(SD_CLI),
        "-M", "upscale",
        "--upscale-model", str(UPSCALE_MODEL),
        "-i", str(in_path),
        "-o", str(out_path),
        "--upscale-tile-size", "128",
    ]

    def event_stream():
        t0 = time.time()
        tail_lines: List[str] = []
        ret = 1
        upscale_time = None

        yield sse_event({
            "type": "progress", "stage": "upscale",
            "message": "جاري تجهيز نموذج التكبير 4x (ESRGAN)...",
            "percent": 3,
        })

        for kind, val in iter_process_lines(cmd):
            if kind == "exit":
                ret = int(val)
                break
            line = str(val)
            tail_lines.append(line)
            if len(tail_lines) > 20:
                tail_lines.pop(0)

            m_done = UPSCALE_DONE_RE.search(line)
            if m_done:
                upscale_time = float(m_done.group(1))
                continue

            m_step = STEP_RE.search(line)
            if m_step:
                cur = int(m_step.group(1))
                tot = int(m_step.group(2))
                info = m_step.group(3).strip()
                if tot > 0:
                    pct = min(98, max(5, int(5 + (cur / tot) * 93)))
                    yield sse_event({
                        "type": "progress", "stage": "upscale",
                        "message": f"تكبير بالذكاء الاصطناعي (4x): جزء {cur} / {tot} ({info})",
                        "percent": pct,
                    })

        elapsed = round(time.time() - t0, 2)
        if ret != 0 or not out_path.is_file():
            yield sse_event({"type": "error", "message": "فشل التكبير:\n" + "\n".join(tail_lines[-10:])})
            return

        yield sse_event({
            "type": "done",
            "image_url": f"/outputs/{out_name}",
            "filename": out_name,
            "elapsed_seconds": elapsed,
            "upscale_seconds": upscale_time,
        })

    return StreamingResponse(event_stream(), media_type="text/event-stream")
