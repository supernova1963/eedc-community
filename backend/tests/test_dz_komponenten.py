"""Speicher, Wärmepumpe, E-Mobilität und die Kurzkarten auf «Lage» (``dz/komponenten.py``, ``api/dz_speicher.py``,
``api/dz_waermepumpe.py``, ``api/dz_emobilitaet.py``) — «Community-Site: Neu», Schritt A4.

Dieselbe Testwelt wie ``test_dz_lage.py`` (SQLite im Speicher, ``_anlage`` und der Aufruf ``rufe`` von dort);
alle Zahlen erfunden und rund. Geprüft wird, was ein Anwender sähe, je mit Gegenprobe im selben Test:

* **Arbeitszahl nur aus ``core/wp_jaz.py``:** die Zeilen-Form ist für jede Anlage und mehrere Fenster gleich
  ``anlagen_jaz``; je Bedingung (P12 · Grenze · ohne Wärme · Regel V · passiv · Abzug) ändert ihr Weglassen das Ergebnis.
* **Wann ein Monat trägt** (Auftrag Punkt 4b) und **Wert je Anlage im Zeitraum** (Bau-Konzept §2 Regel 20, Gernot
  16.12.2026): jede Anlage mit ihren tragenden Monaten, Quote als Summe ÷ Summe, Menge als Mittel je Monat, Band des
  Wirkungsgrads, Regel V nimmt Ladung samt PV-Teil heraus und lässt die Kilometer stehen, PV-Teil über der Ladung,
  passiv gekühlt, ``gesamt`` mit Wert je Anlage (ohne Vorjahr).
* Unbekanntes ``k`` und ``w`` und eine nicht wählbare Bauart: 422 · kein Schlüssel mit «max» oder «min» (``_pruefe_form``)
  · ``kurzkarten`` gleich den Werten der drei Routen bei gleichem Zeitraum ohne Filter.
"""
from __future__ import annotations

import pytest

from dz import bestand as bestand_modul
from dz import gruppen
from dz import komponenten as kp
from models import Anlage, Monatswert
import test_dz_lage
from test_dz_lage import _anlage, _letzte_monate, _pruefe_form, _t

#: Der Aufruf der Testwelt (Fixture aus ``test_dz_lage.py``).
rufe = test_dz_lage.rufe


async def _bestand(db):
    bestand_modul.zuruecksetzen()
    return await bestand_modul.lade_bestand(db)


