import re
from pathlib import Path

from bs4 import BeautifulSoup

from . import db

SITE_DIR = Path(__file__).parent / "site"
STOP_WORDS = {
    "как", "что", "это", "где", "когда", "какой", "какая", "какие", "каком", "сколько",
    "можно", "нужно", "есть", "для", "или", "мне", "меня", "вас", "вам", "ваш", "ваши",
    "если", "при", "под", "над", "без", "так", "все", "они", "она", "здравствуйте",
    "привет", "пожалуйста", "еще", "ещё", "расскажи", "расскажите", "узнать", "хотел", "про", "хочу", "могу", "подскажите", "скажите",
}


def reload() -> None:
    sections = []
    for path in sorted(SITE_DIR.glob("*.html")):
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        for section in soup.select("main section"):
            heading = section.find("h2")
            if not heading:
                continue
            title = heading.get_text(" ", strip=True)
            heading.extract()
            sections.append((path.name, title, section.get_text("\n", strip=True)))
    with db.pool.connection() as conn:
        conn.execute("DELETE FROM knowledge")
        conn.cursor().executemany(
            "INSERT INTO knowledge (page, title, content) VALUES (%s, %s, %s)", sections
        )


def all_sections() -> list[dict]:
    return db.query("SELECT page, title, content FROM knowledge ORDER BY id")


def stems(text: str) -> set[str]:
    """Грубая основа слова (первые 5 букв), чтобы «тарифы» и «тарифов» совпадали."""
    words = re.findall(r"[a-zа-яё0-9]+", text.lower())
    return {w[:5] for w in words if len(w) > 2 and w not in STOP_WORDS}


def search(question: str, sections: list[dict]) -> dict | None:
    wanted = stems(question)
    if not wanted:
        return None
    best, best_score, best_hits = None, 0, 0
    for s in sections:
        title, body = stems(s["title"]), stems(s["content"])
        hits = len(wanted & (title | body))
        score = hits + 2 * len(wanted & title)
        if score > best_score:
            best, best_score, best_hits = s, score, hits
    return best if best and best_hits * 2 >= len(wanted) else None
