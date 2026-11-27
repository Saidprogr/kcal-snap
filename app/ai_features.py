import json
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.ai_providers import AIProviderError, generate_with_provider
from app.gemini_service import AnalysisError, compress_image_to_jpeg, strip_json_wrappers

GOAL_LABELS_RU = {
    "lose": "Похудение",
    "maintain": "Поддержание веса",
    "gain": "Набор массы",
}

ACTIVITY_LABELS_RU = {
    "sedentary": "сидячий образ жизни",
    "light": "лёгкая активность",
    "moderate": "умеренная активность",
    "active": "высокая активность",
    "very_active": "очень высокая активность",
}


def build_user_context_summary(profile: Dict[str, Any], diary: Dict[str, Any]) -> str:
    goal_ru = GOAL_LABELS_RU.get(profile.get("goal", "maintain"), "Поддержание веса")
    act_ru = ACTIVITY_LABELS_RU.get(profile.get("activity", "moderate"), "умеренная активность")
    gender_ru = "мужской" if profile.get("gender") == "male" else "женский"
    totals = diary.get("totals", {})
    eaten_cal = float(totals.get("calories", 0))
    goal_cal = float(diary.get("daily_goal", profile.get("daily_goal", 2000)))
    rem_cal = round(goal_cal - eaten_cal, 1)
    rem_p = round(float(profile.get("protein_goal", 120)) - float(totals.get("protein_g", 0)), 1)
    rem_f = round(float(profile.get("fat_goal", 65)) - float(totals.get("fat_g", 0)), 1)
    rem_c = round(float(profile.get("carbs_goal", 220)) - float(totals.get("carbs_g", 0)), 1)

    meals_desc = []
    for m in diary.get("meals", []):
        names = ", ".join(i.get("name", "") for i in m.get("items", []))
        meals_desc.append(f"- {m.get('meal_type', 'meal')}: {names} ({m['totals']['calories']} ккал)")
    meals_text = "\n".join(meals_desc) if meals_desc else "пока ничего не записано"

    return (
        f"Профиль: пол {gender_ru}, возраст {profile.get('age')} лет, рост {profile.get('height_cm')} см, "
        f"вес {profile.get('weight_kg')} кг, активность: {act_ru}, цель: {goal_ru}.\n"
        f"Дневная норма: {goal_cal} ккал (Б {profile.get('protein_goal')} г, Ж {profile.get('fat_goal')} г, У {profile.get('carbs_goal')} г).\n"
        f"Съедено сегодня ({diary.get('date')}): {eaten_cal} ккал "
        f"(Б {totals.get('protein_g', 0)} г, Ж {totals.get('fat_g', 0)} г, У {totals.get('carbs_g', 0)} г).\n"
        f"Остаток до нормы: {rem_cal} ккал (Б {rem_p} г, Ж {rem_f} г, У {rem_c} г).\n"
        f"Приёмы пищи сегодня:\n{meals_text}"
    )


async def _ai_json(
    system_prompt: str,
    user_text: str,
    image_jpeg: Optional[bytes] = None,
    temperature: float = 0.2,
    preferred_provider: str = "auto",
) -> Tuple[Dict[str, Any], str]:
    last_err: Optional[Exception] = None
    for attempt in range(2):
        prompt = user_text
        if attempt == 1:
            prompt += "\nВАЖНО: Верни строго валидный JSON-объект без markdown."
        try:
            raw, provider_used = await generate_with_provider(
                system_prompt=system_prompt,
                user_text=prompt,
                image_jpeg=image_jpeg,
                json_mode=True,
                temperature=temperature,
                preferred_provider=preferred_provider,
            )
        except AIProviderError as exc:
            raise AnalysisError(exc.message, status_code=exc.status_code)

        try:
            parsed = json.loads(strip_json_wrappers(raw))
            if isinstance(parsed, dict):
                return parsed, provider_used
            raise ValueError("JSON не является объектом")
        except Exception as exc:
            last_err = exc
    raise AnalysisError(f"Не удалось разобрать JSON-ответ модели: {last_err}", status_code=502)