# ── Punkt 5: Zeilen-Form der Arbeitszahl gleich ``anlagen_jaz`` ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_jaz_zeilenform_gleich_anlagen_jaz(db):
    from sqlalchemy import select

    from core.mengen_plausibel import wp_strom_zaehlt_zeile
    from core.wp_jaz import (
        MONATS_ARBEITSZAHL_MAX, anlage_zaehlt_zeile, anlagen_filter, anlagen_jaz, funktionsfremd_abzug_zeile,
        jaz_aus_zeilen, traegt_arbeitszahl_zeile,
    )

    m = _letzte_monate(3)
    haus = dict(netzbezug_kwh=500.0, eigenverbrauch_kwh=100.0, einspeisung_kwh=100.0)

    def zeile(strom, heiz, **mehr):
        return dict(haus, wp_stromverbrauch_kwh=strom, wp_heizwaerme_kwh=heiz, **mehr)

    welt = {
        "normal": dict(monate={m[0]: zeile(100.0, 300.0), m[1]: zeile(200.0, 500.0, wp_warmwasser_kwh=100.0),
                               m[2]: zeile(100.0, 400.0, wp_jaz_belastbar=True)}),
        "p12": dict(monate={m[0]: zeile(100.0, 300.0), m[1]: zeile(100.0, 900.0, wp_jaz_belastbar=False)}),
        # Grenze: 900 ≤ 10 × 100 (Regel W hält), aber 900 > 10 × (100 − 50) — die Zeile trägt keine Arbeitszahl.
        "grenze": dict(monate={m[0]: zeile(100.0, 300.0),
                               m[1]: zeile(100.0, 900.0, wp_strom_funktionsfremd_abzug_kwh=50.0)}),
        "ohne_waerme": dict(monate={m[0]: zeile(100.0, 300.0), m[1]: zeile(400.0, None)}),
        # Regel V: Strom über zehnmal das, was der Hauszähler hergibt (100 + 100 + 100 = 300).
        "regel_v": dict(monate={m[0]: zeile(100.0, 300.0),
                                m[1]: dict(zeile(4000.0, 30000.0), netzbezug_kwh=100.0)}),
        "passiv": dict(kuehlung_art="passiv", monate={m[0]: zeile(100.0, 600.0), m[1]: zeile(100.0, 600.0)}),
        # Abzug: Rückfall auf die Kühl-Menge, eine 0 als Entscheidung, ein negativer Abzug (auf 0 begrenzt).
        "abzug": dict(monate={m[0]: zeile(100.0, 300.0, wp_strom_kuehlen_kwh=20.0),
                              m[1]: zeile(100.0, 300.0, wp_strom_funktionsfremd_abzug_kwh=0.0, wp_strom_kuehlen_kwh=40.0),
                              m[2]: zeile(100.0, 300.0, wp_strom_funktionsfremd_abzug_kwh=-30.0)}),
        "ohne_wp": dict(hat_waermepumpe=False, monate={m[0]: zeile(100.0, 300.0)}),
    }
    ids = {}
    for name, w in welt.items():
        ids[name] = (await _anlage(db, hat_waermepumpe=w.get("hat_waermepumpe", True),
                                   kuehlung_art=w.get("kuehlung_art"), monate=w["monate"])).id
    anlagen = {a.id: a for a in (await db.execute(select(Anlage))).scalars()}
    zeilen = (await db.execute(select(Monatswert))).scalars().all()
    fenster = [m, [m[0]], [m[1]], [m[2]], m[:2], m[1:]]

    def zeilenform(aid, monate, praedikat=traegt_arbeitszahl_zeile):
        tragend = [z for z in zeilen if z.anlage_id == aid and (z.jahr, z.monat) in monate and praedikat(z, anlagen[aid])]
        return jaz_aus_zeilen(tragend)

    async def abfrage(aid, monate):
        (vj, vm), (bj, bm) = min(monate), max(monate)
        return await anlagen_jaz(db, aid, von_jahr=vj, von_monat=vm, bis_jahr=bj, bis_monat=bm)

    verglichen = 0
    for aid in anlagen:
        for monate in fenster:
            assert zeilenform(aid, monate) == await abfrage(aid, monate), (aid, monate)
            verglichen += 1
    assert verglichen == len(anlagen) * len(fenster)
    assert await abfrage(ids["normal"], m) == 1300.0 / 400.0
    # Das Anlagen-Prädikat ist wortgleich zu ``anlagen_filter`` (passiv und ohne Wärmepumpe zählen nicht).
    sql = set((await db.execute(anlagen_filter())).scalars())
    assert sql == {aid for aid, a in anlagen.items() if anlage_zaehlt_zeile(a)} == set(ids.values()) - {
        ids["passiv"], ids["ohne_wp"]}
    assert anlage_zaehlt_zeile(anlagen[ids["normal"]], wp_art="luft_wasser") is False   # Bauart eingegrenzt

    # Gegenproben: fehlt eine Bedingung, weicht die Zeilen-Form an der Anlage dieser Bedingung von ``anlagen_jaz`` ab.
    def ohne(bedingung):
        def praedikat(z, a):
            waerme = (z.wp_heizwaerme_kwh or 0) + (z.wp_warmwasser_kwh or 0)
            strom = z.wp_stromverbrauch_kwh or 0
            teile = {
                "p12": z.wp_jaz_belastbar is not False,
                "grenze": waerme <= MONATS_ARBEITSZAHL_MAX * (strom - funktionsfremd_abzug_zeile(z)),
                "ohne_waerme": waerme > 0,
                "regel_v": wp_strom_zaehlt_zeile(z, a),
            }
            return all(v for k, v in teile.items() if k != bedingung)
        return praedikat

    for bedingung in ("p12", "grenze", "ohne_waerme", "regel_v"):
        aid = ids[bedingung]
        assert zeilenform(aid, m, ohne(bedingung)) != await abfrage(aid, m), bedingung
    # passiv: ohne A5 zählte die Anlage (sie trägt Zeilen mit Arbeitszahl 6).
    assert zeilenform(ids["passiv"], m) == 6.0 and not anlage_zaehlt_zeile(anlagen[ids["passiv"]])
    # Abzug je Monat: Rückfall auf die Kühl-Menge (300 ÷ 80), eine 0 ist eine Entscheidung (300 ÷ 100, nicht ÷ 60),
    # ein negativer Abzug zählt als 0 (300 ÷ 100, nicht ÷ 130) — über die drei Monate die Summe −10, begrenzt auf 0.
    assert [zeilenform(ids["abzug"], [x]) for x in m] == [3.75, 3.0, 3.0]
    assert zeilenform(ids["abzug"], m) == 3.0
    assert 300.0 / (100.0 - 40.0) != zeilenform(ids["abzug"], [m[1]])   # Gegenprobe: ohne die Entscheidung «0»


