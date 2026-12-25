"""Modello dati dell'evento."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .food import NOTHING, Evidence
from .sources import Zone
from .textutil import fold, squash


@dataclass
class Event:
    url: str
    title: str
    source_code: str
    source_name: str
    start: date | None
    end: date | None = None
    time: str | None = None
    teaser: str = ""
    location: str = ""
    zone: int = int(Zone.FUORI_ROTTA)
    zone_reason: str = ""
    online: bool = False
    food_score: int = 0
    food_level: str = NOTHING
    evidence: list[Evidence] = field(default_factory=list)
    context: list[str] = field(default_factory=list)
    negatives: list[str] = field(default_factory=list)
    program: list[str] = field(default_factory=list)
    vision_used: bool = False
    first_seen: str = ""

    @property
    def key(self) -> str:
        t = "".join(ch for ch in fold(self.title) if ch.isalnum())[:60]
        return f"{t}|{self.start.isoformat() if self.start else '?'}"

    @property
    def phases(self) -> list[str]:
        out: list[str] = []
        for e in sorted(self.evidence, key=lambda e: -e.weight):
            if e.phase not in out:
                out.append(e.phase)
        return out

    def in_window(self, a: date, b: date) -> bool:
        if not self.start:
            return False
        return (self.end or self.start) >= a and self.start <= b

    def to_dict(self) -> dict:
        return {
            "url": self.url, "title": self.title, "source_code": self.source_code,
            "source_name": self.source_name,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "time": self.time, "teaser": self.teaser, "location": self.location,
            "zone": int(self.zone), "zone_reason": self.zone_reason, "online": self.online,
            "food_score": self.food_score, "food_level": self.food_level,
            "evidence": [e.to_dict() for e in self.evidence], "context": self.context,
            "negatives": self.negatives, "program": self.program,
            "vision_used": self.vision_used, "first_seen": self.first_seen,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Event":
        return cls(
            url=d["url"], title=squash(d["title"]), source_code=d["source_code"],
            source_name=d.get("source_name", d["source_code"]),
            start=date.fromisoformat(d["start"]) if d.get("start") else None,
            end=date.fromisoformat(d["end"]) if d.get("end") else None,
            time=d.get("time"), teaser=d.get("teaser", ""), location=d.get("location", ""),
            zone=int(d.get("zone", Zone.FUORI_ROTTA)), zone_reason=d.get("zone_reason", ""),
            online=bool(d.get("online")), food_score=int(d.get("food_score", 0)),
            food_level=d.get("food_level", NOTHING),
            evidence=[Evidence.from_dict(e) for e in d.get("evidence", [])],
            context=list(d.get("context", [])), negatives=list(d.get("negatives", [])),
            program=list(d.get("program", [])),
            vision_used=bool(d.get("vision_used")), first_seen=d.get("first_seen", ""),
        )
