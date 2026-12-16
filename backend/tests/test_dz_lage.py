"""Routen der neuen Seite (``api/dz.py``: «Lage», ``api/dz_photovoltaik.py``, ``api/dz_balkonkraftwerk.py``) mit Filter,
Bestand und Antwortform — «Community-Site: Neu», A1 bis A3.

Gefahren über eine eigene App mit dem Router der Seite unter ``/api/dz/…`` (``dz/wurzel.richte_ein``, wie
``main.py``) gegen die SQLite-Testdatenbank. Geprüft wird, was ein Anwender sähe:

* **Unter der Mindestgruppe steht nicht in der Antwort** — die rohe Antwort wird nach den Werten der einen
  kleinen Anlage durchsucht, nicht nur ein Feld (Gegenprobe: mit drei solchen Anlagen stehen sie drin).
* Einfache Regel (Bau-Konzept §2): Summen ohne Filter, je Region und je Größenklasse, nicht bei beiden zugleich;
  Durchschnitt in jeder Lage; eine Lage ab drei Anlagen, ohne Abstandsregel und ohne eigene Schwelle für eine
  Summe neben einem Median. Unbekannte Werte 422, Zeile «übrige» bei abgefragter Gruppe (§2 Regel 5); ein Monat
  unter der Mindestgruppe ist nicht wählbar (§2 Regel 19).
* Monatszahl über mehrere Monate nur mit vollständigen Anlagen, bei ``gesamt`` ``null`` (§2 Regel 11); «12 Monate»
  und das laufende Jahr enden am letzten nicht vorläufigen Monat; Autarkie und Eigenverbrauch nur bei einem Monat
  (§2 Regel 13); Quartile erst ab fünf. ``kopf.regionen`` ohne «ohne Zuordnung».
* Unmögliche Mengen zählen nicht (``core/mengen_plausibel``, je ein Fall Regel W und V).
* Die gestellten Beispieldateien der Oberfläche haben die Form einer echten Antwort (§2 Regel 18).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from core.database import get_db
from dz import antwort as dz_antwort, bestand, gruppen
from dz import wurzel
from dz import komponenten as kp
from models import Anlage, Monatswert

_NR = iter(range(1, 10**6))


async def _anlage(db, *, region="NW", kwp=10.0, speicher_kwh=None, monate=None, ausrichtung="süd",
                  installation_jahr=2020, **ausstattung) -> Anlage:
    a = Anlage(anlage_hash=f"{next(_NR):064x}", region=region, kwp=kwp, ausrichtung=ausrichtung, neigung_grad=30,
               installation_jahr=installation_jahr, speicher_kwh=speicher_kwh, **ausstattung)
    db.add(a)
    await db.flush()
    for (jahr, monat), felder in (monate or {}).items():
        db.add(Monatswert(anlage_id=a.id, jahr=jahr, monat=monat, **{"ertrag_kwh": 100.0, **felder}))
    await db.commit()
    return a


@pytest_asyncio.fixture
async def rufe(db, tmp_path):
    app = FastAPI()
    wurzel.richte_ein(app, tmp_path)

    async def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        async def _rufe(query: str = "", route: str = "lage") -> httpx.Response:
            bestand.zuruecksetzen()  # Daten ändern sich im Test
            return await client.get(f"/api/dz/{route}{query}")

        yield _rufe
    bestand.zuruecksetzen()


def _steht_drin(text: str, zahl: str) -> bool:
    """``zahl`` als ganze Zahl im JSON (nicht als Teil von 119.9 oder 12242.4)."""
    return re.search(rf"(?<![0-9.]){re.escape(zahl)}(?![0-9])", text) is not None


def _pruefe_form(obj, pfad="") -> int:
    """Jede Wert-Form rekursiv: unter der Mindestgruppe nur ``status``; Wert ab ``MINDESTGRUPPE``, Quartile ab
    ``QUARTILE_AB`` (zur Laufzeit gelesen — die Tests des Mechanismus setzen drei und fünf)."""
    from dz.gruppen import MINDESTGRUPPE, QUARTILE_AB

    gezaehlt = 0
    if isinstance(obj, dict):
        for k in obj:
            assert not any(w in k.lower() for w in ("max", "min_", "hoechst", "kleinst")), (pfad, k)
        if obj.get("status") == "unter_mindestgruppe":   # nur die Beschriftung daneben
            assert set(obj) - {"monat", "region", "regionen", "klasse", "name", "ausrichtung", "jahr", "bis"} == {
                "status"}, pfad
        if "wert" in obj and "n" in obj:
            assert obj["n"] >= MINDESTGRUPPE, pfad
            gezaehlt += 1
        if "q1" in obj or "q3" in obj:
            assert obj["n"] >= QUARTILE_AB, pfad
            assert "mittelwert" in obj, pfad   # jede Lage trägt den Durchschnitt
        if "mittelwert" in obj:
            assert obj["n"] >= MINDESTGRUPPE, pfad
        for k, v in obj.items():
            gezaehlt += _pruefe_form(v, f"{pfad}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            gezaehlt += _pruefe_form(v, f"{pfad}[{i}]")
    return gezaehlt


_MONATE = [(2024, 1), (2024, 2), (2024, 3)]
#: Werte der einen kleinen Anlage — so gewählt, dass sie gerundet unverwechselbar sind (Schritt A7: Ertrag je kWp im
#: Monat mit einer Stelle, 98,76 → 98,8; Kilometer ohne Stelle).
_KLEIN = dict(ertrag_kwh=1234.5, eauto_km=4242.4, autarkie_prozent=33.3, eigenverbrauch_prozent=66.6)
_KLEIN_TEXTE = ("98.8", "4242", "33.3", "66.6", "1234.5", "12.5", "9.9")


async def _welt_lage(db):
    """NW 5 Anlagen (10 kWp) · HE 3 (20 kWp) · BY 1 (12,5 kWp, unverwechselbare Werte).

    Regionen: BY (1) im Rest → HE (3) rückt nach; gezeigt NW, wählbar «uebrige» (HE + BY).
    Größen 0 · 0 · 5 · 1 · 3 · 0 · 0 · 0 → «bis 10 kWp» (5) · «über 10 kWp» (4).
    """
    normal = dict(eauto_km=1000.0, autarkie_prozent=50.0, eigenverbrauch_prozent=80.0)
    for _ in range(5):
        await _anlage(db, region="NW", kwp=10.0, speicher_kwh=10.0, monate={m: normal for m in _MONATE})
    for _ in range(3):
        await _anlage(db, region="HE", kwp=20.0, speicher_kwh=20.0, monate={m: normal for m in _MONATE})
    await _anlage(db, region="BY", kwp=12.5, speicher_kwh=9.9, hat_eauto=True,
                  monate={m: _KLEIN for m in _MONATE})


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_unter_mindestgruppe_steht_nicht_in_der_antwort(db, rufe):
    await _welt_lage(db)
    gepruefte_werte = 0
    for z in ("", "z=2024-02", "z=12m", "z=2024", "z=gesamt"):
        for r in ("", "r=NW", "r=uebrige"):
            for g in ("", "g=bis-10", "g=ueber-10"):
                query = "&".join(t for t in (z, r, g) if t)
                antwort = await rufe(f"?{query}" if query else "")
                assert antwort.status_code == 200, (query, antwort.text)
                for text in _KLEIN_TEXTE:
                    assert not _steht_drin(antwort.text, text), (query, text)
                gepruefte_werte += _pruefe_form(antwort.json())
    assert gepruefte_werte > 300

    erst = (await rufe("?z=2024-02")).json()
    assert erst["kopf"]["mindestgruppe"] == 3 and erst["kopf"]["anlagen"] == {"wert": 9, "n": 9, "status": "ok"}
    assert erst["filter"]["optionen"]["regionen"] == ["NW", "uebrige"]
    assert [k["g"] for k in erst["filter"]["optionen"]["groessen"]] == ["bis-10", "ueber-10"]

    # Gegenprobe: mit drei solchen Anlagen ist BY eine gezeigte Gruppe, und ihre Werte stehen in der Antwort.
    for _ in range(2):
        await _anlage(db, region="BY", kwp=12.5, speicher_kwh=9.9, hat_eauto=True,
                      monate={m: _KLEIN for m in _MONATE})
    by = await rufe("?z=2024-02&r=BY")
    assert by.status_code == 200
    assert _steht_drin(by.text, "98.8") and _steht_drin(by.text, "33.3")
    mz = by.json()["monatszahl"]
    assert mz["ertrag_je_kwp"]["zeitraum"] == {"wert": 98.8, "mittelwert": 98.8, "n": 3, "status": "ok"}
    assert mz["autarkie_prozent"]["zeitraum"] == {"wert": 33.3, "mittelwert": 33.3, "n": 3, "status": "ok"}
    assert by.json()["summen"]["eauto_km"] == {"wert": 12727, "n": 3, "status": "ok",
                                               "monate_gezaehlt": 1, "erster_monat": "2024-02"}


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_summen_je_region_und_groesse_uebrige_und_422(db, rufe):
    """Summen ohne Filter, je Region (auch «uebrige») und je Größenklasse — als Zeile ihrer Reihe mit «übrige» (Regel 5);
    seit Schritt A5b auch bei Region und Größe zugleich (die Reihe der Regionen innerhalb der Klasse). Jede Lage trägt
    den Durchschnitt. Mechanismus mit gesetzten Schwellen drei und fünf."""
    await _welt_lage(db)
    # Region und Größe zugleich: Summen als Zeile der Regionen innerhalb der Klasse; ``mit_summen`` entfällt.
    beide = (await rufe("?z=2024-02&r=NW&g=bis-10")).json()
    assert "mit_summen" not in beide["filter"]
    assert beide["summen"]["anlagen"] == {"wert": 5, "n": 5, "status": "ok"}
    assert beide["summen"]["eauto_km"] == {"wert": 5000.0, "n": 5, "status": "ok", "monate_gezaehlt": 1,
                                           "erster_monat": "2024-02"}
    # «übrige» über «über 10 kWp»: in der Klasse BY (1) im Rest, HE (3) rückt nach — die Zeile «übrige» trägt beide.
    rest_rg = (await rufe("?z=12m&r=uebrige&g=ueber-10")).json()["summen"]["anlagen"]
    assert rest_rg == {"wert": 4, "n": 4, "status": "uebrige"}
    frei = (await rufe("?z=2024-02&r=NW&g=bis-10")).json()
    assert frei["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["wert"] == 10.0
    assert frei["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["mittelwert"] == 10.0
    assert frei["filter"]["anlagen"] == {"wert": 5, "n": 5, "status": "ok"}   # Gruppengröße als eigenes Feld
    # Größe allein: Summen der Größenreihe; die zusammengelegte Klasse trägt ihren Status.
    klein = (await rufe("?z=2024-02&g=bis-10")).json()
    assert klein["summen"]["anlagen"] == {"wert": 5, "n": 5, "status": "zusammengelegt"}   # «bis 10» = drei Rohklassen
    gross = (await rufe("?z=2024-02&g=ueber-10")).json()
    assert {"g": "ueber-10", "name": "über 10 kWp", "status": "zusammengelegt"} in gross["filter"]["optionen"]["groessen"]
    assert gross["summen"]["anlagen"] == {"wert": 4, "n": 4, "status": "zusammengelegt"}
    assert gross["summen"]["kwp"] == {"wert": 72.5, "n": 4, "status": "zusammengelegt"}
    assert gross["summen"]["eauto_km"]["wert"] == 7242 and gross["summen"]["eauto_km"]["n"] == 4
    assert "q1" not in gross["monatszahl"]["ertrag_je_kwp"]["zeitraum"]   # vier Anlagen: nur Median, Durchschnitt
    assert gross["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["mittelwert"] == 28.4   # (3 × 5,0 + 98,76) ÷ 4 = 28,44
    # Gegenprobe Größen-Achse: Gesamt minus gezeigte Klassen ist null — jede Klasse hat ihre eigene Zeile.
    alle = (await rufe("?z=2024-02")).json()["summen"]
    assert alle["kwp"]["wert"] - klein["summen"]["kwp"]["wert"] - gross["summen"]["kwp"]["wert"] == 0
    # Je Region: Summen, und der Durchschnitt in jeder Lage.
    nw = (await rufe("?z=2024-02&r=NW")).json()
    assert nw["filter"]["anlagen"] == {"wert": 5, "n": 5, "status": "ok"}
    assert nw["summen"]["anlagen"] == {"wert": 5, "n": 5, "status": "ok"}
    assert set(nw["monatszahl"]["ertrag_je_kwp"]) == {"zeitraum", "vorjahr"}
    for z in ("", "?z=2024-02", "?z=12m", "?z=2024", "?z=gesamt"):
        antwort = (await rufe(z)).json()
        for zeile in [*antwort["jahresertrag_nach_region"]["regionen"], *(antwort["jahresgang"] or {}).get("monate", [])]:
            assert "wert" not in zeile or "mittelwert" in zeile, (z, zeile)
    # Die Zeile «übrige»: HE (3) ist nachgerückt, damit BY (1) nicht als Gesamt minus Gezeigtes erscheint.
    rest = (await rufe("?z=2024-02&r=uebrige")).json()["summen"]
    assert rest["anlagen"] == {"wert": 4, "n": 4, "status": "uebrige"}
    gesamt = (await rufe("?z=2024-02")).json()["summen"]
    assert gesamt["eauto_km"]["wert"] - nw["summen"]["eauto_km"]["wert"] == rest["eauto_km"]["wert"]
    assert (await rufe("?z=2024-02&r=uebrige")).json()["filter"]["anlagen"] == {"wert": 4, "n": 4, "status": "ok"}
    # Unbekannte Werte: 422 mit deutschem Satz; mit Rest nennt der Satz zur Region «uebrige».
    assert (await rufe("?r=ZZ")).json()["detail"] == "Unbekannte Region «ZZ» — erlaubt sind die gezeigten Regionen und «uebrige»."
    for query in ("z=2023-13", "z=2030", "z=morgen", "r=BY", "r=HE", "r=ZZ", "g=7-10", "g=alle"):
        antwort = await rufe(f"?{query}")
        assert antwort.status_code == 422, query
        assert "x-robots-tag" not in antwort.headers, query   # Schritt A8: X-Robots-Tag entfällt mit dem Umschalten
        assert any(w in antwort.json()["detail"] for w in ("Unbekannt", "keine Daten")), query


@pytest.mark.asyncio
async def test_schwelle_eins_auswahl_eingeschraenkt_und_summen_bei_region_und_groesse(db, rufe, monkeypatch):
    """Schritt A5b an den echten Konstanten (Gernot 10.12.2026: «Jetzt kippen: ab einer Anlage», «Band ab zwei Anlagen»,
    «Auswahl einschränken, wenn kein Ergebnis zu erwarten ist»), an derselben Welt wie oben (NW 5 · HE 3 · BY 1).

    Ein Wert aus einer Anlage erscheint mit seiner Anlagenzahl · Quartile ab zwei, bei einer keine · die Region mit einer
    Anlage hat ihre eigene Zeile, keine «übrige» · eine leere Klasse wird zusammengelegt, die Klasse mit einer Anlage
    nicht · die Listen sind auf Region × Größe mit Anlage eingeschränkt, der gewählte Wert bleibt · eine Kombination
    ohne Anlage antwortet 200 ohne Wert · Summen bei Region und Größe zugleich.
    """
    await _welt_lage(db)
    voll = (await rufe("?z=2024-02")).json()
    assert (voll["kopf"]["mindestgruppe"], voll["kopf"]["quartile_ab"]) == (1, 2)
    assert voll["filter"]["optionen"]["regionen"] == ["BY", "HE", "NW"]   # BY (1) eigene Zeile, kein «uebrige»
    assert [(k["g"], k["status"]) for k in voll["filter"]["optionen"]["groessen"]] == [
        ("bis-10", "zusammengelegt"), ("10-15", "ok"), ("ueber-15", "zusammengelegt")]   # leere Klassen zusammengelegt
    assert (await rufe("?z=2024-02&r=uebrige")).status_code == 422
    # Ein Wert aus einer Anlage — mit seiner Anlagenzahl, ohne Band; die Werte der einen Anlage stehen in der Antwort.
    by = await rufe("?z=2024-02&r=BY")
    assert _steht_drin(by.text, "98.8") and _pruefe_form(by.json()) > 20
    mz = by.json()["monatszahl"]
    assert mz["ertrag_je_kwp"]["zeitraum"] == {"wert": 98.8, "mittelwert": 98.8, "n": 1, "status": "ok"}
    assert by.json()["summen"]["eauto_km"] == {"wert": 4242, "n": 1, "status": "ok", "monate_gezaehlt": 1,
                                               "erster_monat": "2024-02"}
    assert by.json()["ausstattung"]["eauto"] == {"wert": 100.0, "n": 1, "status": "ok", "von": 1}
    # Eingeschränkte Listen: mit r nur die Klassen der Region, mit g nur die Regionen der Klasse.
    assert [k["g"] for k in by.json()["filter"]["optionen"]["groessen"]] == ["10-15"]
    assert by.json()["filter"]["optionen"]["regionen"] == ["BY", "HE", "NW"]
    klein = (await rufe("?z=2024-02&g=bis-10")).json()["filter"]["optionen"]
    assert klein["regionen"] == ["NW"] and len(klein["groessen"]) == 3
    # Eine Kombination ohne Anlage (alter Verweis): 200, kein Wert, die gewählten Werte bleiben in ihren Listen.
    leer = await rufe("?z=2024-02&r=BY&g=bis-10")
    assert leer.status_code == 200
    leer = leer.json()
    assert leer["filter"]["anlagen"] == {"status": "unter_mindestgruppe"}
    assert [k["g"] for k in leer["filter"]["optionen"]["groessen"]] == ["bis-10", "10-15"]
    assert leer["filter"]["optionen"]["regionen"] == ["BY", "NW"]
    assert leer["monatszahl"]["ertrag_je_kwp"]["zeitraum"] == {"status": "unter_mindestgruppe"}
    assert leer["summen"]["anlagen"] == leer["summen"]["erzeugt_kwh"] == {"status": "unter_mindestgruppe"}
    # Summen bei Region und Größe: die Zeile der Region innerhalb der Klasse, auch über mehrere Monate.
    he = (await rufe("?z=2024-02&r=HE&g=ueber-15")).json()["summen"]
    assert he["anlagen"] == {"wert": 3, "n": 3, "status": "ok"} and he["kwp"] == {"wert": 60.0, "n": 3, "status": "ok"}
    assert he["eauto_km"] == {"wert": 3000.0, "n": 3, "status": "ok", "monate_gezaehlt": 1, "erster_monat": "2024-02"}
    jahr = (await rufe("?z=2024&r=HE&g=ueber-15")).json()["summen"]["eauto_km"]
    assert (jahr["wert"], jahr["monate_gezaehlt"], jahr["erster_monat"]) == (9000.0, 3, "2024-01")
    # Gegenprobe: die Summe der Regionen einer Klasse ist die Summe der Klasse.
    nw = (await rufe("?z=2024-02&r=NW&g=bis-10")).json()["summen"]["kwp"]["wert"]
    assert nw == (await rufe("?z=2024-02&g=bis-10")).json()["summen"]["kwp"]["wert"] == 50.0
    # Unbekannte Region: der Satz nennt «uebrige» nur, wenn die Reihe einen Rest hat — hier keinen (auch nicht für r=uebrige).
    for query in ("?r=ZZ", "?r=uebrige"):
        antwort = await rufe(query)
        assert antwort.status_code == 422, query
        assert antwort.json()["detail"] == f"Unbekannte Region «{query[3:]}» — erlaubt sind die gezeigten Regionen.", query
    # Gegenprobe: mit einem Rest (Schwelle drei gesetzt, BY mit einer Anlage im Rest) nennt der Satz «uebrige».
    from dz import gruppen

    with monkeypatch.context() as m:
        m.setattr(gruppen, "MINDESTGRUPPE", 3)
        assert (await rufe("?r=ZZ")).json()["detail"].endswith("und «uebrige».")
    # Quartile ab zwei: bei einer Anlage keines (oben), mit einer zweiten in BY ein Band.
    await _anlage(db, region="BY", kwp=12.5, speicher_kwh=9.9, monate={m: dict(_KLEIN, ertrag_kwh=1000.0)
                                                                       for m in _MONATE})
    zwei = (await rufe("?z=2024-02&r=BY")).json()["monatszahl"]["ertrag_je_kwp"]["zeitraum"]
    # 80,0 und 98,76 kWh/kWp: Viertel bei 84,69 und 94,07 (lineare Interpolation), eine Stelle: 84,7 und 94,1
    assert (zwei["n"], zwei["q1"], zwei["wert"], zwei["q3"]) == (2, 84.7, 89.4, 94.1)


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_monatszahl_zeitraeume_und_quartile(db, rufe):
    jahr = {(2024, m): {} for m in range(1, 13)}
    # Autarkie im März: 0,0 zählt, None nicht → vier Anlagen, ohne Quartile; im April alle sechs, mit Quartilen.
    autarkie_maerz = [0.0, 10.0, 20.0, 30.0, None, None]
    for i in range(6):
        monate = {m: dict(felder) for m, felder in jahr.items()}
        monate[(2024, 3)]["autarkie_prozent"] = autarkie_maerz[i]
        monate[(2024, 4)]["autarkie_prozent"] = 10.0 * i
        if i < 3:
            monate[(2024, 5)]["eigenverbrauch_prozent"] = 70.0 + i
        if i == 5:
            del monate[(2024, 6)]   # unvollständig im Jahr
        await _anlage(db, kwp=10.0, monate=monate)
    jetzt = datetime.now(timezone.utc)
    await _anlage(db, monate={(jetzt.year, jetzt.month): {}})   # laufender Monat zählt nie

    maerz = (await rufe("?z=2024-03")).json()
    assert maerz["kopf"]["monatswerte"] == 71 and maerz["kopf"]["juengster_monat"] == "2024-12"
    # Nackte Anlagenzahlen laufen über die Antwortform (§2 Regel 19); der jüngste Monat hat nie unter drei.
    assert maerz["kopf"]["vormonat_anlagen"] == {"wert": 6, "n": 6, "status": "ok"}
    assert maerz["kopf"]["juengster_monat_anlagen"] == 6
    assert maerz["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["n"] == 6
    assert maerz["monatszahl"]["ertrag_je_kwp"]["vorjahr"] == {"status": "unter_mindestgruppe"}
    assert maerz["monatszahl"]["autarkie_prozent"]["zeitraum"] == {"wert": 15.0, "mittelwert": 15.0, "n": 4,
                                                                    "status": "ok"}
    april = (await rufe("?z=2024-04")).json()["monatszahl"]["autarkie_prozent"]["zeitraum"]
    assert (april["n"], april["q1"], april["wert"], april["q3"], april["mittelwert"]) == (6, 12.5, 25.0, 37.5, 25.0)
    mai = (await rufe("?z=2024-05")).json()["monatszahl"]["eigenverbrauch_prozent"]["zeitraum"]
    assert mai == {"wert": 71.0, "mittelwert": 71.0, "n": 3, "status": "ok"}

    # Regel 20 (Gernot 16.12.2026): über mehrere Monate zählt jede Anlage mit ihren Monaten, der Ertrag je kWp ist das
    # Mittel je Monat — alle sechs Anlagen mit 10 kWh/kWp, auch die ohne Juni (vor Regel 20: fünf Anlagen mit der Summe
    # 120). «Gesamt» trägt denselben Wert, ohne Vorjahr.
    zehn = {"wert": 10, "mittelwert": 10, "n": 6, "status": "ok", "q1": 10, "q3": 10}
    for z in ("2024", "12m", "gesamt"):
        mz = (await rufe(f"?z={z}")).json()["monatszahl"]
        assert mz["ertrag_je_kwp"]["zeitraum"] == zehn, z
        assert mz["ertrag_je_kwp"]["vorjahr"] == ({"status": "unter_mindestgruppe"} if z != "gesamt" else None), z
        # Regel 21: über mehrere Monate aus den kWh — diese Welt sendet nur Prozentwerte, keine kWh: kein Wert je Anlage.
        for feld in ("autarkie_prozent", "eigenverbrauch_prozent"):
            assert mz[feld] == {"zeitraum": {"status": "unter_mindestgruppe"},
                                "vorjahr": {"status": "unter_mindestgruppe"} if z != "gesamt" else None}, (z, feld)


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_regel_21_autarkie_und_eigenverbrauch_ueber_mehrere_monate(db, rufe):
    """Bau-Konzept §2 Regel 21 (Gernot 16.12.2026, ohne Prüfung gegen den Prozentwert): über mehrere Monate je Anlage
    Σ Eigenverbrauch ÷ Σ (Eigenverbrauch + Netzbezug) bzw. Σ Eigenverbrauch ÷ Σ Ertrag (höchstens 100) über die Monate,
    die die Kennzahl tragen; der einzelne Monat zeigt den gesendeten Prozentwert. Gegenprobe: ein Monat, dessen
    gesendeter Prozentwert nicht zu seinen kWh passt (99 gegen 50 %), zählt mit seinen kWh — ohne ihn stünde die
    Anlage bei 25 statt 33,3 % und die Lage anders."""
    def m(ev, nb, prozent=None, ertrag=100.0):
        return {"eigenverbrauch_kwh": ev, "netzbezug_kwh": nb, "ertrag_kwh": ertrag, "autarkie_prozent": prozent}

    # Im April senden alle fünf Anlagen nur den Ertrag: der März ist so nicht der jüngste («vorläufige») Monat, und das
    # Jahr 2024 reicht bis April.
    april = {(2024, 4): {}}
    eins = await _anlage(db, monate={(2024, 1): m(30.0, 70.0, 30.0), (2024, 2): m(50.0, 50.0, 99.0),
                                     (2024, 3): m(20.0, 80.0, 20.0), **april})
    await _anlage(db, monate={(2024, 2): m(40.0, 60.0, 40.0), **april})        # ein Monat mit kWh
    # Ohne Netzbezug trägt der Januar keine Autarkie, wohl aber den Eigenverbrauch.
    drei = await _anlage(db, monate={(2024, 1): m(10.0, None), (2024, 2): m(60.0, 40.0, 60.0),
                                     (2024, 3): m(60.0, 40.0), **april})
    await _anlage(db, monate={(2024, 1): m(150.0, 0.0, 100.0), **april})      # Eigenverbrauch über dem Ertrag: 100
    await _anlage(db, monate={(2024, m_): {} for m_ in (1, 2, 3, 4)})          # ohne kWh: kein Wert

    for z in ("2024", "gesamt"):
        mz = (await rufe(f"?z={z}")).json()["monatszahl"]
        # Autarkie je Anlage: 100/300 = 33,3 · 40 · 120/200 = 60 · 100 → Median 50, Durchschnitt 58,3.
        assert mz["autarkie_prozent"]["zeitraum"] == {"wert": 50.0, "mittelwert": 58.3, "n": 4, "status": "ok"}, z
        # Eigenverbrauch je Anlage: 100/300 = 33,3 · 40 · 130/300 = 43,3 · min(100, 150) = 100 → Median 41,7.
        assert mz["eigenverbrauch_prozent"]["zeitraum"] == {"wert": 41.7, "mittelwert": 54.2, "n": 4, "status": "ok"}, z
        assert mz["autarkie_prozent"]["vorjahr"] == (None if z == "gesamt" else {"status": "unter_mindestgruppe"})
    # Der einzelne Monat: die gesendeten Prozentwerte (99 · 40 · 60), auch der, der nicht zu den kWh passt.
    februar = (await rufe("?z=2024-02")).json()["monatszahl"]["autarkie_prozent"]["zeitraum"]
    assert februar == {"wert": 60.0, "mittelwert": 66.3, "n": 3, "status": "ok"}
    # Der Rechner zeigt dieselbe Lage über dieselbe Funktion.
    rechner = (await rufe("?z=2024", route="rechner")).json()["leistung"]
    assert rechner["autarkie_prozent"]["n"] == 4 and rechner["eigenverbrauch_prozent"]["n"] == 4

    # Gegenprobe am Wert je Anlage: ohne den Februar (Prozentwert passt nicht) stünde die erste Anlage bei 25 %.
    b = await bestand.lade_bestand(db)
    drei_monate = [(2024, 1), (2024, 2), (2024, 3)]
    assert round(kp.wert_je_anlage(b, kp.AUTARKIE, eins.id, drei_monate), 1) == 33.3
    assert kp.wert_je_anlage(b, kp.AUTARKIE, eins.id, [(2024, 1), (2024, 3)]) == 25.0
    # Netzbezug fehlt im Januar: die dritte Anlage trägt dort keine Autarkie, wohl aber den Eigenverbrauch.
    assert kp.wert_je_anlage(b, kp.AUTARKIE, drei.id, [(2024, 1)]) is None
    assert kp.wert_je_anlage(b, kp.EIGENVERBRAUCH, drei.id, [(2024, 1)]) == 10.0


@pytest.mark.asyncio
async def test_unmoegliche_mengen_zaehlen_nicht(db, rufe):
    from core.wp_jaz import MONATS_ARBEITSZAHL_MAX, MONATS_VERBRAUCHER_FAKTOR_MAX

    assert (MONATS_ARBEITSZAHL_MAX, MONATS_VERBRAUCHER_FAKTOR_MAX) == (10.0, 10.0)
    haus = dict(netzbezug_kwh=500.0, eigenverbrauch_kwh=50.0, einspeisung_kwh=10.0)
    m = (2024, 1)
    for _ in range(3):
        await _anlage(db, monate={m: dict(haus, wp_stromverbrauch_kwh=100.0, wp_heizwaerme_kwh=300.0)})
    # Regel W: Wärme über zehnmal Strom — Strom, Heizung, Warmwasser zählen nicht.
    await _anlage(db, monate={m: dict(haus, wp_stromverbrauch_kwh=100.0, wp_heizwaerme_kwh=4000.0,
                                      wp_warmwasser_kwh=1000.0)})
    # Regel V: Strom über zehnmal das, was der Hauszähler hergibt (100 + 100 = 200) — nur der Strom fällt.
    await _anlage(db, monate={m: dict(haus, netzbezug_kwh=100.0, wp_stromverbrauch_kwh=10_000.0,
                                      wp_heizwaerme_kwh=400.0)})
    summen = (await rufe("?z=2024-01")).json()["summen"]
    assert summen["wp_strom_kwh"] == {"wert": 300.0, "n": 3, "status": "ok", "monate_gezaehlt": 1, "erster_monat": "2024-01"}
    assert summen["wp_waerme_kwh"] == {"wert": 1300.0, "n": 4, "status": "ok", "monate_gezaehlt": 1, "erster_monat": "2024-01"}
    # Gegenprobe: ohne die Regeln stünden 10 400 kWh Strom und 6 300 kWh Wärme da.
    assert summen["erzeugt_kwh"] == {"wert": 500.0, "n": 5, "status": "ok", "monate_gezaehlt": 1, "erster_monat": "2024-01"}


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_summen_ueber_mehrere_monate_nur_gezeigte_monatszellen(db, rufe):
    """§2 Regel 14: Summe über mehrere Monate = Summe der gezeigten Monatszellen; Abziehen über die Zeit nichts Neues.

    NW (4 Anlagen) meldet Januar bis März vollständig, im Februar nur zwei. HE (5) meldet jeden Monat. Im Februar
    steht NW (2) im Rest, HE (5) rückt nach — der Februar von NW zählt in «übrige», nicht in NW. Dazu ein früher
    Monat (2023-12) mit zwei Anlagen: er zählt nicht in die Summe der ganzen Community.
    """
    for i in range(4):
        monate = {(2024, 1): {"ertrag_kwh": 100.0}, (2024, 3): {"ertrag_kwh": 100.0}}
        if i < 2:
            monate[(2024, 2)] = {"ertrag_kwh": 7.0}
        if i < 2:
            monate[(2023, 12)] = {"ertrag_kwh": 55.5}
        await _anlage(db, region="NW", monate=monate)
    for _ in range(5):
        await _anlage(db, region="HE", monate={(2024, m): {"ertrag_kwh": 10.0} for m in (1, 2, 3)})

    nw = (await rufe("?z=2024&r=NW")).json()["summen"]["erzeugt_kwh"]
    assert nw == {"wert": 800.0, "n": 4, "status": "ok", "monate_gezaehlt": 2, "erster_monat": "2024-01"}
    # Beide Regionen haben ab drei Anlagen: die Filterzeile kennt kein «uebrige».
    assert (await rufe("?z=2024&r=uebrige")).status_code == 422
    he = (await rufe("?z=2024&r=HE")).json()["summen"]["erzeugt_kwh"]
    # Februar: NW (2) im Rest, HE (5) rückt nach → HE hat dort keine eigene Zelle.
    assert he == {"wert": 100.0, "n": 5, "status": "ok", "monate_gezaehlt": 2, "erster_monat": "2024-01"}
    feb = (await rufe("?z=2024-02&r=NW")).json()["summen"]["erzeugt_kwh"]
    assert feb == {"wert": 64.0, "n": 7, "status": "uebrige", "monate_gezaehlt": 1, "erster_monat": "2024-02"}
    # Gegenprobe: Summe über das Jahr = Summe der einzeln gezeigten Monatszellen derselben Gruppe.
    monatlich = 0.0
    for m in ("2024-01", "2024-02", "2024-03"):
        zelle = (await rufe(f"?z={m}&r=NW")).json()["summen"]["erzeugt_kwh"]
        if zelle["status"] == "ok":
            monatlich += zelle["wert"]
    assert monatlich == nw["wert"]
    # Ohne die Regel stünde 814,0 (mit dem Februar zweier Anlagen) — Jahr minus gezeigte Monate ergäbe 14,0.
    assert nw["wert"] != 814.0

    # Ganze Community: 2023-12 (zwei Anlagen) zählt nicht; 2024 zählt jeden Monat.
    start = (await rufe("?z=gesamt")).json()
    assert start["summen"]["erzeugt_kwh"] == {"wert": 964.0, "n": 9, "status": "ok", "monate_gezaehlt": 3,
                                              "erster_monat": "2024-01"}
    # §2 Regel 19: ein Monat unter der Mindestgruppe ist nicht wählbar — wie ein Monat ohne Daten; ebenso sein Jahr.
    # «Gesamt» und «Anlagen mit Daten» beginnen am ersten wählbaren Monat, nicht beim Dezember zweier Anlagen.
    assert start["filter"]["zeitraum"]["von"] == "2024-01" and start["filter"]["zeitraum"]["monate"] == 3
    assert start["anlagen_mit_daten"][0]["monat"] == "2024-01" and len(start["anlagen_mit_daten"]) == 3
    assert start["filter"]["optionen"]["monate"] == ["2024-01", "2024-02", "2024-03"]
    assert start["filter"]["optionen"]["jahre"] == ["2024"]
    for z in ("2023-12", "2023", "2023-11", "2022"):
        klein_oder_leer = await rufe(f"?z={z}")
        assert klein_oder_leer.status_code == 422, z
        assert "keine Daten" in klein_oder_leer.json()["detail"], z
    assert (await rufe("?z=2023-12")).json() == {"detail": "Für den Monat 2023-12 liegen keine Daten vor."}
    assert (await rufe("?z=2023-11")).json() == {"detail": "Für den Monat 2023-11 liegen keine Daten vor."}
    # Gegenprobe: mit einer dritten Anlage im Dezember ist er wählbar und zählt.
    await _anlage(db, region="HE", monate={(2023, 12): {"ertrag_kwh": 1.0}})
    gesamt = (await rufe("?z=gesamt")).json()
    assert gesamt["filter"]["optionen"]["monate"][0] == "2023-12" and gesamt["filter"]["optionen"]["jahre"][0] == "2023"
    assert gesamt["filter"]["zeitraum"]["von"] == "2023-12" and gesamt["anlagen_mit_daten"][0]["monat"] == "2023-12"
    gesamt = gesamt["summen"]["erzeugt_kwh"]
    assert (gesamt["wert"], gesamt["monate_gezaehlt"], gesamt["erster_monat"]) == (1076.0, 4, "2023-12")
    assert (await rufe("?z=2023-12")).status_code == 200 and (await rufe("?z=2023")).status_code == 200


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_lage_ab_drei_ohne_abstandsregel_und_speicher_summe_ab_drei(db, rufe):
    """Einfache Regel: eine Lage erscheint, sobald die Gruppe in der Zahlenreihe drei Anlagen hat — auch wenn die ganze
    Community dort nur eine oder zwei mehr hat (Regel 16 entfällt). Die Speicher-Summe entsteht wie jede Summe:
    Reihe mit «übrige» an der Mindestgruppe, neben ihrem Median (Regel 17 entfällt).

    Welt: NW drei Anlagen mit 10 kWp und Autarkie, HE fünf mit 20 kWp, im Monat k davon mit Autarkie (k = 0 … 3).
    """
    for i in range(3):
        await _anlage(db, region="NW", kwp=10.0, speicher_kwh=4.0,
                      monate={(2024, m): {"autarkie_prozent": 10.0 * (i + 1)} for m in range(1, 5)})
    for i in range(5):
        await _anlage(db, region="HE", kwp=20.0, speicher_kwh=6.0 if i < 3 else None,
                      monate={(2024, m): ({"autarkie_prozent": 50.0} if i < k else {}) for m, k in
                              ((1, 0), (2, 1), (3, 2), (4, 3))})
    klassen = [k["g"] for k in (await rufe("?z=2024-01")).json()["filter"]["optionen"]["groessen"]]
    assert klassen == ["bis-15", "ueber-15"]
    for monat in (1, 2, 3, 4):
        z = f"z=2024-{monat:02d}"
        for query in (f"?{z}&r=NW&g=bis-15", f"?{z}&r=NW", f"?{z}&g=bis-15"):
            w = (await rufe(query)).json()["monatszahl"]["autarkie_prozent"]["zeitraum"]
            # Gegenprobe zur aufgehobenen Abstandsregel: bei k = 1 und 2 (Abstand zur Community eins oder zwei) stand
            # hier «unter_mindestgruppe»; jetzt zeigt jede dieser Gruppen ihre drei Werte.
            assert w == {"wert": 20.0, "mittelwert": 20.0, "n": 3, "status": "ok"}, (query, w)
    # Speicher: NW (3) und HE (3) je eigene Zeile, Summe neben dem Median, auch unter acht Anlagen.
    nw = (await rufe("?z=2024-01&r=NW")).json()["summen"]
    assert nw["speicher_kwh"] == {"wert": 12.0, "n": 3, "status": "ok"}
    assert nw["speicher_kwh_median"] == {"wert": 4.0, "mittelwert": 4.0, "n": 3, "status": "ok"}
    he = (await rufe("?z=2024-01&r=HE")).json()["summen"]["speicher_kwh"]
    assert he == {"wert": 18.0, "n": 3, "status": "ok"}
    alle = (await rufe("?z=2024-01")).json()["summen"]
    assert alle["speicher_kwh"]["wert"] == nw["speicher_kwh"]["wert"] + he["wert"]
    from dz import gruppen

    assert not any(hasattr(gruppen, n) for n in ("SUMME_NEBEN_LAGE_AB", "lagewerte_erlaubt", "Obergruppe"))


@pytest.mark.asyncio
async def test_zeitraum_endet_am_letzten_nicht_vorlaeufigen_monat(db, rufe):
    """§2 Regel 11 (Gernot 10.12.2026): «12 Monate» und das laufende Jahr enden am letzten nicht vorläufigen Monat;
    der jüngste Monat bleibt als einzelner Monat wählbar, «Gesamt» reicht bis zu ihm. Liegt das Ende im Vorjahr
    (vorläufiger Januar), ist das Jahr nicht wählbar."""
    # Zehn Anlagen 2021-01 … 2021-10, im November vier: November vorläufig (4 < 8), Ende Oktober.
    for i in range(10):
        monate = {(2021, m): {"ertrag_kwh": 100.0} for m in range(1, 11)}
        if i < 4:
            monate[(2021, 11)] = {"ertrag_kwh": 50.0}
        await _anlage(db, kwp=10.0, monate=monate)
    vorl = (await rufe("?z=12m")).json()
    assert vorl["kopf"]["juengster_monat"] == "2021-11" and vorl["kopf"]["vorlaeufig"] is True
    zr = vorl["filter"]["zeitraum"]
    assert (zr["von"], zr["bis"], zr["monate"], zr["ohne_vorlaeufigen_monat"]) == ("2020-11", "2021-10", 12, "2021-11")
    jahr = (await rufe("?z=2021")).json()["filter"]["zeitraum"]
    assert (jahr["von"], jahr["bis"], jahr["ohne_vorlaeufigen_monat"]) == ("2021-01", "2021-10", "2021-11")
    # Zehn Anlagen haben jeden Monat Januar bis Oktober — mit dem November wären es vier gewesen (unter fünf: ohne
    # Quartile); die Monatszahl trägt alle zehn.
    assert (await rufe("?z=2021")).json()["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["n"] == 10
    # Unverändert: ohne z der jüngste Monat, «Gesamt» bis zu ihm, kein ausgelassener Monat.
    for query, bis in (("", "2021-11"), ("?z=2021-11", "2021-11"), ("?z=gesamt", "2021-11")):
        zr = (await rufe(query)).json()["filter"]["zeitraum"]
        assert zr["bis"] == bis and zr["ohne_vorlaeufigen_monat"] is None, query
    # Gegenprobe: mit vier weiteren Novembern (8 von 10) ist der November nicht vorläufig — Ende November.
    for _ in range(4):
        await _anlage(db, kwp=10.0, monate={(2021, 11): {"ertrag_kwh": 50.0}})
    fertig = (await rufe("?z=12m")).json()
    assert fertig["kopf"]["vorlaeufig"] is False
    zr = fertig["filter"]["zeitraum"]
    assert (zr["bis"], zr["ohne_vorlaeufigen_monat"]) == ("2021-11", None)
    assert (await rufe("?z=2021")).json()["filter"]["zeitraum"]["bis"] == "2021-11"


@pytest.mark.asyncio
async def test_vorlaeufiger_januar_jahr_nicht_waehlbar_und_regionen_ohne_xx(db, rufe):
    """Vorläufiger Januar: das Ende liegt im Vorjahr, das neue Jahr ist nicht wählbar (422), «12 Monate» endet im
    Dezember. Dazu ``kopf.regionen`` ohne «ohne Zuordnung» (XX) — die Region selbst bleibt wählbar."""
    for i in range(6):
        monate = {(2018, 12): {}}
        if i < 3:
            monate[(2019, 1)] = {}
        await _anlage(db, region="XX" if i < 3 else "NW", monate=monate)
    a = (await rufe("?z=12m")).json()
    assert (a["kopf"]["juengster_monat"], a["kopf"]["vorlaeufig"]) == ("2019-01", True)
    assert (a["filter"]["zeitraum"]["bis"], a["filter"]["zeitraum"]["ohne_vorlaeufigen_monat"]) == ("2018-12", "2019-01")
    assert a["filter"]["optionen"]["jahre"] == ["2018"] and "2019-01" in a["filter"]["optionen"]["monate"]
    antwort = await rufe("?z=2019")
    assert antwort.status_code == 422 and "keine Daten" in antwort.json()["detail"]
    assert (await rufe("?z=2019-01")).status_code == 200   # als einzelner Monat wählbar
    assert (await rufe("?z=2018")).json()["filter"]["zeitraum"]["ohne_vorlaeufigen_monat"] is None
    # Regionen: NW und XX im Bestand, gezählt wird eine.
    assert a["kopf"]["regionen"] == 1
    assert "XX" in a["filter"]["optionen"]["regionen"]
    # Gegenprobe: eine Anlage in einer weiteren Region zählt mit.
    await _anlage(db, region="HE", monate={(2018, 12): {}})
    assert (await rufe("")).json()["kopf"]["regionen"] == 2


# ── Seiten «Photovoltaik» und «Balkonkraftwerk» (Schritt A3) ──────────────────────────────────────────────


def _letzte_monate(anzahl: int) -> list[tuple[int, int]]:
    """Die ``anzahl`` jüngsten abgeschlossenen Monate, aufsteigend (der laufende Monat zählt nie)."""
    from core.spez_ertrag import jetzt_utc

    jahr, monat = jetzt_utc()
    i = jahr * 12 + monat - 1
    return [((i - k) // 12, (i - k) % 12 + 1) for k in range(anzahl, 0, -1)]


def _t(m: tuple[int, int]) -> str:
    return f"{m[0]:04d}-{m[1]:02d}"


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_photovoltaik_flaechen(db, rufe):
    """Photovoltaik: Säulen folgen dem Filter und zeigen die feste Reihe mit leeren Plätzen · Ausrichtung bei zwei und
    drei Anlagen · Quote nur mit Soll über null · Jahres-Quote über die Monate jeder Anlage (Regel 20) · Inbetriebnahme je
    Jahr mit Anlage ·
    kein «max»/«min».

    Jahresertrag = 12 Monate Ertrag ÷ kWp (``core/spez_ertrag``, gemessen). Welt: NW 4 × 960 (süd, 2021, Quote 100) und
    1 × 1 200 (ost, 2022, Quote 125); HE 2 × 660 (süd-west, 2025, Quote 110) und 1 × 660 (ost, 2025, Soll 0 im jüngsten
    Monat); BY 1 × 960 (west, 2010, ohne Soll).
    """
    m12 = _letzte_monate(12)

    def monate(ertrag, soll, ohne_soll_am_ende=False):
        return {m: {"ertrag_kwh": ertrag, "soll_ertrag_kwh": 0.0 if ohne_soll_am_ende and m == m12[-1] else soll}
                for m in m12}

    for _ in range(4):
        await _anlage(db, region="NW", kwp=10.0, installation_jahr=2021, monate=monate(800.0, 800.0))
    await _anlage(db, region="NW", kwp=10.0, ausrichtung="ost", installation_jahr=2022, monate=monate(1000.0, 800.0))
    for _ in range(2):
        await _anlage(db, region="HE", kwp=20.0, ausrichtung="süd-west", installation_jahr=2025,
                      monate=monate(1100.0, 1000.0))
    await _anlage(db, region="HE", kwp=20.0, ausrichtung="ost", installation_jahr=2025,
                  monate=monate(1100.0, 1000.0, ohne_soll_am_ende=True))
    await _anlage(db, region="BY", kwp=5.0, ausrichtung="west", installation_jahr=2010, monate=monate(400.0, None))

    antwort = await rufe("", "photovoltaik")
    assert antwort.status_code == 200 and "x-robots-tag" not in antwort.headers
    pv = antwort.json()
    assert _pruefe_form(pv) > 30   # Wert ab drei, Quartile ab fünf, Durchschnitt in jeder Lage, kein «max»/«min»
    kz = pv["kennzahlen"]
    # Durchschnitt (5 × 960 + 1 200 + 3 × 660) ÷ 9 = 886,7 — das Mittel der Werte je Anlage, nicht Σ Ertrag ÷ Σ kWp.
    assert kz["jahresertrag"]["lage"] == {"wert": 960, "mittelwert": 887, "n": 9, "status": "ok", "q1": 660, "q3": 960}
    assert kz["jahresertrag"]["davon_hochgerechnet"] == {"status": "unter_mindestgruppe"}   # null hochgerechnet
    assert kz["haeufigste_ausrichtung"] == {"wert": 4, "n": 4, "status": "ok", "ausrichtung": "süd"}
    assert kz["bester_monat"]["monat"][:4] == str(m12[-1][0]) and kz["bester_monat"]["n"] == 9
    # Säulen: die feste Reihe mit zehn Plätzen (Gernot 11.12.2026: «Nicht mehr zusammenlegen») — 660 (3), 960 (5),
    # 1 200 (1, unter der Schwelle drei ohne Zahl), die übrigen Plätze leer; sie folgen dem Filter (r=NW: 4 × 960 und
    # 1 × 1 200), nichts heißt «alle».
    def saeulen(antwort: dict) -> list:
        return [(k["klasse"], k.get("n")) for k in antwort["verteilung_jahresertrag"]["klassen"]]

    leer = ["bis-500", "500-600", "700-800", "800-900", "1000-1100", "1200-1300", "ueber-1300"]
    assert [k for k, _ in saeulen(pv)] == ["bis-500", "500-600", "600-700", "700-800", "800-900", "900-1000",
                                           "1000-1100", "1100-1200", "1200-1300", "ueber-1300"]
    assert dict(saeulen(pv)) == {**dict.fromkeys(leer), "600-700": 3, "900-1000": 5, "1100-1200": None}
    assert {k["status"] for k in pv["verteilung_jahresertrag"]["klassen"]} == {"ok", "unter_mindestgruppe"}
    nw = (await rufe("?r=NW", "photovoltaik")).json()
    assert dict(saeulen(nw)) == {**dict.fromkeys(leer), "600-700": None, "900-1000": 4, "1100-1200": None}
    # Gegenprobe: an derselben Menge zusammengelegt hieße die einzige Säule «alle».
    assert [k.schluessel for k in gruppen.zusammengelegte_reihe(gruppen.JAHRESERTRAG, (960,) * 4 + (1200,))] == ["alle"]
    # Ausrichtung: «ost» hat zwei Anlagen — die Zeile ist verborgen; mit der dritten erscheint sie.
    zeilen = {z["ausrichtung"]: z for z in pv["nach_ausrichtung"]}
    assert list(zeilen)[:3] == ["süd", "süd-ost", "süd-west"] and len(zeilen) == 11   # Reihenfolge aus schemas.py
    assert zeilen["ost"] == {"ausrichtung": "ost", "status": "unter_mindestgruppe"}
    assert zeilen["süd"] == {"ausrichtung": "süd", "wert": 960, "mittelwert": 960, "n": 4, "status": "ok"}
    # Quote gegen Soll: im jüngsten Monat ohne die Anlage mit Soll 0 und ohne die ohne Soll (7), im Monat davor 8.
    soll = pv["ertrag_gegen_soll"]
    zellen = {z["monat"]: z for z in soll["monate"]}
    assert zellen[_t(m12[-1])]["n"] == 7 and zellen[_t(m12[-2])]["n"] == 8
    assert zellen[_t(m12[-1])]["wert"] == 100 and zellen[_t(m12[-1])]["mittelwert"] == 106   # (400+125+220) ÷ 7 = 106,4
    # Jahres-Quote (Regel 20): jede Anlage über ihre Monate mit Ertrag und Soll über null — die Anlage mit Soll 0 im
    # jüngsten Monat zählt mit den übrigen Monaten (110 %); vor Regel 20 fehlte sie (7 Anlagen, Median 100).
    jahr = next(j for j in soll["jahre"] if j["jahr"] == m12[-1][0])
    assert (jahr["bis"], jahr["n"], jahr["wert"]) == (_t(m12[-1]), 8, 105)
    assert soll["bester_monat"]["monat"][:4] == str(m12[-1][0])
    # Inbetriebnahme: Zeilen-Liste — je Jahr mit Anlage eine Zeile mit dem Jahr als Namen, kein leeres Jahr
    # (2011 … 2020, 2023, 2024 fehlen), nichts zusammengelegt; 2010 und 2022 mit je einer Anlage ohne Zahl.
    assert [(z["klasse"], z["name"], z["lage"].get("n")) for z in pv["nach_inbetriebnahme"]] == [
        ("2010", "2010", None), ("2021", "2021", 4), ("2022", "2022", None), ("2025", "2025", 3)]
    # Anlagengröße: feste Reihe mit acht Plätzen; ohne g keine Markierung; mit g die Plätze der gewählten Klasse
    # (die Filterzeile legt zusammen: «bis 10 kWp» deckt drei Rohklassen).
    groessen = [(k["klasse"], k.get("n")) for k in pv["anlagengroesse"]["klassen"]]
    assert groessen == [("bis-2", None), ("2-7", None), ("7-10", 5), ("10-15", None), ("15-25", 3), ("25-30", None),
                        ("30-40", None), ("ueber-40", None)]
    assert pv["anlagengroesse"]["markiert"] == []
    klasse = pv["filter"]["optionen"]["groessen"][0]["g"]
    assert klasse == "bis-10"
    mit_g = (await rufe(f"?g={klasse}", "photovoltaik")).json()
    assert mit_g["anlagengroesse"]["markiert"] == ["bis-2", "2-7", "7-10"]
    assert mit_g["anlagengroesse"]["klassen"] == pv["anlagengroesse"]["klassen"]
    # Gegenprobe Ausrichtung: mit der dritten «ost»-Anlage ist die Zeile gezeigt.
    await _anlage(db, region="NW", kwp=10.0, ausrichtung="ost", installation_jahr=2022, monate=monate(1000.0, 800.0))
    ost = {z["ausrichtung"]: z for z in (await rufe("", "photovoltaik")).json()["nach_ausrichtung"]}["ost"]
    assert (ost["n"], ost["wert"]) == (3, 1200)
    # Unbekannte Filter: 422 wie auf «Lage».
    assert (await rufe("?g=gibt-es-nicht", "photovoltaik")).status_code == 422


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_balkonkraftwerk_flaechen(db, rufe):
    """Balkonkraftwerk: Monatszelle der Summe bei zwei und drei Anlagen · Regel 20 · Linie «Dach» ohne Anlagen mit
    Balkonkraftwerk · Verbreitung verbirgt unter drei · «nur Balkonkraftwerk» am Grenzfall · unbekanntes ``b`` 422.

    Welt (zwölf Monate, Ertrag in jedem): NW sechs Geräte, SN zwei, HE vier (eines ohne Modulleistung), dazu Dächer
    ohne Balkonkraftwerk (NW 1, HE 2, SN 2). Im drittjüngsten Monat melden nur zwei Geräte eine Erzeugung, im
    zweitjüngsten drei.
    """
    m12 = _letzte_monate(12)

    async def geraet(region, kwp, bkw_wp, nr):
        def bkw(m):
            if m == m12[-3] and nr > 2:
                return None
            if m == m12[-2] and nr > 3:
                return None
            return 40.0
        await _anlage(db, region=region, kwp=kwp, bkw_wp=bkw_wp, hat_balkonkraftwerk=True,
                      monate={m: {"ertrag_kwh": 40.0, "bkw_erzeugung_kwh": bkw(m)} for m in m12})

    # nur Balkonkraftwerk: 0,8 kWp bei 800 Wp; 0,8 bei 750 Wp (gerundet 0,8); 0,6 bei 600 Wp — zusätzlich: 10,8 bei
    # 800 Wp, 0,9 bei 850 Wp (Grenzfall: 0,85 gerundet 0,8), 5,0 bei 2 100 Wp, 3,0 bei 1 600 Wp, 4,0 bei 1 800 Wp.
    for nr, (region, kwp, wp) in enumerate([("NW", 0.8, 800), ("NW", 0.8, 800), ("NW", 0.8, 800), ("NW", 10.8, 800),
                                            ("NW", 0.8, 750), ("NW", 5.0, 2100), ("HE", 0.9, 850), ("HE", 0.8, None),
                                            ("HE", 3.0, 1600), ("HE", 4.0, 1800), ("SN", 0.6, 600),
                                            ("SN", 0.6, 600)], start=1):
        await geraet(region, kwp, wp, nr)
    for region, anzahl in (("NW", 1), ("HE", 2), ("SN", 2)):
        for _ in range(anzahl):
            await _anlage(db, region=region, kwp=10.0, monate={m: {"ertrag_kwh": 1000.0} for m in m12})

    a = (await rufe("", "balkonkraftwerk")).json()
    assert _pruefe_form(a) > 20
    assert [k["b"] for k in a["filter"]["optionen"]["klassen"]] == ["bis-800", "ueber-800"]
    assert a["filter"]["anlagen"] == {"wert": 12, "n": 12, "status": "ok"} and "r" not in a["filter"]
    assert a["kennzahlen"]["anteil"] == {"wert": 70.6, "n": 12, "status": "ok", "von": 17}
    # Monatszelle der Summe: zwei Geräte verborgen, drei gezeigt.
    zwei = (await rufe(f"?z={_t(m12[-3])}", "balkonkraftwerk")).json()["kennzahlen"]["erzeugt_kwh"]
    drei = (await rufe(f"?z={_t(m12[-2])}", "balkonkraftwerk")).json()["kennzahlen"]["erzeugt_kwh"]
    assert zwei == {"status": "unter_mindestgruppe"}
    assert drei == {"wert": 120.0, "n": 3, "status": "ok", "monate_gezaehlt": 1, "erster_monat": _t(m12[-2])}
    # «12 Monate»: die Summe zählt elf Monate (ohne den mit zwei Geräten); je Gerät (Regel 20) jedes Gerät mit seinen
    # Monaten als Mittel je Monat — alle zwölf mit 40 kWh, auch die zehn mit Lücken (vor Regel 20: nur zwei Geräte mit
    # jedem Monat, verborgen). Je kWp Modulleistung ohne das Gerät ohne Modulleistung.
    zwoelf = (await rufe("?z=12m", "balkonkraftwerk")).json()["kennzahlen"]
    assert zwoelf["erzeugt_kwh"]["monate_gezaehlt"] == 11
    assert zwoelf["erzeugung_je_geraet"]["zeitraum"] == {"wert": 40.0, "mittelwert": 40.0, "n": 12, "status": "ok",
                                                         "q1": 40.0, "q3": 40.0}
    assert zwoelf["ertrag_je_kwp"]["zeitraum"]["n"] == 11
    juengster = (await rufe(f"?z={_t(m12[-1])}", "balkonkraftwerk")).json()["kennzahlen"]
    assert juengster["erzeugung_je_geraet"]["zeitraum"]["n"] == 12
    assert juengster["ertrag_je_kwp"]["zeitraum"]["n"] == 11   # ohne das Gerät ohne Modulleistung
    gesamt = (await rufe("?z=gesamt", "balkonkraftwerk")).json()["kennzahlen"]["erzeugung_je_geraet"]
    assert gesamt == {"zeitraum": zwoelf["erzeugung_je_geraet"]["zeitraum"], "vorjahr": None}
    # Linie «Dach»: nur die fünf Anlagen ohne Balkonkraftwerk (je 100 kWh/kWp) — die Geräte (50 kWh/kWp) zählen nicht.
    monat = {z["monat"]: z for z in a["balkon_gegen_dach"]["monate"]}[_t(m12[-1])]
    assert monat["dach"] == {"wert": 100.0, "mittelwert": 100.0, "n": 5, "status": "ok", "q1": 100.0, "q3": 100.0}
    assert monat["balkon"]["n"] == 11
    # Verbreitung: NW 6 von 7, HE 4 von 6 gezeigt; SN 2 von 4 verborgen.
    verb = {z["region"]: z for z in a["verbreitung_nach_region"]["regionen"]}
    assert verb["NW"] == {"region": "NW", "wert": 85.7, "n": 6, "status": "ok", "von": 7}
    assert verb["SN"] == {"region": "SN", "status": "unter_mindestgruppe"}
    # Teil 1 von A4: die Zahl der Regionen ohne Wert (eine Region, nicht ihre zwei Geräte); «übrige» gibt es hier nicht.
    assert a["verbreitung_nach_region"]["regionen_ohne_wert"] == 1 and a["verbreitung_nach_region"]["uebrige"] is None
    # Nach Größe und «nur Balkonkraftwerk» am Grenzfall (0,9 kWp bei 850 Wp ist zusätzlich).
    # Feste Reihe mit drei Plätzen (bis 800 · über 800 bis 2 000 · über 2 000); leer bleibt leer, nichts zusammengelegt.
    assert [(k["klasse"], k.get("n")) for k in a["nach_groesse"]["klassen"]] == [
        ("bis-800", 7), ("800-2000", 3), ("ueber-2000", None)]   # über 2 000: ein Gerät, Schwelle drei
    assert a["nach_groesse"]["markiert"] == []
    assert a["nach_groesse"]["ohne_angabe"] == {"status": "unter_mindestgruppe"}
    aoz = a["allein_oder_zusaetzlich"]
    assert (aoz["nur_balkonkraftwerk"]["n"], aoz["zusaetzlich"]["n"]) == (6, 5)
    from dz.gruppen import nur_balkonkraftwerk

    assert nur_balkonkraftwerk(0.8, 750) and not nur_balkonkraftwerk(0.9, 850) and nur_balkonkraftwerk(0.9, 900)
    # Mit b: Gruppe der Klasse; markiert; Dach unverändert.
    gross = (await rufe("?b=ueber-800", "balkonkraftwerk")).json()
    assert gross["filter"]["anlagen"]["n"] == 4 and gross["nach_groesse"]["markiert"] == ["800-2000", "ueber-2000"]
    assert {z["monat"]: z for z in gross["balkon_gegen_dach"]["monate"]}[_t(m12[-1])]["dach"]["n"] == 5
    # Unbekannte Klasse und r/g: 422 bzw. nicht gelesen.
    assert (await rufe("?b=bis-2000", "balkonkraftwerk")).status_code == 422
    assert (await rufe("?r=NW&g=x", "balkonkraftwerk")).status_code == 200
    # «Regionen ohne Wert» zählt «ohne Zuordnung» nicht mit (wie ``kopf.regionen``): drei Anlagen in XX ohne
    # Balkonkraftwerk sind eine Zeile ohne Wert, die Zahl bleibt 1 (SN); Gegenprobe: eine weitere Region ohne Wert zählt.
    for _ in range(3):
        await _anlage(db, region="XX", kwp=10.0, monate={m: {"ertrag_kwh": 1000.0} for m in m12})
    verb = (await rufe("", "balkonkraftwerk")).json()["verbreitung_nach_region"]
    assert {"region": "XX", "status": "unter_mindestgruppe"} in verb["regionen"] and verb["regionen_ohne_wert"] == 1
    for _ in range(3):
        await _anlage(db, region="BE", kwp=10.0, monate={m: {"ertrag_kwh": 1000.0} for m in m12})
    assert (await rufe("", "balkonkraftwerk")).json()["verbreitung_nach_region"]["regionen_ohne_wert"] == 2


# ── Gestellte Beispieldateien der Oberfläche (§2 Regel 18) ─────────────────────────────────────────────

_BEISPIELE = Path(__file__).resolve().parents[2] / "frontend" / "src" / "dz" / "beispiele"
#: Schlüssel einer Wert-Form (``dz/antwort.py``); alles andere an einem Wert ist seine Beschriftung (monat, region …).
_WERT_SCHLUESSEL = {"status", "wert", "mittelwert", "n", "q1", "q3", "monate_gezaehlt", "erster_monat", "von"}


def _gestalt(obj):
    """Die Form einer Antwort ohne Werte: Schlüssel, Art der Blätter; eine Wert-Form mit ihrer Beschriftung als Blatt."""
    if isinstance(obj, dict):
        if "status" in obj:
            return ("Wert", tuple(sorted(set(obj) - _WERT_SCHLUESSEL)))
        return {k: _gestalt(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return ("Liste", tuple(sorted({repr(_gestalt(v)) for v in obj})))
    if obj is None or isinstance(obj, bool):
        return repr(obj) if obj is None else "bool"
    return "zahl" if isinstance(obj, (int, float)) else "text"


async def welt_beispiele(db) -> list[tuple[int, int]]:
    """Die Testwelt der gestellten Beispieldateien (erfundene Zahlen): 14 Anlagen über die 14 jüngsten Monate und eine in
    Österreich ohne Monatswerte (Schritt A6; die Reihen des Wetterdienstes legt der Test gestellt dazu); gibt die
    Monate zurück. Den jüngsten Monat melden nur die fünf aus NW: er ist «vorläufig» (5 von 14), «12 Monate» lässt ihn
    aus. Die fünf aus NW haben ein Balkonkraftwerk, ein E-Auto, eine Wallbox und Netzladung des Speichers; die aus NW und
    BY eine Luft-Wasser-, die
    aus HE eine Sole-Wasser-Wärmepumpe; jede Anlage einen Speicher. Entladung, Wärme und Ladung steigen mit der Nummer der
    Anlage (Schritt A4: Median und Durchschnitt unterscheiden sich)."""
    from core.spez_ertrag import jetzt_utc

    jahr, monat = jetzt_utc()
    letzte = [((jahr * 12 + monat - 1 - k) // 12, (jahr * 12 + monat - 1 - k) % 12 + 1) for k in range(14, 0, -1)]
    felder = dict(eigenverbrauch_kwh=50.0, eauto_km=100.0, autarkie_prozent=50.0, eigenverbrauch_prozent=70.0,
                  wp_stromverbrauch_kwh=10.0, wp_heizwaerme_kwh=30.0, netzbezug_kwh=200.0, soll_ertrag_kwh=90.0,
                  speicher_ladung_kwh=100.0, speicher_entladung_kwh=90.0)
    wp_art = {"NW": "luft_wasser", "BY": "luft_wasser", "HE": "sole_wasser"}
    soll_jahr = {"NW": 1100.0, "BY": 1000.0, "HE": 1200.0}   # Schritt A6: Hochrechnung; BE ohne Jahres-Soll
    nr = iter(range(14))
    for region, kwp, anzahl in (("NW", 10.0, 5), ("BY", 20.0, 5), ("HE", 10.0, 3), ("BE", 10.0, 1)):
        for _ in range(anzahl):
            i = next(nr)
            monate = letzte if region == "NW" else letzte[:-1]
            mit = dict(felder, speicher_entladung_kwh=80.0 + i, wp_heizwaerme_kwh=30.0 + 2 * i)
            if region == "NW":
                mit.update(bkw_erzeugung_kwh=20.0, eauto_ladung_gesamt_kwh=20.0 + 2 * i, eauto_ladung_pv_kwh=5.0,
                           wallbox_ladung_kwh=20.0 + 4 * i, wallbox_ladung_pv_kwh=10.0, wallbox_ladevorgaenge=4 + i,
                           speicher_ladung_netz_kwh=10.0 + i)   # Regel 22: Netzladung des Speichers
            await _anlage(db, region=region, kwp=kwp, speicher_kwh=10.0, monate={m: mit for m in monate},
                          hat_balkonkraftwerk=region == "NW", bkw_wp=800.0 if region == "NW" else None,
                          hat_eauto=region == "NW", hat_wallbox=region == "NW",
                          hat_waermepumpe=region in wp_art, wp_art=wp_art.get(region),
                          soll_jahr_kwh=soll_jahr.get(region))
    # Schritt A6: eine Anlage in Österreich (keine Reihe des Wetterdienstes), ohne Monatswerte.
    await _anlage(db, region="AT", kwp=10.0, speicher_kwh=10.0)
    return letzte


def beispiel_faelle(letzte: list[tuple[int, int]]) -> dict[str, dict[str, str]]:
    """Je Route und gestellter Datei die Anfrage an die Testwelt ``welt_beispiele``."""
    erster = f"?z={letzte[0][0]:04d}-{letzte[0][1]:02d}"
    return {
        "lage": {"vorgabe": "", "region": "?z=12m&r=NW", "region-und-groesse": "?r=NW&g=bis-10", "gesamt": "?z=gesamt"},
        # Schritt A5b: «verborgen» ist eine Kombination Region × Größe ohne Anlage (alter Verweis).
        "photovoltaik": {"vorgabe": "", "region": "?z=12m&r=NW", "verborgen": "?r=BE&g=ueber-10"},
        "balkonkraftwerk": {"vorgabe": "", "klasse": "?z=12m&b=alle", "verborgen": f"{erster}&b=alle"},
        "speicher": {"vorgabe": "", "klasse": "?z=12m&k=alle", "verborgen": erster},
        "waermepumpe": {"vorgabe": "", "bauart": "?z=12m&w=luft_wasser", "gesamt": "?z=gesamt"},
        "emobilitaet": {"vorgabe": "", "zwoelf": "?z=12m", "verborgen": erster},
        # Schritt A5: Vorgabe · zwei Merkmale weggelassen · verbreiterte Klasse (Zeilen ohne Wert von Hand) · «12 Monate»;
        # seit A5b «12 Monate» mit einer Anlage in der Gruppe (BE) und das Weglassen ohne «übrige».
        "rechner": {"vorgabe": "", "erweitert": "?g=bis-10&r=HE&wp=nein", "verbreitert": "?g=ueber-10",
                    "zwoelf": "?z=12m&g=bis-10&r=BE"},
        # Schritt A6: Vorgabe · früheres Jahr ohne Hochrechnung · gemeinsame Reihe · Region ohne Reihe · Quelle fehlt (vor
        # dem Speichern der Reihen gerufen, :data:`OHNE_REIHEN`).
        "wetter": {"vorgabe": "", "jahr": f"?z={letzte[0][0]}", "gemeinsam": "?r=BE", "ohne-reihe": "?r=AT",
                   "fehlt": ""},
        # Schritt A7: Route «Methode» — Vorgabe · Quelle fehlt · Schwellen umgestellt (:data:`SCHWELLEN_GESETZT`).
        "methode": {"vorgabe": "", "fehlt": "", "schwellen": ""},
    }


#: Fälle, die ohne gespeicherte Reihen des Wetterdienstes gerufen werden (Quelle fehlt).
OHNE_REIHEN = {("wetter", "fehlt"), ("methode", "fehlt")}
#: Fälle, die mit gesetzten Schwellen gerufen werden (Mindestgruppe drei, Quartile ab fünf) — Schritt A7.
SCHWELLEN_GESETZT = {("methode", "schwellen"): (3, 5)}


@pytest.mark.asyncio
async def test_gestellte_beispiele_haben_die_form_der_antwort(db, rufe, monkeypatch):
    """Die gestellten Antworten der Oberfläche (erfundene Zahlen, Regel 18) haben genau die Form einer echten Antwort.

    Echt heißt: die Route an einer SQLite-Testwelt — nicht die Kopie. Je Datei derselbe Fall (je Seite: Vorgabe · mit
    Filter, etwa Region über «12 Monate» ohne den vorläufigen Monat · Region und Größe oder ein Fall mit verborgenen
    Werten · auf «Lage» und «Wärmepumpe» «Gesamt»); verglichen werden Schlüssel und Art der Blätter, nicht die Werte. Dazu
    hält jede gestellte Datei die Antwortform selbst ein (``_pruefe_form``: Wert ab drei, Quartile ab fünf, Durchschnitt
    in jeder Lage, kein Höchst- oder Kleinstwert).
    """
    import wetter_gestellt

    faelle = beispiel_faelle(await welt_beispiele(db))
    assert sorted(p.name for p in _BEISPIELE.iterdir()) == sorted(
        f"gestellt-{route}-{n}.json" for route, je in faelle.items() for n in je)
    ohne_reihen = {fall: await rufe(faelle[fall[0]][fall[1]], fall[0]) for fall in sorted(OHNE_REIHEN)}
    assert all(e.json()["quelle"]["status"] == "fehlt" for e in ohne_reihen.values())
    await wetter_gestellt.speichern(db)
    gefunden = {"eine Anlage": 0, "Band aus zwei": 0, "ohne Anlage": 0}
    for route, je in faelle.items():
        for name, query in je.items():
            schwellen = SCHWELLEN_GESETZT.get((route, name), (1, 2))
            with monkeypatch.context() as m:
                m.setattr(gruppen, "MINDESTGRUPPE", schwellen[0])
                m.setattr(gruppen, "QUARTILE_AB", schwellen[1])
                echt = ohne_reihen.get((route, name)) or await rufe(query, route)
                assert echt.status_code == 200, (route, name, echt.text)
                gestellt = json.loads((_BEISPIELE / f"gestellt-{route}-{name}.json").read_text())
                assert _gestalt(gestellt) == _gestalt(echt.json()), (route, name)
                ohne_anlage = gestellt.get("filter", {}).get("anlagen") == {"status": "unter_mindestgruppe"}
                # «Methode» trägt nur den Kopf als Wert-Formen (Schritt A7).
                assert _pruefe_form(gestellt) > (0 if ohne_anlage or route == "methode" else 10), (route, name)
            assert gestellt["kopf"]["stand"].startswith("2030"), (route, name)   # erkennbar erfundener Stand
            if "quelle" in gestellt:   # Schritt A6: auch der Stand des Wetterdienstes erkennbar erfunden (oder «fehlt»)
                q = gestellt["quelle"]
                assert (q["status"], q["stand"], q["abgerufen"]) == ("fehlt", None, None) or (
                    q["stand"].startswith("2030") and q["abgerufen"].startswith("2030")), (route, name)
            assert (gestellt["kopf"]["mindestgruppe"], gestellt["kopf"]["quartile_ab"]) == schwellen, (route, name)
            text = json.dumps(gestellt)
            gefunden["eine Anlage"] += '"n": 1, "status": "ok"' in text
            gefunden["Band aus zwei"] += bool(re.search(r'"n": 2, "status": "[a-z]+", "q1"', text))
            gefunden["ohne Anlage"] += ohne_anlage
    # Schritt A5b: mindestens je eine Datei zeigt einen Wert aus einer Anlage, ein Band aus zwei und eine Fläche ohne Anlage.
    assert all(gefunden.values()), gefunden
    # Schritt A7 (Punkt 1): jede Zahl einer gestellten Datei trägt höchstens die Stellen, auf die der Server an derselben
    # Stelle rundet. Die Stellen je Pfad liefert ein Lauf derselben Fälle mit einer Marke statt der Rundung.
    stellen = await _stellen_je_pfad(faelle, rufe)
    zu_viele = [(route, name, *f) for route, je in faelle.items() for name in je for f in _stellen_zu_viel(
        route, name, json.loads((_BEISPIELE / f"gestellt-{route}-{name}.json").read_text()), stellen)]
    assert not zu_viele, zu_viele[:10]
    ohne_marke = sorted({schluessel for schluessel, st in stellen.items() if None in st})
    assert not ohne_marke, ohne_marke[:10]   # jede Kommazahl der Antwort kommt aus der einen Rundung
    # Gegenprobe: ein fehlendes Feld und ein Höchstwert ändern die Form.
    gestellt = json.loads((_BEISPIELE / "gestellt-lage-vorgabe.json").read_text())
    echt = _gestalt((await rufe("")).json())
    ohne = json.loads(json.dumps(gestellt))
    assert _gestalt(gestellt) == echt
    del ohne["filter"]["anlagen"]
    assert _gestalt(ohne) != echt
    mit = json.loads(json.dumps(gestellt))
    mit["monatszahl"]["ertrag_je_kwp"]["max_anlage"] = {"wert": 1.0, "n": 50, "status": "ok"}
    assert _gestalt(mit) != echt
    with pytest.raises(AssertionError):
        _pruefe_form(mit)
    # Gegenprobe Stellen: eine Stelle mehr am Ertrag je kWp der Monatszahl wird gefunden.
    mehr = json.loads(json.dumps(gestellt))
    zeitraum = mehr["monatszahl"]["ertrag_je_kwp"]["zeitraum"]
    zeitraum["wert"] += 0.5 * 10 ** -(max(stellen[("lage", "vorgabe", "monatszahl.ertrag_je_kwp.zeitraum.wert")]) + 1)
    assert [f[0] for f in _stellen_zu_viel("lage", "vorgabe", mehr, stellen)] == [
        "monatszahl.ertrag_je_kwp.zeitraum.wert"]


#: Marke statt Rundung: die Zahl verrät die Stellen, mit denen ``antwort._runden`` gerufen wurde.
_MARKE = {0: 98765, 1: 98765.1, 2: 98765.11, 3: 98765.111}
#: Fälle ohne gespeicherte Reihen laufen nicht mit Marke; ihre Stellen sind die des Falls daneben.
_MARKEN_FALL = {("wetter", "fehlt"): "vorgabe", ("methode", "fehlt"): "vorgabe"}


def _zahlen(obj, pfad: str = ""):
    """Jede Zahl einer Antwort mit ihrem Pfad (Listenplätze als ``[]``)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _zahlen(v, f"{pfad}.{k}" if pfad else k)
    elif isinstance(obj, list):
        for v in obj:
            yield from _zahlen(v, f"{pfad}[]")
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        yield pfad, obj


