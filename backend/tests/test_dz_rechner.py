"""Rechner «Anlage wie meine» (``api/dz_rechner.py``, ``dz/rechner.py``, ``gruppen.erweitern``) — «Community-Site: Neu»,
Schritt A5.

Dieselbe Testwelt wie ``test_dz_lage.py`` (SQLite im Speicher, ``_anlage`` und der Aufruf ``rufe`` von dort);
alle Zahlen erfunden und rund. Geprüft wird, was ein Anwender sähe, je mit Gegenprobe im selben Test: gezählt wird an
den Anlagen mit Ertrag in mindestens einem Monat des Zeitraums (Bau-Konzept §2 Regel 20, auch bei «Gesamt»), die Gruppe
trägt auch die Anlagen ohne Ertrag ·
Reihenfolge des Weglassens · Verbreiterung · fehlendes ``g`` · 422 · Block ``null`` bei ausgeschlossenem Bauteil ·
Autarkie nur bei einem Monat · kein Schlüssel mit «max» oder «min» · die Zeilen gleich «Lage» und «Photovoltaik» bei
gleicher Gruppe · Anteil-Zeile eines gewählten Merkmals entfällt · wählbare Werte (Schritt A6).
"""
from __future__ import annotations

import pytest

import test_dz_lage
from dz.antwort import UNTER
from test_dz_lage import _anlage, _letzte_monate, _pruefe_form, _t

#: Der Aufruf der Testwelt (Fixture aus ``test_dz_lage.py``).
rufe = test_dz_lage.rufe


async def _welt(db) -> list[tuple[int, int]]:
    """16 Anlagen über die 13 jüngsten Monate (erfunden). Den jüngsten Monat melden drei nicht (A3, D2, D3).

    * A1–A3: NW, 12 kWp, süd, Speicher 8 kWh, Wärmepumpe · B1–B3: HE, 12 kWp, süd, Speicher 8 kWh, Wärmepumpe
    * C1–C5: NW, 9 kWp, ost-west, ohne Speicher, E-Auto mit Wallbox · E1: NW, 9 kWp, west, ohne Speicher
    * D1–D3: BY, 20 kWp, süd, Speicher 15 kWh, E-Auto · F1: SL, 12 kWp, gemischt, ohne Speicher

    Größen am Bestand: «bis 10 kWp» (6) · «über 10 bis 15 kWp» (7) · «über 15 kWp» (3, zusammengelegt). Regionen: SL (1) im
    Rest, BY (3) rückt nach → gezeigt HE und NW, «übrige» (4). Ausrichtung wählbar: süd (9), ost-west (5).
    """
    m = _letzte_monate(13)

    def monate(ohne_letzten=False, **felder):
        werte = dict(ertrag_kwh=100.0, autarkie_prozent=50.0, eigenverbrauch_prozent=70.0, **felder)
        return {x: werte for x in (m[:-1] if ohne_letzten else m)}

    for i in range(3):
        await _anlage(db, region="NW", kwp=12.0, speicher_kwh=8.0, hat_waermepumpe=True,
                      monate=monate(ohne_letzten=i == 2))
    for _ in range(3):
        await _anlage(db, region="HE", kwp=12.0, speicher_kwh=8.0, hat_waermepumpe=True, monate=monate())
    for _ in range(5):
        await _anlage(db, region="NW", kwp=9.0, ausrichtung="ost-west", hat_eauto=True, hat_wallbox=True,
                      monate=monate(eauto_km=1000.0, eauto_ladung_gesamt_kwh=200.0, netzbezug_kwh=300.0,
                                    eigenverbrauch_kwh=100.0, einspeisung_kwh=100.0))
    await _anlage(db, region="NW", kwp=9.0, ausrichtung="west", monate=monate())
    for i in range(3):
        await _anlage(db, region="BY", kwp=20.0, speicher_kwh=15.0, hat_eauto=True, monate=monate(ohne_letzten=i > 0))
    await _anlage(db, region="SL", kwp=12.0, ausrichtung="gemischt", monate=monate())
    return m


