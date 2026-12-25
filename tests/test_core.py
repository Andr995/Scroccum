from datetime import date

from scroccum import BOT_NAME, food, geo, messages
from scroccum.models import Event
from scroccum.ranking import recommendations
from scroccum.scraper import _keep_news_item, extract_program, pick_event_date
from scroccum.sources import SOURCES, Zone, source_by_code
from scroccum.textutil import find_dates, find_time, fold

TODAY = date(2026, 12, 25)


def test_bot_name():
    assert BOT_NAME == "Vivat parasitus, Deus eum benedicat!"


def test_fold_keeps_length():
    s = "Venerdì 15 gennaio alle 9:30 – “Città”"
    assert len(fold(s)) == len(s)
    assert "venerdi" in fold(s)


def test_dates_and_time():
    assert find_dates("05/10/2026 to 08/10/2026", TODAY) == [date(2026, 10, 5), date(2026, 10, 8)]
    assert find_dates("Mer 13 Gennaio, auditorium", TODAY) == [date(2027, 1, 13)]
    assert find_dates("Lunedì 14 dicembre 2026", TODAY) == [date(2026, 12, 14)]
    assert find_time("Venerdì 15 gennaio alle 9:30, online") == "09:30"
    assert find_time("alle ore 15.30 presso") == "15:30"
    assert pick_event_date([date(2026, 12, 18), date(2027, 1, 15)], TODAY) == date(2027, 1, 15)


def test_food_confirmed_with_phases_and_narrow_window():
    v = food.analyze(
        "Convegno internazionale. 09:00 Registrazione e welcome coffee. "
        "11:00 Coffee break. 13:00 Lunch. 14:30 Sessione II. 17:30 Closing remarks e rinfresco."
    )
    assert v.level == food.CONFIRMED
    labels = {e.label: e.phase for e in v.evidence}
    assert labels["Welcome coffee/drink"] == food.INIZIO
    assert labels["Coffee break"] == food.DURANTE
    assert labels["Lunch"] == food.DURANTE
    assert labels["Rinfresco"] == food.FINE


def test_food_negation():
    v = food.analyze("Seminario. Non è previsto alcun rinfresco.")
    assert v.level != food.CONFIRMED


def test_food_probable_from_context():
    v = food.analyze("Inaugurazione dell'anno accademico e convegno di studi")
    assert v.level == food.PROBABLE


def test_non_events_flagged():
    for txt in [
        "Consiglio di Dipartimento - 15/12/2026 Aula Magna",
        "Collegio docenti dottorato di ricerca in Giurisprudenza",
        "Counseling psicologico - Spazio di ascolto per studenti",
        "Avviso di chiusura natalizia dei locali",
    ]:
        v = food.analyze(txt)
        assert v.level == food.NOTHING
        assert v.is_non_event


def test_pizza_not_piazza():
    assert food.analyze("Piazza Università").level == food.NOTHING


def test_geo_banned_cities_vs_professor_surnames():
    # Veri eventi a Ragusa e Siracusa -> SEMPRE VIETATO
    g = geo.classify("Giornata di Studio LA GESTIONE DEI RISCHI COSTIERI Ragusa, 19 Luglio 2026", "", "", source_by_code("dicar"))
    assert g.zone == Zone.VIETATO
    g = geo.classify("Workshop di Architettura", "", "Il workshop si terrà presso la sede di Siracusa, Ortigia.", source_by_code("dmi"))
    assert g.zone == Zone.VIETATO
    assert source_by_code("architettura").excluded
    assert source_by_code("sdsragusa").excluded

    # Cognome di docente (es. Prorettrice Prof. Maria Alessandra Ragusa) -> NON deve bandire un evento in Cittadella!
    g = geo.classify(
        "Drug development: from discovery to market",
        "Cittadella Universitaria",
        "9:30 a.m. Prof. Maria Alessandra Ragusa - Deputy Rector, Cittadella Universitaria Via S. Sofia",
        source_by_code("dsf"),
    )
    assert g.zone == Zone.CITTADELLA