# ── Speicher ─────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_speicher_traegt_zeitraum_band_und_route(db, rufe):
    m = _letzte_monate(3)

    def sp(ladung, entladung):
        return {"speicher_ladung_kwh": ladung, "speicher_entladung_kwh": entladung, "autarkie_prozent": 60.0}

    normal = {x: sp(100.0, 90.0) for x in m}
    for _ in range(4):
        await _anlage(db, speicher_kwh=6.0, monate=normal)
    # Summe ÷ Summe: (50 + 300 + 100) ÷ (100 + 300 + 100) = 90 % — das Mittel der Monatsquoten wäre 83,3 %.
    quote = await _anlage(db, speicher_kwh=12.0, monate={m[0]: sp(100.0, 50.0), m[1]: sp(300.0, 300.0),
                                                       m[2]: sp(100.0, 100.0)})
    # Über dem Band im mittleren Monat (120 %), über drei Monate 103,3 % — beides zählt nicht.
    band = await _anlage(db, speicher_kwh=12.0, monate={m[0]: sp(100.0, 100.0), m[1]: sp(100.0, 120.0),
                                                      m[2]: sp(100.0, 90.0)})
    # Ladung 0 im jüngsten Monat: trägt dort keinen Wirkungsgrad, wohl aber Vollzyklen (Entladung 0 zählt).
    leer = await _anlage(db, speicher_kwh=4.0, monate={m[0]: sp(100.0, 90.0), m[1]: sp(100.0, 90.0),
                                                     m[2]: sp(0.0, 0.0)})
    # Kein Monat m[1]: fällt über mehrere Monate heraus.
    luecke = await _anlage(db, speicher_kwh=12.0, monate={m[0]: sp(100.0, 90.0), m[2]: sp(100.0, 90.0)})
    ohne = await _anlage(db, monate={x: {"autarkie_prozent": 30.0} for x in m})   # ohne Speicher
    b = await _bestand(db)
    w, z = kp.WIRKUNGSGRAD, kp.VOLLZYKLEN
    assert kp.wert_je_anlage(b, w, quote.id, m) == 90.0
    assert kp.wert_je_anlage(b, w, quote.id, m) != sum((50.0, 100.0, 100.0)) / 3   # Gegenprobe: kein Mittel der Quoten
    # Vollzyklen sind eine Menge (Regel 20): Mittel je Monat, 450 kWh ÷ 12 kWh ÷ 3 Monate — nicht die Summe 37,5.
    assert kp.wert_je_anlage(b, z, quote.id, m) == 12.5 != 450.0 / 12.0
    assert kp.wert_je_anlage(b, w, leer.id, [m[2]]) is None and kp.wert_je_anlage(b, z, leer.id, [m[2]]) == 0.0
    # Über drei Monate trägt «leer» den Wirkungsgrad aus den zwei Monaten mit Ladung; die Vollzyklen zählen alle drei
    # (Entladung 0 zählt): (22,5 + 22,5 + 0) ÷ 3.
    assert kp.wert_je_anlage(b, w, leer.id, m) == 90.0 and kp.wert_je_anlage(b, z, leer.id, m) == 15.0
    # Eine Anlage ohne den mittleren Monat zählt mit ihren zwei Monaten (vor Regel 20: kein Wert).
    assert kp.wert_je_anlage(b, w, luecke.id, m) == 90.0 and kp.wert_je_anlage(b, w, luecke.id, [m[1]]) is None
    alle = [a.id for a in b.anlagen.values() if a.hat_speicher]
    assert band.id not in kp.werte(b, w, alle, [m[1]]) and band.id in kp.werte_roh(b, w, alle, [m[1]])
    assert band.id not in kp.werte(b, w, alle, m) and band.id in kp.werte(b, w, alle, [m[0]])   # 100 % zählt

    a = (await rufe("", "speicher")).json()
    assert _pruefe_form(a) > 20
    k = a["kennzahlen"]
    assert k["anteil"] == {"wert": 88.9, "n": 8, "status": "ok", "von": 9}
    assert k["wirkungsgrad"]["zeitraum"]["n"] == 7 and k["wirkungsgrad"]["ausserhalb"] == {"status": "unter_mindestgruppe"}
    assert k["kapazitaet_kwh"]["summe"] == {"wert": 64.0, "n": 8, "status": "ok"}
    assert k["geladen_kwh"]["monate_gezaehlt"] == 1 and k["geladen_kwh"]["n"] == 8
    zwei = (await rufe(f"?z={_t(m[1])}", "speicher")).json()["kennzahlen"]["wirkungsgrad"]
    assert zwei["zeitraum"]["n"] == 6 and zwei["ausserhalb"] == {"status": "unter_mindestgruppe"}   # 1 außerhalb
    # Klassen der Kapazität: bis 5 (1) · über 5 bis 8 (4) · über 10 bis 15 (3). Die Filterzeile legt zusammen («bis 8» und
    # «über 8»); die Säulen zeigen die feste Reihe mit sechs Plätzen, leere Plätze und die Klasse unter der Schwelle
    # ohne Zahl (Gernot 11.12.2026: «Nicht mehr zusammenlegen»).
    klassen = [x["k"] for x in a["filter"]["optionen"]["klassen"]]
    assert klassen == ["bis-8", "ueber-8"]
    saeulen = [(x["klasse"], x.get("n"), x["status"]) for x in a["kapazitaet_verteilung"]["klassen"]]
    assert saeulen == [("bis-5", None, "unter_mindestgruppe"), ("5-8", 4, "ok"), ("8-10", None, "unter_mindestgruppe"),
                       ("10-15", 3, "ok"), ("15-20", None, "unter_mindestgruppe"),
                       ("ueber-20", None, "unter_mindestgruppe")]
    # Gegenprobe: zusammengelegt an derselben Menge gäbe es zwei Säulen — die feste Reihe legt nichts zusammen.
    assert len(gruppen.zusammengelegte_reihe(gruppen.SPEICHER_KAPAZITAET, (4.0, 6.0, 6.0, 6.0, 6.0, 12.0, 12.0, 12.0))) == 2
    # Zeilen-Liste: nur Klassen mit Anlage, jede mit eigenem Namen — keine leere Zeile.
    zeilen = a["nach_kapazitaet"]["klassen"]
    assert [(x["klasse"], x["name"]) for x in zeilen] == [("bis-5", "bis 5 kWh"), ("5-8", "über 5 bis 8 kWh"),
                                                          ("10-15", "über 10 bis 15 kWh")]
    assert zeilen[0]["anlagen"] == {"status": "unter_mindestgruppe"}   # eine Anlage, Schwelle drei
    mit_k = (await rufe("?k=bis-8", "speicher")).json()
    assert mit_k["filter"]["anlagen"]["n"] == 5 and mit_k["nach_kapazitaet"]["markiert"] == ["bis-5", "5-8"]
    assert mit_k["kapazitaet_verteilung"]["markiert"] == ["bis-5", "5-8"]
    assert a["kapazitaet_verteilung"]["markiert"] == [] and a["nach_kapazitaet"]["markiert"] == []
    assert mit_k["kennzahlen"]["anteil"] == k["anteil"]   # ohne k
    # Autarkie nach Speichergröße: auch die Anlage ohne Speicher (Klasse «ohne», eine Anlage — eine eigene Linie ohne
    # Wert unter der Schwelle, nicht mehr mit dem Nachbarn zusammengelegt).
    linien = a["autarkie_nach_speicher"]["linien"]
    assert [x["klasse"] for x in linien] == ["ohne", "0-0.7", "0.7-1.3"]   # «über 1,3» ohne Anlage: keine Linie
    ohne_linie = next(x for x in linien if x["klasse"] == "ohne")
    assert ohne_linie["monate"][-1] == {"monat": _t(m[2]), "status": "unter_mindestgruppe"}
    assert sum(x["monate"][-1].get("n", 0) for x in linien) == 8
    # «Gesamt» (Regel 20): Werte je Anlage über alle Monate, ohne Vorjahr — acht Anlagen mit Speicher, «band» liegt über
    # drei Monate bei 103,3 % und zählt beim Wirkungsgrad nicht; Summen bleiben; unbekanntes k: 422.
    gesamt = (await rufe("?z=gesamt", "speicher")).json()
    gk = gesamt["kennzahlen"]
    assert gk["wirkungsgrad"]["zeitraum"]["n"] == 7 and gk["wirkungsgrad"]["vorjahr"] is None
    assert gk["wirkungsgrad"]["ausserhalb"] == {"status": "unter_mindestgruppe"}   # eine Anlage, Schwelle drei
    assert gk["zyklen"]["zeitraum"]["n"] == 8 and gk["zyklen"]["vorjahr"] is None
    assert gesamt["nach_kapazitaet"]["klassen"][1]["wirkungsgrad"]["n"] == 4
    assert gesamt["kennzahlen"]["geladen_kwh"]["monate_gezaehlt"] == 3
    for query in ("?k=bis-5", "?k=alle", "?k=x"):
        assert (await rufe(query, "speicher")).status_code == 422, query
    assert ohne.id not in alle


