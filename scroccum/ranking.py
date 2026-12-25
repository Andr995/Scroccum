"""La Scala dello Scrocco: prima Cittadella e il cibo vero, poi giù fino ai Benedettini. Mai RG/SR."""
from __future__ import annotations

from datetime import date

from .food import CONFIRMED, LEVEL_RANK, PROBABLE
from .models import Event
from .sources import ROUTE, Zone

_ROUTE_INT = {int(z) for z in ROUTE}


def recommendations(events: list[Event], a: date, b: date,
                    levels: tuple[str, ...] = (CONFIRMED, PROBABLE)) -> list[Event]:
    """Eventi consigliabili ordinati secondo la Scala dello Scrocco:

    1. Livello di certezza cibo (CONFERMATO prima di PROBABILE)
    2. Priorità geografica rigorosa:
         🏰 Cittadella → ⬇️ Discesa → 🏛️ Centro → ⛪ Benedettini
    3. Ricchezza dello scrocco (-food_score) e data più vicina (start)
    Mai fuori rotta, mai online, MAI Ragusa o Siracusa.
    """
    pool = [e for e in events
            if e.zone in _ROUTE_INT and not e.online and e.food_level in levels and e.in_window(a, b)]
    return sorted(pool, key=lambda e: (LEVEL_RANK[e.food_level], e.zone, -e.food_score, e.start))


def route_events(events: list[Event], a: date, b: date) -> list[Event]:
    """Tutti gli eventi sulla rotta (anche senza cibo), ordinati da Cittadella ai Benedettini."""
    pool = [e for e in events if e.zone in _ROUTE_INT and not e.online and e.in_window(a, b)]
    return sorted(pool, key=lambda e: (e.zone, e.start, -e.food_score))


def is_recommendable(e: Event) -> bool:
    return e.zone in _ROUTE_INT and not e.online and e.zone != int(Zone.VIETATO)
