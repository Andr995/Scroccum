"""Integrazione AI opzionale (OpenRouter Nemotron + Gemini Vision).

- Locandine JPG/PNG: usa OpenRouter (`nvidia/nemotron-3.5-super-vl:free` di default)
  oppure Gemini (`gemini-2.5-flash`) se `GEMINI_API_KEY` è impostata.
- Predica dello SCROCCO DELLA SETTIMANA: usa OpenRouter (`nvidia/nemotron-3.5-lightning:free`
  di default) per scrivere un breve verdetto ironico e diverso ogni lunedì.
Tutte le chiamate sono opzionali e non bloccanti: in caso di errore/quota il bot usa i testi locali.
"""
from __future__ import annotations

import base64
import json
import logging
import re

import httpx

log = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

PROMPT = (
    "Sei un assistente che legge locandine e programmi di eventi universitari dell'Università di Catania. "
    "Trascrivi FEDELMENTE solo le informazioni utili: titolo, data, orario, luogo/aula/sede, e QUALSIASI "
    "riferimento a cibo o bevande (coffee break, welcome coffee, light lunch, pranzo, buffet, rinfresco, "
    "aperitivo, brindisi, cena sociale...) con l'orario o il momento in cui avviene. "
    'Rispondi SOLO con JSON: {"titolo": str, "data": str, "orario": str, "luogo": str, '
    '"cibo": [str], "testo_rilevante": str}. Se un campo non c\'è usa stringa vuota o lista vuota.'
)


def _format_poster_json(raw: str) -> str | None:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.I)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", cleaned, re.S)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    parts = [
        data.get("titolo", ""),
        data.get("data", ""),
        data.get("orario", ""),
        f"Luogo: {data.get('luogo', '')}" if data.get("luogo") else "",
        " ; ".join(data.get("cibo") or []),
        data.get("testo_rilevante", ""),
    ]
    text = "\n".join(p for p in parts if p)
    return f"[Dalla locandina] {text}" if text else None


async def read_poster(client: httpx.AsyncClient, api_key: str, model: str, image: bytes, mime: str) -> str | None:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [
            {"text": PROMPT},
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(image).decode()}},
        ]}],
        "generationConfig": {"response_mime_type": "application/json", "temperature": 0},
    }
    try:
        r = await client.post(url, json=payload, headers={"x-goog-api-key": api_key}, timeout=60)
        r.raise_for_status()
        raw = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        return _format_poster_json(raw)
    except Exception as exc:
        log.warning("Gemini Vision fallita: %s", exc)
        return None


async def read_poster_openrouter(
    client: httpx.AsyncClient, api_key: str, model: str, image: bytes, mime: str
) -> str | None:
    data_uri = f"data:{mime};base64,{base64.b64encode(image).decode()}"
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 800,
        "reasoning": {"enabled": False},
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ],
        }],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": "https://github.com/Andr995/Scroccum",
        "X-Title": "Vivat parasitus, Deus eum benedicat!",
    }
    try:
        r = await client.post(OPENROUTER_URL, json=payload, headers=headers, timeout=60)
        r.raise_for_status()
        raw = r.json()["choices"][0]["message"]["content"]
        return _format_poster_json(raw)
    except Exception as exc:
        log.warning("OpenRouter Vision (%s) fallita: %s", model, exc)
        return None


async def generate_weekly_sermon(
    client: httpx.AsyncClient,
    api_key: str,
    model: str,
    title: str,
    zone_label: str,
    food_summary: str,
    is_dry_week: bool = False,
) -> str | None:
    """Usa Nemotron Lightning (via OpenRouter) per scrivere 2 frasi ironiche sul bottino settimanale."""
    if is_dry_week:
        user_msg = (
            "Questa settimana all'Università di Catania non ci sono conferenze con coffee break o rinfresco "
            "tra la Cittadella e i Benedettini. Scrivi 2 frasi brevi e ironiche in italiano (massimo 45 parole, "
            "senza markdown né hashtag) in stile solenne-goliardico universitario per consolare il gruppo."
        )
    else:
        user_msg = (
            f"Evento vincitore di SCROCCO DELLA SETTIMANA all'Università di Catania: '{title}'. "
            f"Zona: {zone_label}. Cibo previsto: {food_summary}. "
            "Scrivi 2 frasi brevi, brillanti e ironiche in italiano (massimo 45 parole, senza markdown né hashtag) "
            "in cui sostieni con fervore tutto il programma della conferenza e inviti i colleghi a presentarsi "
            "con faccia seria e tupperware. Non citare mai Ragusa o Siracusa."
        )
    payload = {
        "model": model,
        "temperature": 0.7,
        "max_tokens": 600,
        "reasoning": {"enabled": False},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Sei il predicatore ufficiale del bot Telegram 'Vivat parasitus, Deus eum benedicat!' "
                    "degli studenti dell'Università di Catania. Tono ironico, colto, goliardico e conciso."
                ),
            },
            {"role": "user", "content": user_msg},
        ],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": "https://github.com/Andr995/Scroccum",
        "X-Title": "Vivat parasitus, Deus eum benedicat!",
    }
    try:
        r = await client.post(OPENROUTER_URL, json=payload, headers=headers, timeout=25)
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
        text = re.sub(r"\s+", " ", (content or "")).strip().strip('"')
        return text[:320] if text else None
    except Exception as exc:
        log.warning("OpenRouter Lightning (%s) fallita: %s", model, exc)
        return None