# ── Wärmepumpe ───────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_waermepumpe_passiv_mengen_bauart_und_422(db, rufe):
    m = _letzte_monate(2)
    haus = dict(netzbezug_kwh=500.0, eigenverbrauch_kwh=100.0, einspeisung_kwh=100.0)
    wp = {x: dict(haus, wp_stromverbrauch_kwh=100.0, wp_heizwaerme_kwh=300.0) for x in m}
    for _ in range(3):
        await _anlage(db, hat_waermepumpe=True, wp_art="luft_wasser", monate=wp)
    await _anlage(db, hat_waermepumpe=True, wp_art="luft_wasser", kuehlung_art="passiv",
                  monate={x: dict(haus, wp_stromverbrauch_kwh=100.0, wp_heizwaerme_kwh=900.0) for x in m})
    for _ in range(2):
        await _anlage(db, hat_waermepumpe=True, wp_art="sole_wasser", monate=wp)
    # Regel W im jüngsten Monat: Wärme über zehnmal Strom — Strom, Wärme und Arbeitszahl zählen dort nicht.
    await _anlage(db, hat_waermepumpe=True, monate={m[0]: wp[m[0]], m[1]: dict(haus, wp_stromverbrauch_kwh=10.0,
                                                                                wp_heizwaerme_kwh=5000.0)})
    a = (await rufe("", "waermepumpe")).json()
    assert _pruefe_form(a) > 10
    k = a["kennzahlen"]
    # Arbeitszahl: drei Luft-Wasser und zwei Sole-Wasser (je 3,0); die passiv gekühlte (9,0) und Regel W nicht.
    assert k["arbeitszahl"]["zeitraum"] == {"wert": 3.0, "mittelwert": 3.0, "n": 5, "status": "ok", "q1": 3.0, "q3": 3.0}
    # Mengen: die passiv gekühlte zählt mit (sechs Anlagen), Regel W nicht.
    assert k["strom_kwh"]["lage"]["zeitraum"]["n"] == 6 and k["waerme_kwh"]["summe"]["wert"] == 2400.0
    assert k["strom_kwh"]["summe"] == {"wert": 600.0, "n": 6, "status": "ok", "monate_gezaehlt": 1,
                                       "erster_monat": _t(m[1])}
    # Bauarten: Luft-Wasser (4) wählbar, Sole-Wasser (2) und ohne Angabe (1) nicht — und unter drei Anlagen keine Zeile
    # in «nach Bauart» (auch Bauarten ohne Anlage nicht).
    assert a["filter"]["optionen"]["bauarten"] == [{"w": "luft_wasser", "name": "Luft-Wasser"}]
    zeilen = {x["w"]: x for x in a["nach_bauart"]["bauarten"]}
    assert list(zeilen) == ["luft_wasser"]
    assert zeilen["luft_wasser"]["anlagen"]["n"] == 4 and zeilen["luft_wasser"]["arbeitszahl"]["n"] == 3
    lw = (await rufe("?w=luft_wasser", "waermepumpe")).json()
    assert lw["filter"]["anlagen"]["n"] == 4 and lw["nach_bauart"]["markiert"] == "luft_wasser"
    assert lw["kennzahlen"]["arbeitszahl"]["zeitraum"]["n"] == 3 and lw["kennzahlen"]["anteil"] == k["anteil"]
    # Gegenprobe: im Vormonat trägt auch die Anlage ohne Bauart (Regel W erst im jüngsten Monat).
    vor = (await rufe(f"?z={_t(m[0])}", "waermepumpe")).json()["kennzahlen"]["arbeitszahl"]["zeitraum"]
    assert vor["n"] == 6
    for query in ("?w=sole_wasser", "?w=grundwasser", "?w=ohne", "?w=wasser"):   # nicht wählbar oder unbekannt
        assert (await rufe(query, "waermepumpe")).status_code == 422, query
    # Gegenprobe: mit einer dritten Sole-Wasser-Anlage ohne Arbeitszahl (passiv) ist Sole-Wasser eine Zeile, ihre
    # Arbeitszahl bleibt unter drei — eine Bauart mit Anlagenzahl, aber ohne Wert bleibt eine Zeile.
    await _anlage(db, hat_waermepumpe=True, wp_art="sole_wasser", kuehlung_art="passiv", monate=wp)
    zeilen = {x["w"]: x for x in (await rufe("", "waermepumpe")).json()["nach_bauart"]["bauarten"]}
    assert list(zeilen) == ["luft_wasser", "sole_wasser"] and zeilen["sole_wasser"]["anlagen"]["n"] == 3
    assert zeilen["sole_wasser"]["arbeitszahl"] == {"status": "unter_mindestgruppe"}
    # «Gesamt» (Regel 20): die Anlage mit Regel W im jüngsten Monat zählt mit ihrem anderen Monat (Arbeitszahl 3,0);
    # die zwei passiv gekühlten nicht. Strom als Mittel je Monat: jede der acht Anlagen 100 kWh.
    gesamt = (await rufe("?z=gesamt", "waermepumpe")).json()
    gk = gesamt["kennzahlen"]
    assert gk["arbeitszahl"]["zeitraum"]["n"] == 6 and gk["arbeitszahl"]["vorjahr"] is None
    assert gesamt["nach_region"]["regionen"][0]["n"] == 6
    assert gk["strom_kwh"]["lage"]["zeitraum"] == {"wert": 100.0, "mittelwert": 100.0, "n": 8, "status": "ok",
                                                   "q1": 100.0, "q3": 100.0}
    assert gk["strom_kwh"]["summe"]["n"] == 8 and gk["strom_kwh"]["summe"]["wert"] == 1500.0


