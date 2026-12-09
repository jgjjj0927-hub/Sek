import aiosqlite
from config import DB_PATH


async def _connect() -> aiosqlite.Connection:
    db = await aiosqlite.connect(DB_PATH)
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA synchronous=NORMAL")
    return db


async def init_db() -> None:
    db = await _connect()
    try:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_chat_id
            ON messages(chat_id, id DESC)
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS chat_state (
                chat_id INTEGER PRIMARY KEY,
                ai_enabled INTEGER NOT NULL DEFAULT 0
            )
        """)
        await db.commit()
    finally:
        await db.close()


async def is_ai_enabled(chat_id: int) -> bool:
    db = await _connect()
    try:
        async with db.execute(
            "SELECT ai_enabled FROM chat_state WHERE chat_id = ?",
            (chat_id,),
        ) as cur:
            row = await cur.fetchone()
            return bool(row[0]) if row else False
    finally:
        await db.close()


async def set_ai_enabled(chat_id: int, enabled: bool) -> None:
    db = await _connect()
    try:
        await db.execute(
            "INSERT INTO chat_state(chat_id, ai_enabled) VALUES(?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET ai_enabled = excluded.ai_enabled",
            (chat_id, 1 if enabled else 0),
        )
        await db.commit()
    finally:
        await db.close()


async def add_message(chat_id: int, role: str, content: str) -> None:
    if role not in ("user", "assistant"):
        # system в историю не пишем — только promt в config
        return
    db = await _connect()
    try:
        await db.execute(
            "INSERT INTO messages(chat_id, role, content) VALUES(?, ?, ?)",
            (chat_id, role, content),
        )
        await db.commit()
    finally:
        await db.close()


async def get_history(chat_id: int, limit: int) -> list[dict]:
    db = await _connect()
    try:
        async with db.execute(
            "SELECT role, content FROM messages "
            "WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
            (chat_id, limit),
        ) as cur:
            rows = await cur.fetchall()
    finally:
        await db.close()
    return [{"role": r, "content": c} for r, c in reversed(rows)]


async def clear_history(chat_id: int) -> None:
    db = await _connect()
    try:
        await db.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
        await db.commit()
    finally:
        await db.close()


async def trim_history(chat_id: int, keep: int) -> None:
    """Обрезает историю до последних `keep` сообщений."""
    db = await _connect()
    try:
        await db.execute(
            "DELETE FROM messages WHERE chat_id = ? AND id NOT IN ("
            "  SELECT id FROM messages WHERE chat_id = ? "
            "  ORDER BY id DESC LIMIT ?"
            ")",
            (chat_id, chat_id, keep),
        )
        await db.commit()
    finally:
        await db.close()
