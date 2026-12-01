"""OpenRouter client (OpenAI-compatible) — replaces the google-genai SDK calls.

Stdlib-only (urllib), so it runs in the worker container without extra deps.
All call sites that used ``genai.Client(...).models.generate_content(...)``
route through ``generate()`` here when OPENROUTER_API_KEY is set.

The model name is mapped to OpenRouter's ``google/<name>`` form when it has no
provider prefix, so the existing GEMINI_MODEL value keeps working unchanged.
"""
import os
import json
import base64
import urllib.request
import urllib.error

URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "google/gemini-3.8-flash"


def api_key() -> str:
    return os.environ.get("OPENROUTER_API_KEY") or ""


def map_model(model: str) -> str:
    """Prefix a bare Gemini name with the google/ provider OpenRouter expects."""
    m = model or DEFAULT_MODEL
    if "/" not in m:
        m = "google/" + m
    return m


def _image_part(img):
    if isinstance(img, str):
        return {"type": "image_url", "image_url": {"url": img}}
    b64 = base64.b64encode(img).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}


def generate(model, prompt, images=None, json_mode=True, system=None,
             temperature=None, max_tokens=None):
    """One chat-completions call. Returns {"text": str, "usage": dict}."""
    content = []
    for img in (images or []):
        content.append(_image_part(img))
    content.append({"type": "text", "text": prompt})

    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": content})

    body = {"model": map_model(model), "messages": messages}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if temperature is not None:
        body["temperature"] = temperature
    if max_tokens:
        body["max_tokens"] = max_tokens

    req = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {api_key()}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://openshorts.local",
            "X-Title": "OpenShorts",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode()[:500]
        raise RuntimeError(f"OpenRouter HTTP {e.code}: {detail}") from e

    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    text = msg.get("content") or ""
    if isinstance(text, list):  # some providers return content parts
        text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    return {"text": text, "usage": data.get("usage") or {}}