# ── E-Mobilität ──────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_emobilitaet_regel_v_pv_teil_verbrauch_und_fahrleistung(db, rufe):
    m = _letzte_monate(2)
    haus = dict(netzbezug_kwh=300.0, eigenverbrauch_kwh=100.0, einspeisung_kwh=100.0)

    def auto(km, ladung, pv, **mehr):
        return dict(haus, eauto_km=km, eauto_ladung_gesamt_kwh=ladung, eauto_ladung_pv_kwh=pv, **mehr)

    mit_wallbox = []
    for _ in range(3):
        mit_wallbox.append(await _anlage(
            db, hat_eauto=True, hat_wallbox=True,
            monate={x: dict(auto(1200.0, 200.0, 50.0), wallbox_ladung_kwh=200.0, wallbox_ladung_pv_kwh=100.0,
                            wallbox_ladevorgaenge=10) for x in m}))
    await _anlage(db, hat_eauto=True, monate={x: auto(300.0, 60.0, None) for x in m})   # ohne PV-Teil
    # PV-Teil genau gleich der Ladung (100 % zählt) und darüber (zählt nicht, die Ladung bleibt).
    voll = await _anlage(db, hat_eauto=True, monate={x: auto(400.0, 100.0, 100.0) for x in m})
    ueber = await _anlage(db, hat_eauto=True, monate={x: auto(400.0, 100.0, 150.0) for x in m})
    # Regel V: Ladung über zehnmal das, was der Hauszähler hergibt (500) — Ladung und PV-Teil fallen, km bleiben.
    regel_v = await _anlage(db, hat_eauto=True, hat_wallbox=True,
                            monate={x: dict(auto(2000.0, 9000.0, 100.0), wallbox_ladung_kwh=9000.0,
                                            wallbox_ladung_pv_kwh=100.0) for x in m})
    b = await _bestand(db)
    assert kp.wert_je_anlage(b, kp.PV_ANTEIL_EAUTO, voll.id, m) == 100.0
    assert kp.wert_je_anlage(b, kp.PV_ANTEIL_EAUTO, ueber.id, m) is None
    assert kp.wert_je_anlage(b, kp.LADUNG_EAUTO, ueber.id, m) == 100.0   # Menge: Mittel je Monat (Regel 20)
    assert kp.wert_je_anlage(b, kp.LADUNG_EAUTO, regel_v.id, m) is None
    assert kp.wert_je_anlage(b, kp.LADUNG_WALLBOX, regel_v.id, m) is None
    assert kp.wert_je_anlage(b, kp.PV_ANTEIL_WALLBOX, regel_v.id, m) is None
    assert kp.wert_je_anlage(b, kp.KM, regel_v.id, m) == 2000.0          # die Kilometer bleiben (je Monat)
    assert kp.wert_je_anlage(b, kp.VERBRAUCH, voll.id, m) == 25.0        # 200 kWh ÷ 800 km × 100
    assert kp.wert_je_anlage(b, kp.ENERGIE_JE_LADEVORGANG, regel_v.id, m) is None
    # Gegenprobe Regel V: ohne die Regel stünde die Ladung im Bestand.
    zeile = b.je_anlage[regel_v.id][m[0]]
    assert zeile.eauto_ladung_kwh is None and zeile.wallbox_ladung_pv_kwh is None and zeile.eauto_km == 2000.0

    a = (await rufe("", "emobilitaet")).json()
    assert _pruefe_form(a) > 10 and set(a["filter"]) == {"z", "zeitraum", "optionen"}
    k = a["kennzahlen"]
    # Heimladung aus der Wallbox (13.12.2026, ``core/mengen_plausibel``): bei den drei Anlagen mit Wallbox ist der PV-Teil
    # der Ladung der der Wallbox (100 von 200 → 50 %), nicht «Heim: PV» am E-Auto (50 → 25 %); Gegenprobe am Ende.
    assert k["pv_anteil_eauto"]["zeitraum"] == {"wert": 50.0, "mittelwert": 62.5, "n": 4, "status": "ok"}
    assert k["ladung_eauto_kwh_je_anlage"]["zeitraum"]["n"] == 6
    assert k["km"]["wert"] == 6700.0 and k["km"]["n"] == 7
    assert k["ladung_wallbox_kwh"] == {"wert": 600.0, "n": 3, "status": "ok", "monate_gezaehlt": 1,
                                       "erster_monat": _t(m[1])}
    assert k["energie_je_ladevorgang_kwh"]["zeitraum"]["wert"] == 20.0
    # Fahrleistung: bis 500 km (3) · über 500 bis 1 000 (0) · über 1 000 (4) → Zeilen-Liste der festen Reihe: die leere
    # Klasse fehlt, keine Zusammenlegung (Gegenprobe: zusammengelegt hieße die erste Zeile «bis 1 000 km»).
    fl = a["nach_fahrleistung"]["klassen"]
    assert [(x["klasse"], x["name"]) for x in fl] == [("bis-500", "bis 500 km"), ("ueber-1000", "über 1 000 km")]
    assert [k.schluessel for k in gruppen.zusammengelegte_reihe(gruppen.FAHRLEISTUNG, (300,) * 3 + (1200,) * 4)][0] == "bis-1000"
    assert fl[0]["anlagen"] == {"wert": 3, "n": 3, "status": "ok"} and fl[1]["anlagen"]["n"] == 4
    assert fl[0]["verbrauch_je_100km"]["n"] == 3 and fl[1]["verbrauch_je_100km"]["n"] == 3   # ohne Regel V
    gesamt = (await rufe("?z=gesamt", "emobilitaet")).json()
    # «Gesamt» (Regel 20): jede Anlage mit ihren Monaten; beide Monate gleich, also dieselbe Lage wie im einzelnen Monat.
    assert gesamt["kennzahlen"]["verbrauch_je_100km"] == {"zeitraum": k["verbrauch_je_100km"]["zeitraum"], "vorjahr": None}
    assert gesamt["nach_fahrleistung"]["klassen"][0]["verbrauch_je_100km"]["n"] == 3
    assert gesamt["kennzahlen"]["km_je_anlage"]["zeitraum"] == k["km_je_anlage"]["zeitraum"]   # Mittel je Monat
    assert gesamt["kennzahlen"]["km"]["monate_gezaehlt"] == 2
    # Gegenprobe Heimladung aus der Wallbox: letzte Sendung vor dem Stichtag — der PV-Teil am E-Auto zählt wie bisher.
    from datetime import datetime
    for anlage in mit_wallbox:
        anlage.aktualisiert_am = datetime(2026, 9, 1)
    await db.commit()
    alt = (await rufe("", "emobilitaet")).json()["kennzahlen"]
    assert alt["pv_anteil_eauto"]["zeitraum"] == {"wert": 25.0, "mittelwert": 43.8, "n": 4, "status": "ok"}

    # Feldpaar «Ladung je 100 km» (Fachregel E-20, ``core/mengen_plausibel``): trägt eine Zeile das Paar, zählt nur das
    # Paar — «voll» 120 kWh / 400 km je Monat ⇒ 30,0 statt 25,0 aus der Ladung (Gegenprobe: der Wert oben); 0/0 bei
    # «ueber» heißt «kein Wert» ⇒ die Anlage fällt aus dem Verbrauch, ihre Ladung und km bleiben.
    from sqlalchemy import select
    vorher = (await rufe("", "emobilitaet")).json()["kennzahlen"]["verbrauch_je_100km"]["zeitraum"]["n"]
    for mw in (await db.execute(select(Monatswert).where(Monatswert.anlage_id.in_((voll.id, ueber.id))))).scalars():
        mw.eauto_verbrauch_basis_kwh, mw.eauto_verbrauch_basis_km = (120.0, 400.0) if mw.anlage_id == voll.id else (0.0, 0.0)
    await db.commit()
    b = await _bestand(db)
    assert kp.wert_je_anlage(b, kp.VERBRAUCH, voll.id, m) == 30.0
    assert kp.wert_je_anlage(b, kp.VERBRAUCH, ueber.id, m) is None
    assert kp.wert_je_anlage(b, kp.LADUNG_EAUTO, ueber.id, m) == 100.0 and kp.wert_je_anlage(b, kp.KM, ueber.id, m) == 400.0
    paar = (await rufe("", "emobilitaet")).json()["kennzahlen"]["verbrauch_je_100km"]["zeitraum"]
    assert paar["n"] == vorher - 1


