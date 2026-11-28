import base64
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

ARABIC_RE = re.compile(r"[\u0600-\u06FF]")

DEFAULT_CONFIG = {
    "language": "ar",
    "auto_translate": True,
    "active_engine": "local",
    "providers": [
        # ── مجاني بدون مفتاح ─────────────────────────────────────
        {
            "id": "pollinations_flux",
            "name": "Pollinations.ai — Flux (مجاني بدون مفتاح)",
            "name_en": "Pollinations.ai — Flux (Free, No Key)",
            "type": "pollinations",
            "endpoint": "https://image.pollinations.ai/prompt",
            "model": "flux",
            "api_key": "",
            "key_url": "",
            "key_help_ar": "مجاني بالكامل ولا يحتاج مفتاح API.",
            "key_help_en": "Completely free — no API key required.",
            "enabled": True,
            "builtin": True,
        },
        {
            "id": "pollinations_turbo",
            "name": "Pollinations.ai — Turbo (مجاني فائق السرعة)",
            "name_en": "Pollinations.ai — Turbo (Free, Ultra Fast)",
            "type": "pollinations",
            "endpoint": "https://image.pollinations.ai/prompt",
            "model": "turbo",
            "api_key": "",
            "key_url": "",
            "key_help_ar": "مجاني بالكامل ولا يحتاج مفتاح API.",
            "key_help_en": "Completely free — no API key required.",
            "enabled": True,
            "builtin": True,
        },
        # ── fal.ai — أفضل جودة بمفتاح مجاني ─────────────────────
        {
            "id": "fal_flux_schnell",
            "name": "fal.ai — FLUX Schnell ⚡ (مجاني، جودة عالية)",
            "name_en": "fal.ai — FLUX Schnell ⚡ (Free Tier, High Quality)",
            "type": "fal",
            "endpoint": "https://fal.run/fal-ai/flux/schnell",
            "model": "fal-ai/flux/schnell",
            "api_key": "",
            "key_url": "https://fal.ai/dashboard/keys",
            "key_help_ar": (
                "1. سجّل دخولاً مجانياً على fal.ai\n"
                "2. اذهب إلى: fal.ai/dashboard/keys\n"
                "3. انقر «Create New Key»\n"
                "4. انسخ المفتاح والصقه هنا.\n"
                "الخطة المجانية تمنحك رصيداً شهرياً سخياً لتوليد الصور."
            ),
            "key_help_en": (
                "1. Sign up for free at fal.ai\n"
                "2. Go to: fal.ai/dashboard/keys\n"
                "3. Click 'Create New Key'\n"
                "4. Copy the key and paste it here.\n"
                "The free tier gives generous monthly credits."
            ),
            "enabled": True,
            "builtin": True,
        },
        {
            "id": "fal_flux_dev",
            "name": "fal.ai — FLUX Dev 🎨 (جودة أعلى، مفتاح مجاني)",
            "name_en": "fal.ai — FLUX Dev 🎨 (Highest Quality, Free Key)",
            "type": "fal",
            "endpoint": "https://fal.run/fal-ai/flux/dev",
            "model": "fal-ai/flux/dev",
            "api_key": "",
            "key_url": "https://fal.ai/dashboard/keys",
            "key_help_ar": (
                "1. سجّل دخولاً مجانياً على fal.ai\n"
                "2. اذهب إلى: fal.ai/dashboard/keys\n"
                "3. انقر «Create New Key»\n"
                "4. انسخ المفتاح والصقه هنا.\n"
                "نموذج FLUX Dev يعطي جودة أعلى من Schnell."
            ),
            "key_help_en": (
                "1. Sign up for free at fal.ai\n"
                "2. Go to: fal.ai/dashboard/keys\n"
                "3. Click 'Create New Key'\n"
                "4. Copy the key and paste it here.\n"
                "FLUX Dev gives higher quality than Schnell."
            ),
            "enabled": True,
            "builtin": True,
        },
        {
            "id": "fal_sd35",
            "name": "fal.ai — Stable Diffusion 3.5 (جودة احترافية)",
            "name_en": "fal.ai — Stable Diffusion 3.5 (Professional Quality)",
            "type": "fal",
            "endpoint": "https://fal.run/fal-ai/stable-diffusion-v35-large",
            "model": "fal-ai/stable-diffusion-v35-large",
            "api_key": "",
            "key_url": "https://fal.ai/dashboard/keys",
            "key_help_ar": (
                "نفس مفتاح fal.ai — اذهب إلى fal.ai/dashboard/keys وأنشئ مفتاحاً مجانياً."
            ),
            "key_help_en": (
                "Same fal.ai key — go to fal.ai/dashboard/keys and create a free key."
            ),
            "enabled": True,
            "builtin": True,
        },
        # ── Stability AI ──────────────────────────────────────────
        {
            "id": "stability_core",
            "name": "Stability AI — SD Core 🌟 (رصيد مجاني عند التسجيل)",
            "name_en": "Stability AI — SD Core 🌟 (Free Credits on Signup)",
            "type": "stability",
            "endpoint": "https://api.stability.ai/v2beta/stable-image/generate/core",
            "model": "stable-image-core",
            "api_key": "",
            "key_url": "https://platform.stability.ai/account/keys",
            "key_help_ar": (
                "1. سجّل دخولاً على platform.stability.ai\n"
                "2. اذهب إلى: Account → API Keys\n"
                "3. انقر «Create API Key»\n"
                "4. انسخ المفتاح والصقه هنا.\n"
                "تحصل على رصيد مجاني عند التسجيل الجديد."
            ),
            "key_help_en": (
                "1. Sign in at platform.stability.ai\n"
                "2. Go to: Account → API Keys\n"
                "3. Click 'Create API Key'\n"
                "4. Copy the key and paste it here.\n"
                "New accounts receive free credits."
            ),
            "enabled": True,
            "builtin": True,
        },
        {
            "id": "stability_ultra",
            "name": "Stability AI — SD Ultra 🏆 (أعلى جودة)",
            "name_en": "Stability AI — SD Ultra 🏆 (Highest Quality)",
            "type": "stability",
            "endpoint": "https://api.stability.ai/v2beta/stable-image/generate/ultra",
            "model": "stable-image-ultra",
            "api_key": "",
            "key_url": "https://platform.stability.ai/account/keys",
            "key_help_ar": (
                "نفس مفتاح Stability AI — اذهب إلى platform.stability.ai/account/keys."
            ),
            "key_help_en": (
                "Same Stability AI key — go to platform.stability.ai/account/keys."
            ),
            "enabled": True,
            "builtin": True,
        },
        # ── Together AI ───────────────────────────────────────────
        {
            "id": "together_flux_schnell",
            "name": "Together AI — FLUX Schnell (رصيد مجاني $5)",
            "name_en": "Together AI — FLUX Schnell (Free $5 Credit)",
            "type": "together",
            "endpoint": "https://api.together.xyz/v1/images/generations",
            "model": "black-forest-labs/FLUX.1-schnell-Free",
            "api_key": "",
            "key_url": "https://api.together.ai/settings/api-keys",
            "key_help_ar": (
                "1. سجّل دخولاً على api.together.ai\n"
                "2. اذهب إلى: Settings → API Keys\n"
                "3. انقر «Create» وانسخ المفتاح.\n"
                "تحصل على $5 رصيد مجاني عند التسجيل."
            ),
            "key_help_en": (
                "1. Sign up at api.together.ai\n"
                "2. Go to: Settings → API Keys\n"
                "3. Click 'Create' and copy the key.\n"
                "New accounts get $5 free credit."
            ),
            "enabled": True,
            "builtin": True,
        },
        # ── Hugging Face (احتياطي) ────────────────────────────────
        {
            "id": "huggingface_flux",
            "name": "Hugging Face — FLUX Schnell (Token مجاني — احتياطي)",
            "name_en": "Hugging Face — FLUX Schnell (Free Token — Fallback)",
            "type": "huggingface",
            "endpoint": "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
            "model": "black-forest-labs/FLUX.1-schnell",
            "api_key": "",
            "key_url": "https://huggingface.co/settings/tokens",
            "key_help_ar": (
                "1. سجّل دخولاً على huggingface.co\n"
                "2. اذهب إلى: Settings → Access Tokens\n"
                "3. أنشئ Fine-grained Token بصلاحية Inference\n"
                "4. انسخ المفتاح والصقه هنا.\n"
                "ملاحظة: قد يكون الوصول محدوداً حسب حجم الطلب."
            ),
            "key_help_en": (
                "1. Sign in at huggingface.co\n"
                "2. Go to: Settings → Access Tokens\n"
                "3. Create a Fine-grained token with Inference preset\n"
                "4. Copy the key and paste it here.\n"
                "Note: Access may be limited depending on server load."
            ),
            "enabled": True,
            "builtin": True,
        },
    ],
}


