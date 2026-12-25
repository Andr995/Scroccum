"""Geolocalizzazione testuale: dove si mangia? Cittadella > discesa > centro > Benedettini."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .sources import Source, Zone
from .textutil import fold, squash

PLACE_RULES: list[tuple[Zone, re.Pattern, str]] = [(z, re.compile(p), n) for z, p, n in [
    (Zone.BENEDETTINI,
     r"benedettin|piazza\s+dante|auditorium\s+(?:giancarlo\s+)?de\s+carlo|coro\s+di\s+notte|refettorio\s+(?:piccolo|grande)",
     "Monastero dei Benedettini"),
    (Zone.CITTADELLA,
     r"cittadella|via\s+s(?:anta|\.)\s*sofia|torre\s+biologica|policlinico|rodolico|polo\s+tecnologico|"
     r"cus\s+catania|valdisavoia|aula\s+magna\s+(?:del\s+)?(?:dmi|dieei|dicar|dfa|dsf|di3a|biometec|ingegneria)",
     "Cittadella Universitaria"),
    (Zone.DISCESA,
     r"corso\s+italia|villa\s+san\s+saverio|scuola\s+superiore\s+di\s+catania|orto\s+botanico|"
     r"via\s+androne|palazzo\s+delle\s+scienze|villa\s+citelli|via\s+empodocle",
     "Zona C.so Italia / S. Saverio"),
    (Zone.CENTRO,
     r"palazzo\s+centrale|piazza\s+universita|villa\s+cerami|palazzo\s+sangiuliano|via\s+vittorio\s+emanuele|"
     r"crociferi|palazzo\s+ingrassia|via\s+biblioteca|chiesa\s+della\s+purita|auditorium\s+(?:enzo\s+)?zappala|"
     r"rettorato|palazzo\s+boscarino|via\s+gallo|palazzo\s+pedagaggi|palazzo\s+gravina|via\s+gravina|via\s+ofelia",
     "Centro storico"),
]]

# Luoghi cittadini chiaramente esterni alle sedi della rotta universitaria
EXTERNAL_VENUE = re.compile(
    r"\b(?:istituto\s+scolastico|museo\s+diocesano|teatro\s+(?:stabile|massimo|sangiorgi|ambasciatori)|"
    r"sala\s+(?:de\s+curtis|verga|lomax)|galleria\s+d'arte\s+moderna|le\s+ciminiere|centro\s+fieristico|"
    r"castello\s+ursino|palazzo\s+biscari)\b"
)

BANNED = re.compile(r"\b(ragusa|siracusa|ortigia|ibla|modica|comiso|scicli)\b|\((rg|sr)\)|\b(?:97100|96100)\b")

# Evita falsi positivi sui cognomi siciliani dei docenti (es. "Prof. Maria Alessandra Ragusa", "Prof. Modica")
PERSON_PREFIX = re.compile(
    r"\b(?:prof(?:\.?\s*ssa)?|dott(?:\.?\s*ssa)?|dr|ing|avv|arch|sig(?:\.?\s*ra)?|"
    r"relator[ei]|docent[ei]|rettor[ei]|prorettor\w*|direttor\w*|a\s+cura\s+di)\b[^,;\n()]{0,38}$"
)

# Indizi espliciti che il nome che segue è una città/sede e non un cognome
CITY_BEFORE = re.compile(
    r"(?:presso(?:\s+la\s+sede\s+di)?|(?:nella\s+)?sede\s+di|sds\s+(?:di\s+)?|"
    r"struttura\s+didattica\s+speciale\s+di|polo\s+(?:didattico\s+)?di|campus\s+di|"
    r"comune\s+di|citta\s+di|provincia\s+di|trasferta\s+a|(?<![.\w])(?:a|in|at))\s+$"
)
CITY_AFTER = re.compile(r"^\s*(?:,\s*\d{1,2}\s+[a-z]+|\((?:rg|sr)\)|-\s*(?:aula|sede|palazzo|ex\b))")

ONLINE = re.compile(
    r"\bonline\b|\bon-line\b|google\s+meet|microsoft\s+teams|\bsu\s+teams\b|\bsu\s+zoom\b|"
    r"\bwebinar\b|\bin\s+streaming\b|diretta\s+streaming|\bmeet\.google|\bda\s+remoto\b"
)
# Nota: mai usare "e\s+online" perché fold("è online") -> "e online"!
PRESENZA = re.compile(
    r"\bin\s+presenza\b|modalita\s+(?:mista|ibrida)|\bibrid[oa]\b|anche\s+(?:online|in\s+streaming|da\s+remoto)"
)

_LOC_EXTRACT = re.compile(
    r"(?:presso|nell['’]\s?|nella\s+|nel\s+|in\s+aula|aula\s+magna|auditorium)[^.;\n]{3,95}", re.I
)


@dataclass
class GeoVerdict:
    zone: Zone
    reason: str
    location: str
    online: bool


_LOC_TRIM = re.compile(
    r",\s+(?:cerimonia|lectio|seminario|convegno|conferenza|evento|incontro|conversazione|tavola\s+rotonda|si\s+terr|con\s+l['’])",
    re.I,
)


def extract_location(text: str) -> str:
    m = _LOC_EXTRACT.search(text[:3000])
    if not m:
        return ""
    loc = squash(m.group(0))
    loc = _LOC_TRIM.split(loc, maxsplit=1)[0].rstrip(" ,;:-")
    return loc[:110]


def _find_places(folded_text: str) -> list[tuple[int, Zone, str]]:
    hits: list[tuple[int, Zone, str]] = []
    for zone, rx, name in PLACE_RULES:
        m = rx.search(folded_text)
        if m:
            hits.append((m.start(), zone, name))
    hits.sort()
    return hits


def _is_banned_city(f_full: str, f_head_len: int, has_catania_hit: bool) -> str | None:
    for m in BANNED.finditer(f_full):
        before = f_full[max(0, m.start() - 50):m.start()]
        if PERSON_PREFIX.search(before):
            continue
        after = f_full[m.end():m.end() + 35]
        label = (m.group(1) or m.group(2) or "RG/SR").upper()
        in_head = m.start() < f_head_len
        as_city = bool(CITY_BEFORE.search(before) or CITY_AFTER.search(after) or m.group(2))
        if in_head or as_city or not has_catania_hit:
            return label.title()
    return None


def classify(title: str, teaser: str, body: str, source: Source | None) -> GeoVerdict:
    head = f"{title}\n{teaser}"
    full = f"{head}\n{body[:4000]}"
    f_head, f_full = fold(head), fold(full)
    location = extract_location(f"{teaser}\n{body}") or extract_location(title)

    # 1) Luoghi nel titolo/teaser hanno priorità (evita che un calendario pregresso nel body sposti l'evento)
    head_hits = _find_places(f_head)
    body_hits = head_hits or _find_places(f_full)

    # 2) Ragusa / Siracusa: VIETATE
    banned_city = _is_banned_city(f_full, len(f_head), bool(body_hits))
    if banned_city:
        return GeoVerdict(Zone.VIETATO, f"sede a {banned_city}: troppo lontano", location, False)

    # 3) Se il teaser indica esplicitamente una sede esterna non-UNICT (es. scuola, teatro, museo)
    if not head_hits and EXTERNAL_VENUE.search(f_head):
        return GeoVerdict(Zone.FUORI_ROTTA, "sede cittadina esterna alla rotta UNICT", location, False)

    # 4) Online puro → niente cibo fisico da scroccare
    online = bool(ONLINE.search(f_full)) and not PRESENZA.search(f_full) and not body_hits
    if online:
        return GeoVerdict(Zone.ONLINE, "evento solo online", location, True)

    if body_hits:
        _, zone, name = body_hits[0]
        return GeoVerdict(zone, name, location, False)
    if source is not None and source.zone not in (Zone.FUORI_ROTTA, Zone.VIETATO):
        return GeoVerdict(source.zone, f"sede del dipartimento {source.code.upper()}", location, False)
    return GeoVerdict(Zone.FUORI_ROTTA, "luogo non sulla rotta / sconosciuto", location, False)