# ── Kurzkarten auf «Lage» (Teil 3) ───────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_kurzkarten_gleich_den_routen(db, rufe):
    m = _letzte_monate(13)
    haus = dict(netzbezug_kwh=500.0, eigenverbrauch_kwh=100.0, einspeisung_kwh=100.0)
    felder = dict(haus, speicher_ladung_kwh=100.0, speicher_entladung_kwh=90.0, wp_stromverbrauch_kwh=100.0,
                  wp_heizwaerme_kwh=350.0, eauto_km=800.0, eauto_ladung_gesamt_kwh=160.0, wallbox_ladung_kwh=160.0,
                  wallbox_ladung_pv_kwh=40.0)
    for i in range(6):
        await _anlage(db, region="NW" if i < 3 else "HE", speicher_kwh=10.0 + i, hat_waermepumpe=True,
                      hat_eauto=True, hat_wallbox=True, monate={x: felder for x in m})
    for z in ("", "?z=12m", f"?z={m[0][0]}", "?z=gesamt"):
        karten = (await rufe(z)).json()["kurzkarten"]
        sp = (await rufe(z, "speicher")).json()["kennzahlen"]
        wp = (await rufe(z, "waermepumpe")).json()["kennzahlen"]
        em = (await rufe(z, "emobilitaet")).json()["kennzahlen"]
        im = (lambda g: None if g is None else g["zeitraum"])
        assert karten["speicher"] == {"anteil": sp["anteil"], "kapazitaet_kwh": sp["kapazitaet_kwh"]["lage"],
                                      "wirkungsgrad": im(sp["wirkungsgrad"])}, z
        assert karten["waermepumpe"] == {"anteil": wp["anteil"], "arbeitszahl": im(wp["arbeitszahl"]),
                                         "strom_kwh": im(wp["strom_kwh"]["lage"])}, z
        assert karten["emobilitaet"] == {
            "anteil_eauto": em["anteil_eauto"], "anteil_wallbox": em["anteil_wallbox"],
            "ladung_wallbox_kwh": im(em["ladung_wallbox_kwh_je_anlage"]), "pv_anteil_wallbox": im(em["pv_anteil_wallbox"]),
            "verbrauch_je_100km": im(em["verbrauch_je_100km"])}, z
    # «Gesamt» trägt Werte je Anlage (Regel 20): 13 gleiche Monate, also dieselben Werte wie über zwölf.
    assert karten["speicher"]["wirkungsgrad"]["wert"] == 90.0 and karten["waermepumpe"]["arbeitszahl"]["wert"] == 3.5
    assert karten["waermepumpe"]["strom_kwh"]["wert"] == 100.0   # Menge: Mittel je Monat, nicht die Summe 1 300
    zwoelf = (await rufe("?z=12m")).json()["kurzkarten"]
    assert zwoelf["waermepumpe"]["arbeitszahl"]["wert"] == 3.5 and zwoelf["emobilitaet"]["verbrauch_je_100km"]["wert"] == 20.0
    # Die Auswahl der Seite «Lage» wirkt (Region NW: drei Anlagen mit 10, 11 und 12 kWh).
    nw = (await rufe("?r=NW")).json()["kurzkarten"]
    assert nw["speicher"]["anteil"] == {"wert": 100.0, "n": 3, "status": "ok", "von": 3}
    assert nw["speicher"]["kapazitaet_kwh"] == {"wert": 11.0, "mittelwert": 11.0, "n": 3, "status": "ok"}


