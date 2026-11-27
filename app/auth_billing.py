import base64
import hashlib
import hmac
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx

from app.config import (
    ADSENSE_CLIENT_ID,
    ADSENSE_SLOT_ID,
    APP_PUBLIC_URL,
    CRYPTOBOT_API_TOKEN,
    DATA_DIR,
    DB_PATH,
    FREE_AI_DAILY_LIMIT,
    GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET,
    NOWPAYMENTS_API_KEY,
    PRO_AI_DAILY_LIMIT,
    STRIPE_PRICE_MONTHLY,
    STRIPE_PRICE_YEARLY,
    STRIPE_SECRET_KEY,
    STRIPE_WEBHOOK_SECRET,
    YOOKASSA_SECRET_KEY,
    YOOKASSA_SHOP_ID,
)

PLANS = {
    "pro_monthly": {
        "code": "pro_monthly",
        "title": "Pro — 1 месяц",
        "price_rub": 90,
        "price_azn": 0.90,
        "price_usd": 0.55,
        "days": 30,
    },
    "pro_yearly": {
        "code": "pro_yearly",
        "title": "Pro — 1 год",
        "price_rub": 490,
        "price_azn": 5.00,
        "price_usd": 2.99,
        "days": 365,
    },
}


def _conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_auth_billing_db() -> None:
    with _conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                google_sub TEXT UNIQUE,
                email TEXT UNIQUE,
                password_hash TEXT,
                name TEXT NOT NULL DEFAULT 'Пользователь',
                picture TEXT NOT NULL DEFAULT '',
                plan TEXT NOT NULL DEFAULT 'free',
                plan_expires_at TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS payments (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                external_id TEXT,
                plan_code TEXT NOT NULL,
                amount REAL NOT NULL,
                currency TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def _hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt, _hex = stored.split("$", 1)
        return hmac.compare_digest(_hash_password(password, salt), stored)
    except Exception:
        return False


def _create_session(conn: sqlite3.Connection, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now()
    expires = now + timedelta(days=30)
    conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, expires.isoformat(timespec="seconds"), now.isoformat(timespec="seconds")),
    )
    return token


def _serialize_user(row: sqlite3.Row) -> Dict[str, Any]:
    plan = row["plan"] or "free"
    expires_at = row["plan_expires_at"]
    if plan == "pro" and expires_at:
        try:
            if datetime.fromisoformat(expires_at) < datetime.now():
                plan = "free"
        except ValueError:
            pass
    return {
        "id": row["id"],
        "email": row["email"] or "",
        "name": row["name"] or "Пользователь",
        "picture": row["picture"] or "",
        "plan": plan,
        "plan_expires_at": expires_at,
        "ai_daily_limit": PRO_AI_DAILY_LIMIT if plan == "pro" else FREE_AI_DAILY_LIMIT,
        "is_guest": False,
    }


