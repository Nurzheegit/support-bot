import json
import logging
import os

import httpx

from . import knowledge

log = logging.getLogger("llm")
API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MODEL = os.getenv("GEMINI_MODEL", "").strip() or "gemini-flash-lite-latest"
# Бесплатные модели бывают перегружены, поэтому пробуем несколько по очереди.
MODELS = list(dict.fromkeys([MODEL, "gemini-3.5-flash", "gemini-flash-latest"]))

PROMPT = """Ты вежливый помощник службы поддержки компании. Отвечай ТОЛЬКО по тексту сайта ниже,
кратко и на языке клиента. Ничего не придумывай. Если на сайте нет ответа, или клиент просит
действие, доступное только сотруднику (проверить его договор, вернуть деньги, оформить заявку),
или клиент недоволен и жалуется, установи need_operator = true.
На приветствие и благодарность отвечай сам.

ТЕКСТ САЙТА:
{site}"""


def answer(history: list[dict]) -> str | None:
    """history: сообщения по порядку, последнее от клиента. None означает «нужен оператор»."""
    sections = knowledge.all_sections()
    for model in MODELS if API_KEY else []:
        try:
            return _gemini(model, history, sections)
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            status = getattr(getattr(e, "response", None), "status_code", "")
            log.warning("%s недоступна (%s %s)", model, type(e).__name__, status)
    found = knowledge.search(history[-1]["text"], sections)
    return f"{found['title']}\n\n{found['content']}" if found else None


def _gemini(model: str, history: list[dict], sections: list[dict]) -> str | None:
    site = "\n\n".join(f"## {s['title']}\n{s['content']}" for s in sections)
    contents = [
        {"role": "user" if m["sender"] == "client" else "model", "parts": [{"text": m["text"]}]}
        for m in history
        if m["sender"] != "system"
    ]
    response = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": API_KEY},
        json={
            "systemInstruction": {"parts": [{"text": PROMPT.format(site=site)}]},
            "contents": contents,
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "responseSchema": {
                    "type": "OBJECT",
                    "properties": {
                        "answer": {"type": "STRING"},
                        "need_operator": {"type": "BOOLEAN"},
                    },
                    "required": ["answer", "need_operator"],
                },
            },
        },
        timeout=7,
    )
    response.raise_for_status()
    data = json.loads(response.json()["candidates"][0]["content"]["parts"][0]["text"])
    if data["need_operator"]:
        return None
    return data["answer"].strip() or None