def load_config(config_path: Path) -> dict:
    if config_path.is_file():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            merged = dict(DEFAULT_CONFIG)
            merged.update(data)
            if "providers" not in data:
                merged["providers"] = DEFAULT_CONFIG["providers"]
            else:
                # backfill any missing builtin fields
                builtin_map = {p["id"]: p for p in DEFAULT_CONFIG["providers"]}
                existing_ids = {p.get("id") for p in merged["providers"]}

                # fill missing keys on existing providers
                for p in merged["providers"]:
                    b = builtin_map.get(p.get("id"))
                    if b:
                        for k in ("key_url", "key_help_ar", "key_help_en", "name_en"):
                            if not p.get(k):
                                p[k] = b.get(k, "")
                        # migrate old HF SD3 endpoint → FLUX Schnell
                        if p.get("id") == "huggingface_flux" and (
                            "stable-diffusion-3-medium" in p.get("endpoint", "")
                            or "FLUX.1-schnell" in p.get("endpoint", "")
                        ):
                            p["endpoint"] = b["endpoint"]
                            p["model"] = b["model"]
                            p["name"] = b["name"]
                            p["name_en"] = b["name_en"]

                # inject any new builtin providers that don't exist yet
                for bid, bp in builtin_map.items():
                    if bid not in existing_ids:
                        merged["providers"].append(dict(bp))

            return merged
        except Exception:
            pass
    save_config(config_path, DEFAULT_CONFIG)
    return json.loads(json.dumps(DEFAULT_CONFIG))


