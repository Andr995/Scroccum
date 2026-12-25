"""Handler Telegram e job schedulati."""
from __future__ import annotations

import logging
import time as _time
from datetime import time, timedelta

from telegram import BotCommand, Update
from telegram.constants import ChatMemberStatus, ChatType, ParseMode
from telegram.ext import Application, ChatMemberHandler, CommandHandler, ContextTypes

from . import BOT_NAME, messages
from .food import CONFIRMED, MAYBE, PROBABLE
from .ranking import recommendations, route_events
from .service import NO_PREVIEW, ScroccoService
from .sources import ACTIVE_SOURCES, SOURCES

log = logging.getLogger(__name__)
REFRESH_COOLDOWN_S = 600

COMMANDS = [
    BotCommand("scrocchi", "I migliori scrocchi in arrivo"),
    BotCommand("settimana", "Anteprima SCROCCO DELLA SETTIMANA"),
    BotCommand("oggi", "Cosa si mangia oggi e domani"),
    BotCommand("tutti", "Tutte le conferenze sulla rotta"),
    BotCommand("fonti", "Stato dei sottositi monitorati"),
    BotCommand("aggiorna", "Forza lo scraping giornaliero"),
    BotCommand("pubblica", "Pubblica SCROCCO DELLA SETTIMANA (admin)"),
    BotCommand("iscrivi", "Ricevi post settimanale e alert qui"),
    BotCommand("disiscrivi", "Smetti di ricevere i post"),
    BotCommand("chatid", "ID di questa chat"),
    BotCommand("help", "Guida della Rotta dello Scrocco"),
]


def svc(ctx: ContextTypes.DEFAULT_TYPE) -> ScroccoService:
    return ctx.application.bot_data["service"]


async def reply(update: Update, texts: list[str] | str) -> None:
    for t in [texts] if isinstance(texts, str) else texts:
        await update.effective_message.reply_text(t, parse_mode=ParseMode.HTML, link_preview_options=NO_PREVIEW)


async def _ensure_data(update: Update, s: ScroccoService) -> None:
    if not s.store.data["events"] and s.store.last_scrape is None:
        await reply(update, "⏳ Primo giro di ricognizione tra i buffet UNICT in corso, dammi pochi secondi…")
        await s.refresh()


async def _is_chat_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> bool:
    chat, user = update.effective_chat, update.effective_user
    if chat.type == ChatType.PRIVATE or (user and user.id in svc(ctx).s.admin_ids):
        return True
    if not user:
        return False
    member = await ctx.bot.get_chat_member(chat.id, user.id)
    return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)


# ── comandi ─────────────────────────────────────────────────────────────────
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    s = svc(ctx)
    await s.send_photo(ctx.bot, update.effective_chat.id, f"🍽️ <b>{BOT_NAME}</b>")
    await reply(update, messages.HELP)


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, messages.HELP)


