"""Formattazione dei messaggi Telegram (HTML)."""
from __future__ import annotations

from datetime import date
from html import escape

from . import BOT_NAME
from .food import CONFIRMED, LEVEL_EMOJI, PHASE_LABEL
from .models import Event
from .sources import ZONE_LABEL, Zone
from .textutil import fmt_day

MEDALS = ("🥇", "🥈", "🥉")


def bar(score: int) -> str:
    full = round(score / 12.5)
    return "█" * full + "░" * (8 - full) + f" {score}%"


def when(e: Event) -> str:
    s = fmt_day(e.start)
    if e.end and e.end != e.start:
        s += f" → {fmt_day(e.end)}"
    if e.time:
        s += f" ore {e.time}"
    return s


def fmt_event(e: Event, prefix: str = "•", verbose: bool = True, show_program: bool = False) -> str:
    zone = ZONE_LABEL.get(Zone(e.zone), "?")
    lines = [
        f"{prefix} <b>{escape(e.title)}</b>",
        f"📅 {when(e)}  ·  {zone} <i>({escape(e.source_code.upper())})</i>",
    ]
    if e.location:
        lines.append(f"📍 {escape(e.location)}")
    if e.evidence:
        foods = ", ".join(
            f"<b>{escape(ev.label)}</b> <i>{PHASE_LABEL.get(ev.phase, ev.phase)}</i>"
            for ev in e.evidence[:3]
        )
        lines.append(f"🥐 {foods}")
        if verbose and e.evidence[0].snippet:
            lines.append(f"🔎 <i>“{escape(e.evidence[0].snippet[:220])}”</i>")
    elif e.context:
        lines.append(f"🤔 Indizi: {escape(', '.join(e.context[:3]))} <i>(cibo non dichiarato esplicitamente)</i>")

    if show_program:
        if e.program:
            lines.append("📜 <b>Programma della conferenza:</b>")
            for item in e.program[:6]:
                lines.append(f"   ▫️ {escape(item)}")
        elif e.teaser:
            lines.append(f"📜 <b>In programma:</b> <i>{escape(e.teaser[:260])}</i>")

    lines.append(
        f"{LEVEL_EMOJI.get(e.food_level, '⚪')} {e.food_level}  {bar(e.food_score)}"
        + ("  👁️ locandina letta" if e.vision_used else "")
    )
    lines.append(f'🔗 <a href="{escape(e.url, quote=True)}">Vai al programma ufficiale</a>')
    return "\n".join(lines)


def fmt_list(header: str, events: list[Event], empty: str, limit: int = 8) -> list[str]:
    if not events:
        return [f"{header}\n\n{empty}"]
    blocks = [fmt_event(e, prefix=MEDALS[i] if i < 3 else f"{i + 1}.") for i, e in enumerate(events[:limit])]
    if len(events) > limit:
        blocks.append(f"<i>…e altri {len(events) - limit}.</i>")
    return chunk(header, blocks)


def chunk(header: str, blocks: list[str], limit: int = 3800) -> list[str]:
    out, cur = [], header
    for b in blocks:
        if len(cur) + len(b) + 2 > limit:
            out.append(cur)
            cur = b
        else:
            cur += "\n\n" + b
    out.append(cur)
    return out


def weekly_caption(a: date, b: date) -> str:
    return (
        f"🍽️ <b>SCROCCO DELLA SETTIMANA</b> 🍽️\n"
        f"<i>{escape(BOT_NAME)}</i>\n"
        f"📆 {fmt_day(a)} – {fmt_day(b)}"
    )


