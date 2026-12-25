"""Scraper asincrono: portale UNICT, Agenda d'Ateneo e sottositi di tutti i dipartimenti.

Pipeline:
  1. per ogni fonte → pagine eventi (/it/eventi, archivio mensile, home discovery) + pagine news filtrate
  2. candidati filtrati per finestra temporale e deduplicati
  3. pagina di dettaglio + PDF allegati (programmi/locandine) [+ vision opzionale]
  4. estrazione programma orario + analisi luogo (geo) e cibo (food) → Event
"""
from __future__ import annotations

import asyncio
import io
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

from . import food, geo
from .config import Settings
from .models import Event
from .sources import ACTIVE_SOURCES, Source, Zone, source_for_url
from .store import Store
from .textutil import find_dates, find_time, fold, squash
from .vision import read_poster, read_poster_openrouter

log = logging.getLogger(__name__)

UA = "VivatParasitusBot/1.0 (+telegram bot; scraping educato 1 volta al giorno)"
SKIP_EXT = re.compile(r"\.(?:pdf|jpe?g|png|gif|webp|docx?|xlsx?|pptx?|zip|xml)$", re.I)
SKIP_HOSTS = (
    "facebook.com", "instagram.com", "twitter.com", "x.com", "linkedin.com", "youtube.com",
    "tiktok.com", "threads.net", "t.me", "2tickets.it", "teatrostabilecatania.it",
    "teatromassimosiracusa.it", "meet.google.com", "teams.microsoft.com", "docs.google.com",
    "studenti.smartedu.unict.it", "docenti.smartedu.unict.it",
)
IMG_EXT = re.compile(r"\.(?:jpe?g|png|webp)(?:\?|$)", re.I)
LISTING_HINT = re.compile(r"(?:^|/)(?:eventi|events|seminari|convegni|agenda|tuttiglieventi)(?:/|$)", re.I)
AGENDA_SKIP_LABELS = {"teatro", "cinema", "musica"}

# Filtro per pagine /it/notizie o /it/news: passano solo conferenze, seminari, workshop o eventi con cibo
EVENT_CUE = re.compile(
    r"\b(?:seminari\w*|convegn\w*|conferenz\w*|conference|congress\w*|workshop|lectio\s+magistralis|"
    r"giornat[ae]\s+di\s+stud\w*|tavola\s+rotonda|inaugurazion\w*|welcome\s+day|open\s+day|career\s+day|"
    r"cerimoni\w*|masterclass|symposium|simposio|colloqui\w*|summer\s+school|winter\s+(?:school|camp)|"
    r"winterlab|coffee[\s\-]?break|rinfresc\w*|aperitiv\w*|apericen\w*|buffet|light[\s\-]?lunch|"
    r"degustazion\w*|brindisi|presentazione\s+del(?:l')?\s*(?:libro|volume))\b"
)
NEWS_NOISE = re.compile(
    r"\b(?:bando|bandi|graduatori\w*|scorrimento|esiti\s+prova|chiusura\s+(?:natalizia|estiva|biblioteca|uffici|locali|generale)|"
    r"prenotazione\s+delle\s+aule|modalita\s+di\s+sosta|scatti\s+(?:stipendiali|biennali)|abbonamento|"
    r"orario\s+lezioni|calendario\s+(?:esami|didattico|corsi)|iscrizioni\s+al\s+master|master\s+di\s+[12])\b"
)

_SCHEDULE_LINE = re.compile(
    r"\b((?:[01]?\d|2[0-3])[:.][0-5]\d(?:\s*[-–—/]\s*(?:[01]?\d|2[0-3])[:.][0-5]\d)?)\s*[:\-–—•|]?\s*([^\n\r]{4,95})"
)
_FOOD_LINE_HINT = re.compile(
    r"coffee|caff|lunch|pranzo|buffet|rinfresc|aperitiv|apericen|brindisi|welcome|benvenuto|accoglienza|registrazion|cocktail|cena|degustazion"
)

