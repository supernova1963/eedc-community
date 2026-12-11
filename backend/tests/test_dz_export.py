"""Offene Daten (``api/dz_export.py``) — «Community-Site: Neu», Schritt A7, Punkt 9 bis 11.

Dieselbe Testwelt wie ``test_dz_lage.py`` (SQLite im Speicher, ``_anlage`` und der Vorschau-Aufruf ``rufe`` von dort).
Die Prüfzeile des Schritts: **keine Zeile ohne Anlage · jede Zeile trägt ihre Anlagenzahl · keine Kennung · keine Zeile
aus Region und Größe zugleich · jeder Wert gleich dem der Seiten-Route für dieselbe Auswahl** — je mit Gegenprobe im
selben Test. Dazu: eine Zeile aus einer Anlage ohne «mittlere Hälfte», CSV und JSON mit denselben Zeilen, Kopfzeile und
Schutz der Felder, 404, der Puffer rechnet einmal je Bestand, die Schwellen gesetzt → die Felder folgen.

Die Anlagen liegen in den jüngsten abgeschlossenen Monaten (der Jahresertrag aus ``core/spez_ertrag`` braucht einen
Monat im letzten Jahr); alle Zahlen sind erfunden.
"""
from __future__ import annotations

import csv
import io
import json
import re

import pytest
from sqlalchemy import select

import test_dz_lage
from api import dz_export
from dz import bestand, gruppen
from models import Anlage
from test_dz_lage import _anlage, _letzte_monate, _t

rufe = test_dz_lage.rufe

ZAHLEN = {"median", "durchschnitt", "unteres_viertel", "oberes_viertel", "summe", "anteil", "anlagen", "hochgerechnet"}


async def _welt(db) -> list[tuple[int, int]]:
    """NW 5 Anlagen (10 kWp, Ertrag 100 bis 140 kWh, 13 Monate, eine auch im jüngsten) · HE 3 (20 kWp, die drei Monate
    vor dem jüngsten, mit Jahres-Soll: hochgerechnet) · BY 1 (12,5 kWp, unverwechselbar, 14 Monate). Der jüngste Monat
    trägt 2 von 9 Anlagen des Vormonats: vorläufig."""
    m = _letzte_monate(14)
    for i in range(5):
        monate = m[:13] + (m[13:] if i == 0 else [])
        await _anlage(db, region="NW", kwp=10.0, speicher_kwh=10.0, soll_jahr_kwh=9000.0,
                      monate={x: dict(ertrag_kwh=100.0 + 10 * i, soll_ertrag_kwh=90.0, autarkie_prozent=50.0 + i)
                              for x in monate})
    for _ in range(3):
        await _anlage(db, region="HE", kwp=20.0, speicher_kwh=20.0, soll_jahr_kwh=20000.0, hat_waermepumpe=True,
                      monate={x: dict(ertrag_kwh=300.0, soll_ertrag_kwh=250.0, autarkie_prozent=60.0)
                              for x in m[10:13]})
    await _anlage(db, region="BY", kwp=12.5, speicher_kwh=9.9, soll_jahr_kwh=12000.0, hat_eauto=True,
                  monate={x: dict(ertrag_kwh=1234.5, soll_ertrag_kwh=1000.0, autarkie_prozent=33.3) for x in m})
    return m


def _csv_zeilen(inhalt: bytes) -> tuple[str, list[str], list[dict]]:
    """Kommentar, Spalten und Zeilen einer CSV-Datei, Felder in den Typen der JSON-Fassung."""
    text = inhalt.decode("utf-8")
    kommentar, _, rest = text.partition("\n")
    leser = csv.reader(io.StringIO(rest, newline=""))
    spalten = next(leser)

    def wert(spalte: str, feld: str):
        if feld == "":
            return None
        if spalte in ZAHLEN:
            return json.loads(feld)
        return {"true": True, "false": False}.get(feld, feld) if spalte == "vorlaeufig" else feld

    return kommentar, spalten, [{s: wert(s, f) for s, f in zip(spalten, z)} for z in leser]


