import base64
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    DEEPSEEK_API_KEY,
    DEEPSEEK_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GROQ_API_KEY,
    GROQ_MODEL,
    NVIDIA_API_KEY,
    NVIDIA_MODEL,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    OPENROUTER_API_KEY,
    OPENROUTER_MODEL,
    REQUEST_TIMEOUT_SECONDS,
)


class AIProviderError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


PROVIDER_CATALOG = [
    {
        "id": "gemini",
        "name": "Gemini",
        "vendor": "Google",
        "model": GEMINI_MODEL,
        "supports_vision": True,
        "env_key": "GEMINI_API_KEY",
    },
    {
        "id": "openai",
        "name": "ChatGPT",
        "vendor": "OpenAI",
        "model": OPENAI_MODEL,
        "supports_vision": True,
        "env_key": "OPENAI_API_KEY",
    },
    {
        "id": "anthropic",
        "name": "Claude",
        "vendor": "Anthropic",
        "model": ANTHROPIC_MODEL,
        "supports_vision": True,
        "env_key": "ANTHROPIC_API_KEY",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "vendor": "Multi-model",
        "model": OPENROUTER_MODEL,
        "supports_vision": True,
        "env_key": "OPENROUTER_API_KEY",
    },
    {
        "id": "groq",
        "name": "Groq (GPT-OSS 120B)",
        "vendor": "Groq",
        "model": GROQ_MODEL,
        "supports_vision": False,
        "env_key": "GROQ_API_KEY",
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "vendor": "DeepSeek",
        "model": DEEPSEEK_MODEL,
        "supports_vision": False,
        "env_key": "DEEPSEEK_API_KEY",
    },
    {
        "id": "nvidia",
        "name": "NVIDIA NIM",
        "vendor": "NVIDIA",
        "model": NVIDIA_MODEL,
        "supports_vision": True,
        "env_key": "NVIDIA_API_KEY",
    },
]


def _key_for(provider_id: str) -> str:
    keys = {
        "gemini": GEMINI_API_KEY,
        "openai": OPENAI_API_KEY,
        "anthropic": ANTHROPIC_API_KEY,
        "openrouter": OPENROUTER_API_KEY,
        "groq": GROQ_API_KEY,
        "deepseek": DEEPSEEK_API_KEY,
        "nvidia": NVIDIA_API_KEY,
    }
    val = keys.get(provider_id, "")
    if val in ("", "your_gemini_api_key_here"):
        return ""
    return val


def list_providers_status() -> List[Dict[str, Any]]:
    result = []
    for item in PROVIDER_CATALOG:
        result.append(
            {
                **item,
                "configured": bool(_key_for(item["id"])),
            }
        )
    return result


def _candidate_chain(preferred: str, needs_vision: bool) -> List[str]:
    valid_ids = [p["id"] for p in PROVIDER_CATALOG]
    vision_ids = {p["id"] for p in PROVIDER_CATALOG if p["supports_vision"]}

    if preferred and preferred != "auto":
        if preferred not in valid_ids:
            raise AIProviderError(f"Неизвестный AI-провайдер: {preferred}", status_code=400)
        if not _key_for(preferred):
            meta = next(p for p in PROVIDER_CATALOG if p["id"] == preferred)
            raise AIProviderError(
                f"Провайдер {meta['name']} не настроен. Добавьте {meta['env_key']} в .env.",
                status_code=400,
            )
        if needs_vision and preferred not in vision_ids:
            # Automatically fall back to a configured vision provider for photo tasks
            fallbacks = [pid for pid in valid_ids if pid in vision_ids and _key_for(pid)]
            if fallbacks:
                return fallbacks
            raise AIProviderError(
                "Выбранная модель не поддерживает анализ фото. Подключите Gemini, ChatGPT или Claude.",
                status_code=400,
            )
        return [preferred]

    # Auto mode: try all configured providers (vision-capable first if image is present)
    chain = [
        pid
        for pid in ["gemini", "openai", "anthropic", "groq", "nvidia", "openrouter", "deepseek"]
        if _key_for(pid) and (not needs_vision or pid in vision_ids)
    ]
    if not chain:
        raise AIProviderError(
            "Ни один AI-ключ не настроен. Добавьте GEMINI_API_KEY или OPENAI_API_KEY в .env.",
            status_code=500,
        )
    return chain


