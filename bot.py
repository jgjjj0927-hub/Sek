import asyncio
import logging
import weakref
from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatAction
from aiogram.filters import Command
from aiogram.types import Message
from openai import AsyncOpenAI

from config import (
    BOT_TOKEN,
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_MODEL,
    DEEPSEEK_TEMPERATURE,
    DEEPSEEK_MAX_TOKENS,
    SECRETARY_SYSTEM_PROMPT,
    CONTEXT_LIMIT,
    ALLOWED_USER_IDS,
)
from database import (
    init_db,
    is_ai_enabled,
    set_ai_enabled,
    add_message,
    get_history,
    clear_history,
    trim_history,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("secretary-bot")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

ai = AsyncOpenAI(
    api_key=DEEPSEEK_API_KEY,
    base_url=DEEPSEEK_BASE_URL,
)

# слабые локи — не текут, исчезают когда чат неактивен
_chat_locks: weakref.WeakValueDictionary[int, asyncio.Lock] = (
    weakref.WeakValueDictionary()
)


def get_lock(chat_id: int) -> asyncio.Lock:
    lock = _chat_locks.get(chat_id)
    if lock is None:
        lock = asyncio.Lock()
        _chat_locks[chat_id] = lock
    return lock


def is_allowed(msg: Message) -> bool:
    if not ALLOWED_USER_IDS:
        return True
    return bool(msg.from_user and msg.from_user.id in ALLOWED_USER_IDS)


def split_message(text: str, limit: int = 4000) -> list[str]:
    if not text:
        return []
    parts: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= limit:
            parts.append(remaining)
            break
        cut = remaining.rfind("\n", 0, limit)
        if cut <= 0:
            cut = limit
        parts.append(remaining[:cut])
        remaining = remaining[cut:].lstrip("\n")
    return parts


async def send_long(msg: Message, text: str) -> None:
    chunks = split_message(text, 4000)
    if not chunks:
        await msg.reply("⚠️ Пустой ответ от модели.")
        return
    await msg.reply(chunks[0])
    for chunk in chunks[1:]:
        await msg.answer(chunk)


# ---------- команды ----------

@dp.message(Command("start"))
async def cmd_start(msg: Message) -> None:
    if not is_allowed(msg):
        return
    await msg.answer(
        "👋 Привет. Я секретарь на DeepSeek.\n\n"
        "Команды:\n"
        "• `.oneDe` — включить ИИ-ответы\n"
        "• `.offDe` — выключить\n"
        "• `/clear` — очистить историю\n"
        "• `/help` — помощь\n\n"
        "Пока ИИ выключен — я молчу на обычный текст."
    )


@dp.message(Command("help"))
async def cmd_help(msg: Message) -> None:
    if not is_allowed(msg):
        return
    await msg.answer(
        "Как пользоваться:\n\n"
        "1. Отправь `.oneDe` — включится ИИ-режим.\n"
        "2. Пиши любой вопрос — отвечу с учётом последних "
        f"{CONTEXT_LIMIT} сообщений.\n"
        "3. `.offDe` — режим выключится.\n"
        "4. `/clear` — сброс контекста."
    )


@dp.message(Command("clear"))
async def cmd_clear(msg: Message) -> None:
    if not is_allowed(msg):
        return
    await clear_history(msg.chat.id)
    await msg.answer("🧹 История очищена.")


@dp.message(F.text == ".oneDe")
async def cmd_onede(msg: Message) -> None:
    if not is_allowed(msg):
        return
    await set_ai_enabled(msg.chat.id, True)
    await msg.answer("✅ ИИ-секретарь активирован. Спрашивай что угодно.")


@dp.message(F.text == ".offDe")
async def cmd_offde(msg: Message) -> None:
    if not is_allowed(msg):
        return
    await set_ai_enabled(msg.chat.id, False)
    await msg.answer("💤 ИИ-секретарь выключен.")


# ---------- основной обработчик ----------

@dp.message(F.text.regexp(r"^[^/]"))
async def handle_text(msg: Message) -> None:
    if not is_allowed(msg):
        return

    chat_id = msg.chat.id
    text = (msg.text or "").strip()

    if not text:
        return

    # служебные команды ловятся выше; сюда попадают только .oneDe-не-команды,
    # но .oneDe/.offDe уже отловлены отдельными хендлерами
    if text in (".oneDe", ".offDe"):
        return

    if not await is_ai_enabled(chat_id):
        return

    lock = get_lock(chat_id)
    if lock.locked():
        await msg.reply("⏳ Подожди, я ещё отвечаю на предыдущее...")
        return

    async with lock:
        await bot.send_chat_action(chat_id, ChatAction.TYPING)

        await add_message(chat_id, "user", text)

        history = await get_history(chat_id, CONTEXT_LIMIT)
        messages = [
            {"role": "system", "content": SECRETARY_SYSTEM_PROMPT},
            *history,
        ]

        try:
            resp = await ai.chat.completions.create(
                model=DEEPSEEK_MODEL,
                messages=messages,
                temperature=DEEPSEEK_TEMPERATURE,
                max_tokens=DEEPSEEK_MAX_TOKENS,
                stream=False,
            )
            answer = (resp.choices[0].message.content or "").strip()
        except Exception as e:
            log.exception("DeepSeek error")
            await msg.reply(f"⚠️ Ошибка DeepSeek: {e}")
            return

        if not answer:
            await msg.reply("⚠️ Модель вернула пустой ответ.")
            return

        await add_message(chat_id, "assistant", answer)

        await send_long(msg, answer)

        # мягкий трим: держим в БД не больше CONTEXT_LIMIT * 2
        await trim_history(chat_id, CONTEXT_LIMIT * 2)


# ---------- запуск ----------

async def main() -> None:
    await init_db()
    log.info("БД инициализирована (WAL)")
    await bot.delete_webhook(drop_pending_updates=True)
    log.info("Бот запущен, polling")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("Остановлено вручную")
