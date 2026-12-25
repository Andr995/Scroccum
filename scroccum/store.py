"""Persistenza minimale su file JSON (scrittura atomica).

Nota Render free: il filesystem è effimero, quindi i dati si perdono ai redeploy.
Per questo i gruppi "fissi" vanno messi in TELEGRAM_CHAT_IDS e gli eventi vengono
ri-scrapati all'avvio. Con un Persistent Disk basta puntare DATA_DIR al mount.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .models import Event

log = logging.getLogger(__name__)

_DEFAULT: dict[str, Any] = {
    "events": {},          # key -> event dict
    "subscribers": [],     # chat id iscritti via /iscrivi o aggiunta al gruppo
    "notified": {},        # event key -> data notifica
    "last_scrape": None,
    "last_weekly_week": None,
    "sources_status": {},
    "detail_cache": {},    # url -> {"ts", "text", "images", "pdfs"}
    "vision_cache": {},    # image url -> testo estratto
}


class Store:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "state.json"
        self.data: dict[str, Any] = json.loads(json.dumps(_DEFAULT))
        self._load()

    def _load(self) -> None:
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self.data.update({k: raw.get(k, v) for k, v in _DEFAULT.items()})
        except Exception:  # file corrotto? si riparte puliti
            log.exception("Stato illeggibile, riparto da zero")

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        except Exception:
            log.exception("Impossibile salvare lo stato")

    # ── eventi ──────────────────────────────────────────────────────────────
    def events(self) -> list[Event]:
        return [Event.from_dict(d) for d in self.data["events"].values()]

    def replace_events(self, events: list[Event], now: datetime) -> list[Event]:
        """Sostituisce gli eventi e ritorna quelli MAI visti prima (per gli alert)."""
        old = self.data["events"]
        fresh: list[Event] = []
        new_map: dict[str, dict] = {}
        for ev in events:
            prev = old.get(ev.key)
            ev.first_seen = prev.get("first_seen") if prev else now.isoformat()
            if not prev:
                fresh.append(ev)
            new_map[ev.key] = ev.to_dict()
        self.data["events"] = new_map
        self.data["last_scrape"] = now.isoformat()
        self._prune(now.date())
        self.save()
        return fresh

    def _prune(self, today: date) -> None:
        cutoff = (today - timedelta(days=30)).isoformat()
        self.data["notified"] = {k: v for k, v in self.data["notified"].items() if v >= cutoff}
        old_ts = (datetime.now() - timedelta(days=4)).timestamp()
        self.data["detail_cache"] = {u: c for u, c in self.data["detail_cache"].items() if c.get("ts", 0) >= old_ts}
        if len(self.data["vision_cache"]) > 500:
            self.data["vision_cache"] = dict(list(self.data["vision_cache"].items())[-300:])

    @property
    def last_scrape(self) -> datetime | None:
        v = self.data.get("last_scrape")
        return datetime.fromisoformat(v) if v else None

    # ── iscritti ────────────────────────────────────────────────────────────
    def subscribers(self) -> set[int]:
        return {int(x) for x in self.data["subscribers"]}

    def subscribe(self, chat_id: int) -> bool:
        if chat_id in self.subscribers():
            return False
        self.data["subscribers"].append(chat_id)
        self.save()
        return True

    def unsubscribe(self, chat_id: int) -> bool:
        if chat_id not in self.subscribers():
            return False
        self.data["subscribers"] = [c for c in self.data["subscribers"] if int(c) != chat_id]
        self.save()
        return True

    # ── notifiche / settimanale ─────────────────────────────────────────────
    def was_notified(self, key: str) -> bool:
        return key in self.data["notified"]

    def mark_notified(self, key: str, day: date) -> None:
        self.data["notified"][key] = day.isoformat()

    def weekly_done(self, week_id: str) -> bool:
        return self.data.get("last_weekly_week") == week_id

    def mark_weekly(self, week_id: str) -> None:
        self.data["last_weekly_week"] = week_id
        self.save()