async def generate_with_provider(
    system_prompt: str,
    user_text: str,
    image_jpeg: Optional[bytes] = None,
    history: Optional[List[Dict[str, str]]] = None,
    json_mode: bool = True,
    temperature: float = 0.2,
    preferred_provider: str = "auto",
) -> Tuple[str, str]:
    """
    Unified AI call across Gemini, ChatGPT (OpenAI), Claude, OpenRouter, Groq, and DeepSeek.
    Returns (response_text, provider_id_used).
    """
    chain = _candidate_chain(preferred_provider, needs_vision=bool(image_jpeg))
    last_error: Optional[AIProviderError] = None

    for pid in chain:
        try:
            if pid == "gemini":
                text = await _call_gemini(system_prompt, user_text, image_jpeg, history, json_mode, temperature)
            elif pid in ("openai", "openrouter", "groq", "deepseek", "nvidia"):
                text = await _call_openai_compat(pid, system_prompt, user_text, image_jpeg, history, json_mode, temperature)
            elif pid == "anthropic":
                text = await _call_anthropic(system_prompt, user_text, image_jpeg, history, temperature)
            else:
                continue
            return text, pid
        except AIProviderError as exc:
            last_error = exc
            # In auto mode, fall back to the next configured provider
            if preferred_provider == "auto" and len(chain) > 1:
                continue
            raise

    raise last_error or AIProviderError("Не удалось получить ответ от AI-провайдеров.", status_code=502)


async def _call_gemini(
    system_prompt: str,
    user_text: str,
    image_jpeg: Optional[bytes],
    history: Optional[List[Dict[str, str]]],
    json_mode: bool,
    temperature: float,
) -> str:
    key = _key_for("gemini")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

    contents: List[Dict[str, Any]] = []
    for turn in (history or [])[-8:]:
        role = "user" if turn["role"] == "user" else "model"
        contents.append({"role": role, "parts": [{"text": turn["text"]}]})

    parts: List[Dict[str, Any]] = []
    if image_jpeg:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(image_jpeg).decode("ascii")}})
    parts.append({"text": user_text})
    contents.append({"role": "user", "parts": parts})

    gen_cfg: Dict[str, Any] = {"temperature": temperature}
    if json_mode:
        gen_cfg["responseMimeType"] = "application/json"

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                url,
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json={
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                    "generationConfig": gen_cfg,
                },
            )
    except httpx.TimeoutException:
        raise AIProviderError("Превышено время ожидания ответа от Gemini API.", status_code=504)
    except httpx.RequestError:
        raise AIProviderError("Не удалось подключиться к Gemini API.", status_code=502)

    if resp.status_code == 429:
        raise AIProviderError("Превышен лимит запросов Gemini API.", status_code=429)
    if resp.status_code in (401, 403):
        raise AIProviderError("Неверный GEMINI_API_KEY.", status_code=502)
    if not resp.is_success:
        raise AIProviderError(f"Ошибка Gemini API ({resp.status_code}).", status_code=502)

    body = resp.json()
    cands = body.get("candidates") or []
    if not cands:
        raise AIProviderError("Gemini не вернул ответ.", status_code=502)
    out = "".join(p.get("text", "") for p in (cands[0].get("content", {}).get("parts") or []) if isinstance(p, dict)).strip()
    if not out:
        raise AIProviderError("Gemini вернул пустой ответ.", status_code=502)
    return out


