import hmac
import logging
import os
import threading
import time

import httpx

from . import db

log = logging.getLogger("telegram")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

DIALOGS, HISTORY, CLOSE, HELP = "Диалоги", "История", "Вернуть боту", "Помощь"
MENU = {
    "keyboard": [[{"text": DIALOGS}, {"text": HISTORY}], [{"text": CLOSE}, {"text": HELP}]],
    "resize_keyboard": True,
    "is_persistent": True,
}
COMMANDS = {"/dialogs": DIALOGS, "/history": HISTORY, "/close": CLOSE, "/help": HELP}
HELP_TEXT = (
    "Когда клиенту нужен оператор, придёт уведомление.\n\n"
    "1. Нажмите «Ответить» под ним.\n"
    "2. Пишите обычные сообщения, они уйдут клиенту.\n"
    "3. Закончили: нажмите «Вернуть боту».\n\n"
    "«Диалоги» показывает всех, кто ждёт ответа."
)
WHO = {"client": "Клиент", "bot": "Бот", "operator": "Оператор", "system": "Система"}


def call(method: str, http_timeout: float = 10, **params):
    response = httpx.post(
        f"https://api.telegram.org/bot{TOKEN}/{method}", json=params, timeout=http_timeout
    )
    response.raise_for_status()
    return response.json()["result"]


def send(chat_id: int, text: str, markup: dict = MENU) -> int | None:
    try:
        return call("sendMessage", chat_id=chat_id, text=text[-4000:], reply_markup=markup)[
            "message_id"
        ]
    except httpx.HTTPError as e:
        # Текст исключения не пишем: в URL лежит токен.
        log.warning("Не удалось отправить сообщение: %s", type(e).__name__)
        return None


def buttons(conversation_id) -> dict:
    return {
        "inline_keyboard": [[
            {"text": "Ответить", "callback_data": f"open:{conversation_id}"},
            {"text": CLOSE, "callback_data": f"close:{conversation_id}"},
        ]]
    }


def number_of(conversation_id) -> int:
    return db.one("SELECT number FROM conversations WHERE id = %s", (conversation_id,))["number"]


def notify(conversation_id, text: str) -> None:
    if not TOKEN:
        return
    number = number_of(conversation_id)
    for op in db.query("SELECT chat_id FROM telegram_operators"):
        message_id = send(op["chat_id"], f"Диалог №{number}\n{text}", buttons(conversation_id))
        if message_id:
            db.query(
                "INSERT INTO telegram_links VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (op["chat_id"], message_id, conversation_id),
            )


def active() -> list[dict]:
    return db.query(
        "SELECT id, number, status FROM conversations WHERE status <> 'bot' "
        "ORDER BY status DESC, updated_at DESC LIMIT 20"
    )


def select(chat_id: int, conversation_id) -> None:
    db.query(
        "UPDATE telegram_operators SET current_conversation = %s WHERE chat_id = %s",
        (conversation_id, chat_id),
    )


def target(chat_id: int, message: dict):
    replied = message.get("reply_to_message")
    if replied:
        link = db.one(
            "SELECT conversation_id FROM telegram_links WHERE chat_id = %s AND message_id = %s",
            (chat_id, replied["message_id"]),
        )
        if link:
            return link["conversation_id"]
    chosen = db.one(
        "SELECT c.id FROM telegram_operators o JOIN conversations c ON c.id = o.current_conversation "
        "WHERE o.chat_id = %s AND c.status <> 'bot'",
        (chat_id,),
    )
    if chosen:
        return chosen["id"]
    waiting = active()
    return waiting[0]["id"] if len(waiting) == 1 else None


def show_dialogs(chat_id: int, title: str = "Открытые диалоги:") -> None:
    rows = []
    for c in active():
        last = db.one(
            "SELECT text FROM messages WHERE conversation_id = %s AND sender = 'client' "
            "ORDER BY id DESC LIMIT 1",
            (c["id"],),
        )
        state = "ждёт" if c["status"] == "waiting" else "в работе"
        label = f"№{c['number']} ({state}): {last['text'][:30] if last else 'без сообщений'}"
        rows.append([{"text": label, "callback_data": f"open:{c['id']}"}])
    if rows:
        send(chat_id, title, {"inline_keyboard": rows})
    else:
        send(chat_id, "Сейчас никто не ждёт оператора.")