async def cmd_scrocchi(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    s = svc(ctx)
    await _ensure_data(update, s)
    a = s.now().date()
    picks = recommendations(s.store.events(), a, a + timedelta(days=s.s.lookahead_days))
    await reply(update, messages.fmt_list(
        f"🍽️ <b>Prossimi scrocchi</b> (entro {s.s.lookahead_days} giorni, Cittadella → Benedettini)", picks,
        "Nessun buffet all'orizzonte tra la Cittadella e i Benedettini. Tempi bui."))


async def cmd_oggi(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    s = svc(ctx)
    await _ensure_data(update, s)
    a = s.now().date()
    picks = recommendations(s.store.events(), a, a + timedelta(days=1), levels=(CONFIRMED, PROBABLE, MAYBE))
    await reply(update, messages.fmt_list("🍴 <b>Oggi e domani sulla rotta</b>", picks,
                                          "Oggi niente tra Cittadella e Benedettini. Il frigo di casa ti aspetta."))


async def cmd_settimana(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    s = svc(ctx)
    await _ensure_data(update, s)
    picks, future, a, b = s.weekly_picks()
    await s.send_photo(ctx.bot, update.effective_chat.id, messages.weekly_caption(a, b))
    await reply(update, messages.fmt_weekly(picks, a, b, future_picks=future))


async def cmd_pubblica(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _is_chat_admin(update, ctx):
        await reply(update, "Solo gli admin possono invocare la liturgia settimanale fuori orario.")
        return
    s = svc(ctx)
    if not s.targets():
        s.store.subscribe(update.effective_chat.id)
    res = await s.post_weekly(ctx.bot, force=True)
    if update.effective_chat.id not in s.targets():
        await reply(update, f"📣 SCROCCO DELLA SETTIMANA: {res}")


async def cmd_tutti(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    s = svc(ctx)
    await _ensure_data(update, s)
    a = s.now().date()
    evs = route_events(s.store.events(), a, a + timedelta(days=s.s.lookahead_days))
    await reply(update, messages.fmt_list("🗺️ <b>Tutte le conferenze sulla rotta</b> (Cittadella → Benedettini)",
                                          evs, "Nessuna conferenza trovata in calendario.", limit=20))


async def cmd_fonti(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    s = svc(ctx)
    st = s.store.data.get("sources_status", {})
    lines = ["🛰️ <b>Sottositi e portali UNICT monitorati</b>"]
    for src in SOURCES:
        if src.excluded:
            lines.append(f"🚫 <b>{src.code.upper()}</b> – {src.name} <i>(MAI: troppo lontano)</i>")
            continue
        info = st.get(src.code)
        if not info:
            lines.append(f"⏳ <b>{src.code.upper()}</b> – {src.name}")
        else:
            icon = "✅" if info.get("ok") else "⚠️"
            lines.append(f"{icon} <b>{src.code.upper()}</b> – {src.name}: {info.get('kept', 0)} in finestra")
    last = s.store.last_scrape
    lines.append(f"\n🕒 Ultimo scraping: {last.astimezone(s.s.tz):%d/%m/%Y %H:%M}" if last else "\n🕒 Mai eseguito")
    lines.append(f"📡 {len(ACTIVE_SOURCES)} fonti attive · {len(s.store.data['events'])} conferenze in memoria")
    await reply(update, "\n".join(lines))


async def cmd_aggiorna(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    s = svc(ctx)
    last = ctx.application.bot_data.get("last_manual_refresh", 0)
    uid = update.effective_user.id if update.effective_user else 0
    if _time.time() - last < REFRESH_COOLDOWN_S and uid not in s.s.admin_ids:
        await reply(update, "🧘 Calma, parassita: ho controllato da poco. Riprova tra qualche minuto.")
        return
    if s.busy:
        await reply(update, "⏳ Sto già setacciando i dipartimenti, un attimo…")
        return
    ctx.application.bot_data["last_manual_refresh"] = _time.time()
    await reply(update, "🔍 Setaccio portale UNICT, Agenda e sottositi di dipartimento…")
    report = await s.refresh_and_alert(ctx.bot)
    if report:
        err = f"\n⚠️ Fonti con problemi: {', '.join(report.errors)}" if report.errors else ""
        await reply(update, f"✅ Fatto in {report.duration_s}s: {report.events} conferenze in finestra, "
                            f"{len(report.new)} nuove.{err}\nUsa /scrocchi o /settimana.")


async def cmd_iscrivi(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _is_chat_admin(update, ctx):
        await reply(update, "Solo gli admin del gruppo possono iscriverlo.")
        return
    added = svc(ctx).store.subscribe(update.effective_chat.id)
    await reply(update, "✅ Chat iscritta: ogni settimana arriverà lo <b>SCROCCO DELLA SETTIMANA</b>!"
                if added else "Questa chat è già iscritta alla provvidenza. 🍽️")


async def cmd_disiscrivi(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _is_chat_admin(update, ctx):
        await reply(update, "Solo gli admin del gruppo possono disiscriverlo.")
        return
    removed = svc(ctx).store.unsubscribe(update.effective_chat.id)
    note = ("\n<i>Nota: questa chat è fissata anche in TELEGRAM_CHAT_IDS su Render.</i>"
            if update.effective_chat.id in svc(ctx).s.chat_ids else "")
    await reply(update, ("👋 Disiscritta. Che Dio ti nutra comunque." if removed else "Non era iscritta.") + note)


async def cmd_chatid(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, f"🆔 ID chat: <code>{update.effective_chat.id}</code>\n"
                        "Inseriscilo in <code>TELEGRAM_CHAT_IDS</code> su Render per renderlo permanente ai redeploy.")


async def on_my_chat_member(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Aggiunto a un gruppo → si iscrive automaticamente e si presenta."""
    cmu = update.my_chat_member
    if not cmu or cmu.chat.type == ChatType.PRIVATE:
        return
    s = svc(ctx)
    new = cmu.new_chat_member.status
    if new in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR) and \
            cmu.old_chat_member.status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
        s.store.subscribe(cmu.chat.id)
        await s.send_photo(ctx.bot, cmu.chat.id,
                           f"🍽️ <b>{BOT_NAME}</b>\nSono entrato nel gruppo. Da oggi nessun coffee break tra "
                           "la Cittadella e i Benedettini resterà impunito.")
        await ctx.bot.send_message(cmu.chat.id, messages.HELP, parse_mode=ParseMode.HTML)
    elif new in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
        s.store.unsubscribe(cmu.chat.id)


# ── job schedulati (almeno 1 volta/giorno + 1 volta/settimana) ──────────────
async def job_daily(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await svc(ctx).refresh_and_alert(ctx.bot)


async def job_weekly(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    log.info("SCROCCO DELLA SETTIMANA: %s", await svc(ctx).post_weekly(ctx.bot))


async def job_boot(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    s = svc(ctx)
    if s.is_stale():
        await s.refresh_and_alert(ctx.bot)


async def on_error(update: object, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Errore nell'handler", exc_info=ctx.error)


async def post_init(app: Application) -> None:
    await app.bot.set_my_commands(COMMANDS)
    try:
        await app.bot.set_my_description(
            f"{BOT_NAME}\nIntercetto coffee break, light lunch e buffet nelle conferenze UNICT. "
            "Priorità alla Cittadella, poi giù fino ai Benedettini. Ragusa e Siracusa MAI."
        )
        await app.bot.set_my_short_description("Vivat parasitus, Deus eum benedicat! Scrocchi UNICT 🍽️")
    except Exception:
        pass


def register(app: Application, service: ScroccoService) -> None:
    app.bot_data["service"] = service
    for name, fn in [
        ("start", cmd_start), ("help", cmd_help), ("scrocchi", cmd_scrocchi), ("oggi", cmd_oggi),
        ("settimana", cmd_settimana), ("pubblica", cmd_pubblica), ("tutti", cmd_tutti), ("fonti", cmd_fonti),
        ("aggiorna", cmd_aggiorna), ("iscrivi", cmd_iscrivi), ("disiscrivi", cmd_disiscrivi),
        ("chatid", cmd_chatid),
    ]:
        app.add_handler(CommandHandler(name, fn, block=False))
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_error_handler(on_error)

    s = service.s
    jq = app.job_queue
    jq.run_daily(job_daily, time(s.scrape_hour, s.scrape_minute, tzinfo=s.tz), name="daily-scrape")
    # PTB: days 0=domenica … 6=sabato  ←  ISO 1=lunedì … 7=domenica
    jq.run_daily(job_weekly, time(s.weekly_hour, s.weekly_minute, tzinfo=s.tz),
                 days=(s.weekly_weekday_iso % 7,), name="weekly-scrocco")
    jq.run_once(job_boot, when=3, name="boot-scrape")