MAX_DETAILS_PER_SOURCE = 30
MAX_PDF_BYTES = 6 * 1024 * 1024
MAX_IMG_BYTES = 4 * 1024 * 1024
_ROUTE_SET = {int(z) for z in (Zone.CITTADELLA, Zone.DISCESA, Zone.CENTRO, Zone.BENEDETTINI)}


@dataclass
class Candidate:
    url: str
    title: str
    source: Source
    start: date | None = None
    end: date | None = None
    teaser: str = ""
    from_news: bool = False


@dataclass
class ScrapeReport:
    started: datetime
    duration_s: float = 0.0
    events: int = 0
    new: list[Event] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)


# ── HTTP ────────────────────────────────────────────────────────────────────
class Fetcher:
    def __init__(self, concurrency: int):
        kw = dict(timeout=httpx.Timeout(25, connect=10), follow_redirects=True, headers={"User-Agent": UA})
        self.client = httpx.AsyncClient(**kw)
        self.lenient = httpx.AsyncClient(verify=False, **kw)
        self.sem = asyncio.Semaphore(concurrency)

    async def close(self) -> None:
        await self.client.aclose()
        await self.lenient.aclose()

    async def get(self, url: str, max_bytes: int | None = None) -> httpx.Response | None:
        host = urlparse(url).netloc.lower()
        client = self.client
        for attempt in range(3):
            try:
                async with self.sem:
                    if max_bytes is None:
                        r = await client.get(url)
                    else:
                        async with client.stream("GET", url) as resp:
                            size = int(resp.headers.get("content-length") or 0)
                            if size > max_bytes:
                                return None
                            body = b""
                            async for chunk in resp.aiter_bytes():
                                body += chunk
                                if len(body) > max_bytes:
                                    return None
                            r = httpx.Response(resp.status_code, headers=resp.headers, content=body, request=resp.request)
                if r.status_code >= 500 and attempt < 2:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                return r if r.status_code == 200 else None
            except httpx.ConnectError as exc:
                if "CERTIFICATE_VERIFY_FAILED" in str(exc) and host.endswith("unict.it") and client is self.client:
                    client = self.lenient
                    continue
                if attempt == 2:
                    log.debug("GET %s fallita: %s", url, exc)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt == 2:
                    log.debug("GET %s fallita: %s", url, exc)
            await asyncio.sleep(1.0 * (attempt + 1))
        return None


def decode(r: httpx.Response) -> str:
    try:
        return r.content.decode("utf-8")
    except UnicodeDecodeError:
        return r.content.decode("cp1252", errors="replace")


# ── Parsing elenchi ─────────────────────────────────────────────────────────
def _clean_url(base: str, href: str) -> str | None:
    if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
        return None
    url = urljoin(base, href).split("#")[0]
    if "safelinks.protection.outlook.com" in url:
        inner = parse_qs(urlparse(url).query).get("url", [""])[0]
        url = unquote(inner) if inner else ""
    if not url:
        return None
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if any(host == h or host.endswith("." + h) for h in SKIP_HOSTS):
        return None
    if SKIP_EXT.search(parsed.path):
        return None
    return url


def _span_date(c: Tag, cls: str, today: date) -> date | None:
    el = c.select_one(cls)
    if el:
        ds = find_dates(el.get_text(" ", strip=True), today)
        return ds[0] if ds else None
    return None


def pick_event_date(dates: list[date], today: date) -> date | None:
    if not dates:
        return None
    upcoming = [d for d in dates if today <= d <= today + timedelta(days=365)]
    return min(upcoming) if upcoming else dates[0]