def show_history(chat_id: int, conversation_id) -> None:
    from . import chat  # циклический импорт

    lines = [f"{WHO[m['sender']]}: {m['text']}" for m in chat.history(conversation_id)[-10:]]
    send(
        chat_id,
        f"Диалог №{number_of(conversation_id)}\n\n" + "\n\n".join(lines),
        buttons(conversation_id),
    )


def close_dialog(chat_id: int, conversation_id) -> None:
    from . import chat

    chat.close(conversation_id)
    send(chat_id, f"Диалог №{number_of(conversation_id)} закрыт, клиенту снова отвечает бот.")


def is_operator(chat_id: int) -> bool:
    return bool(db.one("SELECT 1 AS x FROM telegram_operators WHERE chat_id = %s", (chat_id,)))


def handle(message: dict) -> None:
    from . import chat

    chat_id, text = message["chat"]["id"], message.get("text", "").strip()
    if not text:
        return
    if text.startswith("/start"):
        password = text.removeprefix("/start").strip()
        if hmac.compare_digest(password.encode(), os.getenv("OPERATOR_PASSWORD", "admin").encode()):
            db.query(
                "INSERT INTO telegram_operators (chat_id) VALUES (%s) ON CONFLICT DO NOTHING",
                (chat_id,),
            )
            send(chat_id, f"Вы подключены как оператор.\n\n{HELP_TEXT}")
        elif is_operator(chat_id):
            send(chat_id, HELP_TEXT)
        else:
            send(chat_id, "Чтобы подключиться, отправьте: /start ПАРОЛЬ_ОПЕРАТОРА", {})
        return
    if not is_operator(chat_id):
        send(chat_id, "Сначала подключитесь: /start ПАРОЛЬ_ОПЕРАТОРА", {})
        return

    action = COMMANDS.get(text, text)
    if action == HELP:
        send(chat_id, HELP_TEXT)
        return
    if action == DIALOGS:
        show_dialogs(chat_id)
        return
    conversation_id = target(chat_id, message)
    if not conversation_id:
        show_dialogs(chat_id, "Сначала выберите диалог:")
    elif action == HISTORY:
        show_history(chat_id, conversation_id)
    elif action == CLOSE:
        close_dialog(chat_id, conversation_id)
    elif text.startswith("/"):
        send(chat_id, "Такой команды нет. " + HELP_TEXT)
    else:
        select(chat_id, conversation_id)
        chat.operator_message(conversation_id, text)
        send(chat_id, f"Отправлено в диалог №{number_of(conversation_id)}")


def handle_button(query: dict) -> None:
    chat_id = query["message"]["chat"]["id"]
    try:
        call("answerCallbackQuery", callback_query_id=query["id"])
    except httpx.HTTPError:
        pass
    action, _, conversation_id = query.get("data", "").partition(":")
    if not is_operator(chat_id):
        return
    if not db.one("SELECT 1 AS x FROM conversations WHERE id::text = %s", (conversation_id,)):
        send(chat_id, "Этот диалог уже удалён.")
    elif action == "close":
        close_dialog(chat_id, conversation_id)
    elif action == "open":
        select(chat_id, conversation_id)
        show_history(chat_id, conversation_id)
        send(chat_id, "Напишите сообщение, оно уйдёт клиенту.")


def _poll() -> None:
    offset = 0
    while True:
        try:
            updates = call(
                "getUpdates",
                http_timeout=40,
                timeout=30,
                offset=offset,
                allowed_updates=["message", "callback_query"],
            )
            for update in updates:
                offset = update["update_id"] + 1
                if "message" in update:
                    handle(update["message"])
                elif "callback_query" in update:
                    handle_button(update["callback_query"])
        except httpx.ReadTimeout:
            continue
        except Exception as e:  # поток опроса не должен умирать
            log.warning("Ошибка опроса Telegram: %s", type(e).__name__)
            time.sleep(5)


def start() -> None:
    if not TOKEN:
        log.warning("TELEGRAM_BOT_TOKEN не задан: уведомления в Telegram выключены")
        return
    try:
        call(
            "setMyCommands",
            commands=[
                {"command": "dialogs", "description": "Кто ждёт ответа"},
                {"command": "history", "description": "Переписка текущего диалога"},
                {"command": "close", "description": "Вернуть диалог боту"},
                {"command": "help", "description": "Как пользоваться"},
            ],
        )
    except httpx.HTTPError as e:
        log.warning("Не удалось задать меню команд: %s", type(e).__name__)
    threading.Thread(target=_poll, daemon=True).start()
