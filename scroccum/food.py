"""Il cuore del bot: il Rilevatore di Scrocco™.

Analizza il testo di un evento (pagina + PDF + eventuale lettura della locandina)
e stima se ci sarà cibo, in che momento (inizio / durante / fine) e con che affidabilità.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .textutil import fold, snippet

CONFIRMED, PROBABLE, MAYBE, NOTHING = "CONFERMATO", "PROBABILE", "FORSE", "NIENTE"
LEVEL_RANK = {CONFIRMED: 0, PROBABLE: 1, MAYBE: 2, NOTHING: 3}
LEVEL_EMOJI = {CONFIRMED: "🟢", PROBABLE: "🟡", MAYBE: "🟠", NOTHING: "⚪"}

INIZIO, DURANTE, FINE = "inizio", "durante", "fine"
PHASE_LABEL = {
    INIZIO: "all'inizio (accoglienza)",
    DURANTE: "durante (coffee/lunch break)",
    FINE: "alla fine della conferenza",
}

# (regex sul testo "foldato", etichetta, peso, fase di default, fase_fissa)
FOOD_RULES: list[tuple[re.Pattern, str, int, str, bool]] = [
    (re.compile(p), l, w, ph, fixed) for p, l, w, ph, fixed in [
        (r"coffee[\s\-]?break", "Coffee break", 75, DURANTE, True),
        (r"pausa[\s\-]+caff", "Pausa caffè", 70, DURANTE, True),
        (r"welcome\s+(?:coffee|drink|cocktail|reception|buffet)", "Welcome coffee/drink", 80, INIZIO, True),
        (r"caff[e]\s+di\s+benvenuto|colazione\s+di\s+benvenuto", "Caffè di benvenuto", 80, INIZIO, True),
        (r"light[\s\-]?lunch", "Light lunch", 85, DURANTE, False),
        (r"\b(?:working|buffet|business|social)\s+lunch|\blunch\b(?!\s+break)", "Lunch", 65, DURANTE, False),
        (r"\bbuffet\b", "Buffet", 85, FINE, False),
        (r"\brinfresc", "Rinfresco", 85, FINE, False),
        (r"\baperitiv|\baperitif", "Aperitivo", 80, FINE, False),
        (r"\baperice", "Apericena", 85, FINE, False),
        (r"\bcocktail\b", "Cocktail", 65, FINE, False),
        (r"\bbrindisi\b|\btoast\s+(?:di|for|augurale)\b", "Brindisi", 65, FINE, False),
        (r"\bfinger[\s\-]?food", "Finger food", 80, FINE, False),
        (r"\bcatering\b", "Catering", 75, DURANTE, False),
        (r"\bdegustazion|\btasting\b", "Degustazione", 80, FINE, False),
        (r"\bcena\s+(?:sociale|di\s+gala|conviviale)|\b(?:social|gala|conference)\s+dinner", "Cena sociale", 75, FINE, True),
        (r"\bpranzo\s+(?:offerto|a\s+buffet|di\s+lavoro|conviviale|sociale)", "Pranzo offerto", 85, DURANTE, False),
        (r"\bpausa\s+pranzo|\blunch\s+break", "Pausa pranzo", 35, DURANTE, True),
        (r"\bcolazione\s+(?:di\s+lavoro|offerta)|\bbreakfast\b|\bbrunch\b", "Colazione/Brunch", 70, INIZIO, False),
        (r"\b(?:light\s+)?refreshments?\b", "Refreshments", 75, FINE, False),
        (r"\bmomento\s+conviviale|\bconvivialit", "Momento conviviale", 60, FINE, False),
        (r"\bmerenda\b", "Merenda", 60, DURANTE, False),
        (r"\bpanettone|\bpandoro|\bspumante|\bprosecco|\bbollicine", "Bollicine & dolci", 60, FINE, False),
        (r"\barancin[oi]\b|\bcannol[oi]\b|\bpizz(?:a|ette)\b|\bstreet[\s\-]?food|\bpasticcin[oi]\b|\bcornett[oi]\b", "Prelibatezze sicule", 55, FINE, False),
        (r"\bsnacks?\b|\bstuzzichin", "Snack & stuzzichini", 50, DURANTE, False),
    ]
]

# Indizi di contesto: eventi che statisticamente "offrono" anche se non lo scrivono nel testo HTML.
CONTEXT_RULES: list[tuple[re.Pattern, str, int]] = [(re.compile(p), l, w) for p, l, w in [
    (r"\binaugurazion|\bopening\s+ceremony", "Inaugurazione", 25),
    (r"\bcongress", "Congresso", 25),
    (r"\bconvegn", "Convegno", 20),
    (r"\bconference\b|\bsymposium|\bsimposio", "Conference", 20),
    (r"giornat[ae]\s+di\s+stud", "Giornata di studi", 20),
    (r"\bworkshop", "Workshop", 12),
    (r"\b(?:summer|winter|spring)\s?(?:school|camp|lab)", "School/Camp", 15),
    (r"welcome\s+day|open\s+day|career\s+day", "Welcome/Open day", 18),
    (r"\bcerimoni", "Cerimonia", 15),
    (r"\bpremiazion|\bconsegna\s+(?:dei\s+)?(?:premi|diplomi|targhe)", "Premiazione", 18),
    (r"\bauguri|\bnatalizi|\bscambio\s+di\s+auguri", "Festa/Auguri", 25),
    (r"presentazione\s+del(?:l')?\s*(?:libro|volume)", "Presentazione libro", 10),
    (r"\bfest[ae]\b|\bparty\b", "Festa", 20),
    (r"\bvernissage|\binaugurazione\s+della\s+mostra", "Vernissage", 25),
    (r"\bdottorat|\bphd", "Dottorato", 3),
    (r"\bmasterclass", "Masterclass", 5),
    (r"\bsponsor|\bin\s+collaborazione\s+con\s+\w+\s+(?:s\.?p\.?a|s\.?r\.?l)", "Sponsor aziendale", 10),
]]

# Non-eventi o riunioni chiuse: penalizzano il punteggio e permettono allo scraper di scartarli
NON_EVENT_LABELS = {"Riunione istituzionale", "Servizio, non evento", "Avviso chiusura", "Esami", "Burocrazia"}

NEGATIVE_RULES: list[tuple[re.Pattern, str, int]] = [(re.compile(p), l, w) for p, l, w in [
    (r"consiglio\s+di\s+(?:dipartimento|corso|amministrazione)|commissione\s+paritetica|"
     r"collegio\s+(?:dei\s+)?docenti|\bgiunta\b|\bseduta\s+(?:del|di)\b", "Riunione istituzionale", -70),
    (r"\bsportello\b|\bcounseling\b|help[\s\-]?desk|spazio\s+di\s+ascolto|ricevimento\s+studenti", "Servizio, non evento", -70),
    (r"\bbando\b|\bscadenz|\bgraduatori|\bmanifestazione\s+di\s+interesse", "Burocrazia", -45),
    (r"\bchiusura\s+(?:degli\s+uffici|dei\s+locali|generale|natalizia|estiva|biblioteca)|\bavviso\s+di\s+chiusura", "Avviso chiusura", -70),
    (r"\btirocini\w*\s+curricular|\bstage\s+curricular", "Tirocinio", -35),
    (r"\besami?\s+di\s+(?:laurea|profitto|stato)|\bcalendario\s+esami|\bdiario\s+di\s+esami", "Esami", -45),
]]

_NEGATION = re.compile(
    r"(?:non\s+(?:e|sara|sono|saranno|verra|verranno)\s+(?:\w+\s+){0,2}previst\w*|"
    r"senza|nessun\w*|niente|esclus[oi])\s+(?:\w+\s+){0,3}$"
)

_PHASE_CUES: list[tuple[str, re.Pattern]] = [
    (FINE, re.compile(r"al\s+termine|a\s+seguire|seguira|a\s+conclusione|in\s+chiusura|a\s+chiusura|conclusiv|closing|chiude|saluti\s+finali")),
    (INIZIO, re.compile(r"accoglienza|registrazion|benvenuto|welcome|apertura\s+dei\s+lavori|prima\s+dell'inizio|opening")),
    (DURANTE, re.compile(r"\bpausa\b|\bbreak\b|intervallo|tra\s+le\s+sessioni|met[a]\s+mattinata")),
]
_NEAR_HOUR = re.compile(r"\b(\d{1,2})[:.](\d{2})\b")


@dataclass
class Evidence:
    label: str
    snippet: str
    phase: str
    weight: int

    def to_dict(self) -> dict:
        return {"label": self.label, "snippet": self.snippet, "phase": self.phase, "weight": self.weight}

    @classmethod
    def from_dict(cls, d: dict) -> "Evidence":
        return cls(d["label"], d.get("snippet", ""), d.get("phase", FINE), int(d.get("weight", 0)))


@dataclass
class FoodVerdict:
    score: int = 0
    level: str = NOTHING
    evidence: list[Evidence] = field(default_factory=list)
    context: list[str] = field(default_factory=list)
    negatives: list[str] = field(default_factory=list)

    @property
    def is_non_event(self) -> bool:
        return not self.evidence and any(n in NON_EVENT_LABELS for n in self.negatives)

    @property
    def phases(self) -> list[str]:
        seen: list[str] = []
        for e in sorted(self.evidence, key=lambda e: -e.weight):
            if e.phase not in seen:
                seen.append(e.phase)
        return seen


def _phase_near(folded: str, start: int, end: int, default: str, fixed: bool) -> str:
    if fixed:
        return default
    # Finestra locale stretta (55 char) per non pescare righe successive del programma
    window_a, window_b = max(0, start - 55), min(len(folded), end + 55)
    best: tuple[int, str] | None = None
    for phase, rx in _PHASE_CUES:
        for m in rx.finditer(folded, window_a, window_b):
            dist = min(abs(m.start() - start), abs(m.end() - end))
            if best is None or dist < best[0]:
                best = (dist, phase)
    if best:
        return best[1]
    # Se subito prima c'è un orario del programma (es. "08:45 Buffet", "13:00 Light lunch", "18:30 Aperitivo")
    hm = list(_NEAR_HOUR.finditer(folded, max(0, start - 25), start))
    if hm:
        h = int(hm[-1].group(1))
        if 7 <= h <= 9:
            return INIZIO
        if 10 <= h <= 14:
            return DURANTE
        if 17 <= h <= 22:
            return FINE
    return default


def analyze(text: str) -> FoodVerdict:
    folded = fold(text)
    v = FoodVerdict()

    by_label: dict[str, Evidence] = {}
    for rx, label, weight, phase, fixed in FOOD_RULES:
        for m in rx.finditer(folded):
            if _NEGATION.search(folded[max(0, m.start() - 60):m.start()]):
                continue
            ph = _phase_near(folded, m.start(), m.end(), phase, fixed)
            ev = Evidence(label, snippet(text, m.start(), m.end()), ph, weight)
            if label not in by_label or by_label[label].weight < weight:
                by_label[label] = ev
            break
    v.evidence = sorted(by_label.values(), key=lambda e: -e.weight)

    ctx = 0
    for rx, label, weight in CONTEXT_RULES:
        if rx.search(folded):
            v.context.append(label)
            ctx += weight
    ctx = min(ctx, 45)

    neg = 0
    for rx, label, weight in NEGATIVE_RULES:
        if rx.search(folded):
            v.negatives.append(label)
            neg += weight

    strong = [e for e in v.evidence if e.weight >= 50]
    if v.evidence:
        top = v.evidence[0].weight
        extras = min(5 * (len(v.evidence) - 1), 15)
        score = top + extras + int(ctx * 0.3) + (neg // 2)
    else:
        score = ctx + neg
    v.score = max(0, min(100, score))

    if strong and v.score >= 50:
        v.level = CONFIRMED
    elif v.score >= 25:
        v.level = PROBABLE
    elif v.score >= 10:
        v.level = MAYBE
    else:
        v.level = NOTHING
    return v
