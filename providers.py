import json
import re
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
        {
            "id": "huggingface_flux",
            "name": "Hugging Face — SD 3 Medium (يتطلب Token مجاني)",
            "name_en": "Hugging Face — SD 3 Medium (Free Token)",
            "type": "huggingface",
            "endpoint": "https://router.huggingface.co/hf-inference/models/stabilityai/stable-diffusion-3-medium-diffusers",
            "model": "stabilityai/stable-diffusion-3-medium-diffusers",
            "api_key": "",
            "key_url": "https://huggingface.co/settings/tokens",
            "key_help_ar": "افتح الرابط، سجّل الدخول، أنشئ Fine-grained Token بصلاحية Inference والصقه هنا.",
            "key_help_en": "Open link, sign in, create a Fine-grained token with Inference preset, and paste it here.",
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
                builtin_map = {p["id"]: p for p in DEFAULT_CONFIG["providers"]}
                for p in merged["providers"]:
                    b = builtin_map.get(p.get("id"))
                    if b:
                        for k in ("key_url", "key_help_ar", "key_help_en"):
                            if k not in p:
                                p[k] = b.get(k, "")
                        if p.get("id") == "huggingface_flux" and "FLUX.1-schnell" in p.get("endpoint", ""):
                            p["endpoint"] = b["endpoint"]
                            p["model"] = b["model"]
                            p["name"] = b["name"]
                            p["name_en"] = b["name_en"]
                            p["key_help_ar"] = b["key_help_ar"]
                            p["key_help_en"] = b["key_help_en"]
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

    raise RuntimeError("تعذر الاتصال بخدمة الترجمة. يرجى كتابة الوصف بالإنجليزية أو التحقق من الإنترنت.")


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
            import base64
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

    if ptype == "openai_compatible":
        if not api_key:
            return {"ok": False, "message": "⚠️ يرجى إدخال API Key أولاً"}
        return {"ok": True, "message": "✅ تم حفظ المفتاح (صيغة مقبولة)"}

    return {"ok": False, "message": "❌ نوع مزود غير معروف"}
