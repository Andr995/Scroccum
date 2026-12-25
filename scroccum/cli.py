"""CLI di debug: prova lo scraper senza Telegram.

    python -m scroccum.cli scrape           # scraping completo + classifica
    python -m scroccum.cli weekly           # anteprima testuale dello SCROCCO DELLA SETTIMANA
    python -m scroccum.cli analyze "testo"  # prova il Rilevatore di Scrocco
"""
from __future__ import annotations

import asyncio
import logging
import re
import sys
from datetime import datetime, timedelta

from . import food, messages
from .config import load_settings
from .ranking import recommendations
from .scraper import Scraper
from .sources import ZONE_LABEL, Zone
from .store import Store


def _plain(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html).replace("&quot;", '"').replace("&amp;", "&").replace("&#x27;", "'")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "scrape"
    s = load_settings(require_token=False)
    store = Store(s.data_dir)

    if cmd == "analyze":
        v = food.analyze(" ".join(sys.argv[2:]))
        print(v.level, v.score, [(e.label, e.phase) for e in v.evidence], v.context, v.negatives)
        return
    if cmd == "scrape":
        rep = asyncio.run(Scraper(s, store).run())
        print(f"\n== {rep.events} eventi in {rep.duration_s}s, errori: {rep.errors}\n")
        evs = sorted(store.events(), key=lambda e: (e.zone, e.start))
        for e in evs:
            print(f"[{ZONE_LABEL[Zone(e.zone)]:<38}] {e.food_level:<10} {e.food_score:>3}  "
                  f"{e.start} {e.source_code:<10} {e.title[:70]}")
            for ev in e.evidence[:2]:
                print(f"      🥐 {ev.label} ({ev.phase}): {ev.snippet[:120]}")
    today = datetime.now(s.tz).date()
    end_week = today + timedelta(days=6)
    evs = store.events()
    picks = recommendations(evs, today, end_week)
    future = recommendations(evs, end_week + timedelta(days=1), today + timedelta(days=s.lookahead_days))
    print("\n" + "\n\n".join(_plain(t) for t in messages.fmt_weekly(picks, today, end_week, future_picks=future)))


if __name__ == "__main__":
    main()
