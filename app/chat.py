import re

from . import db, llm, telegram

OPERATOR_REQUEST = re.compile(r"оператор|живо(й|го|му) человек|менеджер|позовите человек", re.I)


def add_message(conversation_id, sender: str, text: str) -> None:
    db.query(
        "INSERT INTO messages (conversation_id, sender, text) VALUES (%s, %s, %s)",
        (conversation_id, sender, text),
    )
    db.query("UPDATE conversations SET updated_at = now() WHERE id = %s", (conversation_id,))


def history(conversation_id, after: int = 0) -> list[dict]:
    return db.query(
        "SELECT id, sender, text, created_at FROM messages "
        "WHERE conversation_id = %s AND id > %s ORDER BY id",
        (conversation_id, after),
    )


def client_message(conversation_id, text: str) -> None:
    add_message(conversation_id, "client", text)
    conv = db.one("SELECT status FROM conversations WHERE id = %s", (conversation_id,))
    if conv["status"] != "bot":
        telegram.notify(conversation_id, f"Клиент: {text}")
        return
    if OPERATOR_REQUEST.search(text):
        request_operator(conversation_id, "клиент попросил оператора")
        return
    reply = llm.answer(history(conversation_id)[-10:])
    # Пока бот думал, клиент мог позвать оператора: тогда ответ бота уже не нужен.
    if db.one("SELECT status FROM conversations WHERE id = %s", (conversation_id,))["status"] != "bot":
        return
    if reply:
        add_message(conversation_id, "bot", reply)
    else:
        request_operator(conversation_id, "бот не смог ответить")


def request_operator(conversation_id, reason: str) -> None:
    # Условный UPDATE, чтобы двойное нажатие не создало две заявки.
    changed = db.one(
        "UPDATE conversations SET status = 'waiting', updated_at = now() "
        "WHERE id = %s AND status = 'bot' RETURNING number",
        (conversation_id,),
    )
    if not changed:
        return
    db.query(
        "INSERT INTO handoffs (conversation_id, reason) VALUES (%s, %s)", (conversation_id, reason)
    )
    add_message(conversation_id, "system", "Передаю вас оператору, он скоро ответит.")
    recent = [m for m in history(conversation_id) if m["sender"] == "client"][-3:]
    quoted = "\n".join(f"— {m['text']}" for m in recent) or "(сообщений ещё нет)"
    telegram.notify(
        conversation_id,
        f"Нужен оператор: {reason}.\n\n{quoted}",
    )


def operator_message(conversation_id, text: str) -> None:
    changed = db.one(
        "UPDATE conversations SET status = 'operator' WHERE id = %s AND status <> 'operator' "
        "RETURNING number",
        (conversation_id,),
    )
    if changed:
        add_message(conversation_id, "system", "Оператор подключился к диалогу.")
    add_message(conversation_id, "operator", text)


def close(conversation_id, by_client: bool = False) -> None:
    changed = db.one(
        "UPDATE conversations SET status = 'bot' WHERE id = %s AND status <> 'bot' RETURNING number",
        (conversation_id,),
    )
    if not changed:
        return
    db.query(
        "UPDATE handoffs SET closed_at = now() WHERE conversation_id = %s AND closed_at IS NULL",
        (conversation_id,),
    )
    ended = "Вы вернулись к боту." if by_client else "Оператор завершил диалог."
    add_message(conversation_id, "system", f"{ended} Вам снова отвечает бот.")
    if by_client:
        telegram.notify(conversation_id, "Клиент вернулся к боту.")
