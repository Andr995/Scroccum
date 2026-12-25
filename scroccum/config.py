"""Configurazione da variabili d'ambiente (12-factor, pronta per Render)."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"
MASCOT_PATH = ASSETS_DIR / "scroccum.png"


def _ids(raw: str | None) -> tuple[int, ...]:
    out: list[int] = []
    for chunk in (raw or "").replace(";", ",").split(","):
        chunk = chunk.strip()
        if chunk:
            try:
                out.append(int(chunk))
            except ValueError:
                pass
    return tuple(out)


def _bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "si", "sì", "on"}


def _int(raw: str | None, default: int) -> int:
    try:
        return int(raw) if raw not in (None, "") else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    token: str
    chat_ids: tuple[int, ...]
    admin_ids: tuple[int, ...]
    base_url: str | None
    webhook_secret: str
    cron_secret: str
    port: int
    data_dir: Path
    tz: ZoneInfo
    scrape_hour: int
    scrape_minute: int
    weekly_weekday_iso: int  # 1 = lunedì ... 7 = domenica
    weekly_hour: int
    weekly_minute: int
    lookahead_days: int
    daily_alerts: bool
    http_concurrency: int
    gemini_api_key: str | None
    gemini_model: str
    openrouter_api_key: str | None
    openrouter_model: str
    openrouter_vision_model: str
    max_vision_per_run: int

    @property
    def webhook_mode(self) -> bool:
        return bool(self.base_url)


def load_settings(require_token: bool = True) -> Settings:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if require_token and not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN mancante: impostalo nelle env di Render (o nel file .env).")

    base_url = (os.getenv("WEBHOOK_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if _bool(os.getenv("FORCE_POLLING"), False):
        base_url = ""

    webhook_secret = os.getenv("WEBHOOK_SECRET", "").strip() or hashlib.sha256(
        f"scroccum::{token}".encode()
    ).hexdigest()[:48]

    return Settings(
        token=token,
        chat_ids=_ids(os.getenv("TELEGRAM_CHAT_IDS")),
        admin_ids=_ids(os.getenv("ADMIN_IDS")),
        base_url=base_url or None,
        webhook_secret=webhook_secret,
        cron_secret=os.getenv("CRON_SECRET", "").strip(),
        port=_int(os.getenv("PORT"), 10000),
        data_dir=Path(os.getenv("DATA_DIR", str(ROOT_DIR / "data"))),
        tz=ZoneInfo(os.getenv("BOT_TIMEZONE", "Europe/Rome")),
        scrape_hour=_int(os.getenv("SCRAPE_HOUR"), 7),
        scrape_minute=_int(os.getenv("SCRAPE_MINUTE"), 0),
        weekly_weekday_iso=min(max(_int(os.getenv("WEEKLY_WEEKDAY"), 1), 1), 7),
        weekly_hour=_int(os.getenv("WEEKLY_HOUR"), 9),
        weekly_minute=_int(os.getenv("WEEKLY_MINUTE"), 0),
        lookahead_days=_int(os.getenv("LOOKAHEAD_DAYS"), 45),
        daily_alerts=_bool(os.getenv("DAILY_ALERTS"), True),
        http_concurrency=_int(os.getenv("HTTP_CONCURRENCY"), 6),
        gemini_api_key=(os.getenv("GEMINI_API_KEY") or "").strip() or None,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        openrouter_api_key=(os.getenv("OPENROUTER_API_KEY") or "").strip() or None,
        openrouter_model=os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3.5-lightning:free").strip(),
        openrouter_vision_model=os.getenv("OPENROUTER_VISION_MODEL", "nvidia/nemotron-3.5-super-vl:free").strip(),
        max_vision_per_run=_int(os.getenv("MAX_VISION_PER_RUN"), 12),
    )
