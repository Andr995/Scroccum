"""Lettura opzionale delle locandine con Gemini (vision).

Molti dipartimenti pubblicano SOLO la locandina in JPG: il programma con il
"coffee break delle 11:00" è dentro l'immagine. Se GEMINI_API_KEY è impostata,
il bot trascrive le righe rilevanti della locandina e le passa al Rilevatore di Scrocco.
"""
from __future__ import annotations

import base64
import json
import logging

import httpx

log = logging.getLogger(__name__)

PROMPT = (
    "Sei un assistente che legge locandine e programmi di eventi universitari dell'Università di Catania. "
    "Trascrivi FEDELMENTE solo le informazioni utili: titolo, data, orario, luogo/aula/sede, e QUALSIASI "
    "riferimento a cibo o bevande (coffee break, welcome coffee, light lunch, pranzo, buffet, rinfresco, "
    "aperitivo, brindisi, cena sociale...) con l'orario o il momento in cui avviene. "
    'Rispondi SOLO con JSON: {"titolo": str, "data": str, "orario": str, "luogo": str, '
    '"cibo": [str], "testo_rilevante": str}. Se un campo non c\'è usa stringa vuota o lista vuota.'
)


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
        data = json.loads(raw)
    except Exception as exc:  # quota, formato, rete: la vision è un bonus, mai bloccante
        log.warning("Vision fallita: %s", exc)
        return None
    parts = [
        data.get("titolo", ""), data.get("data", ""), data.get("orario", ""),
        f"Luogo: {data.get('luogo', '')}" if data.get("luogo") else "",
        " ; ".join(data.get("cibo") or []), data.get("testo_rilevante", ""),
    ]
    text = "\n".join(p for p in parts if p)
    return f"[Dalla locandina] {text}" if text else None
