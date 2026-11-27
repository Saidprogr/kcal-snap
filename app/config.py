import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

PROMPT_PATH = BASE_DIR / "prompts" / "nutrition_prompt.txt"
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "diary.db"
STATIC_DIR = BASE_DIR / "static"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"

# Additional AI providers (all keys stay strictly on backend)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest").strip() or "claude-3-5-sonnet-latest"

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini").strip() or "openai/gpt-4o-mini"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip() or "deepseek-chat"

NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "").strip()
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b").strip() or "nvidia/nemotron-3.5-super-vl-120b-a12b"

DEFAULT_AI_PROVIDER = os.getenv("DEFAULT_AI_PROVIDER", "auto").strip().lower() or "auto"
REQUEST_TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "60"))

# Daily AI request limits by plan
FREE_AI_DAILY_LIMIT = int(os.getenv("FREE_AI_DAILY_LIMIT", "10"))
PRO_AI_DAILY_LIMIT = int(os.getenv("PRO_AI_DAILY_LIMIT", "200"))

# Public URL for payment & OAuth redirects (Render sets RENDER_EXTERNAL_URL automatically)
APP_PUBLIC_URL = (
    os.getenv("APP_PUBLIC_URL")
    or os.getenv("RENDER_EXTERNAL_URL")
    or "http://127.0.0.1:8000"
).rstrip("/")

# Google OAuth (Client ID is public; Client Secret stays strictly in .env / Render Env)
GOOGLE_CLIENT_ID = (
    os.getenv(
        "GOOGLE_CLIENT_ID",
        "592130256033-o7cj5640bs0k26aih48us1gh8oms4dlv.apps.googleusercontent.com",
    ).strip()
)
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()

# Billing providers (keys stay strictly on backend)
YOOKASSA_SHOP_ID = os.getenv("YOOKASSA_SHOP_ID", "").strip()
YOOKASSA_SECRET_KEY = os.getenv("YOOKASSA_SECRET_KEY", "").strip()
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "").strip()
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
STRIPE_PRICE_MONTHLY = os.getenv("STRIPE_PRICE_MONTHLY", "").strip()
STRIPE_PRICE_YEARLY = os.getenv("STRIPE_PRICE_YEARLY", "").strip()

# Crypto payments (USDT / TON / BTC / ETH)
CRYPTOBOT_API_TOKEN = os.getenv("CRYPTOBOT_API_TOKEN", "").strip()
NOWPAYMENTS_API_KEY = os.getenv("NOWPAYMENTS_API_KEY", "").strip()

# Ads (Google AdSense for web / banner slot; hidden automatically for Pro users)
ADSENSE_CLIENT_ID = os.getenv("ADSENSE_CLIENT_ID", "").strip()
ADSENSE_SLOT_ID = os.getenv("ADSENSE_SLOT_ID", "").strip()

MAX_IMAGE_SIDE = 1280
JPEG_QUALITY = 85
DEFAULT_DAILY_CALORIES = 2000


def load_system_prompt() -> str:
    if not PROMPT_PATH.exists():
        raise FileNotFoundError(f"Файл системной инструкции не найден: {PROMPT_PATH}")
    text = PROMPT_PATH.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"Файл системной инструкции пуст: {PROMPT_PATH}")
    return text