def _gruppe(antwort: dict) -> tuple:
    g = antwort["gruppe"]
    return (g["groessenklasse"]["g"], g["groessenklasse"]["verbreitert"], [w["merkmal"] for w in g["weggelassen"]],
            g["anlagen"].get("n"), g["mit_daten"] and g["mit_daten"].get("n"))


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_gruppe_zaehlt_an_anlagen_mit_ertrag_und_verbreitert(db, rufe):
    m = await _welt(db)
    jung, vor = _t(m[-1]), _t(m[-2])
    # A3 hat im jüngsten Monat keinen Ertrag: in NW zählen zwei → die Region fällt weg; die Gruppe trägt A3 weiter.
    wahl = "&g=10-15&r=NW&a=süd&sp=bis-10&wp=ja"
    a = (await rufe(f"?z={jung}{wahl}", "rechner")).json()
    assert _gruppe(a) == ("10-15", False, ["r"], 6, 5)
    assert a["gruppe"]["weggelassen"] == [{"merkmal": "r", "name": "Region"}]
    r = next(x for x in a["gruppe"]["merkmale"] if x["merkmal"] == "r")
    assert r == {"merkmal": "r", "name": "Region", "weggelassen": True,
                 "gewaehlt": {"schluessel": "NW", "name": None, "satz": None}}
    assert [x["merkmal"] for x in a["gruppe"]["merkmale"]] == ["g", "r", "a", "sp", "wp", "ea"]
    # Gegenprobe: im Vormonat hat A3 Ertrag — drei zählen, nichts fällt weg.
    assert _gruppe((await rufe(f"?z={vor}{wahl}", "rechner")).json()) == ("10-15", False, [], 3, 3)
    # Regel 20 (Gernot 16.12.2026): über mehrere Monate zählt jede Anlage mit Ertrag in mindestens einem Monat — bei
    # «12 Monate» auch A3 (elf Monate; vor Regel 20 fiel sie heraus und die Region fiel weg), bei «Gesamt» ebenso über
    # die Monate statt an den Stammdaten, mit der Zahl «mit Daten».
    assert _gruppe((await rufe(f"?z=gesamt{wahl}", "rechner")).json()) == ("10-15", False, [], 3, 3)
    assert _gruppe((await rufe(f"?z=12m{wahl}", "rechner")).json()) == ("10-15", False, [], 3, 3)

    # Reihenfolge des Weglassens: Region → Ausrichtung → E-Auto → Wärmepumpe → Speicher. «übrige» (BY, SL) mit Speicher
    # bis 10 kWh, Wärmepumpe und E-Auto gibt es nicht: Region, E-Auto, Wärmepumpe fallen; Speicher bleibt.
    b = (await rufe(f"?z={vor}&g=10-15&r=uebrige&sp=bis-10&wp=ja&ea=ja", "rechner")).json()
    assert _gruppe(b) == ("10-15", False, ["r", "ea"], 6, 6)
    # Gegenprobe: ohne E-Auto fällt nur die Region.
    assert _gruppe((await rufe(f"?z={vor}&g=10-15&r=uebrige&sp=bis-10&wp=ja", "rechner")).json())[2] == ["r"]

    # Verbreiterung: «über 15 kWp» hat im jüngsten Monat eine zählende Anlage (D1) → mit dem einzigen Nachbarn.
    c = (await rufe(f"?z={jung}&g=ueber-15&a=süd", "rechner")).json()
    assert _gruppe(c) == ("ueber-10", True, ["a"], 10, 7)
    k = c["gruppe"]["groessenklasse"]
    assert (k["name"], k["status"]) == ("über 10 kWp", "zusammengelegt")
    assert next(x for x in c["gruppe"]["merkmale"] if x["merkmal"] == "g")["gewaehlt"]["schluessel"] == "ueber-15"
    # Gegenprobe: im Vormonat zählen drei — keine Verbreiterung; bei «Gesamt» ebenso (jede mit Ertrag in einem Monat).
    assert _gruppe((await rufe(f"?z={vor}&g=ueber-15&a=süd", "rechner")).json()) == ("ueber-15", False, [], 3, 3)
    assert _gruppe((await rufe("?z=gesamt&g=ueber-15", "rechner")).json()) == ("ueber-15", False, [], 3, 3)
    for antwort in (a, b, c):
        assert _pruefe_form(antwort) > 20   # Antwortform: Mindestgruppe, Quartile, Durchschnitt, kein «max»/«min»


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_vorgabe_422_bauteile_und_autarkie(db, rufe):
    m = await _welt(db)
    a = (await rufe("", "rechner")).json()
    # Ohne g: die Klasse mit den meisten Anlagen (sieben), die Antwort nennt sie.
    assert a["filter"]["g"] is None and a["filter"]["optionen"]["groesse_vorgabe"] == "10-15"
    g = a["gruppe"]["merkmale"][0]
    assert (g["vorgabe"], g["gewaehlt"]["schluessel"]) == (True, "10-15")
    opt = {x["merkmal"]: x for x in a["filter"]["optionen"]["merkmale"]}
    assert [x["name"] for x in opt.values()] == ["Größe", "Region", "Ausrichtung", "Speicher", "Wärmepumpe", "E-Auto"]
    assert [w["schluessel"] for w in opt["g"]["werte"]] == ["bis-10", "10-15", "ueber-15"]
    assert [w["schluessel"] for w in opt["r"]["werte"]] == ["HE", "NW", "uebrige"]
    assert [(w["schluessel"], w["name"]) for w in opt["a"]["werte"]] == [("süd", "Süd"), ("ost-west", "Ost-West")]
    assert [w["schluessel"] for w in opt["sp"]["werte"]] == ["ohne", "bis-10", "ueber-10"]
    assert [w["satz"] for w in opt["wp"]["werte"]] == ["mit Wärmepumpe", "ohne Wärmepumpe"]
    # Unbekannt oder nicht wählbar: 422 mit deutschem Satz — West hat eine Anlage, BY steht in «übrige».
    for query in ("a=west", "a=nord", "a=Süd", "sp=ohne-10", "sp=x", "wp=vielleicht", "ea=1", "ea=", "r=BY", "r=ZZ",
                  "g=7-10", "g=alle", "z=2030"):
        antwort = await rufe(f"?{query}", "rechner")
        assert antwort.status_code == 422, query
        assert any(w in antwort.json()["detail"] for w in ("Unbekannt", "keine Daten")), query
    # Gegenprobe: wählbare Werte antworten; b, k und w der anderen Seiten kennt die Route nicht.
    for query in ("a=süd", "r=uebrige", "sp=ohne", "wp=nein", "ea=ja", "g=ueber-15", "b=x&k=x&w=x"):
        assert (await rufe(f"?{query}", "rechner")).status_code == 200, query

    # Block null, wenn die wirksame Auswahl ein Bauteil ausschließt; bleibt das Merkmal unberücksichtigt, steht er da.
    ohne = (await rufe("?g=bis-10&sp=ohne&wp=nein", "rechner")).json()
    assert _gruppe(ohne)[2] == [] and ohne["leistung"]["speicher"] is None and ohne["leistung"]["waermepumpe"] is None
    assert ohne["leistung"]["emobilitaet"]["anteil_eauto"]["n"] == 5
    # Gewählt und wirksam: die Anteil-Zeile des Merkmals entfällt (Gernot 11.12.2026: «Zeile weglassen»), die übrigen
    # Zeilen des Bauteils bleiben; bei «egal» steht der Anteil da.
    mit = (await rufe("?g=10-15&sp=bis-10&wp=ja", "rechner")).json()
    assert _gruppe(mit)[2] == []
    assert "anteil" not in mit["leistung"]["speicher"] and "anteil" not in mit["leistung"]["waermepumpe"]
    assert mit["leistung"]["speicher"]["kapazitaet_kwh"]["n"] == 6 and "arbeitszahl" in mit["leistung"]["waermepumpe"]
    assert mit["leistung"]["emobilitaet"]["anteil_eauto"] == {"status": "unter_mindestgruppe"}   # «egal»: Zeile da
    egal = a["leistung"]
    assert egal["speicher"]["anteil"]["n"] == 6 and egal["waermepumpe"]["anteil"]["n"] == 6
    assert "anteil_eauto" in egal["emobilitaet"] and "anteil_wallbox" in egal["emobilitaet"]
    # E-Auto «nein» schließt die Wallbox nicht aus: der Block bleibt ohne die Zeile «Anlagen mit E-Auto»; die Wallbox
    # bleibt. E-Auto «mit» ebenso.
    kein_auto = (await rufe("?g=10-15&ea=nein", "rechner")).json()
    assert _gruppe(kein_auto)[2] == [] and kein_auto["leistung"]["speicher"] is not None
    assert "anteil_eauto" not in kein_auto["leistung"]["emobilitaet"]
    assert "anteil_wallbox" in kein_auto["leistung"]["emobilitaet"]
    auto = (await rufe("?g=bis-10&ea=ja", "rechner")).json()["leistung"]["emobilitaet"]
    assert "anteil_eauto" not in auto and auto["anteil_wallbox"]["n"] == 5
    # Gegenprobe: ein weggelassenes Merkmal ist nicht wirksam — seine Zeile bleibt. «übrige» mit E-Auto: Region und
    # E-Auto fallen weg (wie oben), der Speicher bleibt wirksam.
    weg = (await rufe(f"?z={_t(m[-2])}&g=10-15&r=uebrige&sp=bis-10&wp=ja&ea=ja", "rechner")).json()
    assert _gruppe(weg)[2] == ["r", "ea"]
    assert "anteil_eauto" in weg["leistung"]["emobilitaet"] and "anteil" not in weg["leistung"]["speicher"]

    # Autarkie und Eigenverbrauch: bei einem Monat die gesendeten Prozentwerte (Regel 13), über mehrere Monate aus den
    # kWh (Regel 21, Gernot 16.12.2026) — die Gruppe der Vorgabe sendet keine kWh: kein Wert; die Gruppe «bis 10 kWp»
    # mit den fünf Anlagen, die kWh senden: Autarkie 100 ÷ (100 + 300) = 25 %, Eigenverbrauch 100 ÷ 100 = 100 %,
    # obwohl sie 50 und 70 % senden. Ertrag je kWp über mehrere Monate als Mittel je Monat (Regel 20), auch bei «Gesamt».
    monat = (await rufe(f"?z={_t(m[-2])}", "rechner")).json()["leistung"]
    assert monat["autarkie_prozent"]["wert"] == 50.0 and monat["eigenverbrauch_prozent"]["n"] == 7
    for z in ("12m", str(m[-2][0]), "gesamt"):
        mehr = (await rufe(f"?z={z}", "rechner")).json()
        assert mehr["leistung"]["autarkie_prozent"] == dict(UNTER), z
        assert mehr["leistung"]["eigenverbrauch_prozent"] == dict(UNTER), z
        assert _pruefe_form(mehr) > 10
        klein = (await rufe(f"?z={z}&g=bis-10", "rechner")).json()["leistung"]
        assert klein["autarkie_prozent"] == {"wert": 25.0, "mittelwert": 25.0, "n": 5, "status": "ok", "q1": 25.0,
                                             "q3": 25.0}, z
        assert (klein["eigenverbrauch_prozent"]["wert"], klein["eigenverbrauch_prozent"]["n"]) == (100.0, 5), z
    sieben = {"wert": 8, "mittelwert": 8, "n": 7, "status": "ok", "q1": 8, "q3": 8}   # 100 kWh ÷ 12 kWp je Monat
    assert (await rufe("?z=gesamt", "rechner")).json()["leistung"]["ertrag_je_kwp"] == sieben
    assert (await rufe("?z=12m", "rechner")).json()["leistung"]["ertrag_je_kwp"] == sieben   # mit A3 (vorher 6)
    # Jahresgang: Ertrag je kWp und Autarkie je Monat des Jahres bis zum jüngsten Monat der Seite.
    jg = a["jahresgang"]
    assert jg["jahr"] == m[-1][0] and jg["ertrag_je_kwp"][-1]["monat"] == _t(m[-1])
    assert [x["monat"] for x in jg["autarkie_prozent"]] == [x["monat"] for x in jg["ertrag_je_kwp"]]
    assert jg["autarkie_prozent"][-1]["n"] == 6 and jg["ertrag_je_kwp"][-1]["wert"] == 8.3

    # Gegenprobe zum Gleichstand der Vorgabe: mit einer weiteren Anlage bis 10 kWp haben beide Klassen sieben — die untere.
    await _anlage(db, region="NW", kwp=9.0, monate={x: {"ertrag_kwh": 100.0} for x in m})
    assert (await rufe("", "rechner")).json()["filter"]["optionen"]["groesse_vorgabe"] == "bis-10"