def test_geo_places_and_external_venue():
    assert geo.classify("X", "", "presso l'Auditorium Giancarlo De Carlo del Monastero dei Benedettini", None).zone == Zone.BENEDETTINI
    assert geo.classify("X", "", "Aula 3, Cittadella Universitaria, via Santa Sofia 64", None).zone == Zone.CITTADELLA
    assert geo.classify("X", "", "nell'aula magna del Palazzo Centrale", None).zone == Zone.CENTRO
    assert geo.classify("X", "", "nessun luogo", source_by_code("dfa")).zone == Zone.CITTADELLA
    # Sede esterna nel teaser non deve essere sovrascritta da incontri passati nel body
    g = geo.classify(
        "Poveri, ma belli?",
        "Giovedì 14 gennaio alle 16:30 (Istituto scolastico “Maria Ausiliatrice”)",
        "Incontro precedente: 15 dicembre Aula Magna del Palazzo Centrale",
        source_by_code("agenda"),
    )
    assert g.zone == Zone.FUORI_ROTTA


def test_geo_online_even_with_accented_e_online():
    g = geo.classify("Gemini Academy", "online su Google Meet", "L'iniziativa è rivolta ai docenti ed è online.", source_by_code("agenda"))
    assert g.online and g.zone == Zone.ONLINE
    g = geo.classify("Seminario", "in presenza e online su Teams", "Aula Magna Cittadella", None)
    assert not g.online and g.zone == Zone.CITTADELLA


def test_news_filter_and_program_extraction():
    assert _keep_news_item('Seminario "Basi metaboliche"', "Mercoledì alle 12:00 in Aula Magna")
    assert not _keep_news_item("Pubblicazione bando DR n. 4572 per n. 1 borsa di ricerca", "")
    assert not _keep_news_item("Chiusura natalizia 2026 ufficio della didattica", "")

    prog = extract_program("09:00 Registrazione e welcome coffee\n09:30 Apertura lavori\n11:15 - 11:45 Coffee break\n13:00 Light lunch")
    assert len(prog) == 4
    assert any("Coffee break" in p for p in prog)


def _ev(title, zone, level, score, d=date(2026, 12, 28)):
    return Event(
        url="https://www.dmi.unict.it/it/eventi/" + title,
        title=title, source_code="dmi", source_name="DMI", start=d, zone=int(zone),
        food_level=level, food_score=score,
        program=["09:00 – Welcome coffee", "11:00 – Coffee break", "13:00 – Light lunch"],
    )


def test_ladder_cittadella_first_then_down_to_benedettini_never_far():
    evs = [
        _ev("bened", Zone.BENEDETTINI, food.CONFIRMED, 95),
        _ev("citta_top", Zone.CITTADELLA, food.CONFIRMED, 85),
        _ev("citta_low", Zone.CITTADELLA, food.CONFIRMED, 70),
        _ev("discesa", Zone.DISCESA, food.CONFIRMED, 90),
        _ev("centro", Zone.CENTRO, food.CONFIRMED, 99),
        _ev("citta_prob", Zone.CITTADELLA, food.PROBABLE, 40),
        _ev("ragusa", Zone.VIETATO, food.CONFIRMED, 100),
        _ev("online", Zone.ONLINE, food.CONFIRMED, 100),
        _ev("fuori", Zone.FUORI_ROTTA, food.CONFIRMED, 100),
    ]
    order = [e.title for e in recommendations(evs, date(2026, 12, 25), date(2026, 12, 31))]
    assert order == ["citta_top", "citta_low", "discesa", "centro", "bened", "citta_prob"]


def test_weekly_message_contains_liturgy_and_program():
    ev = _ev("Convegno AI alla Cittadella", Zone.CITTADELLA, food.CONFIRMED, 88)
    msgs = messages.fmt_weekly([ev], date(2026, 12, 25), date(2026, 12, 31))
    full = "\n".join(msgs)
    assert "SCROCCO DELLA SETTIMANA" in full
    assert "Vivat parasitus, Deus eum benedicat!" in full
    assert "Programma della conferenza" in full
    assert "Coffee break" in full
    assert len(SOURCES) >= 22

    ai_msgs = messages.fmt_weekly([ev], date(2026, 12, 25), date(2026, 12, 31), ai_verdict="Gloria al buffet!")
    assert "Gloria al buffet!" in "\n".join(ai_msgs)
