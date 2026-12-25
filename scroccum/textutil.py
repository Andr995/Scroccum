"""Utility testuali: normalizzazione che preserva le posizioni, date e orari in italiano."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

_SPECIAL = {"’": "'", "‘": "'", "“": '"', "”": '"', "«": '"', "»": '"', "–": "-", "—": "-", "\xa0": " "}


def _fold_char(c: str) -> str:
    if c in _SPECIAL:
        return _SPECIAL[c]
    base = "".join(ch for ch in unicodedata.normalize("NFKD", c) if not unicodedata.combining(ch))
    return (base[:1] or " ").lower()


def fold(text: str) -> str:
    """Minuscolo senza accenti, STESSA lunghezza dell'originale (gli indici restano validi)."""
    return "".join(_fold_char(c) for c in text)


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def snippet(text: str, start: int, end: int, radius: int = 90) -> str:
    a, b = max(0, start - radius), min(len(text), end + radius)
    s = squash(text[a:b])
    return ("…" if a > 0 else "") + s + ("…" if b < len(text) else "")


MONTHS = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6, "luglio": 7,
    "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}
_NUM_DATE = re.compile(r"(?<![\d/])(\d{1,2})[/.\-](\d{1,2})[/.\-](20\d{2})(?![\d/])")
_TXT_DATE = re.compile(r"\b(\d{1,2})(?:°|º|st|nd|rd|th)?\s+(" + "|".join(MONTHS) + r")\b(?:\s+(20\d{2}))?", re.I)
_TIME = re.compile(r"\b(?:ore|alle(?:\s+ore)?|dalle(?:\s+ore)?|h)\s*(\d{1,2})(?:[:.](\d{2}))?\b", re.I)

WEEKDAYS_IT = ("Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom")


def _mk(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def infer_year(day: int, month: int, today: date) -> date | None:
    cand = _mk(today.year, month, day)
    if cand and cand < today - timedelta(days=60):
        cand = _mk(today.year + 1, month, day)
    return cand


def find_dates(text: str, today: date) -> list[date]:
    """Tutte le date nel testo, in ordine di apparizione."""
    found: list[tuple[int, date]] = []
    for m in _NUM_DATE.finditer(text):
        d = _mk(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if d:
            found.append((m.start(), d))
    for m in _TXT_DATE.finditer(text):
        day, month = int(m.group(1)), MONTHS[m.group(2).lower()]
        d = _mk(int(m.group(3)), month, day) if m.group(3) else infer_year(day, month, today)
        if d:
            found.append((m.start(), d))
    found.sort(key=lambda t: t[0])
    return [d for _, d in found]


def find_time(text: str) -> str | None:
    for m in _TIME.finditer(text):
        h = int(m.group(1))
        mm = int(m.group(2) or 0)
        if 7 <= h <= 21 and 0 <= mm < 60:
            return f"{h:02d}:{mm:02d}"
    return None


def fmt_day(d: date | None) -> str:
    if not d:
        return "data ?"
    return f"{WEEKDAYS_IT[d.weekday()]} {d.day:02d}/{d.month:02d}"