async def _beide(rufe, name: str) -> tuple[list[dict], dict, bytes]:
    csv_ = await rufe(f"/{name}.csv", "export")
    js = await rufe(f"/{name}.json", "export")
    assert csv_.status_code == js.status_code == 200, name
    _, _, zeilen = _csv_zeilen(csv_.content)
    return zeilen, js.json(), csv_.content


class _Routen:
    """Antworten der Seiten-Routen je Abfrage (jede Abfrage einmal)."""

    def __init__(self, rufe):
        self.rufe, self.antworten = rufe, {}

    async def __call__(self, route: str, **param) -> dict:
        query = "?" + "&".join(f"{k}={v}" for k, v in param.items() if v is not None)
        if (route, query) not in self.antworten:
            antwort = await self.rufe(query, route)
            assert antwort.status_code == 200, (route, query)
            self.antworten[(route, query)] = antwort.json()
        return self.antworten[(route, query)]


def _zelle(monate: list[dict], monat: str) -> dict:
    return next((z for z in monate if z["monat"] == monat), {"status": "fehlt"})


async def _form_der_route(routen: _Routen, datei: str, z: dict) -> tuple[dict, str]:
    """Die Antwortform der Seiten-Route für die Auswahl einer Zeile und wie die Zeile sie liest (``lage``/``summe``/…)."""
    r = z["gruppe"] if z["gruppenart"] == "region" else None
    g = z["gruppe"] if z["gruppenart"] == "groesse" else None
    k = z["kennzahl"]
    if datei == "jahresertrag":
        return (await routen("photovoltaik", r=r, g=g))["kennzahlen"]["jahresertrag"], "jahresertrag"
    if datei == "anlagen":
        lage = await routen("lage", r=r, g=g)
        teil = {"anlagen": ("summe", lage["summen"]["anlagen"]), "leistung": ("summe", lage["summen"]["kwp"]),
                "speicher": ("summe", lage["summen"]["speicher_kwh"]),
                "speicher_je_anlage": ("lage", lage["summen"]["speicher_kwh_median"]),
                "leistung_je_anlage": ("lage", (await routen("photovoltaik", r=r, g=g))["kennzahlen"]["kwp"])}
        if k.startswith("ausstattung_"):
            return lage["ausstattung"][k.removeprefix("ausstattung_")], "anteil"
        art, form = teil[k]
        return form, art
    m = z["monat"]
    if k == "ertrag_je_kwp":
        return _zelle((await routen("lage", z=m, r=r, g=g))["jahresgang"]["monate"], m), "lage"
    if k == "ertrag_gegen_soll":
        return _zelle((await routen("photovoltaik", r=r, g=g))["ertrag_gegen_soll"]["monate"], m), "lage"
    if k == "dach_ertrag_je_kwp":
        monate = (await routen("balkonkraftwerk", z=m))["balkon_gegen_dach"]["monate"]
        return _zelle([{"monat": x["monat"], **x["dach"]} for x in monate], m), "lage"
    if k.startswith("autarkie_speicher_je_kwp_"):
        linien = (await routen("speicher", z=m))["autarkie_nach_speicher"]["linien"]
        linie = next(x for x in linien if x["klasse"] == k.removeprefix("autarkie_speicher_je_kwp_"))
        return _zelle(linie["monate"], m), "lage"
    raise AssertionError(f"Kennzahl ohne Vergleich im Test: {k}")