def get_user_by_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    if not token:
        return None
    with _conn() as conn:
        row = conn.execute(
            """
            SELECT u.*, s.expires_at AS sess_exp
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
    if not row:
        return None
    try:
        if datetime.fromisoformat(row["sess_exp"]) < datetime.now():
            return None
    except ValueError:
        return None
    return _serialize_user(row)


def get_user_by_id(user_id: str) -> Optional[Dict[str, Any]]:
    with _conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return _serialize_user(row) if row else None


def logout_token(token: str) -> None:
    if not token:
        return
    with _conn() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()


def migrate_guest_data(guest_user_id: str, target_user_id: str) -> None:
    """Move anonymous device records to the newly signed-in user account."""
    if not guest_user_id or guest_user_id == target_user_id:
        return
    with _conn() as conn:
        conn.execute("UPDATE meals SET user_id = ? WHERE user_id = ?", (target_user_id, guest_user_id))
        conn.execute(
            "UPDATE OR IGNORE water_logs SET user_id = ? WHERE user_id = ?",
            (target_user_id, guest_user_id),
        )
        conn.execute(
            "UPDATE OR IGNORE weight_logs SET user_id = ? WHERE user_id = ?",
            (target_user_id, guest_user_id),
        )
        conn.execute(
            "UPDATE OR IGNORE favorites SET user_id = ? WHERE user_id = ?",
            (target_user_id, guest_user_id),
        )
        conn.execute(
            "UPDATE OR IGNORE profile SET user_id = ? WHERE user_id = ?",
            (target_user_id, guest_user_id),
        )
        conn.commit()


def auth_with_email(
    email: str,
    password: str,
    name: str = "",
    guest_user_id: str = "",
) -> Dict[str, Any]:
    clean_email = email.strip().lower()
    now = datetime.now().isoformat(timespec="seconds")
    with _conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
        if row:
            if not row["password_hash"] or not _verify_password(password, row["password_hash"]):
                raise ValueError("Неверный email или пароль.")
            user_id = row["id"]
        else:
            user_id = f"usr_{uuid.uuid4().hex[:12]}"
            display_name = name.strip() or clean_email.split("@")[0]
            conn.execute(
                """
                INSERT INTO users (id, email, password_hash, name, plan, created_at)
                VALUES (?, ?, ?, ?, 'free', ?)
                """,
                (user_id, clean_email, _hash_password(password), display_name, now),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

        token = _create_session(conn, user_id)
        conn.commit()

    if guest_user_id:
        migrate_guest_data(guest_user_id, user_id)
    return {"token": token, "user": _serialize_user(row)}


async def auth_with_google_id_token(credential: str, guest_user_id: str = "") -> Dict[str, Any]:
    if not GOOGLE_CLIENT_ID:
        raise ValueError("GOOGLE_CLIENT_ID не настроен на сервере (.env).")

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": credential},
            )
    except httpx.RequestError:
        raise ValueError("Не удалось проверить токен Google. Проверьте подключение.")

    if not resp.is_success:
        raise ValueError("Недействительный токен Google.")

    info = resp.json()
    if info.get("aud") != GOOGLE_CLIENT_ID:
        raise ValueError("Токен Google выдан для другого приложения.")

    sub = str(info.get("sub") or "").strip()
    email = str(info.get("email") or "").strip().lower()
    name = str(info.get("name") or email.split("@")[0] or "Пользователь").strip()
    picture = str(info.get("picture") or "").strip()
    if not sub or not email:
        raise ValueError("Google не вернул идентификатор или email.")

    now = datetime.now().isoformat(timespec="seconds")
    with _conn() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE google_sub = ? OR email = ?",
            (sub, email),
        ).fetchone()
        if row:
            user_id = row["id"]
            conn.execute(
                "UPDATE users SET google_sub = ?, name = ?, picture = ? WHERE id = ?",
                (sub, name, picture, user_id),
            )
        else:
            user_id = f"usr_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO users (id, google_sub, email, name, picture, plan, created_at)
                VALUES (?, ?, ?, ?, ?, 'free', ?)
                """,
                (user_id, sub, email, name, picture, now),
            )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        token = _create_session(conn, user_id)
        conn.commit()

    if guest_user_id:
        migrate_guest_data(guest_user_id, user_id)
    return {"token": token, "user": _serialize_user(row)}


async def auth_with_google_code(code: str, redirect_uri: str, guest_user_id: str = "") -> Dict[str, Any]:
    """Exchange Google OAuth authorization code (used by Android system-browser login)."""
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        raise ValueError("На сервере не заданы GOOGLE_CLIENT_ID и GOOGLE_CLIENT_SECRET.")

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": GOOGLE_CLIENT_ID,
                    "client_secret": GOOGLE_CLIENT_SECRET,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
    except httpx.RequestError:
        raise ValueError("Не удалось обменять код Google.")

    if not token_resp.is_success:
        raise ValueError(f"Ошибка обмена кода Google ({token_resp.status_code}).")

    id_token = token_resp.json().get("id_token")
    if not id_token:
        raise ValueError("Google не вернул id_token.")
    return await auth_with_google_id_token(id_token, guest_user_id=guest_user_id)