# 1. AI-нутрициолог в чате (с возможностью добавлять блюда прямо в дневник)
async def ai_chat(
    message: str,
    history: List[Dict[str, str]],
    profile: Dict[str, Any],
    diary: Dict[str, Any],
    preferred_provider: str = "auto",
) -> Tuple[Dict[str, Any], str]:
    context = build_user_context_summary(profile, diary)
    system_prompt = (
        "Ты — дружелюбный, доказательный AI-нутрициолог в приложении для подсчёта калорий. "
        "Отвечай на русском языке, кратко, конкретно и по делу (до 150 слов, без эмодзи). "
        "Всегда опирайся на контекст пользователя (цель, что уже съедено, остаток нормы КБЖУ). "
        "Если пользователь ЯВНО просит добавить/записать блюдо или продукт в дневник "
        "(например: 'добавь творог в дневник', 'запиши омлет на ужин'), заполни поле add_meal. "
        "Если пользователь просто задаёт вопрос — оставь add_meal: null.\n"
        "Верни ТОЛЬКО валидный JSON:\n"
        '{"reply": "текст ответа пользователю", "add_meal": null}\n'
        "Формат add_meal при добавлении:\n"
        '{"meal_type": "breakfast|lunch|dinner|snack", "items": ['
        '{"name": "Творог 5%", "weight_g": 150, "calories": 190, "protein_g": 26, "fat_g": 7.5, "carbs_g": 4.5}]}'
        f"\n\nКОНТЕКСТ ПОЛЬЗОВАТЕЛЯ:\n{context}"
    )
    try:
        raw, provider_used = await generate_with_provider(
            system_prompt=system_prompt,
            user_text=message,
            history=history,
            json_mode=True,
            temperature=0.35,
            preferred_provider=preferred_provider,
        )
    except AIProviderError as exc:
        raise AnalysisError(exc.message, status_code=exc.status_code)

    try:
        parsed = json.loads(strip_json_wrappers(raw))
        if isinstance(parsed, dict) and isinstance(parsed.get("reply"), str):
            return {
                "reply": parsed["reply"].strip(),
                "add_meal": parsed.get("add_meal"),
            }, provider_used
    except Exception:
        pass

    return {"reply": raw.strip(), "add_meal": None}, provider_used


# 2. Анализ дня и недели ("Разбор от AI")
async def ai_review_diet(
    period: str,
    profile: Dict[str, Any],
    diary: Dict[str, Any],
    history_7d: Dict[str, Any],
    preferred_provider: str = "auto",
) -> Dict[str, Any]:
    context = build_user_context_summary(profile, diary)
    if period == "week":
        days_lines = [
            f"- {d['date']}: {d['calories']} ккал (Б {d['protein_g']} / Ж {d['fat_g']} / У {d['carbs_g']} г)"
            for d in history_7d.get("series", [])
        ]
        period_block = (
            f"ПЕРИОД: НЕДЕЛЯ (активных дней: {history_7d.get('active_days')}/7).\n"
            f"Среднее за активный день: {history_7d.get('averages', {}).get('calories', 0)} ккал "
            f"(Б {history_7d.get('averages', {}).get('protein_g', 0)} / "
            f"Ж {history_7d.get('averages', {}).get('fat_g', 0)} / "
            f"У {history_7d.get('averages', {}).get('carbs_g', 0)} г).\n"
            "По дням:\n" + "\n".join(days_lines)
        )
    else:
        period_block = f"ПЕРИОД: ОДИН ДЕНЬ ({diary.get('date')})."

    system_prompt = (
        "Ты — AI-нутрициолог. Сделай разбор рациона пользователя, найди перекосы "
        "(мало белка, много сахара/жиров, мало клетчатки, перебор или недобор калорий) "
        "и дай ровно 3 конкретных практичных совета на русском языке.\n"
        "Верни ТОЛЬКО валидный JSON:\n"
        '{"score": 7, "summary": "краткая оценка", "imbalances": ["перекос 1", "перекос 2"], '
        '"tips": ["совет 1", "совет 2", "совет 3"]}'
    )
    data, provider_used = await _ai_json(
        system_prompt=system_prompt,
        user_text=f"{context}\n\n{period_block}",
        temperature=0.2,
        preferred_provider=preferred_provider,
    )
    data["provider_used"] = provider_used
    return data