def parse_agenda(html: str, page_url: str, src: Source, today: date) -> list[Candidate]:
    soup = BeautifulSoup(html, "lxml")
    out: list[Candidate] = []
    current: date | None = None
    # 1) /prossimi-eventi.htm
    for el in soup.select("#c .giorno, #c .ev"):
        classes = el.get("class") or []
        if "giorno" in classes:
            a = el.find("a")
            q = parse_qs(urlparse(a["href"]).query) if a and a.get("href") else {}
            try:
                current = date(int(q["anno"][0]), int(q["mese"][0]), int(q["giorno"][0]))
            except (KeyError, ValueError, IndexError):
                ds = find_dates(el.get_text(" ", strip=True), today)
                current = ds[0] if ds else None
            continue
        a = el.select_one("h2 a[href]")
        if not a:
            continue
        label = squash(el.select_one(".label").get_text()) if el.select_one(".label") else ""
        if label.lower() in AGENDA_SKIP_LABELS:
            continue
        url = _clean_url(page_url, a["href"])
        if not url:
            continue
        note = squash(el.select_one(".note").get_text(" ")) if el.select_one(".note") else ""
        ds = find_dates(note, today)
        end = max(ds) if len(ds) > 1 else None
        out.append(Candidate(url, squash(a.get_text(" ")), src, current,
                             end if end and current and end > current else None, note))
    # 2) Homepage di agenda.unict.it (box .he in evidenza e colonna #info_calendario)
    for he in soup.select("#col_sx .he"):
        sez = squash(he.select_one(".sez").get_text()).lower() if he.select_one(".sez") else ""
        if sez in AGENDA_SKIP_LABELS:
            continue
        a = he.select_one(".ha a[href]")
        if not a:
            continue
        url = _clean_url(page_url, a["href"])
        if not url:
            continue
        title = squash(a.get_text(" "))
        note = squash(he.select_one(".ha").get_text(" ")).replace(title, "", 1).strip()
        ds = find_dates(note, today)
        out.append(Candidate(url, title, src, ds[0] if ds else None,
                             max(ds) if len(ds) > 1 else None, note))
    return out


def _title_anchor(c: Tag) -> Tag | None:
    for a in c.select("a[href]"):
        if a.find(["h1", "h2", "h3", "h4", "h5", "h6"]) or (a.parent and a.parent.name in {"h1", "h2", "h3", "h4", "h5", "h6"}):
            return a
    best = None
    for a in c.select("a[href]"):
        t = squash(a.get_text(" "))
        if len(t) >= 12 and (best is None or len(t) > len(squash(best.get_text(" ")))):
            best = a
    return best


def _is_listing_url(url: str) -> bool:
    path = urlparse(url).path.rstrip("/")
    if path in {"", "/it", "/en", "/it/notizie", "/it/news", "/news", "/news-elenco"}:
        return True
    return bool(LISTING_HINT.search(path + "/")) and path.count("/") <= 2 or "tuttiglieventi" in path


def _keep_news_item(title: str, teaser: str) -> bool:
    f = fold(f"{title} {teaser}")
    return bool(EVENT_CUE.search(f)) and not bool(NEWS_NOISE.search(f))


def parse_generic(html: str, page_url: str, src: Source, today: date, is_news: bool = False) -> list[Candidate]:
    soup = BeautifulSoup(html, "lxml")
    for junk in soup.select("nav, header, footer, script, style, .breadcrumb, form, #menu"):
        junk.decompose()
    containers = soup.select(".views-row") or soup.select(".card-body") or soup.select("article")
    out: list[Candidate] = []
    for c in containers:
        a = _title_anchor(c)
        if not a:
            continue
        url = _clean_url(page_url, a.get("href", ""))
        if not url or _is_listing_url(url):
            continue
        title = squash(a.get_text(" "))
        if len(title) < 6:
            continue
        text = squash(c.get_text(" "))
        teaser = text.replace(title, "", 1).strip()[:500]
        if is_news:
            if not _keep_news_item(title, teaser):
                continue
            # Sulle pagine news .date-display-single è la data di pubblicazione, non la data dell'evento!
            # Rimuoviamo l'eventuale data iniziale del post prima di cercare la data della conferenza nel teaser.
            teaser_body = re.sub(r"^\s*(?:[A-Za-zÀ-ÿ]{3},?\s*)?\d{1,2}/\d{1,2}/20\d{2}\s*", "", teaser)
            ds = find_dates(f"{title} {teaser_body}", today)
            start = pick_event_date(ds, today)
            end = None
        else:
            start = _span_date(c, ".date-display-start", today) or _span_date(c, ".date-display-single", today)
            end = _span_date(c, ".date-display-end", today)
            if not start:
                ds = find_dates(text, today)
                start = ds[0] if ds else None
        out.append(Candidate(url, title, src, start, end, teaser, from_news=is_news))
    if not out:
        main = soup.select_one("main, #block-system-main, #content, body")
        for a in (main.select("a[href]") if main else []):
            url = _clean_url(page_url, a["href"])
            title = squash(a.get_text(" "))
            if url and len(title) >= 15 and re.search(
                r"/(?:eventi|events|content|comunicazioni|seminari|news|notizie)/[^/]+", urlparse(url).path, re.I
            ):
                ctx = squash(a.parent.get_text(" ")) if a.parent else title
                if is_news and not _keep_news_item(title, ctx):
                    continue
                ds = find_dates(ctx, today)
                out.append(Candidate(url, title, src, pick_event_date(ds, today) if is_news else (ds[0] if ds else None),
                                     None, ctx[:500], from_news=is_news))
    return out