def activate_pro_plan(user_id: str, plan_code: str, provider: str, external_id: str = "") -> Dict[str, Any]:
    plan = PLANS.get(plan_code)
    if not plan:
        raise ValueError("Неизвестный тариф.")

    now = datetime.now()
    expires = now + timedelta(days=plan["days"])
    pay_id = f"pay_{uuid.uuid4().hex[:12]}"

    with _conn() as conn:
        # Ensure user row exists (even for guest demo upgrade)
        existing = conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO users (id, name, plan, plan_expires_at, created_at) VALUES (?, 'Гость', 'pro', ?, ?)",
                (user_id, expires.isoformat(timespec="seconds"), now.isoformat(timespec="seconds")),
            )
        else:
            conn.execute(
                "UPDATE users SET plan = 'pro', plan_expires_at = ? WHERE id = ?",
                (expires.isoformat(timespec="seconds"), user_id),
            )

        conn.execute(
            """
            INSERT INTO payments (id, user_id, provider, external_id, plan_code, amount, currency, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'succeeded', ?)
            """,
            (
                pay_id,
                user_id,
                provider,
                external_id or pay_id,
                plan_code,
                plan["price_rub"] if provider != "stripe" else plan["price_usd"],
                "RUB" if provider != "stripe" else "USD",
                now.isoformat(timespec="seconds"),
            ),
        )
        conn.commit()

    return {
        "payment_id": pay_id,
        "status": "succeeded",
        "plan": "pro",
        "plan_expires_at": expires.isoformat(timespec="seconds"),
        "ai_daily_limit": PRO_AI_DAILY_LIMIT,
    }


async def create_checkout(user_id: str, plan_code: str, provider: str) -> Dict[str, Any]:
    plan = PLANS.get(plan_code)
    if not plan:
        raise ValueError("Неизвестный тариф.")

    # Demo / Sandbox mode for immediate testing
    if provider == "demo":
        res = activate_pro_plan(user_id, plan_code, provider="demo")
        return {"mode": "instant", **res}

    # YooKassa (Russian cards / SBP)
    if provider == "yookassa":
        if not YOOKASSA_SHOP_ID or not YOOKASSA_SECRET_KEY:
            raise ValueError("ЮKassa не настроена. Добавьте YOOKASSA_SHOP_ID и YOOKASSA_SECRET_KEY в .env.")
        auth_b64 = base64.b64encode(f"{YOOKASSA_SHOP_ID}:{YOOKASSA_SECRET_KEY}".encode()).decode()
        idem_key = str(uuid.uuid4())
        payload = {
            "amount": {"value": f"{plan['price_rub']:.2f}", "currency": "RUB"},
            "capture": True,
            "confirmation": {
                "type": "redirect",
                "return_url": f"{APP_PUBLIC_URL}/?payment=success",
            },
            "description": f"Тарелка {plan['title']}",
            "metadata": {"user_id": user_id, "plan_code": plan_code},
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                "https://api.yookassa.ru/v3/payments",
                headers={
                    "Authorization": f"Basic {auth_b64}",
                    "Idempotence-Key": idem_key,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
        if not resp.is_success:
            raise ValueError(f"Ошибка ЮKassa ({resp.status_code}).")
        body = resp.json()
        return {
            "mode": "redirect",
            "provider": "yookassa",
            "payment_id": body.get("id"),
            "checkout_url": body.get("confirmation", {}).get("confirmation_url"),
        }

    # Stripe (International cards — works with STRIPE_SECRET_KEY alone or optional STRIPE_PRICE_*)
    if provider == "stripe":
        if not STRIPE_SECRET_KEY:
            raise ValueError("Stripe не настроен. Добавьте STRIPE_SECRET_KEY в .env / Render.")
        price_id = STRIPE_PRICE_MONTHLY if plan_code == "pro_monthly" else STRIPE_PRICE_YEARLY
        form_data = {
            "mode": "subscription" if price_id else "payment",
            "line_items[0][quantity]": "1",
            "success_url": f"{APP_PUBLIC_URL}/?payment=success",
            "cancel_url": f"{APP_PUBLIC_URL}/?payment=cancel",
            "client_reference_id": user_id,
            "metadata[user_id]": user_id,
            "metadata[plan_code]": plan_code,
        }
        if price_id:
            form_data["line_items[0][price]"] = price_id
        else:
            form_data["line_items[0][price_data][currency]"] = "azn"
            form_data["line_items[0][price_data][unit_amount]"] = str(int(round(plan["price_azn"] * 100)))
            form_data["line_items[0][price_data][product_data][name]"] = f"Kcal Snap {plan['title']}"

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                "https://api.stripe.com/v1/checkout/sessions",
                headers={"Authorization": f"Bearer {STRIPE_SECRET_KEY}"},
                data=form_data,
            )
        if not resp.is_success:
            raise ValueError(f"Ошибка Stripe ({resp.status_code}).")
        body = resp.json()
        return {
            "mode": "redirect",
            "provider": "stripe",
            "payment_id": body.get("id"),
            "checkout_url": body.get("url"),
        }

    # Crypto (CryptoBot or NOWPayments — USDT / TON / BTC / ETH)
    if provider == "crypto":
        if CRYPTOBOT_API_TOKEN:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://pay.crypt.bot/api/createInvoice",
                    headers={"Crypto-Pay-API-Token": CRYPTOBOT_API_TOKEN},
                    json={
                        "currency_type": "fiat",
                        "fiat": "USD",
                        "amount": f"{plan['price_usd']:.2f}",
                        "accepted_assets": "USDT,TON,BTC,ETH",
                        "description": f"Kcal Snap {plan['title']}",
                        "payload": f"{user_id}|{plan_code}",
                        "paid_btn_name": "callback",
                        "paid_btn_url": f"{APP_PUBLIC_URL}/?payment=success",
                    },
                )
            if not resp.is_success or not resp.json().get("ok"):
                raise ValueError(f"Ошибка CryptoBot ({resp.status_code}).")
            inv = resp.json()["result"]
            return {
                "mode": "redirect",
                "provider": "cryptobot",
                "payment_id": str(inv.get("invoice_id")),
                "checkout_url": inv.get("pay_url") or inv.get("bot_invoice_url"),
            }

        if NOWPAYMENTS_API_KEY:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://api.nowpayments.io/v1/invoice",
                    headers={
                        "x-api-key": NOWPAYMENTS_API_KEY,
                        "Content-Type": "application/json",
                    },
                    json={
                        "price_amount": plan["price_usd"],
                        "price_currency": "usd",
                        "order_id": f"{user_id}|{plan_code}|{uuid.uuid4().hex[:6]}",
                        "order_description": f"Kcal Snap {plan['title']}",
                        "ipn_callback_url": f"{APP_PUBLIC_URL}/api/billing/webhook/nowpayments",
                        "success_url": f"{APP_PUBLIC_URL}/?payment=success",
                        "cancel_url": f"{APP_PUBLIC_URL}/?payment=cancel",
                    },
                )
            if not resp.is_success:
                raise ValueError(f"Ошибка NOWPayments ({resp.status_code}).")
            inv = resp.json()
            return {
                "mode": "redirect",
                "provider": "nowpayments",
                "payment_id": str(inv.get("id")),
                "checkout_url": inv.get("invoice_url"),
            }

        raise ValueError(
            "Криптооплата не настроена. Добавьте CRYPTOBOT_API_TOKEN или NOWPAYMENTS_API_KEY в .env / Render."
        )

    raise ValueError("Неподдерживаемый способ оплаты.")