def _gleich(z: dict, form: dict, art: str) -> bool:
    if art == "jahresertrag":
        # Nachtrag 2: kein hochgerechneter Wert → 0 (bei Mindestgruppe 1 heißt «kein Wert» genau 0).
        hoch = form["davon_hochgerechnet"].get("wert", 0 if gruppen.MINDESTGRUPPE <= 1 else None)
        return _gleich(z, form["lage"], "lage") and z["hochgerechnet"] == hoch
    if "wert" not in form:
        return False
    if art == "summe":
        return (z["summe"], z["anlagen"]) == (form["wert"], form["n"])
    if art == "anteil":
        return (z["anteil"], z["anlagen"]) == (form["wert"], form["n"])
    return (z["median"], z["durchschnitt"], z["unteres_viertel"], z["oberes_viertel"], z["anlagen"]) == (
        form["wert"], form["mittelwert"], form.get("q1"), form.get("q3"), form["n"])


async def _abweichungen(routen: _Routen, datei: str, zeilen: list[dict]) -> list[str]:
    aus = []
    for z in zeilen:
        form, art = await _form_der_route(routen, datei, z)
        if not _gleich(z, form, art):
            aus.append(f"{datei} {z} ≠ {form}")
    return aus


def _kennungen_im_text(text: str, kennungen: list[str]) -> int:
    return sum(text.count(k) for k in kennungen)


@pytest.mark.asyncio
async def test_pruefzeile_der_offenen_daten_gegen_die_seiten_routen(db, rufe):
    """Die fünf Teile der Prüfzeile an allen drei Dateien, je mit Gegenprobe; dazu vorläufig, eine Zeile aus einer Anlage
    und CSV = JSON."""
    m = await _welt(db)
    kennungen = list((await db.execute(select(Anlage.anlage_hash))).scalars())
    routen = _Routen(rufe)
    regionen, klassen = {"BY", "HE", "NW"}, {"bis-10", "10-15", "ueber-15"}
    alle_zeilen = {}
    for name in dz_export.DATEIEN:
        zeilen, js, roh = await _beide(rufe, name)
        alle_zeilen[name] = zeilen
        # CSV und JSON tragen dieselben Zeilen und Spalten.
        assert js["spalten"] == list(dz_export.SPALTEN[name]) and js["zeilen"] == zeilen, name
        assert zeilen, name
        # Jede Zeile trägt ihre Anlagenzahl, keine Zeile ohne Anlage.
        assert all(isinstance(z["anlagen"], int) and z["anlagen"] >= gruppen.MINDESTGRUPPE for z in zeilen), name
        # Keine Zeile aus Region und Größe zugleich, keine «übrige»: genau die Gruppen der Filterzeile.
        assert {(z["gruppenart"], z["gruppe"]) for z in zeilen} <= {
            ("alle", None), *(("region", r) for r in regionen), *(("groesse", k) for k in klassen)}, name
        # Keine Kennung im Text der Datei — Gegenprobe: eine hineingesetzte wird gefunden.
        for text in (roh.decode("utf-8"), json.dumps(js)):
            assert _kennungen_im_text(text, kennungen) == 0, name
            assert _kennungen_im_text(text + kennungen[3], kennungen) == 1
        # Jeder Wert gleich dem der Seiten-Route für dieselbe Auswahl — Gegenprobe: ein verschobener Wert fällt auf.
        assert await _abweichungen(routen, name, zeilen) == [], name
        falsch = dict(zeilen[-1], anlagen=zeilen[-1]["anlagen"] + 1)
        assert len(await _abweichungen(routen, name, [falsch])) == 1, name

    monate = alle_zeilen["monate"]
    ertrag = [z for z in monate if z["kennzahl"] == "ertrag_je_kwp"]
    # Zeilen «Monat × Gruppe»: alle 14 · NW 14, HE 3, BY 14 · Klassen 14, 14, 3 — keine Gruppe ohne Anlage im Monat.
    assert [len([z for z in ertrag if z["gruppenart"] == a]) for a in ("alle", "region", "groesse")] == [14, 31, 31]
    assert not [z for z in ertrag if z["gruppe"] == "HE" and z["monat"] in {_t(x) for x in m[:10]}]
    assert {z["kennzahl"] for z in monate} == {"ertrag_je_kwp", "ertrag_gegen_soll", "dach_ertrag_je_kwp",
                                               "autarkie_speicher_je_kwp_0.7-1.3"}
    # Vorläufig: genau der jüngste Monat.
    assert {z["monat"] for z in monate if z["vorlaeufig"]} == {_t(m[-1])}
    # Eine Zeile aus einer Anlage: Median und Durchschnitt, keine «mittlere Hälfte».
    by = next(z for z in ertrag if z["gruppe"] == "BY" and z["monat"] == _t(m[5]))
    assert (by["median"], by["durchschnitt"], by["unteres_viertel"], by["oberes_viertel"], by["anlagen"]) == (
        98.8, 98.8, None, None, 1)
    nw = next(z for z in ertrag if z["gruppe"] == "NW" and z["monat"] == _t(m[5]))
    assert (nw["unteres_viertel"], nw["median"], nw["oberes_viertel"], nw["anlagen"]) == (11.0, 12.0, 13.0, 5)
    # Die Spalten aus Anlagen der Monatstabelle von «Prognose und Wetter» sind dieselben Werte.
    wetter = await routen("wetter", z=_t(m[-1]), r="NW")
    for spalte in ("ertrag_je_kwp", "ertrag_gegen_soll"):
        for zelle in wetter["monate"]:
            zeile = next((z for z in monate if z["kennzahl"] == spalte and z["gruppe"] == "NW"
                          and z["monat"] == zelle["monat"]), None)
            assert (zeile is None) == ("wert" not in zelle[spalte]), (spalte, zelle["monat"])
            assert zeile is None or _gleich(zeile, zelle[spalte], "lage"), (spalte, zelle["monat"])
    # Jahresertrag: HE ist hochgerechnet (drei Monate), NW nicht.
    je = {z["gruppe"]: z for z in alle_zeilen["jahresertrag"]}
    assert (je["HE"]["hochgerechnet"], je["NW"]["hochgerechnet"], je[None]["hochgerechnet"]) == (3, 0, 3)
    assert all(isinstance(z["hochgerechnet"], int) for z in alle_zeilen["jahresertrag"]), "nie leer bei Mindestgruppe 1"
    assert all(z["hochgerechnet"] is not None for z in (await rufe("/jahresertrag.json", "export")).json()["zeilen"])
    # Anlagen: Zahl, Leistung und Ausstattung der Region BY.
    by = {z["kennzahl"]: z for z in alle_zeilen["anlagen"] if z["gruppe"] == "BY"}
    assert (by["anlagen"]["summe"], by["leistung"]["summe"], by["ausstattung_eauto"]["anteil"]) == (1, 12.5, 100.0)
    assert "ausstattung_waermepumpe" not in by   # keine Zeile ohne Anlage