# 3. Фото холодильника или продуктов -> 3 рецепта
async def ai_fridge_recipes(
    image_bytes: bytes,
    comment: str,
    profile: Dict[str, Any],
    diary: Dict[str, Any],
    preferred_provider: str = "auto",
) -> Dict[str, Any]:
    jpeg_bytes, _, _ = compress_image_to_jpeg(image_bytes)
    context = build_user_context_summary(profile, diary)

    system_prompt = (
        "Ты — AI-нутрициолог и шеф-повар. По фото холодильника или набора продуктов определи "
        "видимые продукты и предложи ровно 3 простых рецепта с расчётом КБЖУ под остаток нормы. "
        "Отвечай на русском.\n"
        "Верни ТОЛЬКО валидный JSON:\n"
        '{"detected_ingredients": ["продукт 1"], "recipes": ['
        '{"title": "Название", "description": "Почему подходит", "weight_g": 300, '
        '"calories": 420, "protein_g": 32, "fat_g": 12, "carbs_g": 44, '
        '"ingredients": ["ингредиент 1"], "steps": ["шаг 1", "шаг 2"]}]}'
    )
    user_text = f"Контекст:\n{context}"
    if comment.strip():
        user_text += f"\nПожелание пользователя: {comment.strip()}"

    data, provider_used = await _ai_json(
        system_prompt=system_prompt,
        user_text=user_text,
        image_jpeg=jpeg_bytes,
        temperature=0.3,
        preferred_provider=preferred_provider,
    )
    data["provider_used"] = provider_used
    return data


# 4. Фото меню ресторана -> 3 лучших блюда
async def ai_restaurant_menu(
    image_bytes: bytes,
    comment: str,
    profile: Dict[str, Any],
    diary: Dict[str, Any],
    preferred_provider: str = "auto",
) -> Dict[str, Any]:
    jpeg_bytes, _, _ = compress_image_to_jpeg(image_bytes)
    context = build_user_context_summary(profile, diary)

    system_prompt = (
        "Ты — AI-нутрициолог. Прочитай фото меню ресторана и выбери 3 лучших блюда "
        "под цель пользователя и его остаток нормы. Объясни, почему каждое блюдо удачное. "
        "Отвечай на русском.\n"
        "Верни ТОЛЬКО валидный JSON:\n"
        '{"recommendations": ['
        '{"dish_name": "Название из меню", "fit_score": 9, "reason": "Почему подходит", '
        '"weight_g": 300, "calories": 450, "protein_g": 35, "fat_g": 15, "carbs_g": 40}]}'
    )
    user_text = f"Контекст:\n{context}"
    if comment.strip():
        user_text += f"\nПожелание пользователя: {comment.strip()}"

    data, provider_used = await _ai_json(
        system_prompt=system_prompt,
        user_text=user_text,
        image_jpeg=jpeg_bytes,
        temperature=0.2,
        preferred_provider=preferred_provider,
    )
    data["provider_used"] = provider_used
    return data


