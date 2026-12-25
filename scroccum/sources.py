"""Registro delle fonti (portale UNICT, Agenda e sottositi di tutti i dipartimenti).

La "rotta dello scrocco" parte dalla Cittadella Universitaria (via S. Sofia) e
scende verso il centro fino al Monastero dei Benedettini, che è il limite massimo.
Ragusa e Siracusa sono VIETATE: troppo lontane dalla sede principale.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from urllib.parse import urlparse


class Zone(IntEnum):
    CITTADELLA = 1    # Cittadella Universitaria / via S. Sofia / Policlinico / Torre Biologica
    DISCESA = 2       # Villa San Saverio, Corso Italia, Orto Botanico, Via Androne
    CENTRO = 3        # Palazzo Centrale, Villa Cerami, via Vittorio Emanuele, via Biblioteca
    BENEDETTINI = 4   # Monastero dei Benedettini / Piazza Dante: ultimo avamposto
    FUORI_ROTTA = 8   # Catania fuori rotta o luogo esterno non universitario
    ONLINE = 9        # Nessun panino passa da Teams o Meet
    VIETATO = 99      # Ragusa / Siracusa: MAI


ROUTE: tuple[Zone, ...] = (Zone.CITTADELLA, Zone.DISCESA, Zone.CENTRO, Zone.BENEDETTINI)

ZONE_LABEL: dict[Zone, str] = {
    Zone.CITTADELLA: "🏰 Cittadella",
    Zone.DISCESA: "⬇️ In discesa (C.so Italia / S. Saverio)",
    Zone.CENTRO: "🏛️ Centro",
    Zone.BENEDETTINI: "⛪ Benedettini",
    Zone.FUORI_ROTTA: "🧭 Fuori rotta",
    Zone.ONLINE: "💻 Online",
    Zone.VIETATO: "🚫 Vietato (RG/SR)",
}


@dataclass(frozen=True)
class Source:
    code: str
    name: str
    base: str
    zone: Zone
    kind: str = "drupal"                      # drupal | agenda | generic
    paths: tuple[str, ...] = ("/it/eventi",)  # pagine dedicate a eventi/seminari
    news_paths: tuple[str, ...] = ("/it/notizie",)  # pagine news (filtrate solo per conferenze/seminari)
    excluded: bool = False
    month_archive: bool = True                # Drupal: /it/tuttiglieventi/YYYY-MM
    discover: bool = True                     # scopre altri link eventi/seminari nella home del sottosito
    extra_hosts: tuple[str, ...] = field(default_factory=tuple)

    @property
    def host(self) -> str:
        return urlparse(self.base).netloc.lower()


def _d(code: str, name: str, zone: Zone, **kw) -> Source:
    return Source(code=code, name=name, base=f"https://www.{code}.unict.it", zone=zone, **kw)


SOURCES: tuple[Source, ...] = (
    # ── Portale centrale UNICT e Agenda d'Ateneo ────────────────────────────
    Source("unict", "Portale UNICT", "https://www.unict.it", Zone.FUORI_ROTTA,
           paths=(), news_paths=("/it/news",), month_archive=False, discover=False),
    Source("agenda", "Agenda UNICT", "https://www.agenda.unict.it", Zone.FUORI_ROTTA, kind="agenda",
           paths=("/prossimi-eventi.htm", "/"), news_paths=(), month_archive=False, discover=False),

    # ── 1. Cittadella Universitaria (PRIORITÀ MASSIMA) ──────────────────────
    _d("dmi", "Matematica e Informatica", Zone.CITTADELLA, paths=("/it/eventi", "/it/seminari")),
    _d("dfa", "Fisica e Astronomia", Zone.CITTADELLA, paths=("/it/eventi", "/it/eventi/seminars")),
    _d("dsc", "Scienze Chimiche", Zone.CITTADELLA),
    _d("dieei", "Ingegneria Elettrica, Elettronica e Informatica", Zone.CITTADELLA),
    _d("dicar", "Ingegneria Civile e Architettura", Zone.CITTADELLA),
    _d("di3a", "Agricoltura, Alimentazione e Ambiente", Zone.CITTADELLA),
    _d("dsf", "Scienze del Farmaco e della Salute", Zone.CITTADELLA, news_paths=("/it/news",)),
    _d("biometec", "Scienze Biomediche e Biotecnologiche", Zone.CITTADELLA),
    _d("gfingrassia", "Scienze Mediche, Chirurgiche e Tecn. Avanzate", Zone.CITTADELLA),
    _d("chirmed", "Chirurgia generale e Specialità medico-chirurgiche", Zone.CITTADELLA),
    _d("medclin", "Medicina Clinica e Sperimentale", Zone.CITTADELLA),
    _d("medicina", "Scuola \"Facoltà di Medicina\"", Zone.CITTADELLA,
       paths=(), news_paths=("/it/notizie",), month_archive=False),

    # ── 2. In discesa (Villa S. Saverio / Corso Italia / Via Androne) ───────
    Source("ssc", "Scuola Superiore di Catania", "https://ssc.unict.it", Zone.DISCESA, kind="generic",
           paths=("/agenda-ssc/",), news_paths=("/news-elenco/", "/news/"), month_archive=False),
    _d("dei", "Economia e Impresa", Zone.DISCESA, news_paths=("/comunicazioni/home",)),
    _d("dsbga", "Scienze Biologiche, Geologiche e Ambientali", Zone.DISCESA),

    # ── 3. Centro storico (Palazzo Centrale / Villa Cerami / Purità) ────────
    _d("lex", "Giurisprudenza", Zone.CENTRO, news_paths=()),
    _d("dsps", "Scienze Politiche e Sociali", Zone.CENTRO, paths=("/it/Dipartimento/Eventi", "/it/eventi")),
    _d("disfor", "Scienze della Formazione", Zone.CENTRO, news_paths=("/it/news",)),

    # ── 4. Monastero dei Benedettini (LIMITE MASSIMO DELLA ROTTA) ───────────
    _d("disum", "Scienze Umanistiche", Zone.BENEDETTINI),
    _d("italstra", "Scuola di Lingua Italiana per Stranieri", Zone.BENEDETTINI,
       paths=(), news_paths=("/it/news",), month_archive=False),

    # ── Sedi decentrate VIETATE: MAI consigliate, nemmeno scrapate ──────────
    _d("architettura", "SDS Architettura (Siracusa)", Zone.VIETATO, excluded=True),
    _d("sdsragusa", "SDS Lingue e Letterature Straniere (Ragusa)", Zone.VIETATO, excluded=True),
)

ACTIVE_SOURCES: tuple[Source, ...] = tuple(s for s in SOURCES if not s.excluded)
_BY_HOST = {s.host: s for s in SOURCES}
_BY_HOST.update({s.host.removeprefix("www."): s for s in SOURCES})


def source_for_url(url: str) -> Source | None:
    host = urlparse(url).netloc.lower()
    return _BY_HOST.get(host) or _BY_HOST.get(host.removeprefix("www."))


def source_by_code(code: str) -> Source | None:
    return next((s for s in SOURCES if s.code == code), None)