# ── Bau-Konzept §2 Regel 20: jede Anlage mit ihren Monaten (Gernot 16.12.2026) ─────────────────────────────


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_regel_20_anlage_mit_drei_von_zwoelf_monaten_und_gesamt(db, rufe):
    """Eine Anlage mit drei von zwölf Monaten zählt: ihre Mengen sind das Mittel dieser drei Monate, ihre Quoten Summe ÷
    Summe; «Gesamt» trägt Werte je Anlage (ohne Vorjahr). Gegenproben je Wert: nicht die Summe, nicht das Mittel der
    Monatsquoten, und mit «jeder Monat» (Regel 11, abgelöst) fiele die Anlage heraus."""
    from dz import seite

    m12 = _letzte_monate(12)
    haus = dict(netzbezug_kwh=500.0, eigenverbrauch_kwh=100.0, einspeisung_kwh=100.0)

    def zeile(ertrag, ladung, entladung, strom):
        return dict(haus, ertrag_kwh=ertrag, speicher_ladung_kwh=ladung, speicher_entladung_kwh=entladung,
                    wp_stromverbrauch_kwh=strom, wp_heizwaerme_kwh=3 * strom)

    teil = await _anlage(db, kwp=10.0, speicher_kwh=10.0, hat_waermepumpe=True, monate={
        m12[0]: zeile(500.0, 100.0, 90.0, 100.0), m12[5]: zeile(800.0, 200.0, 150.0, 200.0),
        m12[11]: zeile(200.0, 100.0, 80.0, 300.0)})
    for _ in range(2):
        await _anlage(db, kwp=10.0, speicher_kwh=10.0, hat_waermepumpe=True,
                      monate={m: zeile(1000.0, 100.0, 90.0, 100.0) for m in m12})
    b = await _bestand(db)
    # Quote: (90 + 150 + 80) ÷ (100 + 200 + 100) = 80 % — das Mittel der Monatsquoten wäre 81,7 %.
    assert kp.wert_je_anlage(b, kp.WIRKUNGSGRAD, teil.id, m12) == 80.0
    assert kp.wert_je_anlage(b, kp.WIRKUNGSGRAD, teil.id, m12) != (90.0 + 75.0 + 80.0) / 3
    # Mengen: Mittel je Monat über die drei Monate — nicht die Summe.
    assert kp.wert_je_anlage(b, kp.VOLLZYKLEN, teil.id, m12) == pytest.approx(32.0 / 3) != 32.0
    assert kp.wert_je_anlage(b, kp.WP_STROM, teil.id, m12) == 200.0 != 600.0
    assert kp.wert_je_anlage(b, kp.ARBEITSZAHL, teil.id, m12) == 3.0
    assert seite.ertrag_je_kwp_im_zeitraum(b, [teil.id], tuple(m12)) == {teil.id: 50.0}   # 1 500 kWh ÷ 3 ÷ 10 kWp
    # Gegenprobe Regel 11 (abgelöst): «jeder Monat» hätte die Anlage nicht gezählt.
    assert not all(m in b.je_anlage[teil.id] for m in m12)

    # Route: «12 Monate» und «Gesamt» zählen alle drei Anlagen; «Gesamt» ohne Vorjahr, mit dem Wert über alle Monate.
    for z in ("12m", "gesamt"):
        k = (await rufe(f"?z={z}", "speicher")).json()["kennzahlen"]
        assert k["wirkungsgrad"]["zeitraum"]["n"] == 3 and k["zyklen"]["zeitraum"]["n"] == 3, z
        assert (k["wirkungsgrad"]["vorjahr"] is None) == (z == "gesamt"), z
        mz = (await rufe(f"?z={z}")).json()["monatszahl"]["ertrag_je_kwp"]
        assert (mz["zeitraum"]["n"], mz["zeitraum"]["wert"], mz["zeitraum"]["mittelwert"]) == (3, 100, 83), z
        assert _pruefe_form((await rufe(f"?z={z}", "waermepumpe")).json()) > 5, z
    wp = (await rufe("?z=gesamt", "waermepumpe")).json()["kennzahlen"]["strom_kwh"]["lage"]["zeitraum"]
    assert (wp["wert"], wp["mittelwert"], wp["n"]) == (100, 133, 3)   # 100, 100, 200 kWh je Monat