@pytest.mark.asyncio
async def test_form_kopfzeile_schutz_404_puffer_und_schwellen(db, rufe, monkeypatch):
    """Kopfzeile, Spalten, UTF-8 ohne BOM, ``\\n``, Anhang-Name · Schutz der Felder · 404 · der Puffer rechnet einmal je
    Bestand · Schwellen gesetzt (drei und fünf) → Zeilen und Felder folgen, Gegenprobe an den echten Schwellen."""
    m = await _welt(db)
    antwort = await rufe("/monate.csv", "export")
    assert antwort.headers["content-type"] == "text/csv; charset=utf-8"
    assert antwort.headers["content-disposition"] == 'attachment; filename="eedc-community-monate.csv"'
    roh = antwort.content
    assert not roh.startswith(b"\xef\xbb\xbf") and b"\r" not in roh
    kommentar, spalten, _ = _csv_zeilen(roh)
    assert re.fullmatch(r"# Quelle: eedc Community, energy\.raunet\.eu · Lizenz: CC BY 4\.0 "
                        r"\(https://creativecommons\.org/licenses/by/4\.0/deed\.de\) · Stand: \d{4}-\d{2}-\d{2} · "
                        r"Jede Zeile nennt ihre Anlagenzahl", kommentar), kommentar
    assert spalten == ["monat", "gruppenart", "gruppe", "kennzahl", "einheit", "median", "durchschnitt",
                       "unteres_viertel", "oberes_viertel", "summe", "anlagen", "vorlaeufig"]
    js = await rufe("/anlagen.json", "export")
    assert js.headers["content-type"] == "application/json"
    assert js.headers["content-disposition"] == 'attachment; filename="eedc-community-anlagen.json"'
    kopf = {k: v for k, v in js.json().items() if k not in ("spalten", "zeilen")}
    assert kopf == {"quelle": "eedc Community, energy.raunet.eu", "lizenz": "CC BY 4.0",
                    "lizenz_adresse": "https://creativecommons.org/licenses/by/4.0/deed.de", "stand": kopf["stand"],
                    "hinweis": "Jede Zeile nennt ihre Anlagenzahl"}
    # Schutz der Felder (RFC 4180): Komma, Anführungszeichen und Zeilenende in einem Feld kommen unverändert zurück.
    feld = 'a,"b"\nc'
    text = dz_export.als_csv("anlagen", [{"gruppenart": "region", "gruppe": feld, "anlagen": 1}], "2030-01-01")
    assert b'"a,""b""\nc"' in text
    assert _csv_zeilen(text)[2][0]["gruppe"] == feld
    # 404 für unbekannte Namen und Endungen.
    for datei in ("monate", "monate.xml", "unbekannt.csv", "monate.csv.json", ".csv", "MONATE.csv"):
        assert (await rufe(f"/{datei}", "export")).status_code == 404, datei

    # Puffer: zwei Formen derselben Datei für denselben Bestand — eine Rechnung; neuer Bestand — neue Rechnung.
    gerechnet = []
    echt = dz_export.DATEIEN["jahresertrag"]
    monkeypatch.setitem(dz_export.DATEIEN, "jahresertrag", lambda b: gerechnet.append(b.geladen_am) or echt(b))
    zuruecksetzen = bestand.zuruecksetzen
    with monkeypatch.context() as mp:
        mp.setattr(bestand, "zuruecksetzen", lambda: None)
        for datei in ("jahresertrag.csv", "jahresertrag.json", "jahresertrag.csv"):
            assert (await rufe(f"/{datei}", "export")).status_code == 200
        assert len(gerechnet) == 1
        zuruecksetzen()
        assert (await rufe("/jahresertrag.json", "export")).status_code == 200
        assert len(gerechnet) == 2 and gerechnet[0] != gerechnet[1]

    # Schwellen drei und fünf: BY (1) geht in den Rest, HE (3) rückt nach — beide ohne Zeile, keine Zeile «übrige»; die
    # Klassen werden zusammengelegt: «über 10 kWp» (HE und BY, 4 Anlagen) ohne «mittlere Hälfte», «bis 10 kWp» (NW, 5)
    # mit; keine Zeile unter drei Anlagen. Gegenprobe an den echten Schwellen: HE, BY und ihre Viertel stehen drin.
    monat = _t(m[11])

    def im_monat(zeilen):
        return {z["gruppe"]: z for z in zeilen if z["kennzahl"] == "ertrag_je_kwp" and z["monat"] == monat}

    echt = im_monat((await _beide(rufe, "monate"))[0])
    assert echt["HE"]["unteres_viertel"] is not None and echt["BY"]["anlagen"] == 1 and "10-15" in echt
    with monkeypatch.context() as mp:
        mp.setattr(gruppen, "MINDESTGRUPPE", 3)
        mp.setattr(gruppen, "QUARTILE_AB", 5)
        zeilen = (await _beide(rufe, "monate"))[0]
        gesetzt = im_monat(zeilen)
        assert set(gesetzt) == {None, "NW", "bis-10", "ueber-10"}
        ueber = gesetzt["ueber-10"]
        assert (ueber["unteres_viertel"], ueber["oberes_viertel"], ueber["anlagen"]) == (None, None, 4)
        assert gesetzt["bis-10"]["unteres_viertel"] is not None and gesetzt["bis-10"]["anlagen"] == 5
        assert min(z["anlagen"] for z in zeilen) >= 3 and not [z for z in zeilen if z["monat"] == _t(m[-1])]
        assert not [z for z in zeilen if z["gruppe"] in ("BY", "HE", "uebrige")]