def save_config(config_path: Path, cfg: dict) -> None:
    config_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def has_arabic(text: str) -> bool:
    return bool(ARABIC_RE.search(text or ""))


def translate_ar_to_en(text: str) -> str:
    """Translate Arabic prompt to English using free web translation endpoints."""
    text = (text or "").strip()
    if not text or not has_arabic(text):
        return text

    # 1) Google Translate public endpoint
    try:
        q = urllib.parse.quote(text)
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=ar&tl=en&dt=t&q={q}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            translated = "".join(part[0] for part in data[0] if part and part[0])
            if translated.strip():
                return translated.strip()
    except Exception:
        pass

    # 2) Fallback: MyMemory free translation API
    try:
        q = urllib.parse.quote(text)
        url = f"https://api.mymemory.translated.net/get?q={q}&langpair=ar|en"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            translated = data.get("responseData", {}).get("translatedText", "")
            if translated.strip():
                return translated.strip()
    except Exception:
        pass

    raise RuntimeError(
        "تعذر الاتصال بخدمة الترجمة. يرجى كتابة الوصف بالإنجليزية أو التحقق من الإنترنت."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Image generation helpers
# ─────────────────────────────────────────────────────────────────────────────

def _fal_generate(provider: dict, prompt: str, width: int, height: int, seed: int, out_path: Path) -> None:
    """Generate via fal.ai REST API (supports FLUX and SD3.5)."""
    endpoint = provider.get("endpoint", "").rstrip("/")
    api_key = (provider.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("⚠️ يرجى إدخال مفتاح fal.ai أولاً من الإعدادات.")

    payload: dict = {
        "prompt": prompt,
        "image_size": {"width": width, "height": height},
        "num_inference_steps": 4,
        "num_images": 1,
        "enable_safety_checker": False,
    }
    if seed >= 0:
        payload["seed"] = seed

    # SD3.5 uses different param name
    if "stable-diffusion" in endpoint:
        payload["num_inference_steps"] = 28
        payload.pop("enable_safety_checker", None)

    headers = {
        "Authorization": f"Key {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "RX580-Local-Image-Gen/1.0",
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    # fal.ai returns: {"images": [{"url": "...", "content_type": "image/jpeg"}]}
    images = data.get("images") or []
    if not images:
        raise RuntimeError(f"لم تُرجع fal.ai أي صورة. الرد: {data}")

    img_url = images[0].get("url", "")
    if not img_url:
        raise RuntimeError(f"رابط الصورة فارغ في رد fal.ai: {data}")

    img_req = urllib.request.Request(img_url, headers={"User-Agent": "RX580-Local-Image-Gen/1.0"})
    with urllib.request.urlopen(img_req, timeout=60) as img_resp:
        out_path.write_bytes(img_resp.read())


def _stability_generate(
    provider: dict, prompt: str, width: int, height: int, seed: int, out_path: Path
) -> None:
    """Generate via Stability AI REST API (multipart/form-data)."""
    endpoint = provider.get("endpoint", "").rstrip("/")
    api_key = (provider.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("⚠️ يرجى إدخال مفتاح Stability AI أولاً من الإعدادات.")

    # Build multipart/form-data manually
    boundary = "----StabilityBoundary7788"
    fields = {
        "prompt": prompt,
        "output_format": "png",
        "aspect_ratio": _get_aspect_ratio(width, height),
    }
    if seed >= 0:
        fields["seed"] = str(seed)

    body_parts = []
    for name, value in fields.items():
        body_parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        )
    body_parts.append(f"--{boundary}--\r\n")
    body = "".join(body_parts).encode("utf-8")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Accept": "image/*",
        "User-Agent": "RX580-Local-Image-Gen/1.0",
    }
    req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=120) as resp:
        raw = resp.read()

    # Stability returns raw image bytes when Accept: image/*
    out_path.write_bytes(raw)


def _get_aspect_ratio(width: int, height: int) -> str:
    """Convert pixel dimensions to nearest Stability AI aspect ratio string."""
    ratio = width / max(height, 1)
    ratios = {
        "1:1": 1.0,
        "16:9": 16 / 9,
        "9:16": 9 / 16,
        "4:3": 4 / 3,
        "3:4": 3 / 4,
        "21:9": 21 / 9,
        "3:2": 3 / 2,
        "2:3": 2 / 3,
        "5:4": 5 / 4,
        "4:5": 4 / 5,
    }
    return min(ratios, key=lambda k: abs(ratios[k] - ratio))


def _together_generate(
    provider: dict, prompt: str, width: int, height: int, seed: int, out_path: Path
) -> None:
    """Generate via Together AI image generation endpoint (OpenAI-compatible)."""
    endpoint = provider.get("endpoint", "").rstrip("/")
    model = provider.get("model", "black-forest-labs/FLUX.1-schnell-Free")
    api_key = (provider.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("⚠️ يرجى إدخال مفتاح Together AI أولاً من الإعدادات.")

    payload: dict = {
        "model": model,
        "prompt": prompt,
        "width": width,
        "height": height,
        "steps": 4,
        "n": 1,
        "response_format": "b64_json",
    }
    if seed >= 0:
        payload["seed"] = seed

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "RX580-Local-Image-Gen/1.0",
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    b64 = (data.get("data") or [{}])[0].get("b64_json", "")
    if not b64:
        # Try url field as fallback
        url = (data.get("data") or [{}])[0].get("url", "")
        if url:
            img_req = urllib.request.Request(url, headers={"User-Agent": "RX580-Local-Image-Gen/1.0"})
            with urllib.request.urlopen(img_req, timeout=60) as img_resp:
                out_path.write_bytes(img_resp.read())
            return
        raise RuntimeError(f"لم تُرجع Together AI أي صورة. الرد: {data}")

    out_path.write_bytes(base64.b64decode(b64))


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def generate_via_external_api(
    provider: dict,
    prompt: str,
    width: int,
    height: int,
    seed: int,
    out_path: Path,
) -> None:
    """Generate an image using an external API provider and save to out_path."""
    ptype = provider.get("type", "pollinations")
    endpoint = provider.get("endpoint", "").rstrip("/")
    model = provider.get("model", "")
    api_key = (provider.get("api_key") or "").strip()

    if ptype == "pollinations":
        encoded = urllib.parse.quote(prompt)
        params = {
            "model": model or "flux",
            "width": str(width),
            "height": str(height),
            "nologo": "true",
        }
        if seed >= 0:
            params["seed"] = str(seed)
        qs = urllib.parse.urlencode(params)
        url = f"{endpoint}/{encoded}?{qs}"
        headers = {"User-Agent": "RX580-Local-Image-Gen/1.0"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=90) as resp:
            out_path.write_bytes(resp.read())
        return

    if ptype == "huggingface":
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "RX580-Local-Image-Gen/1.0",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        body = json.dumps({"inputs": prompt}).encode("utf-8")
        req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=120) as resp:
            out_path.write_bytes(resp.read())
        return

    if ptype == "fal":
        _fal_generate(provider, prompt, width, height, seed, out_path)
        return

    if ptype == "stability":
        _stability_generate(provider, prompt, width, height, seed, out_path)
        return

    if ptype == "together":
        _together_generate(provider, prompt, width, height, seed, out_path)
        return

    if ptype == "openai_compatible":
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "RX580-Local-Image-Gen/1.0",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {
            "model": model,
            "prompt": prompt,
            "size": f"{width}x{height}",
            "response_format": "b64_json",
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            b64 = data["data"][0]["b64_json"]
            out_path.write_bytes(base64.b64decode(b64))
        return

    raise RuntimeError(f"Unsupported provider type: {ptype}")


def verify_provider_key(provider: dict) -> dict:
    """Verify API key or connectivity for a provider."""
    ptype = provider.get("type", "pollinations")
    api_key = (provider.get("api_key") or "").strip()

    if ptype == "pollinations":
        try:
            req = urllib.request.Request(
                "https://image.pollinations.ai/prompt/apple?model=flux&width=64&height=64&nologo=true",
                headers={"User-Agent": "RX580-Local-Image-Gen/1.0"},
                method="HEAD",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status < 400:
                    return {"ok": True, "message": "✅ متصل وجاهز (لا يحتاج مفتاح)"}
        except Exception as exc:
            return {"ok": False, "message": f"❌ تعذر الاتصال: {exc}"}

    if ptype == "huggingface":
        if not api_key:
            return {"ok": False, "message": "⚠️ يرجى إدخال مفتاح Hugging Face أولاً"}
        try:
            req = urllib.request.Request(
                "https://huggingface.co/api/whoami-v2",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "User-Agent": "RX580-Local-Image-Gen/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                user = data.get("name") or data.get("fullname") or "OK"
                return {"ok": True, "message": f"✅ المفتاح صحيح (الحساب: {user})"}
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                return {"ok": False, "message": "❌ المفتاح غير صالح أو منتهي الصلاحية"}
            return {"ok": False, "message": f"❌ خطأ HTTP {exc.code}"}
        except Exception as exc:
            return {"ok": False, "message": f"❌ تعذر الفحص: {exc}"}

    if ptype == "fal":
        if not api_key:
            return {"ok": False, "message": "⚠️ يرجى إدخال مفتاح fal.ai أولاً"}
        try:
            req = urllib.request.Request(
                "https://fal.run/fal-ai/flux/schnell",
                data=json.dumps({
                    "prompt": "test",
                    "image_size": {"width": 64, "height": 64},
                    "num_inference_steps": 1,
                    "num_images": 1,
                }).encode("utf-8"),
                headers={
                    "Authorization": f"Key {api_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "RX580-Local-Image-Gen/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("images"):
                    return {"ok": True, "message": "✅ مفتاح fal.ai صحيح وجاهز للاستخدام"}
                return {"ok": True, "message": "✅ المفتاح مقبول (الاتصال ناجح)"}
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", errors="ignore")[:200]
            except Exception:
                pass
            if exc.code == 401:
                return {"ok": False, "message": "❌ المفتاح غير صالح — تحقق من fal.ai/dashboard/keys"}
            if exc.code == 403:
                return {"ok": False, "message": "❌ المفتاح لا يملك الصلاحية الكافية"}
            if exc.code == 429:
                return {"ok": False, "message": "⚠️ تجاوزت الحد المسموح به — انتظر قليلاً"}
            return {"ok": False, "message": f"❌ خطأ HTTP {exc.code}: {body}"}
        except Exception as exc:
            return {"ok": False, "message": f"❌ تعذر الفحص: {exc}"}

    if ptype == "stability":
        if not api_key:
            return {"ok": False, "message": "⚠️ يرجى إدخال مفتاح Stability AI أولاً"}
        try:
            req = urllib.request.Request(
                "https://api.stability.ai/v1/user/account",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "User-Agent": "RX580-Local-Image-Gen/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                email = data.get("email", "")
                credits = data.get("credits", "?")
                return {
                    "ok": True,
                    "message": f"✅ مفتاح Stability AI صحيح — الحساب: {email} | الرصيد: {credits}",
                }
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                return {"ok": False, "message": "❌ المفتاح غير صالح أو منتهي الصلاحية"}
            return {"ok": False, "message": f"❌ خطأ HTTP {exc.code}"}
        except Exception as exc:
            return {"ok": False, "message": f"❌ تعذر الفحص: {exc}"}

    if ptype == "together":
        if not api_key:
            return {"ok": False, "message": "⚠️ يرجى إدخال مفتاح Together AI أولاً"}
        try:
            req = urllib.request.Request(
                "https://api.together.xyz/v1/models",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "User-Agent": "RX580-Local-Image-Gen/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status < 400:
                    return {"ok": True, "message": "✅ مفتاح Together AI صحيح وجاهز"}
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                return {"ok": False, "message": "❌ المفتاح غير صالح"}
            return {"ok": False, "message": f"❌ خطأ HTTP {exc.code}"}
        except Exception as exc:
            return {"ok": False, "message": f"❌ تعذر الفحص: {exc}"}

    if ptype == "openai_compatible":
        if not api_key:
            return {"ok": False, "message": "⚠️ يرجى إدخال API Key أولاً"}
        return {"ok": True, "message": "✅ تم حفظ المفتاح (صيغة مقبولة)"}

    return {"ok": False, "message": "❌ نوع مزود غير معروف"}