@pytest.mark.asyncio
@pytest.mark.usefixtures("schwellen_drei_fuenf")
async def test_regel_22_netzladung_des_speichers(db, rufe):
    """Bau-Konzept §2 Regel 22 (Gernot 16.12.2026, ohne Ausschluss): «Anlagen mit Netzladung» zählt die Anlagen mit
    Speicher, die im Zeitraum mindestens einen Monat Netzladung über null haben; «Anteil der Netzladung an der Ladung» je
    Anlage Σ Netzladung ÷ Σ Ladung über die Monate mit Netzladung (Regel 20), ohne Deckel. Gegenprobe: eine Netzladung
    über der Ladung zählt mit — ohne sie stünde die erste Anlage bei 20 statt 133,3 % und der Median bei 20 statt 25."""
    m = _letzte_monate(3)

    def monate(je=None):   # jede Anlage sendet jeden Monat (kein «vorläufiger» Monat); Felder je Monat-Index
        return {x: {"speicher_ladung_kwh": 100.0, **(je or {}).get(i, {})} for i, x in enumerate(m)}

    eins = await _anlage(db, speicher_kwh=10.0, monate=monate({
        0: {"speicher_ladung_netz_kwh": 20.0}, 2: {"speicher_ladung_kwh": 50.0, "speicher_ladung_netz_kwh": 180.0}}))
    await _anlage(db, speicher_kwh=10.0, monate=monate({1: {"speicher_ladung_netz_kwh": 10.0}}))
    # Netzladung ohne Ladung des Monats: zählt bei «Anlagen mit Netzladung», trägt keine Quote (durch 0 wird nicht geteilt).
    ohne_ladung = await _anlage(db, speicher_kwh=10.0, monate=monate({
        0: {"speicher_ladung_kwh": None, "speicher_ladung_netz_kwh": 30.0}}))
    await _anlage(db, speicher_kwh=10.0, monate=monate())                     # ohne Netzladung
    await _anlage(db, speicher_kwh=10.0, monate=monate({2: {"speicher_ladung_kwh": 200.0,
                                                              "speicher_ladung_netz_kwh": 50.0}}))
    b = await _bestand(db)
    assert kp.wert_je_anlage(b, kp.NETZLADUNG_ANTEIL, eins.id, m) == pytest.approx(200.0 / 150.0 * 100)   # über 100
    assert kp.wert_je_anlage(b, kp.NETZLADUNG_ANTEIL, ohne_ladung.id, m) is None
    assert kp.anlagen_mit_netzladung(b, list(b.anlagen), m) == 4
    # Gegenprobe: ohne den Monat mit Netzladung über der Ladung stünde die erste Anlage bei 20 %.
    assert kp.wert_je_anlage(b, kp.NETZLADUNG_ANTEIL, eins.id, m[:2]) == 20.0

    for z in ("12m", "gesamt"):
        nl = (await rufe(f"?z={z}", "speicher")).json()["kennzahlen"]["netzladung"]
        assert nl["anteil"] == {"wert": 80.0, "n": 4, "status": "ok", "von": 5}, z
        # Werte je Anlage 133,3 · 10 · 25 → Median 25 (Durchschnitt 56,1).
        assert nl["anteil_an_ladung"]["zeitraum"] == {"wert": 25.0, "mittelwert": 56.1, "n": 3, "status": "ok"}, z
        assert (nl["anteil_an_ladung"]["vorjahr"] is None) == (z == "gesamt"), z
    # Ein Monat: im jüngsten nur zwei Anlagen mit Netzladung — unter der Mindestgruppe.
    nl = (await rufe(f"?z={_t(m[-1])}", "speicher")).json()["kennzahlen"]["netzladung"]
    assert nl["anteil"] == {"status": "unter_mindestgruppe"}
    assert nl["anteil_an_ladung"]["zeitraum"] == {"status": "unter_mindestgruppe"}