@pytest.mark.asyncio
async def test_methode_gestalt_wetterdienst_fehlt_und_klassen_der_filterzeile(db, rufe):
    """Route «Methode»: Gestalt ohne Wert der Reihe · Wetterdienst fehlt → ``fehlt`` mit 200, gespeichert → Stand · die
    Reihe der Größenklassen ist die der Filterzeile (Gegenprobe: am zusammengelegten Bestand deckt die Filterzeile
    dieselben Rohklassen, mit einer Anlage je Klasse sind beide Listen gleich) · die offenen Dateien antworten."""
    import wetter_gestellt as gs

    await _welt(db)
    antwort = await rufe("", "methode")
    assert antwort.status_code == 200
    d = antwort.json()
    assert set(d) == {"kopf", "quelle", "groessenklassen", "offene_daten"}
    assert (d["kopf"]["mindestgruppe"], d["kopf"]["quartile_ab"]) == (gruppen.MINDESTGRUPPE, gruppen.QUARTILE_AB)
    assert d["quelle"]["status"] == "fehlt" and d["quelle"]["stand"] is None
    assert set(d["quelle"]) == {"name", "lizenz", "adresse", "stand", "abgerufen", "status"}
    klassen = d["groessenklassen"]
    assert klassen["grenzen"] == list(gruppen.GROESSE.grenzen) and klassen["einheit"] == "kWp"
    assert [(k["ueber"], k["bis"]) for k in klassen["klassen"]] == list(
        zip([None, *gruppen.GROESSE.grenzen], [*gruppen.GROESSE.grenzen, None]))
    assert d["offene_daten"] == [{"name": n, "formate": ["csv", "json"]} for n in ("monate", "jahresertrag", "anlagen")]
    # Die gestellten Dateien der Seite tragen dieselben Klassen und Dateien wie die Route (die Seite prüft ihre Tabelle
    # der Fundstellen gegen diese Grenzen).
    for fall in ("vorgabe", "fehlt", "schwellen"):
        gestellt = json.loads((test_dz_lage._BEISPIELE / f"gestellt-methode-{fall}.json").read_text(encoding="utf-8"))
        assert (gestellt["groessenklassen"], gestellt["offene_daten"]) == (klassen, d["offene_daten"]), fall
    for datei in d["offene_daten"]:
        for endung in datei["formate"]:
            assert (await rufe(f"/{datei['name']}.{endung}", "export")).status_code == 200
    # Klassen: am zusammengelegten Bestand deckt die Filterzeile genau die Rohklassen der Route.
    roh = [k["klasse"] for k in klassen["klassen"]]
    filterzeile = (await rufe("", "lage")).json()["filter"]["optionen"]["groessen"]
    assert [k["g"] for k in filterzeile] != roh
    gedeckt = [r for k in filterzeile
               for r in (await rufe(f"?g={k['g']}", "photovoltaik")).json()["anlagengroesse"]["markiert"]]
    assert gedeckt == roh
    for kwp in (1.5, 5.0, 8.0, 12.0, 20.0, 28.0, 35.0, 50.0):
        await _anlage(db, region="NW", kwp=kwp)
    assert [k["g"] for k in (await rufe("", "lage")).json()["filter"]["optionen"]["groessen"]] == roh
    # Gespeicherte Reihe: Stand und Status, weiter kein Wert der Reihe in der Antwort.
    await gs.speichern(db)
    mit = (await rufe("", "methode")).json()
    assert (mit["quelle"]["status"], mit["quelle"]["stand"]) == ("ok", "2030-12-02")
    assert set(mit) == set(d) and "sonnenschein" not in json.dumps(mit)