def fmt_weekly(
    picks: list[Event],
    a: date,
    b: date,
    future_picks: list[Event] | None = None,
    ai_verdict: str | None = None,
) -> list[str]:
    header = (
        f"🍽️ <b>SCROCCO DELLA SETTIMANA</b> 🍽️\n"
        f"<i>{escape(BOT_NAME)}</i>\n"
        f"📆 Settimana {fmt_day(a)} – {fmt_day(b)}"
    )
    if not picks:
        intro = (
            f"😔 <b>Settimana di magra tra la Cittadella e i Benedettini.</b>\n{escape(ai_verdict)}"
            if ai_verdict
            else "😔 <b>Settimana di magra tra la Cittadella e i Benedettini.</b>\n"
                 "Nessun coffee break o rinfresco degno di fede nei prossimi 7 giorni: "
                 "tocca digiuno, penitenza e schiscetta da casa."
        )
        blocks = [intro]
        if future_picks:
            nxt = future_picks[0]
            blocks.append(
                "🔭 <b>MA TENETEVI PRONTI — Prossimo scrocco già in calendario:</b>\n"
                + fmt_event(nxt, prefix="✨", verbose=True, show_program=True)
            )
        blocks.append("🙏 <i>Vivat parasitus, Deus eum benedicat!</i>")
        return chunk(header, blocks)

    top = picks[0]
    verdict = (
        f"🔥 <b>{escape(ai_verdict)}</b>"
        if ai_verdict
        else (
            "🔥 <b>Sosteniamo con fervore tutto il programma di questa conferenza!</b> "
            "Il ristoro è DICHIARATO: presentarsi con faccia accademica, annuire ai relatori e colpire al momento giusto."
            if top.food_level == CONFIRMED
            else "🕯️ <b>Sosteniamo il programma con fede incrollabile!</b> "
                 "Il buffet non è scritto nero su bianco, ma il calibro dell'evento profuma di vassoi."
        )
    )
    blocks = [f"👑 <b>LO SCROCCO SUPREMO</b>\n{fmt_event(top, prefix='🥇', show_program=True)}\n\n{verdict}"]
    if len(picks) > 1:
        blocks.append("🗓️ <b>TUTTO IL PROGRAMMA DEGLI SCROCCHI DELLA SETTIMANA</b>\n"
                      "<i>(in rigoroso ordine di priorità: Cittadella → giù fino ai Benedettini)</i>")
        blocks += [
            fmt_event(e, prefix=MEDALS[i] if i < 3 else f"{i + 1}.", verbose=False, show_program=True)
            for i, e in enumerate(picks[1:6], start=1)
        ]
    blocks.append("🙏 <i>Vivat parasitus, Deus eum benedicat! Portate i tupperware, mai andare a Ragusa o Siracusa.</i>")
    return chunk(header, blocks)


def fmt_alert(e: Event) -> str:
    return "🚨 <b>NUOVO SCROCCO CONFERMATO AVVISTATO</b> 🚨\n\n" + fmt_event(e, prefix="🍽️", show_program=True)


HELP = (
    f"🍽️ <b>{escape(BOT_NAME)}</b>\n\n"
    "Ogni giorno setaccio il portale UNICT, l'Agenda d'Ateneo e i sottositi di <b>tutti i dipartimenti</b>, "
    "leggo pagine, programmi in PDF (e locandine JPG se ho <code>GEMINI_API_KEY</code>) e intercetto "
    "coffee break, welcome coffee, light lunch, buffet e rinfreschi — distinguendo se si mangia "
    "<b>all'inizio</b>, <b>durante il break</b> o <b>alla fine</b>.\n\n"
    "<b>La Rotta dello Scrocco</b>\n"
    "1️⃣ 🏰 <b>Cittadella Universitaria</b> (priorità assoluta)\n"
    "2️⃣ ⬇️ <b>In discesa</b> (S. Saverio / C.so Italia / Via Androne)\n"
    "3️⃣ 🏛️ <b>Centro storico</b> (Palazzo Centrale / Villa Cerami / Purità)\n"
    "4️⃣ ⛪ <b>Monastero dei Benedettini</b> (confine ultimo)\n"
    "🚫 <b>Ragusa e Siracusa</b>: MAI consigliate.\n\n"
    "<b>Comandi</b>\n"
    "/scrocchi – classifica dei migliori scrocchi in arrivo\n"
    "/settimana – anteprima dello <b>SCROCCO DELLA SETTIMANA</b>\n"
    "/oggi – cosa si mangia oggi e domani\n"
    "/tutti – tutte le conferenze sulla rotta (anche a secco)\n"
    "/fonti – stato di tutti i sottositi monitorati\n"
    "/aggiorna – forza un giro di scraping immediato\n"
    "/pubblica – pubblica ora lo SCROCCO DELLA SETTIMANA nel gruppo (admin)\n"
    "/iscrivi · /disiscrivi – attiva/disattiva i post automatici in questa chat\n"
    "/chatid – mostra l'ID numerico di questa chat per Render\n\n"
    "<i>Legenda: 🟢 confermato · 🟡 probabile · 🟠 forse</i>"
)
