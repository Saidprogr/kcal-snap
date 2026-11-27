from contextlib import asynccontextmanager
from datetime import date as dt_date
from typing import Any, Dict, Optional, Tuple

from urllib.parse import urlencode
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.ai_features import (
    GOAL_LABELS_RU,
    ai_chat,
    ai_fridge_recipes,
    ai_generate_meal_plan,
    ai_parse_text_food,
    ai_read_nutrition_label,
    ai_replace_meal_plan_dish,
    ai_restaurant_menu,
    ai_review_diet,
    lookup_barcode_off,
)
from app.ai_providers import list_providers_status
from app.auth_billing import (
    activate_pro_plan,
    auth_with_email,
    auth_with_google_code,
    auth_with_google_id_token,
    create_checkout,
    downgrade_user_to_free,
    get_public_auth_billing_config,
    get_user_by_id,
    get_user_by_token,
    init_auth_billing_db,
    list_user_payments,
    logout_token,
    verify_stripe_signature,
)
from app.config import APP_PUBLIC_URL, FREE_AI_DAILY_LIMIT, GOOGLE_CLIENT_ID, PRO_AI_DAILY_LIMIT, STATIC_DIR, load_system_prompt
from app.database import (
    add_favorite,
    add_meal,
    add_water,
    clear_chat_messages,
    consume_ai_quota,
    delete_favorite,
    delete_meal,
    delete_weight,
    get_ai_provider,
    get_ai_usage,
    get_daily_goal,
    get_diary_by_date,
    get_history_stats,
    get_profile,
    get_streak_and_achievements,
    get_water_by_date,
    get_weight_history,
    init_db,
    list_chat_messages,
    list_favorites,
    list_frequent_dishes,
    log_weight,
    save_chat_message,
    save_profile,
    set_ai_provider,
    set_daily_goal,
    update_meal,
)
from app.gemini_service import AnalysisError, analyze_food_image
from app.models import (
    AIChatRequest,
    AIMealPlanReplaceRequest,
    AIMealPlanRequest,
    AIProviderUpdate,
    AIReviewRequest,
    AITextFoodRequest,
    CheckoutRequest,
    DailyGoalUpdate,
    EmailAuthRequest,
    FavoriteCreateRequest,
    GoogleAuthRequest,
    ProfileUpdate,
    SaveMealRequest,
    UpdateMealRequest,
    WaterAddRequest,
    WeightLogRequest,
)

SYSTEM_PROMPT: str = ""


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global SYSTEM_PROMPT
    SYSTEM_PROMPT = load_system_prompt()
    init_db()
    init_auth_billing_db()
    yield


