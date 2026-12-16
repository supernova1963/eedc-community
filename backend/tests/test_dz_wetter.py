"""Wetterdienst (``dz/wetterdienst.py``) und Route «Prognose und Wetter im Rückblick» (``api/dz_wetter.py``) — Schritt A6.

SQLite im Speicher, ohne Netz: die Dateien des Deutschen Wetterdienstes sind gestellt (``wetter_gestellt.py``, Werte aus
einer Formel, Stand 20301202, Jahre 1991 bis 2030, Dezember ohne das letzte Jahr). Kein Test erreicht den Vorgabe-Lader
(``conftest.py`` ersetzt ihn durch einen, der wirft); der Schalter steht in den Tests auf ``aus``.

Die Anlagen kommen über ``_anlage`` und den Aufruf ``rufe`` aus ``test_dz_lage.py`` (dieselbe Testwelt, keine
zweite); die Monate liegen fest in 2023 und 2024, damit «laufendes Jahr» am Bestand hängt und nicht am Kalender.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from dz import wetterdienst as wd
import test_dz_lage
import wetter_gestellt as gs
from test_dz_lage import _anlage, _pruefe_form

rufe = test_dz_lage.rufe

JAHR_ZUVOR = [(2023, m) for m in range(1, 13)]
LAUFEND = [(2024, m) for m in range(1, 7)]


async def _zeilen(db) -> int:
    return (await db.execute(select(func.count()).select_from(wd.OeffentlicheReihe))).scalar_one()


# ── Lesen, Prüfen, Abruf ───────────────────────────────────────────────────────────────────────────────


def test_lesen_format_der_quelle():
    """Leerzeichen vor den Werten, Semikolon am Zeilenende, CRLF, Latin-1 in Zeile 1, der laufende Monat fehlt (Dezember
    ohne das letzte Jahr); gespeichert wird ab 1991; «für» in Latin-1 führt nicht zum Fehler. Gegenprobe: eine Datei,
    deren Zeilen einen anderen Monat tragen, wird abgewiesen."""
    roh = gs.datei(wd.SONNENSCHEIN, 6)
    assert b"\r\n" in roh and "für".encode("latin-1") in roh and b";  2" in roh
    stand, werte = wd.lesen(roh, 6)
    assert stand.isoformat() == "2030-12-02"
    nw = gs.spalte("Nordrhein-Westfalen")
    assert werte[("Nordrhein-Westfalen", 2024)] == gs.sonnenschein(nw, 2024, 6)
    assert len(werte) == 17 * 40 and min(j for _, j in werte) == 1991
    _, dezember = wd.lesen(gs.datei(wd.SONNENSCHEIN, 12), 12)
    assert ("Deutschland", 2030) not in dezember and ("Deutschland", 2029) in dezember
    # Monat der Zeile passt nicht zur Datei
    with pytest.raises(wd.Pruefungsfehler, match="Monat 6 in der Datei des Monats 7"):
        wd.lesen(roh, 7)


@pytest.mark.asyncio
async def test_abruf_alles_oder_nichts_gleicher_stand_und_berichtigter_wert(db):
    """Prüfung schlägt fehl (Spalte fehlt · Text statt Zahl · Lücke im Bezugszeitraum) → nichts geschrieben, alte Werte
    bleiben, der Fehler steht an der Quelle · gleicher Stand → eine Anfrage, nichts geschrieben · neuer Stand mit einem
    berichtigten Wert → genau dieser überschrieben, der gehaltene Stand verworfen."""
    erste = await gs.speichern(db)
    assert (erste.neu, erste.geaendert) == (2 * (17 * 40 * 12 - 17), 0)   # 1991–2030, Dezember ohne 2030
    vorher = await _zeilen(db)
    assert vorher == erste.neu
    quelle = await db.get(wd.OeffentlicheQuelle, wd.QUELLE)
    assert quelle.stand.isoformat() == "2030-12-02" and quelle.letzter_fehler is None

    # Gleicher Stand: eine Anfrage, nichts geschrieben.
    lader = gs.Lader(gs.dateien())
    gleich = await wd.abrufen(db, lader)
    assert (gleich.ausgang, gleich.anfragen, len(lader.anfragen), await _zeilen(db)) == ("unveraendert", 1, 1, vorher)

    neu = "20301203"
    nw = gs.spalte("Nordrhein-Westfalen")
    faelle = {
        "Spalte fehlt": dict(spalten=tuple("Saar" if s == "Saarland" else s for s in wd.SPALTEN)),
        "kein Zahlenwert": dict(aendern=lambda j, i, t: "abc" if (j, i) == (2024, nw) else t),
        "Lücke im Bezugszeitraum": dict(aendern=lambda j, i, t: "" if (j, i) == (2000, nw) else t),
    }
    for satz, je_datei in faelle.items():
        inhalte = gs.dateien(stand=neu)
        adresse = wd.adressen()[17][2]   # Temperatur Juni: der Fehler steht in einer späteren Datei
        inhalte[adresse] = gs.datei(wd.TEMPERATUR, 6, stand=neu, **je_datei)
        aus = await wd.abrufen(db, gs.Lader(inhalte))
        assert aus.ausgang == "fehler" and satz in aus.fehler and "tm_06" in aus.fehler, aus
        await db.refresh(quelle)
        assert satz in quelle.letzter_fehler and quelle.stand.isoformat() == "2030-12-02"
        assert await _zeilen(db) == vorher
    # Gegenprobe: dieselben Dateien ohne den Fehler werden geschrieben — ein berichtigter Wert wird überschrieben.
    reihen_vorher = await wd.lade_reihen(db)
    inhalte = gs.dateien(stand=neu)
    adresse = wd.adressen()[5][2]   # Sonnenschein Juni
    inhalte[adresse] = gs.datei(wd.SONNENSCHEIN, 6, stand=neu,
                                aendern=lambda j, i, t: "999.00" if (j, i) == (2024, nw) else t)
    aus = await wd.abrufen(db, gs.Lader(inhalte))
    assert (aus.ausgang, aus.anfragen, aus.neu, aus.geaendert) == ("neu", 24, 0, 1)
    await db.refresh(quelle)
    assert quelle.stand.isoformat() == "2030-12-03" and quelle.letzter_fehler is None
    reihen = await wd.lade_reihen(db)
    assert reihen is not reihen_vorher   # verworfen und neu geladen
    assert reihen.wert(wd.SONNENSCHEIN, "Nordrhein-Westfalen", (2024, 6)) == 999.0
    assert reihen_vorher.wert(wd.SONNENSCHEIN, "Nordrhein-Westfalen", (2024, 6)) == gs.sonnenschein(nw, 2024, 6)


@pytest.mark.asyncio
async def test_kein_test_erreicht_den_vorgabe_lader_und_schalter_aus(db, monkeypatch):
    """Ohne Lader ruft ``abrufen`` den Vorgabe-Lader — in den Tests einer, der wirft (``conftest.py``); der Fehler steht an
    der Quelle, nichts geschrieben. Mit ``DZ_WETTERDIENST_ABRUF=aus`` startet keine Aufgabe; Gegenprobe ``an`` mit
    gestelltem Lader: die Aufgabe ruft ab, ein zweiter Start am selben Tag nicht."""
    aus = await wd.abrufen(db)
    assert aus.ausgang == "fehler" and "VorgabeLaderErreicht" in aus.fehler
    assert await _zeilen(db) == 0

    @asynccontextmanager
    async def sitzungen():
        yield db

    lader = gs.Lader(gs.dateien())
    monkeypatch.setenv("DZ_WETTERDIENST_ABRUF", "aus")
    assert not wd.abruf_an()
    async with wd.hintergrund(sitzungen, lader, warten_s=0) as aufgabe:
        await asyncio.sleep(0.05)
        assert aufgabe is None
    assert lader.anfragen == []

    # Der fehlgeschlagene Abruf oben zählt als Prüfung: vor 23 Stunden ist nichts fällig, vor 25 Stunden schon.
    quelle = await db.get(wd.OeffentlicheQuelle, wd.QUELLE)
    quelle.zuletzt_geprueft = wd._jetzt() - timedelta(hours=23)
    await db.commit()
    assert not await wd.faellig(db)
    quelle.zuletzt_geprueft = wd._jetzt() - timedelta(hours=25)
    await db.commit()
    assert await wd.faellig(db)
    monkeypatch.setenv("DZ_WETTERDIENST_ABRUF", "an")
    assert wd.abruf_an()
    fertig = asyncio.Event()
    original = wd.abrufen

    async def abrufen_und_melden(*args, **kwargs):
        try:
            return await original(*args, **kwargs)
        finally:
            fertig.set()

    monkeypatch.setattr(wd, "abrufen", abrufen_und_melden)
    async with wd.hintergrund(sitzungen, lader, warten_s=0) as aufgabe:
        assert aufgabe is not None
        await asyncio.wait_for(fertig.wait(), timeout=30)   # die Aufgabe nutzt die Sitzung des Tests: hier nur warten
    assert len(lader.anfragen) == 24 and await _zeilen(db) > 0
    assert aufgabe.cancelled()
    # Neustart am selben Tag: die letzte Prüfung steht in der Tabelle — keine zweite Anfrage.
    async with wd.hintergrund(sitzungen, lader, warten_s=0):
        await asyncio.sleep(0.05)
    assert len(lader.anfragen) == 24
    assert not await wd.faellig(db)


def test_zuordnung_eigene_gemeinsame_keine_reihe():
    """13 Länder mit eigener Reihe · BE, HB, HH gemeinsam · ohne Region «Deutschland» · AT, CH, IT, XX ohne Reihe."""
    assert len(wd.EIGENE) == 13 and set(wd.SPALTE_JE_REGION.values()) <= set(wd.SPALTEN)
    assert wd.spalte_fuer("BE") == "Brandenburg/Berlin"
    assert wd.spalte_fuer("HH") == wd.spalte_fuer("HB") == "Niedersachsen/Hamburg/Bremen"
    assert wd.spalte_fuer("TH") == "Thueringen" and wd.spalte_fuer(None) == wd.DEUTSCHLAND
    for r in ("AT", "CH", "IT", "XX", "uebrige"):
        assert wd.reihe_ausgabe(r) == {"reihe": None, "gemeinsam": False, "ohne_reihe": True}
    assert wd.reihe_ausgabe("HH") == {"reihe": "Niedersachsen/Hamburg/Bremen", "gemeinsam": True, "ohne_reihe": False}
    assert wd.reihe_ausgabe("NW")["gemeinsam"] is False


@pytest.mark.asyncio
async def test_mittel_prozent_und_abweichung(db):
    """Mittel 1991–2020 je Region, Kalendermonat und Reihe; Prozent = Stunden ÷ Mittel, über mehrere Monate Σ ÷ Σ, nur
    über Monate mit Wert; Abweichung der Temperatur = Wert − Mittel. Gerundet: Stunden und Grad eine Stelle, Prozent keine."""
    await gs.speichern(db)
    reihen = await wd.lade_reihen(db)
    i = gs.spalte("Hessen")
    assert reihen.mittel(wd.SONNENSCHEIN, "Hessen", 3) == gs.mittel_sonnenschein(i, 3)
    assert reihen.sonnenschein_im_monat("Hessen", (2024, 3)) == {
        "stunden": gs.sonnenschein(i, 2024, 3), "mittel": gs.mittel_sonnenschein(i, 3),
        "prozent": round(100 * gs.sonnenschein(i, 2024, 3) / gs.mittel_sonnenschein(i, 3))}
    t = reihen.temperatur_im_monat("Hessen", (2024, 3))
    assert t == {"grad": round(gs.temperatur(i, 2024, 3), 1), "mittel": round(gs.mittel_temperatur(i, 3), 1),
                 "abweichung": round(gs.temperatur(i, 2024, 3) - gs.mittel_temperatur(i, 3), 1)}
    ueber = reihen.sonnenschein_ueber("Hessen", [(2030, 10), (2030, 11), (2030, 12)])   # Dezember 2030 fehlt
    summe = sum(gs.sonnenschein(i, 2030, m) for m in (10, 11))
    mittel = sum(gs.mittel_sonnenschein(i, m) for m in (10, 11))
    assert ueber == {"stunden": summe, "mittel": mittel, "prozent": round(100 * summe / mittel),
                     "monate_gezaehlt": 2, "von": "2030-10", "bis": "2030-11"}
    # Σ ÷ Σ, nicht das Mittel der Monatsprozente (Gegenprobe: beide verschieden).
    je_monat = [100 * gs.sonnenschein(i, 2030, m) / gs.mittel_sonnenschein(i, m) for m in (10, 11)]
    assert round(sum(je_monat) / 2, 3) != round(100 * summe / mittel, 3)
    assert reihen.sonnenschein_ueber(None, [(2024, 1)]) is None
    assert reihen.sonnenschein_ueber("Hessen", [(2030, 12)]) is None


# ── Route und Blöcke ───────────────────────────────────────────────────────────────────────────────────


async def _welt(db):
    """2023 ganz und 2024 Januar bis Juni (Ende 2024-06, nicht vorläufig). Lücken so gestellt, dass zwei Anlagen nur einen
    Teil der Monate tragen (HE2 ohne März, BY ohne Soll im Februar); Jahres-Soll so, dass die Hochrechnung eine Anlage ohne
    Jahres-Soll zeigt."""
    def monate(ertrag, soll, *, ohne=(), soll_none=()):
        return {m: {"ertrag_kwh": ertrag, "soll_ertrag_kwh": None if m in soll_none else soll}
                for m in [*JAHR_ZUVOR, *LAUFEND] if m not in ohne}

    await _anlage(db, region="NW", kwp=10.0, soll_jahr_kwh=1200.0, monate=monate(100.0, 80.0))   # H 132
    await _anlage(db, region="NW", kwp=10.0, soll_jahr_kwh=1000.0, monate=monate(120.0, 80.0))   # H 124
    await _anlage(db, region="NW", kwp=10.0, soll_jahr_kwh=400.0, monate=monate(100.0, 80.0))    # Rest negativ
    await _anlage(db, region="HE", kwp=20.0, monate=monate(200.0, 200.0))                         # ohne Jahres-Soll
    await _anlage(db, region="HE", kwp=20.0, soll_jahr_kwh=2400.0, monate=monate(200.0, 200.0, ohne=[(2024, 3)]))
    await _anlage(db, region="BE", kwp=5.0, soll_jahr_kwh=600.0, monate=monate(50.0, 40.0))       # H 132
    await _anlage(db, region="AT", kwp=10.0, soll_jahr_kwh=1200.0, monate=monate(100.0, 100.0))   # H 120
    await _anlage(db, region="BY", kwp=10.0, soll_jahr_kwh=1200.0, monate=monate(100.0, 80.0, soll_none=[(2024, 2)]))


def _sd(region_spalte: str, m) -> dict:
    i = gs.spalte(region_spalte)
    s, mi = gs.sonnenschein(i, *m), gs.mittel_sonnenschein(i, m[1])
    return {"stunden": s, "mittel": mi, "prozent": round(100 * s / mi)}


@pytest.mark.asyncio
async def test_route_wetter_quelle_fehlt_regionen_jahr_hochrechnung_und_laender(db, rufe, monkeypatch):
    """Ohne gespeicherte Werte ``fehlt`` mit 200, alles aus Anlagen steht da · Liste der Regionen nur mit Reihe, eine
    gewählte Region ohne Reihe zusätzlich (der gewählte Wert bleibt in seiner Liste) · Teil «Jahr» (Gernot 16.12.2026):
    jede Anlage zählt in ihren Monaten, die Kurven sind die laufende Summe der Monats-Mediane, ein Monat unter der
    Mindestgruppe macht seinen und jeden späteren Punkt ``unter_mindestgruppe`` · Hochrechnung im laufenden Jahr auf den
    Werten der Fläche (negativer Rest: kein Wert), im abgeschlossenen Jahr keine · Spalte «Ertrag gegen Soll» je Land ·
    Region ohne Reihe (AT) und mit gemeinsamer (BE)."""
    await _welt(db)
    fehlt = await rufe("", "wetter")
    assert fehlt.status_code == 200
    d = fehlt.json()
    assert d["quelle"]["status"] == "fehlt" and d["quelle"]["stand"] is None and d["quelle"]["name"] == wd.NAME
    assert all(z["sonnenschein"] is None and z["temperatur"] is None for z in d["monate"])
    assert d["jahr"]["sonnenschein"] is None and d["jahr"]["ertrag_gegen_soll"]["n"] == 8
    assert all(z["sonnenschein"] is None for z in d["laender"]["zeilen"])

    await gs.speichern(db)
    d = (await rufe("", "wetter")).json()
    assert _pruefe_form(d) > 20
    assert d["quelle"] == {"name": "Deutscher Wetterdienst", "lizenz": "CC BY 4.0", "adresse": wd.ADRESSE,
                           "stand": "2030-12-02", "abgerufen": d["quelle"]["abgerufen"], "status": "ok"}
    assert d["filter"]["optionen"]["regionen"] == ["BE", "BY", "HE", "NW"]   # ohne AT
    assert d["filter"]["z"] == "2024-06" and "g" not in d["filter"]
    # Werte der Reihe tragen nie n oder status der Antwortform.
    for z in d["monate"]:
        assert not {"n", "status"} & set(z["sonnenschein"]) and not {"n", "status"} & set(z["temperatur"])

    # sonne_und_ertrag und monate: ohne Region «Deutschland», je Monat bis zum jüngsten Monat der Seite.
    su = d["sonne_und_ertrag"]
    assert (su["reihe"], su["gemeinsam"], su["ohne_reihe"], su["jahr"]) == ("Deutschland", False, False, 2024)
    assert [z["monat"] for z in su["monate"]] == [f"2024-{m:02d}" for m in range(1, 7)]
    assert su["monate"][5]["sonnenschein"] == _sd("Deutschland", (2024, 6))
    assert su["monate"][0]["ertrag_gegen_soll"]["n"] == 8   # BY ohne Soll im Februar zählt im Januar mit
    assert su["monate"][1]["ertrag_gegen_soll"]["n"] == 7 and su["monate"][2]["ertrag_gegen_soll"]["n"] == 7
    assert d["monate"][5]["ertrag_je_kwp"]["n"] == 8 and d["monate"][2]["ertrag_je_kwp"]["n"] == 7

    # Teil «Jahr»: Januar bis Juni; jede Anlage zählt in den Monaten, deren Zeile Ertrag und Soll trägt — HE2 (ohne März) und
    # BY (ohne Soll im Februar) zählen in ihren Monaten und in «anlagen».
    j = d["jahr"]
    assert (j["von"], j["bis"], j["anlagen"]["n"]) == ("2024-01", "2024-06", 8)
    assert [p["ertrag_je_kwp"]["n"] for p in j["aufgelaufen"]] == [8, 7, 7, 8, 8, 8]
    # Monats-Median Ertrag 10, Soll 8 kWh/kWp in jedem Monat — laufende Summe; ein Punkt ist ein Wert ohne Lage.
    assert [p["ertrag_je_kwp"]["wert"] for p in j["aufgelaufen"]] == [10, 20, 30, 40, 50, 60]
    assert [p["soll_je_kwp"]["wert"] for p in j["aufgelaufen"]] == [8, 16, 24, 32, 40, 48]
    assert j["aufgelaufen"][5]["ertrag_je_kwp"] == {"wert": 60, "n": 8, "status": "ok"}
    # Ertrag gegen Soll: je Anlage Σ ÷ Σ über ihre Monate (Regel 20) — 100 · 100 · 100 · 125 · 125 · 125 · 125 · 150.
    assert (j["ertrag_gegen_soll"]["wert"], j["ertrag_gegen_soll"]["n"]) == (125.0, 8)
    assert (j["soll_jahr_je_kwp"]["wert"], j["soll_jahr_je_kwp"]["n"]) == (120, 7)   # HE1 ohne Jahres-Soll
    # Hochrechnung auf den Werten der Fläche: 60 + (Median Jahres-Soll 120 − 48) = 132, n = Anlagen mit Jahres-Soll.
    assert j["hochrechnung"] == {"abgeleitet": True, "lage": {"wert": 132, "n": 7, "status": "ok"}}

    # HE: HE1 (jeder Monat) und HE2 (ohne März). Kurve = Summe der Monats-Mediane 10 · 10 · 10 (nur HE1) · 10 · 10 · 10 = 60;
    # der Median der Summen je Anlage wäre (60 + 50) / 2 = 55.
    he = (await rufe("?r=HE", "wetter")).json()["jahr"]
    assert he["anlagen"]["n"] == 2 and [p["ertrag_je_kwp"]["n"] for p in he["aufgelaufen"]] == [2, 2, 1, 2, 2, 2]
    assert he["aufgelaufen"][5]["ertrag_je_kwp"]["wert"] == 60 and he["aufgelaufen"][5]["soll_je_kwp"]["wert"] == 60
    assert he["hochrechnung"]["lage"] == {"wert": 120, "n": 1, "status": "ok"}   # 60 + (120 − 60), nur HE2 mit Jahres-Soll
    from statistics import median

    from dz import bestand as bestand_modul
    bestand_modul.zuruecksetzen()
    b = await bestand_modul.lade_bestand(db)
    summen = [sum(z.ertrag_kwh for m, z in b.je_anlage[aid].items() if m in LAUFEND) / b.anlagen[aid].kwp
              for aid in b.anlagen if b.anlagen[aid].region == "HE"]
    assert sorted(summen) == [50.0, 60.0] and median(summen) == 55 != he["aufgelaufen"][5]["ertrag_je_kwp"]["wert"]

    # Mindestgruppe zwei: der März (nur HE1) liegt darunter — sein Punkt und jeder spätere tragen keinen Wert, die
    # Hochrechnung auch nicht; Januar und Februar bleiben.
    from dz import gruppen
    monkeypatch.setattr(gruppen, "MINDESTGRUPPE", 2)
    he2 = (await rufe("?r=HE", "wetter")).json()["jahr"]
    assert [p["ertrag_je_kwp"].get("wert") for p in he2["aufgelaufen"]] == [10, 20, None, None, None, None]
    assert all(p["soll_je_kwp"] == {"status": "unter_mindestgruppe"} for p in he2["aufgelaufen"][2:])
    assert he2["hochrechnung"]["lage"] == {"status": "unter_mindestgruppe"} and he2["anlagen"]["n"] == 2
    monkeypatch.setattr(gruppen, "MINDESTGRUPPE", 1)

    # Gegenprobe: mit der Auswahl «Ertrag und Soll in jedem Monat» fielen HE2 und BY heraus — der Test bemerkt es.
    import api.dz_wetter as dw
    from dz.seite import ertrag_und_soll_im_monat
    monkeypatch.setattr(dw, "ertrag_und_soll_im_monat",
                        lambda b, aid, m: all(ertrag_und_soll_im_monat(b, aid, x) for x in LAUFEND))
    assert (await rufe("", "wetter")).json()["jahr"]["anlagen"]["n"] == 6
    monkeypatch.setattr(dw, "ertrag_und_soll_im_monat", ertrag_und_soll_im_monat)
    summe = sum(_sd("Deutschland", m)["stunden"] for m in LAUFEND)
    mittel = sum(_sd("Deutschland", m)["mittel"] for m in LAUFEND)
    assert j["sonnenschein"] == {"stunden": summe, "mittel": mittel, "prozent": round(100 * summe / mittel),
                                 "monate_gezaehlt": 6, "von": "2024-01", "bis": "2024-06"}

    # Länder: 13 eigene, BE (gemeinsam, im Bestand), Deutschland; HH nicht im Bestand → keine Zeile.
    la = d["laender"]
    assert la["monat"] == "2024-06"
    regionen = [z["region"] for z in la["zeilen"]]
    assert regionen == sorted([*wd.EIGENE, "BE"]) + [None]
    je = {z["region"]: z for z in la["zeilen"]}
    assert je["BE"]["gemeinsam"] is True and je["BE"]["reihe"] == "Brandenburg/Berlin"
    assert je["HE"]["sonnenschein"] == _sd("Hessen", (2024, 6))
    assert (je["NW"]["ertrag_gegen_soll"]["wert"], je["NW"]["ertrag_gegen_soll"]["n"]) == (125.0, 3)
    assert je["HE"]["ertrag_gegen_soll"]["n"] == 2 and je["SL"]["ertrag_gegen_soll"] == {"status": "unter_mindestgruppe"}
    assert (je[None]["ertrag_gegen_soll"]["n"], je[None]["reihe"], je[None]["gewaehlt"]) == (7, "Deutschland", True)
    assert not any(z["gewaehlt"] for z in la["zeilen"] if z["region"] is not None)

    # Region mit gemeinsamer Reihe; die Länder-Liste hängt nicht an r, die gewählte Region ist markiert.
    be = (await rufe("?r=BE", "wetter")).json()
    assert (be["sonne_und_ertrag"]["reihe"], be["sonne_und_ertrag"]["gemeinsam"]) == ("Brandenburg/Berlin", True)
    assert be["monate"][5]["sonnenschein"] == _sd("Brandenburg/Berlin", (2024, 6))
    assert [z["region"] for z in be["laender"]["zeilen"]] == regionen
    assert [z["region"] for z in be["laender"]["zeilen"] if z["gewaehlt"]] == ["BE"]
    assert be["jahr"]["hochrechnung"]["lage"]["n"] == 1

    # Region ohne Reihe: 200, alles aus Anlagen steht da, die Reihe trägt ohne_reihe.
    at = await rufe("?r=AT", "wetter")
    assert at.status_code == 200
    at = at.json()
    assert at["sonne_und_ertrag"]["ohne_reihe"] is True and at["sonne_und_ertrag"]["reihe"] is None
    assert all(z["sonnenschein"] is None and z["temperatur"] is None for z in at["monate"])
    assert at["jahr"]["sonnenschein"] is None and at["jahr"]["hochrechnung"]["lage"]["wert"] == 120
    assert at["monate"][0]["ertrag_gegen_soll"]["wert"] == 100.0
    # Der gewählte Wert bleibt in seiner Liste: AT nur, wenn gewählt — an seinem Platz in der Reihe der Regionen.
    assert at["filter"]["optionen"]["regionen"] == ["AT", "BE", "BY", "HE", "NW"]
    assert "AT" not in (await rufe("?r=BE", "wetter")).json()["filter"]["optionen"]["regionen"]
    # Gegenprobe: ohne die Regel (gewählte Region ignoriert) fehlt AT — der Test bemerkt es.
    alt = dw.regionen_mit_reihe
    monkeypatch.setattr(dw, "regionen_mit_reihe", lambda bestand, opt, gewaehlt=None: alt(bestand, opt))
    assert "AT" not in (await rufe("?r=AT", "wetter")).json()["filter"]["optionen"]["regionen"]
    monkeypatch.setattr(dw, "regionen_mit_reihe", alt)
    assert (await rufe("?r=ZZ", "wetter")).status_code == 422
    assert (await rufe("?g=bis-10", "wetter")).json()["filter"]["optionen"]["regionen"] == ["BE", "BY", "HE", "NW"]

    # Abgeschlossenes Jahr: keine Hochrechnung; Januar bis Dezember; Länder-Monat ist der jüngste mit Wert.
    v = (await rufe("?z=2023", "wetter")).json()
    assert v["jahr"]["hochrechnung"] is None and v["jahr"]["bis"] == "2023-12" and v["jahr"]["anlagen"]["n"] == 8
    assert v["laender"]["monat"] == "2023-12" and len(v["monate"]) == 12
    assert (await rufe("?z=12m", "wetter")).json()["laender"]["monat"] == "2024-06"

    # Negativer Rest: NW mit Jahres-Soll 400 kWh (40 je kWp) bei aufgelaufenem Soll 48 — keine Hochrechnung, nichts auf
    # null gesetzt; vorher 60 + (100 − 48) = 112.
    nw = (await rufe("?r=NW", "wetter")).json()["jahr"]
    assert nw["hochrechnung"]["lage"] == {"wert": 112, "n": 3, "status": "ok"}
    from sqlalchemy import update

    from models import Anlage
    await db.execute(update(Anlage).where(Anlage.region == "NW").values(soll_jahr_kwh=400.0))
    await db.commit()
    nw = (await rufe("?r=NW", "wetter")).json()["jahr"]
    assert nw["aufgelaufen"][5]["soll_je_kwp"]["wert"] == 48 and nw["soll_jahr_je_kwp"]["wert"] == 40
    assert nw["hochrechnung"] == {"abgeleitet": True, "lage": {"status": "unter_mindestgruppe"}}


@pytest.mark.asyncio
async def test_sonnenschein_auf_lage_und_photovoltaik(db, rufe):
    """«Lage»: je Region mit Reihe Stunden und Prozent über die Monate des Zeitraums, dazu «Deutschland» (Monat, zwölf
    Monate, «Gesamt» — eine Regel). «Photovoltaik»: Sonnenjahr Januar bis zum Ende für die gewählte Region, sonst
    «Deutschland»; Region ohne Reihe ``ohne_reihe``. Beide Antworten tragen ``quelle``."""
    await _welt(db)
    ohne = (await rufe("", "lage")).json()
    assert ohne["quelle"]["status"] == "fehlt" and ohne["sonnenschein"]["deutschland"] is None
    await gs.speichern(db)
    lage = (await rufe("", "lage")).json()
    assert lage["quelle"]["status"] == "ok"
    s = lage["sonnenschein"]
    # jede Region mit Reihe, auch ohne Anlage (HB, HH, SN …); AT hat keine Reihe und fehlt
    assert [z["region"] for z in s["regionen"]] == sorted(wd.SPALTE_JE_REGION) and len(s["regionen"]) == 16
    hb = {z["region"]: z for z in s["regionen"]}["HB"]
    assert hb["reihe"] == "Niedersachsen/Hamburg/Bremen" and hb["gemeinsam"] is True and hb["sonnenschein"]["stunden"] > 0
    nw = {z["region"]: z for z in s["regionen"]}["NW"]
    assert nw["reihe"] == "Nordrhein-Westfalen" and nw["gemeinsam"] is False
    assert nw["sonnenschein"] == {**_sd("Nordrhein-Westfalen", (2024, 6)), "monate_gezaehlt": 1,
                                  "von": "2024-06", "bis": "2024-06"}
    zwoelf = (await rufe("?z=12m&r=AT", "lage")).json()["sonnenschein"]
    assert zwoelf["deutschland"]["monate_gezaehlt"] == 12 and zwoelf["deutschland"]["von"] == "2023-07"
    gesamt = (await rufe("?z=gesamt", "lage")).json()["sonnenschein"]["deutschland"]
    assert (gesamt["monate_gezaehlt"], gesamt["von"], gesamt["bis"]) == (18, "2023-01", "2024-06")

    pv = (await rufe("?r=NW", "photovoltaik")).json()
    assert pv["quelle"]["stand"] == "2030-12-02"
    summe = sum(_sd("Nordrhein-Westfalen", m)["stunden"] for m in LAUFEND)
    mittel = sum(_sd("Nordrhein-Westfalen", m)["mittel"] for m in LAUFEND)
    assert pv["sonnenschein"] == {"reihe": "Nordrhein-Westfalen", "gemeinsam": False, "ohne_reihe": False, "jahr": 2024,
                                  "sonnenjahr": {"stunden": summe, "mittel": mittel, "prozent": round(100 * summe / mittel),
                                                 "monate_gezaehlt": 6, "von": "2024-01", "bis": "2024-06"}}
    assert (await rufe("", "photovoltaik")).json()["sonnenschein"]["reihe"] == "Deutschland"
    assert (await rufe("?z=2023", "photovoltaik")).json()["sonnenschein"]["sonnenjahr"]["monate_gezaehlt"] == 12
    at = (await rufe("?r=AT", "photovoltaik")).json()["sonnenschein"]
    assert at["ohne_reihe"] is True and at["sonnenjahr"] is None
