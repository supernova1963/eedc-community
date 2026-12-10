"""Route «Lage» der neuen Seite (``api/dz.py``) mit Filter, Bestand und Antwortform — «Community-Site: Neu», A1.

Gefahren über den Vorschau-Pfad einer eigenen App (``dz/vorschau.richte_vorschau_ein``) gegen die
SQLite-Testdatenbank. Geprüft wird, was ein Anwender sähe:

* **Unter der Mindestgruppe steht nicht in der Antwort** — die rohe Antwort wird nach den Werten der einen
  kleinen Anlage durchsucht, nicht nur ein Feld (Gegenprobe: mit drei solchen Anlagen stehen sie drin).
* Fest gegen frei (§2 Regel 4), unbekannte Werte 422, Zeile «übrige» bei abgefragter Gruppe (§2 Regel 5).
* Monatszahl über mehrere Monate nur mit vollständigen Anlagen, bei ``gesamt`` ``null`` (§2 Regel 11);
  Autarkie und Eigenverbrauch nur bei einem Monat (§2 Regel 13); Quartile erst ab fünf.
* Unmögliche Mengen zählen nicht (``core/mengen_plausibel``, je ein Fall Regel W und V).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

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
            assert not any(w in k.lower() for w in ("max", "min_", "hoechst", "kleinst")), (pfad, k)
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
    assert erst["kopf"]["mindestgruppe"] == 3 and erst["kopf"]["anlagen"] == 9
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
async def test_filter_fest_frei_uebrige_und_422(db, rufe):
    await _welt_lage(db)
    # Frei gefiltert (Region und Größe): keine Summe, kein Mittelwert.
    frei = await rufe("?z=2024-02&r=NW&g=bis-10")
    assert frei.json()["summen"] is None and "mittelwert" not in frei.text
    assert frei.json()["filter"]["fest"] is False
    assert frei.json()["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["wert"] == 10.0   # Median bleibt
    # Fest: Summen und Mittelwert.
    nw = (await rufe("?z=2024-02&r=NW")).json()
    assert nw["filter"]["fest"] is True
    assert nw["summen"]["anlagen"] == {"wert": 5, "n": 5, "status": "ok"}
    assert nw["monatszahl"]["ertrag_je_kwp"]["mittelwert"] == {"wert": 10.0, "n": 5, "status": "ok"}
    # Die Zeile «übrige»: HE (3) ist nachgerückt, damit BY (1) nicht als Gesamt minus Gezeigtes erscheint.
    rest = (await rufe("?z=2024-02&r=uebrige")).json()["summen"]
    assert rest["anlagen"] == {"wert": 4, "n": 4, "status": "uebrige"}
    gesamt = (await rufe("?z=2024-02")).json()["summen"]
    assert gesamt["eauto_km"]["wert"] - nw["summen"]["eauto_km"]["wert"] == rest["eauto_km"]["wert"]
    # Zusammengelegte Klasse trägt den Status.
    gross = (await rufe("?z=2024-02&g=ueber-10")).json()
    assert gross["summen"]["anlagen"] == {"wert": 4, "n": 4, "status": "zusammengelegt"}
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
    gesamt = (await rufe("?z=gesamt")).json()["summen"]["erzeugt_kwh"]
    assert gesamt == {"wert": 964.0, "n": 9, "status": "ok", "monate_gezaehlt": 3, "erster_monat": "2024-01"}
    assert (await rufe("?z=2023-12")).json()["summen"]["erzeugt_kwh"] == {"status": "unter_mindestgruppe"}
    # Gegenprobe: mit einer dritten Anlage im Dezember zählt er.
    await _anlage(db, region="HE", monate={(2023, 12): {"ertrag_kwh": 1.0}})
    gesamt = (await rufe("?z=gesamt")).json()["summen"]["erzeugt_kwh"]
    assert (gesamt["wert"], gesamt["monate_gezaehlt"], gesamt["erster_monat"]) == (1076.0, 4, "2023-12")
