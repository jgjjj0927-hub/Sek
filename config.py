import os
from dotenv import load_dotenv

load_dotenv()


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Переменная окружения {name} не задана в .env")
    return value


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        raise RuntimeError(f"{name} должен быть числом, получено: {raw!r}")


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        raise RuntimeError(f"{name} должен быть целым числом, получено: {raw!r}")


BOT_TOKEN = _require("BOT_TOKEN")
DEEPSEEK_API_KEY = _require("DEEPSEEK_API_KEY")

DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
DEEPSEEK_TEMPERATURE = _float("DEEPSEEK_TEMPERATURE", 0.7)
DEEPSEEK_MAX_TOKENS = _int("DEEPSEEK_MAX_TOKENS", 2000)

CONTEXT_LIMIT = _int("CONTEXT_LIMIT", 20)

_raw_ids = os.getenv("ALLOWED_USER_IDS", "").strip()
ALLOWED_USER_IDS: set[int] = set()
if _raw_ids:
    for part in _raw_ids.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ALLOWED_USER_IDS.add(int(part))
        except ValueError:
            raise RuntimeError(f"ALLOWED_USER_IDS: не число -> {part!r}")

SECRETARY_SYSTEM_PROMPT = (
    "Ты — обычная ии модель deepseek"

DB_PATH = os.getenv("DB_PATH", "bot.db")
