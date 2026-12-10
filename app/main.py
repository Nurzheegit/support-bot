import hmac
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import chat, db, knowledge, telegram

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # иначе токен Telegram попадёт в лог

APP_DIR = Path(__file__).parent
PASSWORD = os.getenv("OPERATOR_PASSWORD", "admin")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    knowledge.reload()
    telegram.start()
    yield
    db.pool.close()


app = FastAPI(title="Support bot", lifespan=lifespan)


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=1000, pattern=r"\S")


def existing(conversation_id: UUID) -> dict:
    conv = db.one("SELECT id, number, status FROM conversations WHERE id = %s", (conversation_id,))
    if not conv:
        raise HTTPException(404, "Диалог не найден")
    return conv


def operator(x_operator_password: str = Header("")) -> None:
    if not hmac.compare_digest(unquote(x_operator_password).encode(), PASSWORD.encode()):
        raise HTTPException(401, "Неверный пароль")


@app.get("/health")
def health():
    db.one("SELECT 1")
    return {"ok": True}


# Клиент не авторизуется: случайный UUID диалога служит ключом доступа.

@app.post("/api/chat")
def new_chat():
    return db.one("INSERT INTO conversations DEFAULT VALUES RETURNING id")


@app.get("/api/chat/{conversation_id}")
def read_chat(conversation_id: UUID, after: int = 0):
    conv = existing(conversation_id)
    return {"status": conv["status"], "messages": chat.history(conversation_id, after)}


@app.post("/api/chat/{conversation_id}/messages", status_code=204)
def send_message(conversation_id: UUID, message: Message):
    existing(conversation_id)
    chat.client_message(conversation_id, message.text.strip())


@app.post("/api/chat/{conversation_id}/operator", status_code=204)
def call_operator(conversation_id: UUID):
    existing(conversation_id)
    chat.request_operator(conversation_id, "клиент нажал кнопку")



@app.post("/api/chat/{conversation_id}/cancel", status_code=204)
def cancel_operator(conversation_id: UUID):
    existing(conversation_id)
    chat.close(conversation_id, by_client=True)


@app.get("/api/operator/conversations", dependencies=[Depends(operator)])
def conversations():
    return db.query(
        """
        SELECT c.id, c.number, c.status, c.updated_at, m.text AS last_message
        FROM conversations c
        JOIN LATERAL (
            SELECT text FROM messages WHERE conversation_id = c.id ORDER BY id DESC LIMIT 1
        ) m ON true
        ORDER BY array_position(ARRAY['waiting', 'operator', 'bot'], c.status), c.updated_at DESC
        LIMIT 100
        """
    )


@app.get("/api/operator/conversations/{conversation_id}", dependencies=[Depends(operator)])
def conversation(conversation_id: UUID):
    return read_chat(conversation_id)


@app.post(
    "/api/operator/conversations/{conversation_id}/messages",
    status_code=204,
    dependencies=[Depends(operator)],
)
def reply(conversation_id: UUID, message: Message):
    existing(conversation_id)
    chat.operator_message(conversation_id, message.text.strip())


@app.post(
    "/api/operator/conversations/{conversation_id}/close",
    status_code=204,
    dependencies=[Depends(operator)],
)
def close(conversation_id: UUID):
    existing(conversation_id)
    chat.close(conversation_id)



@app.get("/operator")
def operator_page():
    return FileResponse(APP_DIR / "static" / "operator.html")


app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
app.mount("/", StaticFiles(directory=APP_DIR / "site", html=True), name="site")