def discover_listing_pages(html: str, page_url: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    found: list[str] = []
    for a in soup.select("a[href]"):
        url = _clean_url(page_url, a["href"])
        if not url or urlparse(url).netloc.lower() != urlparse(page_url).netloc.lower():
            continue
        path = urlparse(url).path.rstrip("/")
        if path.count("/") <= 3 and LISTING_HINT.search(path + "/") and url not in found:
            found.append(url)
    return found[:4]


# ── Parsing dettaglio ed estrazione programma ───────────────────────────────
@dataclass
class Detail:
    title: str
    text: str
    lines_text: str
    images: list[str]
    pdfs: list[str]


def extract_program(lines_text: str, max_items: int = 6) -> list[str]:
    """Estrae le tappe orarie principali del programma (dando priorità ai momenti di scrocco)."""
    items: list[tuple[bool, int, str]] = []
    seen: set[str] = set()
    for line in (lines_text or "").splitlines():
        line = squash(line)
        if len(line) < 10 or len(line) > 160:
            continue
        m = _SCHEDULE_LINE.search(line)
        if not m:
            continue
        slot, desc = m.group(1).replace(".", ":"), m.group(2).strip(" -–—:;.,")
        if len(desc) < 4 or re.match(r"^\d{4}\b", desc):
            continue
        entry = f"{slot} – {desc[:90]}"
        norm = fold(entry)[:45]
        if norm in seen:
            continue
        seen.add(norm)
        has_food = bool(_FOOD_LINE_HINT.search(fold(desc)))
        items.append((has_food, len(items), entry))
    if len(items) <= max_items:
        return [e for _, _, e in items]
    # Tieni sempre le righe col cibo + inizio/fine del programma in ordine cronologico
    must = {idx for has_food, idx, _ in items if has_food} | {0, len(items) - 1}
    for _, idx, _ in items:
        if len(must) >= max_items:
            break
        must.add(idx)
    return [items[i][2] for i in sorted(must)[:max_items]]


def parse_detail(html: str, url: str) -> Detail:
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.find("h1")
    title = squash(h1.get_text(" ")) if h1 else ""
    for junk in soup.select("nav, header, footer, script, style, noscript, form, .breadcrumb, "
                            ".region-sidebar-first, .sidebar-wrapper, #col_dx, .in_evidenza, #share, #menu"):
        junk.decompose()
    main = None
    for sel in ("#corpo", "#block-system-main", ".region-content", "article", "main", "#col_sx", "#content", "body"):
        main = soup.select_one(sel)
        if main and len(main.get_text(strip=True)) > 40:
            break
    main = main or soup
    lines_text = "\n".join(squash(line) for line in main.get_text("\n").splitlines() if squash(line))[:22000]
    text = squash(lines_text)[:20000]
    images: list[str] = []
    pdfs: list[str] = []
    for tag in main.select("img[src], a[href]"):
        raw = tag.get("src") or tag.get("href") or ""
        full = urljoin(url, raw)
        low = full.lower()
        if low.split("?")[0].endswith(".pdf"):
            if full not in pdfs:
                pdfs.append(full)
        elif IMG_EXT.search(low) and not re.search(r"logo|icon|sprite|banner|social|facebook|twitter|instagram", low):
            if full not in images:
                images.append(full)
    return Detail(title, text, lines_text, images[:3], pdfs[:3])


def pdf_text(data: bytes, max_pages: int = 6) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        raw = "\n".join((p.extract_text() or "") for p in reader.pages[:max_pages])
        return "\n".join(squash(line) for line in raw.splitlines() if squash(line))[:15000]
    except Exception as exc:
        log.debug("PDF illeggibile: %s", exc)
        return ""


# ── Orchestrazione ──────────────────────────────────────────────────────────
class Scraper:
    def __init__(self, settings: Settings, store: Store):
        self.s = settings
        self.store = store

    async def _listing_urls(self, f: Fetcher, src: Source, today: date) -> list[tuple[str, bool]]:
        entries: list[tuple[str, bool]] = [(src.base + p, False) for p in src.paths]
        if src.month_archive:
            nxt = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
            entries += [(f"{src.base}/it/tuttiglieventi/{d:%Y-%m}", False) for d in (today, nxt)]
        if src.discover:
            r = await f.get(src.base + ("/it" if src.kind == "drupal" else "/"))
            if r is not None:
                seen = {u for u, _ in entries}
                for u in discover_listing_pages(decode(r), str(r.url)):
                    if u not in seen:
                        entries.append((u, False))
                        seen.add(u)
        seen = {u for u, _ in entries}
        for np in src.news_paths:
            u = src.base + np
            if u not in seen:
                entries.append((u, True))
                seen.add(u)
        return entries

    async def _scan_source(self, f: Fetcher, src: Source, today: date) -> tuple[list[Candidate], str | None]:
        try:
            entries = await self._listing_urls(f, src, today)
            pages = await asyncio.gather(*(f.get(u) for u, _ in entries))
            cands: list[Candidate] = []
            ok = 0
            for (u, is_news), r in zip(entries, pages):
                if r is None:
                    continue
                ok += 1
                if src.kind == "agenda":
                    cands += parse_agenda(decode(r), str(r.url), src, today)
                else:
                    cands += parse_generic(decode(r), str(r.url), src, today, is_news=is_news)
            return cands, (None if ok else "nessuna pagina raggiungibile")
        except Exception as exc:
            log.exception("Fonte %s in errore", src.code)
            return [], str(exc)[:200]

    async def _detail(self, f: Fetcher, url: str) -> Detail | None:
        cache = self.store.data["detail_cache"].get(url)
        if cache and time.time() - cache.get("ts", 0) < 20 * 3600:
            return Detail(cache.get("title", ""), cache["text"], cache.get("lines_text", cache["text"]),
                          cache.get("images", []), cache.get("pdfs", []))
        r = await f.get(url)
        if r is None:
            return None
        d = parse_detail(decode(r), str(r.url))
        for pdf_url in d.pdfs[:2]:
            pr = await f.get(pdf_url, max_bytes=MAX_PDF_BYTES)
            if pr is not None:
                pt = await asyncio.to_thread(pdf_text, pr.content)
                if pt:
                    d.lines_text += "\n" + pt
                    d.text += "\n[PDF] " + squash(pt)
        self.store.data["detail_cache"][url] = {
            "ts": time.time(), "title": d.title, "text": d.text,
            "lines_text": d.lines_text, "images": d.images, "pdfs": d.pdfs,
        }
        return d

    async def _vision(self, f: Fetcher, images: list[str], budget: list[int]) -> str:
        if not (self.s.openrouter_api_key or self.s.gemini_api_key) or not images:
            return ""
        vc = self.store.data["vision_cache"]
        img = images[0]
        if img in vc:
            return vc[img]
        if budget[0] <= 0:
            return ""
        budget[0] -= 1
        r = await f.get(img, max_bytes=MAX_IMG_BYTES)
        if r is None:
            return ""
        mime = r.headers.get("content-type", "image/jpeg").split(";")[0]
        txt = ""
        if self.s.openrouter_api_key:
            txt = await read_poster_openrouter(
                f.client, self.s.openrouter_api_key, self.s.openrouter_vision_model, r.content, mime
            ) or ""
        if not txt and self.s.gemini_api_key:
            txt = await read_poster(f.client, self.s.gemini_api_key, self.s.gemini_model, r.content, mime) or ""
        vc[img] = txt
        return txt

    async def _build(self, f: Fetcher, c: Candidate, today: date, budget: list[int]) -> Event | None:
        d = await self._detail(f, c.url)
        body = d.text if d else ""
        lines_text = d.lines_text if d else ""
        title = c.title or (d.title if d else "")
        start, end = c.start, c.end
        if not start:
            ds = find_dates(f"{title} {c.teaser} {body[:2500]}", today)
            start = pick_event_date(ds, today) if c.from_news else (ds[0] if ds else None)
        if not start:
            return None
        src = source_for_url(c.url) or c.source
        corpus = f"{title}\n{c.teaser}\n{body}"
        verdict = food.analyze(corpus)
        if verdict.is_non_event:
            return None
        g = geo.classify(title, c.teaser, body, src)

        vision_used = False
        if d and verdict.level != food.CONFIRMED and int(g.zone) in _ROUTE_SET:
            extra = await self._vision(f, d.images, budget)
            if extra:
                vision_used = True
                corpus += "\n" + extra
                lines_text += "\n" + extra
                verdict = food.analyze(corpus)
                g = geo.classify(title, c.teaser, body + "\n" + extra, src)

        return Event(
            url=c.url, title=title, source_code=src.code, source_name=src.name,
            start=start, end=end, time=find_time(f"{c.teaser} {body[:3000]}"),
            teaser=c.teaser[:400], location=g.location, zone=int(g.zone), zone_reason=g.reason,
            online=g.online, food_score=verdict.score, food_level=verdict.level,
            evidence=verdict.evidence[:4], context=verdict.context, negatives=verdict.negatives,
            program=extract_program(lines_text), vision_used=vision_used,
        )

    async def run(self) -> ScrapeReport:
        now = datetime.now(self.s.tz)
        today = now.date()
        horizon = today + timedelta(days=self.s.lookahead_days)
        report = ScrapeReport(started=now)
        t0 = time.monotonic()
        f = Fetcher(self.s.http_concurrency)
        try:
            results = await asyncio.gather(*(self._scan_source(f, s, today) for s in ACTIVE_SOURCES))
            status: dict[str, dict] = {}
            picked: dict[str, Candidate] = {}
            for src, (cands, err) in zip(ACTIVE_SOURCES, results):
                kept = 0
                for c in cands:
                    if c.start and ((c.end or c.start) < today or c.start > horizon):
                        continue
                    if not c.start and kept >= MAX_DETAILS_PER_SOURCE // 2:
                        continue
                    if c.url in picked or kept >= MAX_DETAILS_PER_SOURCE:
                        continue
                    picked[c.url] = c
                    kept += 1
                status[src.code] = {"ok": err is None, "error": err, "found": len(cands), "kept": kept,
                                    "at": now.isoformat()}
                if err:
                    report.errors[src.code] = err
            self.store.data["sources_status"] = status

            budget = [self.s.max_vision_per_run]
            built = await asyncio.gather(*(self._build(f, c, today, budget) for c in picked.values()),
                                         return_exceptions=True)
            events: dict[str, Event] = {}
            for ev in built:
                if isinstance(ev, Exception):
                    log.warning("Evento scartato per errore: %s", ev)
                    continue
                if ev is None or not ev.in_window(today, horizon):
                    continue
                prev = events.get(ev.key)
                if prev is None or (ev.food_score, ev.zone != Zone.FUORI_ROTTA, len(ev.program)) > (
                    prev.food_score, prev.zone != Zone.FUORI_ROTTA, len(prev.program)
                ):
                    events[ev.key] = ev
            report.new = self.store.replace_events(list(events.values()), now)
            report.events = len(events)
        finally:
            await f.close()
        report.duration_s = round(time.monotonic() - t0, 1)
        log.info("Scrape completato: %d eventi (%d nuovi) in %.1fs, errori: %s",
                 report.events, len(report.new), report.duration_s, list(report.errors))
        return report
