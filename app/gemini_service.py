import base64
import io
import json
import re
from typing import Tuple

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import ValidationError

from app.ai_providers import AIProviderError, generate_with_provider
from app.config import (
    JPEG_QUALITY,
    MAX_IMAGE_SIDE,
)
from app.models import AnalysisResponse


class AnalysisError(Exception):
    def __init__(self, message: str, status_code: int = 500):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def compress_image_to_jpeg(image_bytes: bytes) -> Tuple[bytes, int, int]:
    """Compress uploaded photo to max 1280px on the longest side as JPEG."""
    if not image_bytes:
        raise AnalysisError("Файл изображения пуст.", status_code=400)

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA", "P"):
                background = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode == "P":
                    img = img.convert("RGBA")
                background.paste(img, mask=img.split()[-1] if "A" in img.mode else None)
                img = background
            elif img.mode != "RGB":
                img = img.convert("RGB")

            width, height = img.size
            longest = max(width, height)
            if longest > MAX_IMAGE_SIDE:
                scale = MAX_IMAGE_SIDE / float(longest)
                new_size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
                img = img.resize(new_size, Image.Resampling.LANCZOS)

            out = io.BytesIO()
            img.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
            return out.getvalue(), img.size[0], img.size[1]
    except UnidentifiedImageError:
        raise AnalysisError(
            "Не удалось прочитать изображение. Загрузите фото в формате JPG, PNG или WEBP.",
            status_code=400,
        )
    except AnalysisError:
        raise
    except Exception as exc:
        raise AnalysisError(f"Ошибка обработки изображения: {exc}", status_code=400)


def strip_json_wrappers(raw_text: str) -> str:
    text = raw_text.strip()
    fenced = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", text, flags=re.IGNORECASE)
    if fenced:
        return fenced.group(1).strip()

    # Fallback: extract first JSON object if extra text leaked around it
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1].strip()
    return text


def parse_and_validate_response(raw_text: str) -> AnalysisResponse:
    cleaned = strip_json_wrappers(raw_text)
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Ответ модели не является JSON-объектом.")
    return AnalysisResponse.model_validate(data)


async def _call_gemini_once(
    jpeg_bytes: bytes,
    system_prompt: str,
    comment: str,
    is_retry: bool = False,
    goal_context: str = "",
) -> str:
    if not GEMINI_API_KEY or GEMINI_API_KEY == "your_gemini_api_key_here":
        raise AnalysisError(
            "API-ключ Gemini не настроен. Укажите GEMINI_API_KEY в файле .env и перезапустите сервер.",
            status_code=500,
        )

    b64_image = base64.b64encode(jpeg_bytes).decode("ascii")
    user_prompt = "Проанализируй фото еды и верни результат строго в заданном JSON-формате."
    if comment.strip():
        user_prompt += f"\nКомментарий пользователя: {comment.strip()}"
    if goal_context:
        user_prompt += (
            f"\nКонтекст цели пользователя: {goal_context}. "
            "Если на фото еда (is_food=true), дополнительно добавь в корневой JSON два поля: "
            '"goal_score" (целое число от 1 до 10, насколько блюдо подходит под цель пользователя) '
            'и "goal_comment" (1 короткое предложение-комментарий на русском языке).'
        )
    if is_retry:
        user_prompt += (
            "\nВАЖНО: Предыдущий ответ не прошёл проверку JSON. "
            "Верни строго валидный JSON без markdown, где для каждого блюда "
            "calories_min <= calories <= calories_max и все числовые поля — числа."
        )

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent"
    )

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"inline_data": {"mime_type": "image/jpeg", "data": b64_image}},
                    {"text": user_prompt},
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
        },
    }

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            response = await client.post(
                url,
                headers={
                    "x-goog-api-key": GEMINI_API_KEY,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except httpx.TimeoutException:
        raise AnalysisError(
            "Превышено время ожидания ответа от Gemini API. Попробуйте ещё раз.",
            status_code=504,
        )
    except httpx.RequestError:
        raise AnalysisError(
            "Не удалось подключиться к Gemini API. Проверьте интернет-соединение.",
            status_code=502,
        )

    if response.status_code == 400:
        detail = _extract_api_error(response)
        raise AnalysisError(f"Ошибка запроса к Gemini API: {detail}", status_code=400)
    if response.status_code in (401, 403):
        raise AnalysisError(
            "Неверный или неактивный GEMINI_API_KEY. Проверьте ключ в файле .env.",
            status_code=502,
        )
    if response.status_code == 429:
        raise AnalysisError(
            "Превышен лимит запросов к Gemini API. Подождите немного и повторите попытку.",
            status_code=429,
        )
    if response.status_code >= 500:
        raise AnalysisError(
            "Сервис Gemini временно недоступен. Попробуйте повторить запрос позже.",
            status_code=502,
        )
    if not response.is_success:
        detail = _extract_api_error(response)
        raise AnalysisError(
            f"Ошибка Gemini API ({response.status_code}): {detail}",
            status_code=502,
        )

    body = response.json()
    candidates = body.get("candidates") or []
    if not candidates:
        raise AnalysisError(
            "Модель не вернула результат анализа. Попробуйте сделать более чёткое фото.",
            status_code=502,
        )

    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts if isinstance(part, dict)).strip()
    if not text:
        raise AnalysisError(
            "Модель вернула пустой ответ. Попробуйте повторить анализ.",
            status_code=502,
        )
    return text


def _extract_api_error(response: httpx.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict) and "error" in data:
            return str(data["error"].get("message", response.text[:200]))
    except Exception:
        pass
    return response.text[:200] or "Неизвестная ошибка"


async def analyze_food_image(
    image_bytes: bytes,
    comment: str,
    system_prompt: str,
    goal_context: str = "",
    preferred_provider: str = "auto",
) -> Tuple[AnalysisResponse, str]:
    jpeg_bytes, _, _ = compress_image_to_jpeg(image_bytes)

    base_user_prompt = "Проанализируй фото еды и верни результат строго в заданном JSON-формате."
    if comment.strip():
        base_user_prompt += f"\nКомментарий пользователя: {comment.strip()}"
    if goal_context:
        base_user_prompt += (
            f"\nКонтекст цели пользователя: {goal_context}. "
            "Если на фото еда (is_food=true), дополнительно добавь в корневой JSON два поля: "
            '"goal_score" (целое число от 1 до 10, насколько блюдо подходит под цель пользователя) '
            'и "goal_comment" (1 короткое предложение-комментарий на русском языке).'
        )

    last_parse_error: Exception | None = None
    for attempt in range(2):
        user_prompt = base_user_prompt
        if attempt == 1:
            user_prompt += (
                "\nВАЖНО: Предыдущий ответ не прошёл проверку JSON. "
                "Верни строго валидный JSON без markdown, где для каждого блюда "
                "calories_min <= calories <= calories_max и все числовые поля — числа."
            )
        try:
            raw_text, provider_used = await generate_with_provider(
                system_prompt=system_prompt,
                user_text=user_prompt,
                image_jpeg=jpeg_bytes,
                json_mode=True,
                temperature=0.0,
                preferred_provider=preferred_provider,
            )
        except AIProviderError as exc:
            raise AnalysisError(exc.message, status_code=exc.status_code)

        try:
            return parse_and_validate_response(raw_text), provider_used
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_parse_error = exc
            if attempt == 0:
                continue

    raise AnalysisError(
        f"Не удалось корректно разобрать ответ модели после повторной попытки ({last_parse_error}). "
        "Попробуйте сделать другое фото или добавить комментарий.",
        status_code=502,
    )