# 5. Голосовой и текстовый ввод
async def ai_parse_text_food(text: str, preferred_provider: str = "auto") -> Dict[str, Any]:
    system_prompt = (
        "Ты — AI-нутрициолог. Пользователь текстом или голосом описал, что съел "
        "(например: 'съел две ложки риса и котлету'). Преобразуй описание в список блюд "
        "с реалистичным весом в граммах и КБЖУ. Проверь, что calories ≈ Б*4 + Ж*9 + У*4. "
        "Отвечай на русском.\n"
        "Верни ТОЛЬКО валидный JSON:\n"
        '{"items": [{"name": "Рис отварной", "weight_g": 60, "calories": 78, '
        '"protein_g": 1.6, "fat_g": 0.2, "carbs_g": 17, "ingredients": ["рис"], "notes": "2 ст. ложки"}], '
        '"totals": {"calories": 78, "protein_g": 1.6, "fat_g": 0.2, "carbs_g": 17}}'
    )
    data, provider_used = await _ai_json(
        system_prompt=system_prompt,
        user_text=f"Что съел пользователь: {text.strip()}",
        temperature=0.0,
        preferred_provider=preferred_provider,
    )
    data["provider_used"] = provider_used
    return data


# 6a. Штрихкод Open Food Facts
async def lookup_barcode_off(code: str) -> Dict[str, Any]:
    clean_code = "".join(ch for ch in code if ch.isdigit())
    if len(clean_code) < 6:
        raise AnalysisError("Введите корректный штрихкод (минимум 6 цифр).", status_code=400)

    url = f"https://world.openfoodfacts.org/api/v2/product/{clean_code}.json"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, headers={"User-Agent": "TarelkaCalorieCounter/1.0"})
    except httpx.TimeoutException:
        raise AnalysisError("Open Food Facts не ответил вовремя.", status_code=504)
    except httpx.RequestError:
        raise AnalysisError("Не удалось подключиться к Open Food Facts.", status_code=502)

    if not resp.is_success:
        return {"found": False, "barcode": clean_code}

    data = resp.json()
    if data.get("status") != 1 or not data.get("product"):
        return {"found": False, "barcode": clean_code}

    prod = data["product"]
    nutr = prod.get("nutriments") or {}
    name = (
        prod.get("product_name_ru")
        or prod.get("product_name")
        or prod.get("generic_name_ru")
        or prod.get("generic_name")
        or f"Продукт {clean_code}"
    ).strip()
    brand = str(prod.get("brands") or "").strip()
    full_name = f"{name} ({brand})" if brand and brand.lower() not in name.lower() else name

    kcal_100 = float(nutr.get("energy-kcal_100g") or nutr.get("energy-kcal") or 0)
    if kcal_100 == 0 and nutr.get("energy-kj_100g"):
        kcal_100 = round(float(nutr["energy-kj_100g"]) / 4.184, 1)

    return {
        "found": True,
        "barcode": clean_code,
        "name": full_name,
        "weight_g": 100,
        "calories": round(kcal_100, 1),
        "protein_g": round(float(nutr.get("proteins_100g") or 0), 1),
        "fat_g": round(float(nutr.get("fat_100g") or 0), 1),
        "carbs_g": round(float(nutr.get("carbohydrates_100g") or 0), 1),
        "ingredients_text": str(prod.get("ingredients_text_ru") or prod.get("ingredients_text") or "").strip()[:300],
    }


# 6b. Чтение этикетки через выбранный AI
async def ai_read_nutrition_label(image_bytes: bytes, preferred_provider: str = "auto") -> Dict[str, Any]:
    jpeg_bytes, _, _ = compress_image_to_jpeg(image_bytes)
    system_prompt = (
        "Ты — AI-нутрициолог. Прочитай фотографию этикетки / упаковки продукта "
        "(таблицу пищевой ценности и состав). Извлеки название, состав и КБЖУ на 100 г. "
        "Отвечай на русском.\n"
        "Верни ТОЛЬКО валидный JSON:\n"
        '{"name": "Название продукта", "weight_g": 100, "calories": 250, '
        '"protein_g": 12, "fat_g": 8, "carbs_g": 32, '
        '"ingredients": ["ингредиент 1"], "notes": "считано с этикетки на 100 г"}'
    )
    data, provider_used = await _ai_json(
        system_prompt=system_prompt,
        user_text="Прочитай состав и КБЖУ с этой этикетки.",
        image_jpeg=jpeg_bytes,
        temperature=0.0,
        preferred_provider=preferred_provider,
    )
    data["provider_used"] = provider_used
    return data


