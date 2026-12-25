"""Logica applicativa condivisa da job schedulati, comandi e endpoint cron."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from telegram import Bot, LinkPreviewOptions
from telegram.constants import ParseMode
from telegram.error import Forbidden, TelegramError

from . import messages
from .config import MASCOT_PATH, Settings
from .food import CONFIRMED
from .mascot import ensure_mascot
from .ranking import recommendations
from .scraper import ScrapeReport, Scraper
from .sources import ZONE_LABEL, Zone
from .store import Store
from .vision import generate_weekly_sermon
import httpx

log = logging.getLogger(__name__)
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


class ScroccoService:
    def __init__(self, settings: Settings):
        self.s = settings
        self.store = Store(settings.data_dir)
        self.scraper = Scraper(settings, self.store)
        self._lock = asyncio.Lock()
        self._photo_id: str | None = None
        self.last_report: ScrapeReport | None = None

    # ── utilità ─────────────────────────────────────────────────────────────
    def now(self) -> datetime:
        return datetime.now(self.s.tz)

    def targets(self) -> set[int]:
        return set(self.s.chat_ids) | self.store.subscribers()

    @property
    def busy(self) -> bool:
        return self._lock.locked()

    def is_stale(self, hours: int = 20) -> bool:
        last = self.store.last_scrape
        return last is None or self.now() - last.astimezone(self.s.tz) > timedelta(hours=hours)

    # ── scraping ────────────────────────────────────────────────────────────
    async def refresh(self) -> ScrapeReport | None:
        if self._lock.locked():
            log.info("Scrape già in corso, salto")
            return None
        async with self._lock:
            self.last_report = await self.scraper.run()
            return self.last_report

    async def refresh_and_alert(self, bot: Bot) -> ScrapeReport | None:
        report = await self.refresh()
        if report and self.s.daily_alerts:
            await self.send_alerts(bot, report)
        return report

    async def send_alerts(self, bot: Bot, report: ScrapeReport) -> None:
        today = self.now().date()
        horizon = today + timedelta(days=self.s.lookahead_days)
        fresh_keys = {e.key for e in report.new}
        picks = [
            e for e in recommendations(self.store.events(), today, horizon, levels=(CONFIRMED,))
            if e.key in fresh_keys and not self.store.was_notified(e.key)
        ]
        if not picks or not self.targets():
            return
        for e in picks[:5]:
            await self.broadcast(bot, [messages.fmt_alert(e)])
            self.store.mark_notified(e.key, today)
        self.store.save()

    # ── settimanale ─────────────────────────────────────────────────────────
    def week_window(self):
        a = self.now().date()
        return a, a + timedelta(days=6)

    def weekly_picks(self):
        a, b = self.week_window()
        evs = self.store.events()
        picks = recommendations(evs, a, b)
        future = recommendations(evs, b + timedelta(days=1), a + timedelta(days=self.s.lookahead_days))
        return picks, future, a, b

    async def post_weekly(self, bot: Bot, force: bool = False) -> str:
        week_id = "{}-W{:02d}".format(*self.now().isocalendar()[:2])
        if not force and self.store.weekly_done(week_id):
            return f"già pubblicato ({week_id})"
        if self.is_stale(hours=12):
            await self.refresh()
        picks, future, a, b = self.weekly_picks()
        targets = self.targets()
        if not targets:
            log.warning("Nessuna chat configurata per lo SCROCCO DELLA SETTIMANA")
            return "nessuna chat configurata"
        ai_verdict: str | None = None
        if self.s.openrouter_api_key:
            async with httpx.AsyncClient() as client:
                if picks:
                    top = picks[0]
                    foods = ", ".join(ev.label for ev in top.evidence[:3]) or ", ".join(top.context[:3]) or "indizi"
                    ai_verdict = await generate_weekly_sermon(
                        client, self.s.openrouter_api_key, self.s.openrouter_model,
                        top.title, ZONE_LABEL.get(Zone(top.zone), "Catania"), foods, is_dry_week=False,
                    )
                else:
                    ai_verdict = await generate_weekly_sermon(
                        client, self.s.openrouter_api_key, self.s.openrouter_model,
                        "", "", "", is_dry_week=True,
                    )
        await self.broadcast(
            bot,
            messages.fmt_weekly(picks, a, b, future_picks=future, ai_verdict=ai_verdict),
            photo_caption=messages.weekly_caption(a, b),
        )
        self.store.mark_weekly(week_id)
        return f"pubblicato su {len(targets)} chat ({len(picks)} scrocchi)"

    # ── invio ───────────────────────────────────────────────────────────────
    async def send_photo(self, bot: Bot, chat_id: int, caption: str) -> None:
        if self._photo_id:
            await bot.send_photo(chat_id, self._photo_id, caption=caption, parse_mode=ParseMode.HTML)
            return
        path = ensure_mascot(MASCOT_PATH)
        with open(path, "rb") as fh:
            msg = await bot.send_photo(chat_id, fh, caption=caption, parse_mode=ParseMode.HTML)
        if msg.photo:
            self._photo_id = msg.photo[-1].file_id

    async def broadcast(self, bot: Bot, texts: list[str], photo_caption: str | None = None) -> None:
        for chat_id in self.targets():
            try:
                if photo_caption:
                    await self.send_photo(bot, chat_id) if caption_empty(photo_caption) else await self.send_photo(bot, chat_id, photo_caption)
                for t in texts:
                    await bot.send_message(chat_id, t, parse_mode=ParseMode.HTML, link_preview_options=NO_PREVIEW)
            except Forbidden:
                log.warning("Chat %s mi ha bloccato/rimosso: la disiscrivo", chat_id)
                self.store.unsubscribe(chat_id)
            except TelegramError as exc:
                log.error("Invio a %s fallito: %s", chat_id, exc)


def caption_empty(c: str | None) -> bool:
    return not (c or "").strip()