app = FastAPI(title="Счётчик калорий — AI", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost",
        "https://localhost",
        "capacitor://localhost",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "*",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _extract_bearer(request: Request) -> Optional[str]:
    auth = (request.headers.get("Authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def _resolve_actor(request: Request) -> Tuple[str, Dict[str, Any]]:
    """Return (user_id, actor_info) from Bearer session or anonymous X-User-Id."""
    token = _extract_bearer(request)
    user = get_user_by_token(token)
    if user:
        return user["id"], user

    raw_uid = (request.headers.get("X-User-Id") or "").strip()[:64]
    guest_id = f"guest_{raw_uid}" if raw_uid else "default"
    # Check if guest upgraded via demo checkout
    existing = get_user_by_id(guest_id)
    if existing:
        existing["is_guest"] = True
        return guest_id, existing

    return guest_id, {
        "id": guest_id,
        "email": "",
        "name": "Гость",
        "picture": "",
        "plan": "free",
        "plan_expires_at": None,
        "ai_daily_limit": FREE_AI_DAILY_LIMIT,
        "is_guest": True,
    }


def _enforce_ai_quota(request: Request) -> Dict[str, Any]:
    user_id, actor = _resolve_actor(request)
    limit = PRO_AI_DAILY_LIMIT if actor.get("plan") == "pro" else FREE_AI_DAILY_LIMIT
    quota = consume_ai_quota(user_id, limit)
    if not quota["allowed"]:
        raise HTTPException(
            status_code=429,
            detail=(
                f"Достигнут дневной лимит AI-запросов ({quota['used']}/{quota['limit']}). "
                "Перейдите на Pro в разделе «Профиль», чтобы увеличить лимит до 200 запросов в день."
            ),
        )
    return quota


@app.get("/api/health")
async def health():
    return {"status": "ok", "prompt_loaded": bool(SYSTEM_PROMPT)}


# --- Auth & Billing ---
@app.get("/api/auth/config")
async def auth_config():
    return get_public_auth_billing_config()


@app.get("/api/auth/me")
async def auth_me(request: Request):
    user_id, actor = _resolve_actor(request)
    usage = get_ai_usage(user_id, actor["ai_daily_limit"])
    return {
        "user": actor,
        "ai_usage": usage,
        "payments": list_user_payments(user_id),
    }


@app.post("/api/auth/google")
async def auth_google(request: Request, payload: GoogleAuthRequest):
    guest_id, _ = _resolve_actor(request)
    try:
        res = await auth_with_google_id_token(
            payload.credential,
            guest_user_id=guest_id if guest_id.startswith("guest_") else "",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return res


@app.get("/api/auth/google/start")
async def auth_google_start(
    request: Request,
    platform: str = Query(default="android"),
    guest_id: str = Query(default=""),
):
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=400, detail="GOOGLE_CLIENT_ID не настроен на сервере.")
    base = APP_PUBLIC_URL or str(request.base_url).rstrip("/")
    redirect_uri = f"{base}/api/auth/google/callback"
    state_str = f"{platform}|{guest_id[:64]}"
    params = urlencode(
        {
            "client_id": GOOGLE_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "online",
            "prompt": "select_account",
            "state": state_str,
        }
    )
    return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@app.get("/api/auth/google/callback")
async def auth_google_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: str = Query(default="web|"),
):
    if not code:
        raise HTTPException(status_code=400, detail="Код авторизации Google не получен.")
    parts = state.split("|", 1)
    platform = parts[0] if parts else "web"
    guest_id = parts[1] if len(parts) > 1 else ""
    base = APP_PUBLIC_URL or str(request.base_url).rstrip("/")
    redirect_uri = f"{base}/api/auth/google/callback"
    try:
        res = await auth_with_google_code(code=code, redirect_uri=redirect_uri, guest_user_id=guest_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    token = res["token"]
    if platform == "android":
        return RedirectResponse(f"kcalsnap://auth?token={token}")
    return RedirectResponse(f"{base}/?auth_token={token}")


@app.post("/api/auth/email")
async def auth_email(request: Request, payload: EmailAuthRequest):
    guest_id, _ = _resolve_actor(request)
    try:
        res = auth_with_email(
            email=payload.email,
            password=payload.password,
            name=payload.name,
            guest_user_id=guest_id if guest_id.startswith("guest_") else "",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return res


@app.post("/api/auth/logout")
async def auth_logout(request: Request):
    token = _extract_bearer(request)
    if token:
        logout_token(token)
    return {"logged_out": True}


@app.post("/api/billing/checkout")
async def billing_checkout(request: Request, payload: CheckoutRequest):
    user_id, _ = _resolve_actor(request)
    try:
        return await create_checkout(user_id, payload.plan_code, payload.provider)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/billing/webhook/yookassa")
async def webhook_yookassa(request: Request):
    body = await request.json()
    if body.get("event") == "payment.succeeded":
        obj = body.get("object") or {}
        meta = obj.get("metadata") or {}
        if meta.get("user_id") and meta.get("plan_code"):
            activate_pro_plan(
                user_id=meta["user_id"],
                plan_code=meta["plan_code"],
                provider="yookassa",
                external_id=str(obj.get("id") or ""),
            )
    return {"received": True}


@app.post("/api/billing/webhook/stripe")
async def webhook_stripe(request: Request):
    raw_body = await request.body()
    sig = request.headers.get("Stripe-Signature", "")
    if not verify_stripe_signature(raw_body, sig):
        raise HTTPException(status_code=400, detail="Invalid Stripe signature.")

    import json as _json
    body = _json.loads(raw_body.decode("utf-8"))
    event_type = body.get("type")
    obj = (body.get("data") or {}).get("object") or {}
    meta = obj.get("metadata") or {}

    if event_type == "checkout.session.completed":
        uid = meta.get("user_id") or obj.get("client_reference_id")
        plan_code = meta.get("plan_code") or "pro_monthly"
        if uid:
            activate_pro_plan(
                user_id=uid,
                plan_code=plan_code,
                provider="stripe",
                external_id=str(obj.get("id") or ""),
            )
    elif event_type == "customer.subscription.deleted":
        uid = meta.get("user_id")
        if uid:
            downgrade_user_to_free(uid)
    return {"received": True}


@app.post("/api/billing/webhook/cryptobot")
async def webhook_cryptobot(request: Request):
    body = await request.json()
    if body.get("update_type") == "invoice_paid":
        payload_obj = body.get("payload") or {}
        raw_meta = str(payload_obj.get("payload") or "")
        if "|" in raw_meta:
            uid, plan_code = raw_meta.split("|", 1)
            activate_pro_plan(
                user_id=uid,
                plan_code=plan_code,
                provider="cryptobot",
                external_id=str(payload_obj.get("invoice_id") or ""),
            )
    return {"received": True}


@app.post("/api/billing/webhook/nowpayments")
async def webhook_nowpayments(request: Request):
    body = await request.json()
    if body.get("payment_status") in ("finished", "confirmed"):
        order_id = str(body.get("order_id") or "")
        parts = order_id.split("|")
        if len(parts) >= 2:
            activate_pro_plan(
                user_id=parts[0],
                plan_code=parts[1],
                provider="nowpayments",
                external_id=str(body.get("payment_id") or ""),
            )
    return {"received": True}


@app.get("/api/ai/usage")
async def read_ai_usage(request: Request):
    user_id, actor = _resolve_actor(request)
    return get_ai_usage(user_id, actor["ai_daily_limit"])


@app.get("/api/ai/providers")
async def read_ai_providers(request: Request):
    user_id, _ = _resolve_actor(request)
    return {
        "selected": get_ai_provider(user_id),
        "providers": list_providers_status(),
    }


@app.put("/api/ai/provider")
async def update_ai_provider(request: Request, payload: AIProviderUpdate):
    user_id, _ = _resolve_actor(request)
    updated = set_ai_provider(payload.provider, user_id)
    return {"selected": updated, "providers": list_providers_status()}


# --- Photo Analysis ---
@app.post("/api/analyze")
async def analyze(
    request: Request,
    image: Optional[UploadFile] = File(default=None),
    comment: str = Form(default=""),
):
    if image is None or not image.filename:
        return JSONResponse(status_code=400, content={"detail": "Пожалуйста, выберите или сделайте фото еды."})
    image_bytes = await image.read()
    if not image_bytes:
        return JSONResponse(status_code=400, content={"detail": "Загруженный файл пуст."})

    user_id, _ = _resolve_actor(request)
    quota = _enforce_ai_quota(request)
    provider = get_ai_provider(user_id)
    profile = get_profile(user_id)
    today_diary = get_diary_by_date(dt_date.today().isoformat(), user_id)
    rem_kcal = round(profile["daily_goal"] - today_diary["totals"]["calories"], 1)
    goal_ru = GOAL_LABELS_RU.get(profile["goal"], "Поддержание веса")
    goal_context = f"Цель: {goal_ru}, дневная норма: {profile['daily_goal']} ккал, остаток на сегодня: {rem_kcal} ккал"

    try:
        result, provider_used = await analyze_food_image(
            image_bytes=image_bytes,
            comment=comment,
            system_prompt=SYSTEM_PROMPT,
            goal_context=goal_context,
            preferred_provider=provider,
        )
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    payload = result.model_dump()
    payload["ai_usage"] = quota
    payload["provider_used"] = provider_used
    return payload


# --- AI Features ---
@app.get("/api/ai/chat/history")
async def endpoint_chat_history(request: Request):
    user_id, _ = _resolve_actor(request)
    return {"messages": list_chat_messages(user_id)}


@app.delete("/api/ai/chat/history")
async def endpoint_chat_clear(request: Request):
    user_id, _ = _resolve_actor(request)
    clear_chat_messages(user_id)
    return {"cleared": True}


@app.post("/api/ai/chat")
async def endpoint_ai_chat(request: Request, payload: AIChatRequest):
    user_id, _ = _resolve_actor(request)
    quota = _enforce_ai_quota(request)
    provider = get_ai_provider(user_id)
    target_date = _normalize_date(payload.date)
    profile = get_profile(user_id)
    diary = get_diary_by_date(target_date, user_id)

    db_history = list_chat_messages(user_id, limit=10)
    history_turns = [{"role": m["role"], "text": m["text"]} for m in db_history]
    if not history_turns and payload.history:
        history_turns = [m.model_dump() for m in payload.history]

    try:
        chat_res, provider_used = await ai_chat(
            message=payload.message,
            history=history_turns,
            profile=profile,
            diary=diary,
            preferred_provider=provider,
        )
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    added_meal = None
    add_spec = chat_res.get("add_meal")
    if isinstance(add_spec, dict) and isinstance(add_spec.get("items"), list) and add_spec["items"]:
        meal_type = add_spec.get("meal_type")
        if meal_type not in ("breakfast", "lunch", "dinner", "snack"):
            meal_type = "snack"
        cleaned_items = []
        for it in add_spec["items"]:
            if not isinstance(it, dict) or not it.get("name"):
                continue
            cal = max(0.0, float(it.get("calories", 0) or 0))
            cleaned_items.append(
                {
                    "name": str(it["name"]).strip(),
                    "weight_g": max(0.0, float(it.get("weight_g", 100) or 100)),
                    "calories": cal,
                    "calories_min": cal,
                    "calories_max": cal,
                    "protein_g": max(0.0, float(it.get("protein_g", 0) or 0)),
                    "fat_g": max(0.0, float(it.get("fat_g", 0) or 0)),
                    "carbs_g": max(0.0, float(it.get("carbs_g", 0) or 0)),
                    "ingredients": [],
                    "notes": "Добавлено через AI-чат",
                    "confidence": 0.9,
                }
            )
        if cleaned_items:
            added_meal = add_meal(
                meal_date=target_date,
                meal_type=meal_type,
                comment="Добавлено через AI-чат",
                items=cleaned_items,
                warnings=[],
                user_id=user_id,
            )

    save_chat_message(user_id, "user", payload.message.strip())
    save_chat_message(user_id, "assistant", chat_res["reply"], provider=provider_used)

    return {
        "reply": chat_res["reply"],
        "provider_used": provider_used,
        "added_meal": added_meal,
        "ai_usage": quota,
    }


@app.post("/api/ai/review")
async def endpoint_ai_review(request: Request, payload: AIReviewRequest):
    user_id, _ = _resolve_actor(request)
    quota = _enforce_ai_quota(request)
    provider = get_ai_provider(user_id)
    target_date = _normalize_date(payload.date)
    profile = get_profile(user_id)
    diary = get_diary_by_date(target_date, user_id)
    history_7d = get_history_stats(7, user_id)
    try:
        result = await ai_review_diet(payload.period, profile, diary, history_7d, preferred_provider=provider)
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    return {**result, "ai_usage": quota}


@app.post("/api/ai/fridge")
async def endpoint_ai_fridge(
    request: Request,
    image: Optional[UploadFile] = File(default=None),
    comment: str = Form(default=""),
    date: Optional[str] = Form(default=None),
):
    if image is None or not image.filename:
        return JSONResponse(status_code=400, content={"detail": "Загрузите фото холодильника или продуктов."})
    image_bytes = await image.read()
    if not image_bytes:
        return JSONResponse(status_code=400, content={"detail": "Файл изображения пуст."})

    user_id, _ = _resolve_actor(request)
    quota = _enforce_ai_quota(request)
    provider = get_ai_provider(user_id)
    profile = get_profile(user_id)
    diary = get_diary_by_date(_normalize_date(date), user_id)
    try:
        result = await ai_fridge_recipes(image_bytes, comment, profile, diary, preferred_provider=provider)
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    return {**result, "ai_usage": quota}


@app.post("/api/ai/menu")
async def endpoint_ai_menu(
    request: Request,
    image: Optional[UploadFile] = File(default=None),
    comment: str = Form(default=""),
    date: Optional[str] = Form(default=None),
):
    if image is None or not image.filename:
        return JSONResponse(status_code=400, content={"detail": "Загрузите фото меню ресторана."})
    image_bytes = await image.read()
    if not image_bytes:
        return JSONResponse(status_code=400, content={"detail": "Файл изображения пуст."})

    user_id, _ = _resolve_actor(request)
    quota = _enforce_ai_quota(request)
    provider = get_ai_provider(user_id)
    profile = get_profile(user_id)
    diary = get_diary_by_date(_normalize_date(date), user_id)
    try:
        result = await ai_restaurant_menu(image_bytes, comment, profile, diary, preferred_provider=provider)
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    return {**result, "ai_usage": quota}


@app.post("/api/ai/parse-text")
async def endpoint_ai_parse_text(request: Request, payload: AITextFoodRequest):
    user_id, _ = _resolve_actor(request)
    quota = _enforce_ai_quota(request)
    provider = get_ai_provider(user_id)
    try:
        result = await ai_parse_text_food(payload.text, preferred_provider=provider)
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    return {**result, "ai_usage": quota}


@app.get("/api/barcode/{code}")
async def endpoint_barcode(code: str):
    try:
        return await lookup_barcode_off(code)
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.post("/api/ai/label")
async def endpoint_ai_label(
    request: Request,
    image: Optional[UploadFile] = File(default=None),
):
    if image is None or not image.filename:
        return JSONResponse(status_code=400, content={"detail": "Загрузите фото этикетки продукта."})
    image_bytes = await image.read()
    if not image_bytes:
        return JSONResponse(status_code=400, content={"detail": "Файл изображения пуст."})

    user_id, _ = _resolve_actor(request)
    quota = _enforce_ai_quota(request)
    provider = get_ai_provider(user_id)
    try:
        result = await ai_read_nutrition_label(image_bytes, preferred_provider=provider)
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    return {**result, "ai_usage": quota}


@app.post("/api/ai/meal-plan")
async def endpoint_ai_meal_plan(request: Request, payload: AIMealPlanRequest):
    user_id, _ = _resolve_actor(request)
    quota = _enforce_ai_quota(request)
    provider = get_ai_provider(user_id)
    profile = get_profile(user_id)
    try:
        result = await ai_generate_meal_plan(
            payload.period, payload.preferences, payload.restrictions, profile, preferred_provider=provider
        )
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    return {**result, "ai_usage": quota}


@app.post("/api/ai/meal-plan/replace")
async def endpoint_ai_meal_plan_replace(request: Request, payload: AIMealPlanReplaceRequest):
    user_id, _ = _resolve_actor(request)
    quota = _enforce_ai_quota(request)
    provider = get_ai_provider(user_id)
    profile = get_profile(user_id)
    try:
        result = await ai_replace_meal_plan_dish(
            payload.meal_type,
            payload.current_dish,
            payload.target_calories,
            payload.preferences,
            payload.restrictions,
            profile,
            preferred_provider=provider,
        )
    except AnalysisError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    return {**result, "ai_usage": quota}


# --- Diary & Meal editing (user-scoped) ---
@app.get("/api/diary")
async def get_diary(
    request: Request,
    date: Optional[str] = Query(default=None, description="Дата в формате YYYY-MM-DD"),
):
    user_id, _ = _resolve_actor(request)
    return get_diary_by_date(_normalize_date(date), user_id)


@app.post("/api/diary")
async def save_meal(request: Request, payload: SaveMealRequest):
    if not payload.items:
        raise HTTPException(status_code=400, detail="Нельзя сохранить пустой приём пищи.")
    user_id, _ = _resolve_actor(request)
    return add_meal(
        meal_date=_normalize_date(payload.date),
        meal_type=payload.meal_type,
        comment=payload.comment.strip(),
        items=[item.model_dump() for item in payload.items],
        warnings=payload.warnings,
        totals=payload.totals.model_dump() if payload.totals else None,
        user_id=user_id,
    )


@app.put("/api/diary/{meal_id}")
async def edit_meal(request: Request, meal_id: int, payload: UpdateMealRequest):
    user_id, _ = _resolve_actor(request)
    updated = update_meal(
        meal_id=meal_id,
        items=[item.model_dump() for item in payload.items],
        meal_type=payload.meal_type,
        comment=payload.comment.strip() if payload.comment is not None else None,
        user_id=user_id,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Запись в дневнике не найдена.")
    return updated


@app.delete("/api/diary/{meal_id}")
async def remove_meal(request: Request, meal_id: int):
    user_id, _ = _resolve_actor(request)
    if not delete_meal(meal_id, user_id):
        raise HTTPException(status_code=404, detail="Запись в дневнике не найдена.")
    return {"deleted": True, "id": meal_id}


# --- Settings & Profile ---
@app.get("/api/settings")
async def get_settings(request: Request):
    user_id, _ = _resolve_actor(request)
    return {"daily_goal": get_daily_goal(user_id)}


@app.put("/api/settings")
async def update_settings(request: Request, payload: DailyGoalUpdate):
    user_id, _ = _resolve_actor(request)
    return {"daily_goal": set_daily_goal(payload.daily_goal, user_id)}


@app.get("/api/profile")
async def read_profile(request: Request):
    user_id, _ = _resolve_actor(request)
    return get_profile(user_id)


@app.put("/api/profile")
async def update_profile(request: Request, payload: ProfileUpdate):
    user_id, _ = _resolve_actor(request)
    return save_profile(payload.model_dump(), user_id)


# --- Water ---
@app.get("/api/water")
async def read_water(request: Request, date: Optional[str] = Query(default=None)):
    user_id, _ = _resolve_actor(request)
    return get_water_by_date(_normalize_date(date), user_id)


@app.post("/api/water")
async def update_water(request: Request, payload: WaterAddRequest):
    user_id, _ = _resolve_actor(request)
    return add_water(_normalize_date(payload.date), payload.amount_ml, user_id)


# --- Weight ---
@app.get("/api/weight")
async def read_weight(request: Request, days: int = Query(default=90, ge=7, le=365)):
    user_id, _ = _resolve_actor(request)
    return get_weight_history(days, user_id)


@app.post("/api/weight")
async def save_weight(request: Request, payload: WeightLogRequest):
    user_id, _ = _resolve_actor(request)
    return log_weight(_normalize_date(payload.date), payload.weight_kg, user_id)


@app.delete("/api/weight/{log_date}")
async def remove_weight(request: Request, log_date: str):
    user_id, _ = _resolve_actor(request)
    normalized = _normalize_date(log_date)
    if not delete_weight(normalized, user_id):
        raise HTTPException(status_code=404, detail="Запись веса не найдена.")
    return {"deleted": True, "date": normalized}


# --- Favorites & Frequent ---
@app.get("/api/favorites")
async def read_favorites(request: Request):
    user_id, _ = _resolve_actor(request)
    return {"favorites": list_favorites(user_id), "frequent": list_frequent_dishes(user_id=user_id)}


@app.post("/api/favorites")
async def create_favorite(request: Request, payload: FavoriteCreateRequest):
    user_id, _ = _resolve_actor(request)
    return add_favorite(payload.model_dump(), user_id)


@app.delete("/api/favorites/{fav_id}")
async def remove_favorite(request: Request, fav_id: int):
    user_id, _ = _resolve_actor(request)
    if not delete_favorite(fav_id, user_id):
        raise HTTPException(status_code=404, detail="Избранное блюдо не найдено.")
    return {"deleted": True, "id": fav_id}


# --- History & Gamification ---
@app.get("/api/history")
async def read_history(request: Request, days: int = Query(default=7, ge=1, le=90)):
    user_id, _ = _resolve_actor(request)
    return get_history_stats(days, user_id)


@app.get("/api/gamification")
async def read_gamification(request: Request):
    user_id, _ = _resolve_actor(request)
    return get_streak_and_achievements(user_id)


def _normalize_date(date_str: Optional[str]) -> str:
    if not date_str:
        return dt_date.today().isoformat()
    try:
        parsed = dt_date.fromisoformat(date_str)
        return parsed.isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail="Неверный формат даты. Используйте YYYY-MM-DD.")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