# 7a. План питания
async def ai_generate_meal_plan(
    period: str,
    preferences: str,
    restrictions: str,
    profile: Dict[str, Any],
    preferred_provider: str = "auto",
) -> Dict[str, Any]:
    days_count = 7 if period == "week" else 1
    goal_ru = GOAL_LABELS_RU.get(profile.get("goal", "maintain"), "Поддержание веса")

    system_prompt = (
        "Ты — AI-нутрициолог. Составь реалистичный план питания из доступных продуктов "
        f"на {days_count} дн. под дневную норму калорий и БЖУ, с учётом предпочтений и ограничений. "
        "Также составь объединённый список покупок. Отвечай на русском.\n"
        "Верни ТОЛЬКО валидный JSON:\n"
        '{"days": [{"day_label": "День 1", "total_calories": 2000, "meals": ['
        '{"meal_type": "breakfast", "name": "...", "weight_g": 300, "calories": 420, "protein_g": 24, "fat_g": 10, "carbs_g": 56}, '
        '{"meal_type": "lunch", "name": "...", "weight_g": 350, "calories": 650, "protein_g": 45, "fat_g": 18, "carbs_g": 70}, '
        '{"meal_type": "dinner", "name": "...", "weight_g": 300, "calories": 550, "protein_g": 40, "fat_g": 16, "carbs_g": 55}, '
        '{"meal_type": "snack", "name": "...", "weight_g": 150, "calories": 250, "protein_g": 15, "fat_g": 8, "carbs_g": 28}'
        ']}], "shopping_list": ["Куриное филе — 600 г"]}'
    )
    user_text = (
        f"Цель: {goal_ru}.\n"
        f"Дневная норма: {profile.get('daily_goal')} ккал "
        f"(Б {profile.get('protein_goal')} г, Ж {profile.get('fat_goal')} г, У {profile.get('carbs_goal')} г).\n"
        f"Предпочтения: {preferences.strip() or 'нет'}.\n"
        f"Ограничения: {restrictions.strip() or 'нет'}."
    )
    data, provider_used = await _ai_json(
        system_prompt=system_prompt,
        user_text=user_text,
        temperature=0.4,
        preferred_provider=preferred_provider,
    )
    data["provider_used"] = provider_used
    return data


# 7b. Заменить одно блюдо в плане
async def ai_replace_meal_plan_dish(
    meal_type: str,
    current_dish: str,
    target_calories: float,
    preferences: str,
    restrictions: str,
    profile: Dict[str, Any],
    preferred_provider: str = "auto",
) -> Dict[str, Any]:
    goal_ru = GOAL_LABELS_RU.get(profile.get("goal", "maintain"), "Поддержание веса")
    system_prompt = (
        "Ты — AI-нутрициолог. Предложи ОДНО другое блюдо для замены в плане питания, "
        "близкое по калорийности, с учётом цели, предпочтений и ограничений. Отвечай на русском.\n"
        "Верни ТОЛЬКО валидный JSON:\n"
        '{"meal_type": "lunch", "name": "Новое блюдо", "weight_g": 320, '
        '"calories": 500, "protein_g": 35, "fat_g": 15, "carbs_g": 52}'
    )
    user_text = (
        f"Приём пищи: {meal_type}. Текущее блюдо: {current_dish}.\n"
        f"Целевая калорийность: около {round(target_calories)} ккал. Цель: {goal_ru}.\n"
        f"Предпочтения: {preferences.strip() or 'нет'}. Ограничения: {restrictions.strip() or 'нет'}."
    )
    data, provider_used = await _ai_json(
        system_prompt=system_prompt,
        user_text=user_text,
        temperature=0.5,
        preferred_provider=preferred_provider,
    )
    data["provider_used"] = provider_used
    return data