async def _call_openai_compat(
    pid: str,
    system_prompt: str,
    user_text: str,
    image_jpeg: Optional[bytes],
    history: Optional[List[Dict[str, str]]],
    json_mode: bool,
    temperature: float,
) -> str:
    endpoints = {
        "openai": ("https://api.openai.com/v1/chat/completions", OPENAI_MODEL, "ChatGPT (OpenAI)"),
        "openrouter": ("https://openrouter.ai/api/v1/chat/completions", OPENROUTER_MODEL, "OpenRouter"),
        "groq": ("https://api.groq.com/openai/v1/chat/completions", GROQ_MODEL, "Groq"),
        "deepseek": ("https://api.deepseek.com/chat/completions", DEEPSEEK_MODEL, "DeepSeek"),
        "nvidia": ("https://integrate.api.nvidia.com/v1/chat/completions", NVIDIA_MODEL, "NVIDIA NIM"),
    }
    url, model, label = endpoints[pid]
    key = _key_for(pid)

    messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for turn in (history or [])[-8:]:
        messages.append({"role": "user" if turn["role"] == "user" else "assistant", "content": turn["text"]})

    if image_jpeg:
        b64 = base64.b64encode(image_jpeg).decode("ascii")
        messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            }
        )
    else:
        messages.append({"role": "user", "content": user_text})

    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if json_mode and pid in ("openai", "deepseek", "openrouter"):
        payload["response_format"] = {"type": "json_object"}

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if pid == "openrouter":
        headers["HTTP-Referer"] = "https://tarelka.local"
        headers["X-Title"] = "Calorie Counter"

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            resp = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException:
        raise AIProviderError(f"Превышено время ожидания ответа от {label}.", status_code=504)
    except httpx.RequestError:
        raise AIProviderError(f"Не удалось подключиться к {label}.", status_code=502)

    if resp.status_code == 429:
        raise AIProviderError(f"Превышен лимит запросов {label}.", status_code=429)
    if resp.status_code in (401, 403):
        raise AIProviderError(f"Неверный API-ключ для {label}.", status_code=502)
    if not resp.is_success:
        raise AIProviderError(f"Ошибка {label} ({resp.status_code}).", status_code=502)

    body = resp.json()
    choices = body.get("choices") or []
    if not choices:
        raise AIProviderError(f"{label} не вернул ответ.", status_code=502)
    content = choices[0].get("message", {}).get("content", "")
    text = content.strip() if isinstance(content, str) else ""
    if not text:
        raise AIProviderError(f"{label} вернул пустой ответ.", status_code=502)
    return text


async def _call_anthropic(
    system_prompt: str,
    user_text: str,
    image_jpeg: Optional[bytes],
    history: Optional[List[Dict[str, str]]],
    temperature: float,
) -> str:
    key = _key_for("anthropic")
    messages: List[Dict[str, Any]] = []
    for turn in (history or [])[-8:]:
        messages.append({"role": "user" if turn["role"] == "user" else "assistant", "content": turn["text"]})

    if image_jpeg:
        b64 = base64.b64encode(image_jpeg).decode("ascii")
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/jpeg", "data": b64},
                    },
                    {"type": "text", "text": user_text},
                ],
            }
        )
    else:
        messages.append({"role": "user", "content": user_text})

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json={
                    "model": ANTHROPIC_MODEL,
                    "max_tokens": 1600,
                    "temperature": temperature,
                    "system": system_prompt,
                    "messages": messages,
                },
            )
    except httpx.TimeoutException:
        raise AIProviderError("Превышено время ожидания ответа от Claude.", status_code=504)
    except httpx.RequestError:
        raise AIProviderError("Не удалось подключиться к Claude API.", status_code=502)

    if resp.status_code == 429:
        raise AIProviderError("Превышен лимит запросов Claude API.", status_code=429)
    if resp.status_code in (401, 403):
        raise AIProviderError("Неверный ANTHROPIC_API_KEY.", status_code=502)
    if not resp.is_success:
        raise AIProviderError(f"Ошибка Claude API ({resp.status_code}).", status_code=502)

    body = resp.json()
    blocks = body.get("content") or []
    text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()
    if not text:
        raise AIProviderError("Claude вернул пустой ответ.", status_code=502)
    return text