def verify_stripe_signature(payload_bytes: bytes, sig_header: str) -> bool:
    """Verify Stripe-Signature header using HMAC-SHA256 when STRIPE_WEBHOOK_SECRET is configured."""
    if not STRIPE_WEBHOOK_SECRET:
        return True
    if not sig_header:
        return False
    parts = {}
    for item in sig_header.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            parts[k.strip()] = v.strip()
    ts = parts.get("t")
    v1 = parts.get("v1")
    if not ts or not v1:
        return False
    signed_payload = f"{ts}.".encode("utf-8") + payload_bytes
    expected = hmac.new(
        STRIPE_WEBHOOK_SECRET.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, v1)


def downgrade_user_to_free(user_id: str) -> None:
    with _conn() as conn:
        conn.execute(
            "UPDATE users SET plan = 'free', plan_expires_at = NULL WHERE id = ?",
            (user_id,),
        )
        conn.commit()


def list_user_payments(user_id: str) -> List[Dict[str, Any]]:
    with _conn() as conn:
        rows = conn.execute(
            "SELECT * FROM payments WHERE user_id = ? ORDER BY created_at DESC LIMIT 10",
            (user_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_public_auth_billing_config() -> Dict[str, Any]:
    return {
        "google_client_id": GOOGLE_CLIENT_ID,
        "google_enabled": bool(GOOGLE_CLIENT_ID),
        "providers": {
            "yookassa": bool(YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY),
            "stripe": bool(STRIPE_SECRET_KEY),
            "crypto": bool(CRYPTOBOT_API_TOKEN or NOWPAYMENTS_API_KEY),
            "demo": True,
        },
        "plans": list(PLANS.values()),
        "limits": {
            "free": FREE_AI_DAILY_LIMIT,
            "pro": PRO_AI_DAILY_LIMIT,
        },
        "ads": {
            "enabled": True,
            "adsense_client_id": ADSENSE_CLIENT_ID,
            "adsense_slot_id": ADSENSE_SLOT_ID,
        },
    }