@pytest.mark.asyncio
async def test_schwelle_eins_erweitert_erst_bei_null_anlagen_mit_ertrag(db, rufe):
    """Schritt A5b an den echten Konstanten (Gernot 10.12.2026: «Auch im Rechner ab einer Anlage»): der Rechner erweitert
    erst, wenn keine Anlage mit Ertrag im Zeitraum passt; eine Gruppe aus einer Anlage mit Daten bleibt stehen."""
    m = await _welt(db)
    jung = _t(m[-1])
    # NW, süd, Speicher bis 10, Wärmepumpe: im jüngsten Monat zählen zwei (A3 ohne Ertrag) — nichts fällt weg.
    a = (await rufe(f"?z={jung}&g=10-15&r=NW&a=süd&sp=bis-10&wp=ja", "rechner")).json()
    assert _gruppe(a) == ("10-15", False, [], 3, 2)
    # Eine Anlage mit Daten (SL, F1): die Gruppe bleibt, ein Wert aus einer Anlage trägt seine Anlagenzahl, kein Band.
    sl = (await rufe(f"?z={jung}&g=10-15&r=SL", "rechner")).json()
    assert _gruppe(sl) == ("10-15", False, [], 1, 1)
    assert sl["leistung"]["ertrag_je_kwp"] == {"wert": 8.3, "mittelwert": 8.3, "n": 1, "status": "ok"}
    assert _pruefe_form(sl) > 10
    # «über 15 kWp» mit einer zählenden Anlage (D1) wird nicht mehr verbreitert.
    assert _gruppe((await rufe(f"?z={jung}&g=ueber-15&a=süd", "rechner")).json()) == ("ueber-15", False, [], 3, 1)
    # Gegenprobe: SL hat keine Anlage nach Süden — null zählende, die Region fällt weg.
    weg = (await rufe(f"?z={jung}&g=10-15&r=SL&a=süd", "rechner")).json()
    assert _gruppe(weg) == ("10-15", False, ["r"], 6, 5)
    # Wählbar ab einer Anlage: SL als Region, West als Ausrichtung; «übrige» gibt es nicht.
    opt = {x["merkmal"]: [w["schluessel"] for w in x["werte"]] for x in a["filter"]["optionen"]["merkmale"]}
    assert opt["r"] == ["BY", "HE", "NW", "SL"] and opt["a"] == ["süd", "west", "ost-west", "gemischt"]
    assert (await rufe("?r=uebrige", "rechner")).status_code == 422

    # Wählbar (Gernot 11.12.2026: «Ausgrauen, und im Restfall klar „0"»): mit den übrigen gewählten Merkmalen und diesem
    # Wert gibt es eine zählende Anlage. Zwei Merkmale (NW, Süd, über 10 bis 15 kWp; zählend A1, A2):
    def waehlbar(antwort: dict) -> dict:
        return {x["merkmal"]: {w["schluessel"]: w["waehlbar"] for w in x["werte"]}
                for x in antwort["filter"]["optionen"]["merkmale"]}

    zwei = (await rufe(f"?z={jung}&g=10-15&r=NW&a=süd", "rechner")).json()
    assert _gruppe(zwei) == ("10-15", False, [], 3, 2)
    w = waehlbar(zwei)
    assert w["r"] == {"BY": False, "HE": True, "NW": True, "SL": False}
    assert w["a"] == {"süd": True, "west": False, "ost-west": False, "gemischt": False}
    assert w["sp"] == {"ohne": False, "bis-10": True, "ueber-10": False}
    assert w["wp"] == {"ja": True, "nein": False} and w["ea"] == {"ja": False, "nein": True}
    assert w["g"] == {"bis-10": False, "10-15": True, "ueber-15": False}
    # Gegenprobe am Aufruf: der wählbare Wert ergibt eine Gruppe ohne Erweiterung, der nicht wählbare den Restfall.
    assert _gruppe((await rufe(f"?z={jung}&g=10-15&r=NW&a=süd&sp=bis-10", "rechner")).json())[2] == []
    rest = (await rufe(f"?z={jung}&g=10-15&r=NW&a=süd&sp=ohne", "rechner")).json()
    assert _gruppe(rest)[2] == ["r", "a"]
    # Der gewählte Wert bleibt wählbar, auch im Restfall (ohne Speicher gibt es mit NW und Süd keine Anlage).
    assert waehlbar(rest)["sp"]["ohne"] is True and waehlbar(rest)["r"]["NW"] is True
    # Ein Merkmal (nur die Vorgabe-Größe über 10 bis 15 kWp):
    w = waehlbar((await rufe(f"?z={jung}", "rechner")).json())
    assert w["r"] == {"BY": False, "HE": True, "NW": True, "SL": True}
    assert w["a"] == {"süd": True, "west": False, "ost-west": False, "gemischt": True}
    assert w["sp"] == {"ohne": True, "bis-10": True, "ueber-10": False} and w["ea"] == {"ja": False, "nein": True}
    # «Gesamt» und mehrere Monate: eine Anlage in HE nach Norden, 9 kWp, mit Ertrag nur im ältesten Monat.
    await _anlage(db, region="HE", kwp=9.0, ausrichtung="nord", monate={m[0]: {"ertrag_kwh": 100.0}})
    nord = "&g=bis-10&r=HE"
    assert waehlbar((await rufe(f"?z={jung}{nord}", "rechner")).json())["a"]["nord"] is False
    assert waehlbar((await rufe(f"?z=12m{nord}", "rechner")).json())["a"]["nord"] is False      # nicht jeder Monat
    assert waehlbar((await rufe(f"?z={_t(m[0])}{nord}", "rechner")).json())["a"]["nord"] is True
    assert waehlbar((await rufe(f"?z=gesamt{nord}", "rechner")).json())["a"]["nord"] is True   # Stammdaten
    assert _gruppe((await rufe(f"?z=gesamt{nord}&a=nord", "rechner")).json())[2] == []
    assert _gruppe((await rufe(f"?z=12m{nord}&a=nord", "rechner")).json())[2] == ["r", "a"]


