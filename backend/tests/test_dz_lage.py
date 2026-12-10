"""Route «Lage» der neuen Seite (``api/dz.py``) mit Filter, Bestand und Antwortform — «Community-Site: Neu», A1.

Gefahren über den Vorschau-Pfad einer eigenen App (``dz/vorschau.richte_vorschau_ein``) gegen die
SQLite-Testdatenbank. Geprüft wird, was ein Anwender sähe:

* **Unter der Mindestgruppe steht nicht in der Antwort** — die rohe Antwort wird nach den Werten der einen
  kleinen Anlage durchsucht, nicht nur ein Feld (Gegenprobe: mit drei solchen Anlagen stehen sie drin).
* Summen nur ohne Filter und je Region, kein Mittelwert (§2 Regel 4), unbekannte Werte 422, Zeile «übrige» bei
  abgefragter Gruppe (§2 Regel 5); ein Monat unter der Mindestgruppe ist nicht wählbar (§2 Regel 19).
* Abstandsregel (§2 Regel 16) und Summe neben Median erst ab acht Anlagen (§2 Regel 17).
* Monatszahl über mehrere Monate nur mit vollständigen Anlagen, bei ``gesamt`` ``null`` (§2 Regel 11);
  Autarkie und Eigenverbrauch nur bei einem Monat (§2 Regel 13); Quartile erst ab fünf.
* Unmögliche Mengen zählen nicht (``core/mengen_plausibel``, je ein Fall Regel W und V).
* Die gestellten Beispieldateien der Oberfläche haben die Form einer echten Antwort (§2 Regel 18).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from core.database import get_db
from dz import bestand
from dz.vorschau import richte_vorschau_ein
from models import Anlage, Monatswert

PFAD = "testpfad-vorschau-0001"
_NR = iter(range(1, 10**6))


async def _anlage(db, *, region="NW", kwp=10.0, speicher_kwh=None, monate=None, **ausstattung) -> Anlage:
    a = Anlage(anlage_hash=f"{next(_NR):064x}", region=region, kwp=kwp, ausrichtung="süd", neigung_grad=30,
               installation_jahr=2020, speicher_kwh=speicher_kwh, **ausstattung)
    db.add(a)
    await db.flush()
    for (jahr, monat), felder in (monate or {}).items():
        db.add(Monatswert(anlage_id=a.id, jahr=jahr, monat=monat, **{"ertrag_kwh": 100.0, **felder}))
    await db.commit()
    return a


@pytest_asyncio.fixture
async def rufe(db, tmp_path):
    app = FastAPI()
    assert richte_vorschau_ein(app, pfad=PFAD, ordner=tmp_path)

    async def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        async def _rufe(query: str = "") -> httpx.Response:
            bestand.zuruecksetzen()  # Daten ändern sich im Test
            return await client.get(f"/{PFAD}/api/dz/lage{query}")

        yield _rufe
    bestand.zuruecksetzen()


def _steht_drin(text: str, zahl: str) -> bool:
    """``zahl`` als ganze Zahl im JSON (nicht als Teil von 119.9 oder 12242.4)."""
    return re.search(rf"(?<![0-9.]){re.escape(zahl)}(?![0-9])", text) is not None


def _pruefe_form(obj, pfad="") -> int:
    """Jede Wert-Form rekursiv: unter der Mindestgruppe nur ``status``; Wert ab drei, Quartile ab fünf."""
    gezaehlt = 0
    if isinstance(obj, dict):
        for k in obj:
            assert not any(w in k.lower() for w in ("max", "min_", "hoechst", "kleinst", "mittelwert")), (pfad, k)
        if obj.get("status") == "unter_mindestgruppe":
            assert set(obj) - {"monat", "region"} == {"status"}, pfad   # nur die Beschriftung daneben
        if "wert" in obj and "n" in obj:
            assert obj["n"] >= 3, pfad
            gezaehlt += 1
        if "q1" in obj or "q3" in obj:
            assert obj["n"] >= 5, pfad
        for k, v in obj.items():
            gezaehlt += _pruefe_form(v, f"{pfad}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            gezaehlt += _pruefe_form(v, f"{pfad}[{i}]")
    return gezaehlt


_MONATE = [(2024, 1), (2024, 2), (2024, 3)]
#: Werte der einen kleinen Anlage — so gewählt, dass sie gerundet unverwechselbar sind.
_KLEIN = dict(ertrag_kwh=1234.5, eauto_km=4242.4, autarkie_prozent=33.3, eigenverbrauch_prozent=66.6)
_KLEIN_TEXTE = ("98.76", "4242.4", "33.3", "66.6", "1234.5", "12.5", "9.9")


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
    assert _steht_drin(by.text, "98.76") and _steht_drin(by.text, "33.3")
    mz = by.json()["monatszahl"]
    assert mz["ertrag_je_kwp"]["zeitraum"] == {"wert": 98.76, "n": 3, "status": "ok"}
    assert mz["autarkie_prozent"]["zeitraum"] == {"wert": 33.3, "n": 3, "status": "ok"}
    assert by.json()["summen"]["eauto_km"] == {"wert": 12727.2, "n": 3, "status": "ok",
                                               "monate_gezaehlt": 1, "erster_monat": "2024-02"}


@pytest.mark.asyncio
async def test_summen_nur_community_und_region_uebrige_und_422(db, rufe):
    """§2 Regel 4: Summen ohne Filter und je Region (auch «uebrige»); mit ``g`` keine; nirgends ein Mittelwert."""
    await _welt_lage(db)
    # Größe gewählt, mit und ohne Region: keine Summe, kein Mittelwert; der Median bleibt.
    for query in ("?z=2024-02&r=NW&g=bis-10", "?z=2024-02&g=bis-10", "?z=2024-02&g=ueber-10", "?z=12m&g=bis-10"):
        mit_g = await rufe(query)
        assert mit_g.json()["summen"] is None and "mittelwert" not in mit_g.text, query
        assert mit_g.json()["filter"]["mit_summen"] is False, query
    frei = (await rufe("?z=2024-02&r=NW&g=bis-10")).json()
    assert frei["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["wert"] == 10.0
    assert frei["filter"]["anlagen"] == {"wert": 5, "n": 5, "status": "ok"}   # Gruppengröße als eigenes Feld
    # Ohne Filter und je Region: Summen, kein Mittelwert.
    nw = (await rufe("?z=2024-02&r=NW")).json()
    assert nw["filter"]["mit_summen"] is True and nw["filter"]["anlagen"] == {"wert": 5, "n": 5, "status": "ok"}
    assert nw["summen"]["anlagen"] == {"wert": 5, "n": 5, "status": "ok"}
    assert set(nw["monatszahl"]["ertrag_je_kwp"]) == {"zeitraum", "vorjahr"}
    for z in ("", "?z=2024-02", "?z=12m", "?z=2024", "?z=gesamt"):
        assert "mittelwert" not in (await rufe(z)).text, z
    # Die Zeile «übrige»: HE (3) ist nachgerückt, damit BY (1) nicht als Gesamt minus Gezeigtes erscheint.
    rest = (await rufe("?z=2024-02&r=uebrige")).json()["summen"]
    assert rest["anlagen"] == {"wert": 4, "n": 4, "status": "uebrige"}
    gesamt = (await rufe("?z=2024-02")).json()["summen"]
    assert gesamt["eauto_km"]["wert"] - nw["summen"]["eauto_km"]["wert"] == rest["eauto_km"]["wert"]
    assert (await rufe("?z=2024-02&r=uebrige")).json()["filter"]["anlagen"] == {"wert": 4, "n": 4, "status": "ok"}
    # Zusammengelegte Klasse: der Status steht in der Filterzeile; Summen gibt es dort keine.
    gross = (await rufe("?z=2024-02&g=ueber-10")).json()
    assert {"g": "ueber-10", "name": "über 10 kWp", "status": "zusammengelegt"} in gross["filter"]["optionen"]["groessen"]
    assert gross["summen"] is None and gross["filter"]["anlagen"] == {"wert": 4, "n": 4, "status": "ok"}
    assert "q1" not in gross["monatszahl"]["ertrag_je_kwp"]["zeitraum"]   # vier Anlagen: nur Median
    # Unbekannte Werte: 422 mit deutschem Satz.
    for query in ("z=2023-13", "z=2030", "z=morgen", "r=BY", "r=HE", "r=ZZ", "g=7-10", "g=alle"):
        antwort = await rufe(f"?{query}")
        assert antwort.status_code == 422, query
        assert antwort.headers["x-robots-tag"] == "noindex, nofollow", query
        assert any(w in antwort.json()["detail"] for w in ("Unbekannt", "keine Daten")), query


@pytest.mark.asyncio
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
    assert maerz["monatszahl"]["autarkie_prozent"]["zeitraum"] == {"wert": 15.0, "n": 4, "status": "ok"}
    april = (await rufe("?z=2024-04")).json()["monatszahl"]["autarkie_prozent"]["zeitraum"]
    assert (april["n"], april["q1"], april["wert"], april["q3"]) == (6, 12.5, 25.0, 37.5)
    mai = (await rufe("?z=2024-05")).json()["monatszahl"]["eigenverbrauch_prozent"]["zeitraum"]
    assert mai == {"wert": 71.0, "n": 3, "status": "ok"}

    for z in ("2024", "12m"):
        mz = (await rufe(f"?z={z}")).json()["monatszahl"]
        assert mz["ertrag_je_kwp"]["zeitraum"] == {"wert": 120.0, "n": 5, "status": "ok", "q1": 120.0, "q3": 120.0}
        assert mz["autarkie_prozent"] is None and mz["eigenverbrauch_prozent"] is None
    gesamt = (await rufe("?z=gesamt")).json()["monatszahl"]
    assert gesamt == {"ertrag_je_kwp": None, "autarkie_prozent": None, "eigenverbrauch_prozent": None}
    assert '"ertrag_je_kwp": null' in json.dumps(gesamt)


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


#: Abstandsregel: je Monat (Autarkie) die Zahl der NW-Anlagen mit 20 kWp (B) und der HE-Anlagen (C) mit Wert.
#: Die fünf NW-Anlagen mit 10 kWp (A) haben jeden Monat einen Wert.
_ABSTAND = {1: (0, 0), 2: (1, 0), 3: (2, 3), 4: (3, 1), 5: (3, 2), 6: (3, 3)}


@pytest.mark.asyncio
async def test_abstandsregel_je_obergruppe(db, rufe, monkeypatch):
    """§2 Regel 16: eine Gruppe zeigt in einer Zahlenreihe Lagewerte nur, wenn keine Obergruppe dort eine oder zwei
    Anlagen mehr hat. Klassen: «bis 10 kWp» (A und C, zehn Anlagen) · «über 10 kWp» (B, fünf).

    Monat (B, C) · Zelle NW × bis 10 (5) gegen NW (5 + B) und bis 10 (5 + C) · NW gegen Community (5 + B + C) ·
    bis 10 gegen Community: Abstand 0 und 3 zeigen, 1 und 2 nicht.
    """
    for gruppe, region, kwp in (("A", "NW", 10.0), ("B", "NW", 20.0), ("C", "HE", 10.0)):
        for i in range(5):
            monate = {}
            for m, (b, c) in _ABSTAND.items():
                hat = gruppe == "A" or (gruppe == "B" and i < b) or (gruppe == "C" and i < c)
                monate[(2024, m)] = {"autarkie_prozent": 10.0 * (i + 1)} if hat else {}
            await _anlage(db, region=region, kwp=kwp, monate=monate)

    def aut(query):
        return rufe(query)

    erwartet = {   # Monat: (Zelle, NW, bis 10) gezeigt?
        1: (True, True, True),     # Abstände 0 · 0 · 0
        2: (False, True, False),   # Zelle–NW 1; NW–Community 0; bis 10–Community 1
        3: (False, True, False),   # Zelle–NW 2, Zelle–bis 10 3; NW–Community 3; bis 10–Community 2
        4: (False, False, True),   # Zelle–bis 10 1; NW–Community 1; bis 10–Community 3
        5: (False, False, True),   # Zelle–bis 10 2; NW–Community 2; bis 10–Community 3
        6: (True, True, True),     # Abstände 3 · 3 · 3
    }
    for m, (zelle, nw, klasse) in erwartet.items():
        z = f"z=2024-{m:02d}"
        for query, gezeigt in ((f"?{z}&r=NW&g=bis-10", zelle), (f"?{z}&r=NW", nw), (f"?{z}&g=bis-10", klasse)):
            w = (await aut(query)).json()["monatszahl"]["autarkie_prozent"]["zeitraum"]
            if gezeigt:
                assert "wert" in w and w["n"] >= 5, (query, w)
            else:
                assert w == {"status": "unter_mindestgruppe"}, (query, w)
        # Ohne Filter gibt es keine Obergruppe; der Ertrag (alle 15 mit Wert) ist nie betroffen.
        alle = (await aut(f"?{z}")).json()["monatszahl"]
        assert "wert" in alle["autarkie_prozent"]["zeitraum"]
        assert "wert" in (await aut(f"?{z}&r=NW&g=bis-10")).json()["monatszahl"]["ertrag_je_kwp"]["zeitraum"]

    # Gegenprobe: ohne die Abstandsregel zeigen alle diese Gruppen ihre Lagewerte (sie haben je mindestens fünf).
    from dz import antwort as antwort_modul

    monkeypatch.setattr(antwort_modul, "lagewerte_erlaubt", lambda n, ober=(): True)
    for m in (2, 3, 4, 5):
        z = f"z=2024-{m:02d}"
        for query in (f"?{z}&r=NW&g=bis-10", f"?{z}&r=NW", f"?{z}&g=bis-10"):
            assert "wert" in (await aut(query)).json()["monatszahl"]["autarkie_prozent"]["zeitraum"], query


@pytest.mark.asyncio
async def test_summe_neben_median_erst_ab_acht(db, rufe):
    """§2 Regel 17: Summe der Speicherkapazität neben ihrem Median erst ab acht Anlagen — eine Region darunter steht
    in der Reihe der Speicher-Summe im Rest (Schwelle acht, Nachrücken); ihr Median bleibt ihr eigener."""
    m = {(2024, 1): {}}
    for _ in range(5):
        await _anlage(db, region="NW", speicher_kwh=10.0, monate=m)
    # Fünf Anlagen mit Speicher in der ganzen Community: der Rest erreicht acht nie — keine Summe, nur der Median.
    alle = (await rufe("?z=2024-01")).json()["summen"]
    assert alle["speicher_kwh"] == {"status": "unter_mindestgruppe"} and alle["speicher_kwh_median"]["n"] == 5
    for _ in range(2):
        await _anlage(db, region="NW", speicher_kwh=10.0, monate=m)
    for region, anzahl, kwh in (("HE", 10, 5.0), ("BY", 12, 1.0)):
        for _ in range(anzahl):
            await _anlage(db, region=region, speicher_kwh=kwh, monate=m)
    # NW (7) in den Rest; Rest 7 < 8 → HE (10) rückt nach; BY (12) steht selbst.
    nw = (await rufe("?z=2024-01&r=NW")).json()["summen"]
    assert nw["speicher_kwh"] == {"wert": 120.0, "n": 17, "status": "uebrige"}
    assert nw["speicher_kwh_median"] == {"wert": 10.0, "n": 7, "status": "ok", "q1": 10.0, "q3": 10.0}
    assert nw["anlagen"] == {"wert": 7, "n": 7, "status": "ok"}   # andere Summen: Schwelle drei
    assert (await rufe("?z=2024-01&r=HE")).json()["summen"]["speicher_kwh"]["status"] == "uebrige"
    by = (await rufe("?z=2024-01&r=BY")).json()["summen"]
    assert by["speicher_kwh"] == {"wert": 12.0, "n": 12, "status": "ok"} and by["speicher_kwh_median"]["n"] == 12
    # Gesamt minus Gezeigtes ist die Zeile «übrige» (17 Anlagen), nicht die Summe der sieben NW-Anlagen.
    gesamt = (await rufe("?z=2024-01")).json()["summen"]["speicher_kwh"]
    assert gesamt["wert"] - by["speicher_kwh"]["wert"] == nw["speicher_kwh"]["wert"] != 70.0
    # Gegenprobe: mit der achten Anlage steht NW selbst, Summe und Median nebeneinander.
    await _anlage(db, region="NW", speicher_kwh=10.0, monate=m)
    nw = (await rufe("?z=2024-01&r=NW")).json()["summen"]
    assert nw["speicher_kwh"] == {"wert": 80.0, "n": 8, "status": "ok"}
    assert nw["speicher_kwh_median"]["n"] == 8


@pytest.mark.asyncio
async def test_abstandsregel_mehrere_stufen(db, rufe):
    """§2 Regel 16, mehrere Stufen: Zelle NW × «bis 15» = NW = «bis 15» (drei Anlagen mit Autarkie), die ganze
    Community hat k mehr (HE, 20 kWp, k von fünf mit Autarkie). Bei k = 1 oder 2 sind NW und «bis 15» verborgen
    (Abstand zur Community), und die Zelle mit Abstand 0 zu beiden auch — sonst zeigte sie deren Werte."""
    for i in range(3):
        await _anlage(db, region="NW", kwp=10.0,
                      monate={(2024, m): {"autarkie_prozent": 10.0 * (i + 1)} for m in range(1, 5)})
    for i in range(5):
        await _anlage(db, region="HE", kwp=20.0,
                      monate={(2024, m): ({"autarkie_prozent": 50.0} if i < k else {}) for m, k in
                              ((1, 0), (2, 1), (3, 2), (4, 3))})
    klassen = [k["g"] for k in (await rufe("?z=2024-01")).json()["filter"]["optionen"]["groessen"]]
    assert klassen == ["bis-15", "ueber-15"]
    for monat, gezeigt in ((1, True), (2, False), (3, False), (4, True)):
        z = f"z=2024-{monat:02d}"
        for query in (f"?{z}&r=NW&g=bis-15", f"?{z}&r=NW", f"?{z}&g=bis-15"):
            w = (await rufe(query)).json()["monatszahl"]["autarkie_prozent"]["zeitraum"]
            assert ("wert" in w) is gezeigt, (query, w)
    # Gegenprobe: nur eine Stufe gezählt (Obergruppen ohne ihre eigenen) zeigte die Zelle bei k = 1 und 2.
    from dz import gruppen

    assert gruppen.lagewerte_erlaubt(3, [3, 3]) and not gruppen.lagewerte_erlaubt(
        3, [gruppen.Obergruppe(3, (gruppen.Obergruppe(4),)), gruppen.Obergruppe(3, (gruppen.Obergruppe(4),))])


# ── Gestellte Beispieldateien der Oberfläche (§2 Regel 18) ─────────────────────────────────────────────

_BEISPIELE = Path(__file__).resolve().parents[2] / "frontend" / "src" / "dz" / "beispiele"
#: Schlüssel einer Wert-Form (``dz/antwort.py``); alles andere an einem Wert ist seine Beschriftung (monat, region …).
_WERT_SCHLUESSEL = {"status", "wert", "n", "q1", "q3", "monate_gezaehlt", "erster_monat", "von"}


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


@pytest.mark.asyncio
async def test_gestellte_beispiele_haben_die_form_der_antwort(db, rufe):
    """Die gestellten Antworten der Oberfläche (erfundene Zahlen, Regel 18) haben genau die Form einer echten Antwort.

    Echt heißt: die Route an einer SQLite-Testwelt — nicht die Kopie. Je Datei derselbe Fall (Vorgabe · Region über
    ein Jahr · Region und Größe · «Gesamt»); verglichen werden Schlüssel und Art der Blätter, nicht die Werte. Dazu
    hält jede gestellte Datei die Antwortform selbst ein (``_pruefe_form``: Wert ab drei, Quartile ab fünf, kein
    Mittelwert, kein Höchst- oder Kleinstwert).
    """
    from core.spez_ertrag import jetzt_utc

    jahr, monat = jetzt_utc()
    letzte = [((jahr * 12 + monat - 1 - k) // 12, (jahr * 12 + monat - 1 - k) % 12 + 1) for k in range(14, 0, -1)]
    felder = dict(eigenverbrauch_kwh=50.0, eauto_km=100.0, autarkie_prozent=50.0, eigenverbrauch_prozent=70.0,
                  wp_stromverbrauch_kwh=10.0, wp_heizwaerme_kwh=30.0, netzbezug_kwh=200.0)
    for region, kwp, anzahl in (("NW", 10.0, 5), ("BY", 20.0, 5), ("HE", 10.0, 3), ("BE", 10.0, 1)):
        for _ in range(anzahl):
            await _anlage(db, region=region, kwp=kwp, speicher_kwh=10.0, monate={m: felder for m in letzte})
    faelle = {"vorgabe": "", "region": f"?z={letzte[-1][0]}&r=NW", "region-und-groesse": "?r=NW&g=bis-10",
              "gesamt": "?z=gesamt"}
    assert sorted(p.name for p in _BEISPIELE.iterdir()) == sorted(f"gestellt-lage-{n}.json" for n in faelle)
    for name, query in faelle.items():
        echt = (await rufe(query)).json()
        gestellt = json.loads((_BEISPIELE / f"gestellt-lage-{name}.json").read_text())
        assert _gestalt(gestellt) == _gestalt(echt), name
        assert _pruefe_form(gestellt) > 10, name
        assert gestellt["kopf"]["stand"].startswith("2030"), name   # erkennbar erfundener Stand
    # Gegenprobe: ein fehlendes Feld und ein Mittelwert ändern die Form.
    gestellt = json.loads((_BEISPIELE / "gestellt-lage-vorgabe.json").read_text())
    echt = _gestalt((await rufe("")).json())
    ohne = json.loads(json.dumps(gestellt))
    del ohne["filter"]["anlagen"]
    assert _gestalt(ohne) != echt
    mit = json.loads(json.dumps(gestellt))
    mit["monatszahl"]["ertrag_je_kwp"]["mittelwert"] = {"wert": 1.0, "n": 50, "status": "ok"}
    assert _gestalt(mit) != echt
    with pytest.raises(AssertionError):
        _pruefe_form(mit)