def _ziffern(x) -> int:
    """Nachkommastellen einer Zahl, wie JSON sie schreibt."""
    return 0 if isinstance(x, int) else max(0, -Decimal(repr(x)).normalize().as_tuple().exponent)


def _stellen_zu_viel(route: str, name: str, gestellt: dict, stellen: dict) -> list[tuple[str, float]]:
    """Die Zahlen einer gestellten Datei mit mehr Stellen, als der Server an ihrem Pfad im selben Fall rundet."""
    fall = _MARKEN_FALL.get((route, name), name)
    return [(pfad, x) for pfad, x in _zahlen(gestellt) if _ziffern(x) > max(stellen.get((route, fall, pfad), {0}))]


async def _stellen_je_pfad(faelle, rufe) -> dict[tuple[str, str, str], set]:
    """Je Fall und Pfad die Stellen der einen Rundung; ``None`` für eine Kommazahl, die nicht aus ihr kommt."""
    marke_zu_stellen = {v: k for k, v in _MARKE.items()}
    aus: dict[tuple[str, str, str], set] = {}
    with pytest.MonkeyPatch.context() as m:
        m.setattr(dz_antwort, "_runden", lambda x, stellen: _MARKE[stellen])
        for route, je in faelle.items():
            for name, query in je.items():
                if (route, name) in OHNE_REIHEN:
                    continue
                for pfad, x in _zahlen((await rufe(query, route)).json()):
                    st = marke_zu_stellen.get(x, 0 if isinstance(x, int) else None)
                    aus.setdefault((route, name, pfad), set()).add(st)
    return aus