@pytest.mark.asyncio
async def test_zeilen_gleich_lage_und_photovoltaik(db, rufe):
    """Bei gleicher Gruppe (nur ``g``, oder ``g`` und ``r``) sind die Zeilen des Rechners die Werte von «Lage» und
    «Photovoltaik» — dieselben Funktionen, keine zweite Rechnung."""
    m = await _welt(db)
    verglichen = 0
    for z in ("", f"?z={_t(m[-2])}", "?z=12m", f"?z={m[-2][0]}", "?z=gesamt"):
        for auswahl in ("g=bis-10", "g=10-15", "g=10-15&r=HE", "g=bis-10&r=NW"):
            query = f"{z}&{auswahl}" if z else f"?{auswahl}"
            rechner = (await rufe(query, "rechner")).json()
            assert not rechner["gruppe"]["weggelassen"] and not rechner["gruppe"]["groessenklasse"]["verbreitert"]
            lage = (await rufe(query)).json()
            pv = (await rufe(query, "photovoltaik")).json()
            ls = rechner["leistung"]
            assert ls["jahresertrag"] == pv["kennzahlen"]["jahresertrag"], query
            for feld in ("ertrag_je_kwp", "autarkie_prozent", "eigenverbrauch_prozent"):
                assert ls[feld] == (lage["monatszahl"][feld] and lage["monatszahl"][feld]["zeitraum"]), (query, feld)
            for block in ("speicher", "waermepumpe", "emobilitaet"):
                assert ls[block] == lage["kurzkarten"][block], (query, block)
            assert rechner["jahresgang"]["ertrag_je_kwp"] == lage["jahresgang"]["monate"], query
            assert rechner["gruppe"]["anlagen"] == lage["filter"]["anlagen"], query
            verglichen += 1
    assert verglichen == 20
    # Gegenprobe: eine andere Gruppe (ohne Region) trägt andere Werte als «Lage» mit Region.
    rechner = (await rufe("?g=10-15", "rechner")).json()
    lage = (await rufe("?g=10-15&r=HE")).json()
    assert rechner["leistung"]["speicher"] != lage["kurzkarten"]["speicher"]
