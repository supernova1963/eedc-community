"""Unmögliche Mengen zählen in keiner Auswertung (N-832, Entscheid Gernot 3.12.2026).

**Die Lage.** Der Server nahm jede Menge ``≥ 0`` an und rechnete sie ein: ein
Monat mit Wärmepumpen-Strom 226 492 708,7 kWh (Einheitenfehler an der Quelle,
Anlage 40, 11/2026) stellte den Community-Schnitt auf 8 Mio. kWh; Zählerstände
statt Monatswerten (Heizwärme 57 664 + Warmwasser 11 736 kWh bei 1 751,6 kWh
Strom, 1/2026) verzerrten die Wärme. SoT: ``core/mengen_plausibel.py``.

Zwei Welten, je eine Regel — jede mit dem Fall, der vorher falsch einrechnete,
der Gegenprobe (plausibel zählt weiter) und dem Grenzfall genau auf der Grenze.
Die Regel-V-Welt prüft zusätzlich, dass SQL- und Zeilen-Form dieselben Felder
sperren, und fährt die Stellen mit Anlagen-Join (Regionen), ohne Join
(Gesamtsummen), je Anlage (Kennzahlen) und in Python (Monatsvergleich).
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from models import Anlage, Monatswert

_ZAEHLER = iter(range(10_000))


async def _anlage(db, *, hat_sonstiges=False, region="ST", hat_wallbox=True, aktualisiert_am=None,
                  **mw) -> Anlage:
    """Eine Anlage mit genau einem Monatswert (``aktualisiert_am``: letzte Sendung, ohne Angabe jetzt)."""
    anlage = Anlage(
        anlage_hash=f"{next(_ZAEHLER):064d}", region=region, kwp=10.0,
        ausrichtung="süd", neigung_grad=30, installation_jahr=2020,
        hat_waermepumpe=True, wp_art="luft_wasser", hat_eauto=True,
        hat_wallbox=hat_wallbox, hat_sonstiges=hat_sonstiges,
        **({"aktualisiert_am": aktualisiert_am} if aktualisiert_am else {}),
    )
    db.add(anlage)
    await db.flush()
    db.add(Monatswert(anlage_id=anlage.id, **mw))
    return anlage


# ══ Regel W — Wärme höchstens 10 × Strom ══════════════════════════════════════


@pytest.mark.asyncio
async def test_regel_w_zaehlerstand_zaehlt_nicht_grenzfall_zaehlt(db):
    from api.benchmark import get_monats_benchmark
    from api.statistics import get_global_totals

    hausbilanz = dict(jahr=2026, monat=1, ertrag_kwh=500.0, netzbezug_kwh=2000.0)
    await _anlage(db, **hausbilanz, wp_stromverbrauch_kwh=500.0, wp_heizwaerme_kwh=2000.0)
    # Der Fall von 43/59: Zählerstand statt Monatswert — Strom, Heizung, WW fallen.
    await _anlage(db, **hausbilanz, wp_stromverbrauch_kwh=1751.6,
                  wp_heizwaerme_kwh=57664.0, wp_warmwasser_kwh=11736.0)
    # Grenzfall: Wärme genau 10 × Strom zählt.
    await _anlage(db, **hausbilanz, wp_stromverbrauch_kwh=100.0,
                  wp_heizwaerme_kwh=900.0, wp_warmwasser_kwh=100.0)
    await _anlage(db, **hausbilanz, wp_stromverbrauch_kwh=700.0, wp_heizwaerme_kwh=2800.0)
    # Wärme ohne Strom (wörtlich Regel W): die Wärme zählt nicht.
    await _anlage(db, **hausbilanz, wp_stromverbrauch_kwh=0.0, wp_heizwaerme_kwh=1821.0)
    await db.commit()

    mv = await get_monats_benchmark(2026, 1, db=db)
    assert mv.wp_stromverbrauch.anzahl_anlagen == 3
    assert mv.wp_stromverbrauch.durchschnitt == pytest.approx(433.3)
    assert mv.wp_stromverbrauch.max == 700.0, "1 751,6 kWh des Zählerstand-Monats zählen nicht"
    assert mv.wp_waerme.anzahl_anlagen == 3
    assert mv.wp_waerme.max == 2800.0, "69 400 kWh (Zählerstand) und 1 821 kWh (ohne Strom) fallen"
    assert mv.wp_waerme.min == 1000.0, "der Grenzfall 1 000 = 10 × 100 zählt"

    summen = await get_global_totals(db=db)
    assert summen.wp_stromverbrauch_kwh == pytest.approx(1300.0)
    assert summen.wp_waerme_kwh == pytest.approx(5800.0)


# ══ Regel V — Verbraucher höchstens 10 × Hauszähler ═══════════════════════════


@pytest.mark.asyncio
async def test_regel_v_einheitenfehler_zaehlt_nicht_grenzfall_und_ausnahmen_zaehlen(db):
    from api.benchmark import (
        berechne_eauto_kpis,
        berechne_wallbox_kpis,
        berechne_wp_kpis,
        get_monats_benchmark,
    )
    from api.components import get_eauto_by_usage
    from api.statistics import get_global_totals, get_ranking
    from api.stats import get_regionen_statistiken
    from core import mengen_plausibel as mp
    from core.wp_jaz import anlagen_jaz

    monat = dict(jahr=2025, monat=11)
    # Grenze 150: Ertrag 100, EV 90 + Einsp. 10 = 100, Netzbezug 50.
    klein = dict(monat, ertrag_kwh=100.0, eigenverbrauch_kwh=90.0, einspeisung_kwh=10.0,
                 netzbezug_kwh=50.0)

    # Anlage 40 nachgebaut (Grenze 2 693,6): Strom fällt, die Wärme der Zeile bleibt.
    a40 = await _anlage(db, **monat, ertrag_kwh=275.7, eigenverbrauch_kwh=798.3,
                        einspeisung_kwh=20.0, netzbezug_kwh=1077.0,
                        speicher_entladung_kwh=798.3, wp_stromverbrauch_kwh=226492708.7,
                        wp_heizwaerme_kwh=677.4, wp_warmwasser_kwh=31.6)
    # Gegenprobe plausibel (Grenze 1 200).
    gut = await _anlage(db, **monat, ertrag_kwh=300.0, eigenverbrauch_kwh=250.0,
                        einspeisung_kwh=50.0, netzbezug_kwh=900.0,
                        wp_stromverbrauch_kwh=600.0, wp_heizwaerme_kwh=1800.0,
                        wallbox_ladung_kwh=300.0, wallbox_ladung_pv_kwh=100.0)
    # Grenzfall: Strom 1 500 = genau 10 × 150 zählt; die Wallbox 1 501 fällt samt PV-Teil.
    await _anlage(db, **klein, wp_stromverbrauch_kwh=1500.0, wp_heizwaerme_kwh=4500.0,
                  wallbox_ladung_kwh=1501.0, wallbox_ladung_pv_kwh=50.0)
    await _anlage(db, **klein, wallbox_ladung_kwh=1500.0)
    # Weiterer Erzeuger (BHKW) steht im Eigenverbrauch: Erzeugung 1 000 statt 100 ⇒
    # Grenze 1 050; 9 000 zählt (mit dem Ertrag allein fiele es).
    await _anlage(db, **monat, ertrag_kwh=100.0, eigenverbrauch_kwh=900.0,
                  einspeisung_kwh=100.0, netzbezug_kwh=50.0,
                  wp_stromverbrauch_kwh=9000.0, wp_heizwaerme_kwh=27000.0)
    # Nicht anwendbar: alter Client ohne Eigenverbrauch bei `hat_sonstiges` …
    await _anlage(db, hat_sonstiges=True, **monat, ertrag_kwh=100.0, netzbezug_kwh=100.0,
                  wp_stromverbrauch_kwh=5000.0, wp_heizwaerme_kwh=15000.0)
    # … und ohne Netzbezug.
    await _anlage(db, **monat, ertrag_kwh=100.0, wp_stromverbrauch_kwh=3000.0,
                  wp_heizwaerme_kwh=9000.0)
    # E-Auto: extern geladen ist kein Strom des Hauses — Heimladung 1 000 zählt …
    ea_ok = await _anlage(db, **klein, eauto_ladung_gesamt_kwh=5000.0,
                          eauto_ladung_extern_kwh=4000.0, eauto_ladung_pv_kwh=50.0,
                          eauto_km=10000.0)
    # … Heimladung 2 000 nicht (samt PV-Teil; die km bleiben Menge, nicht Nenner).
    ea_weg = await _anlage(db, **klein, eauto_ladung_gesamt_kwh=2000.0,
                           eauto_ladung_pv_kwh=20.0, eauto_km=800.0)
    await db.commit()

    # ── Monatsvergleich (Zeilen-Form) ──
    mv = await get_monats_benchmark(2025, 11, db=db)
    assert mv.wp_stromverbrauch.anzahl_anlagen == 5
    assert mv.wp_stromverbrauch.max == 9000.0, "226 Mio. kWh zählen nicht"
    assert mv.wp_stromverbrauch.min == 600.0
    assert mv.wp_waerme.min == pytest.approx(709.0), "die Wärme der Regel-V-Zeile bleibt"
    assert mv.wp_jaz.min == pytest.approx(3.0), "Arbeitszahl 0,0 des Einheitenfehlers fällt"
    assert mv.wallbox_ladung.anzahl_anlagen == 2
    assert mv.wallbox_ladung.durchschnitt == pytest.approx(900.0)
    assert mv.eauto_ladung.anzahl_anlagen == 1
    assert mv.eauto_ladung.durchschnitt == pytest.approx(5000.0)

    # ── Gesamtsummen (SQL-Form, ohne Join) ──
    summen = await get_global_totals(db=db)
    assert summen.wp_stromverbrauch_kwh == pytest.approx(600 + 1500 + 9000 + 5000 + 3000)
    assert summen.wp_waerme_kwh == pytest.approx(709 + 1800 + 4500 + 27000 + 15000 + 9000)
    assert summen.wallbox_ladung_kwh == pytest.approx(1800.0)
    assert summen.wallbox_pv_kwh == pytest.approx(100.0)
    assert summen.eauto_ladung_kwh == pytest.approx(5000.0)
    assert summen.eauto_pv_kwh == pytest.approx(50.0)
    assert summen.eauto_km == pytest.approx(10800.0), "km sind keine Strom-Menge"

    # ── Regionen (SQL-Form mit Anlagen-Join — die Unterabfrage muss korrelieren) ──
    (st,) = await get_regionen_statistiken(db)
    assert st.avg_wallbox_kwh == pytest.approx(900.0)
    assert st.avg_wallbox_pv_anteil == pytest.approx(100 / 1800 * 100, abs=0.05)
    assert st.avg_eauto_ladung_kwh == pytest.approx(1000.0)

    # ── Kennzahlen je Anlage ──
    assert await anlagen_jaz(db, a40.id) is None, "der unmögliche Monat trägt keine Arbeitszahl"
    assert await anlagen_jaz(db, gut.id) == pytest.approx(3.0)
    fenster = (2025, 11, 2025, 11)
    wb = await berechne_wallbox_kpis(db, gut.id, *fenster)
    assert wb["pv_anteil"] == pytest.approx(33.3)
    assert await berechne_eauto_kpis(db, ea_weg.id, *fenster) is None
    ea = await berechne_eauto_kpis(db, ea_ok.id, *fenster)
    assert ea["verbrauch_100km"] == pytest.approx(50.0)
    assert await berechne_wp_kpis(db, a40.id, *fenster) is None
    assert st.avg_wp_jaz == pytest.approx(3.0), "Σ Wärme / Σ Strom ohne die 226 Mio. kWh"
    assert st.wp_jaz_anzahl == 5
    assert summen.wp_waerme_je_kwh_strom == pytest.approx(3.0)
    nutzung = {k.klasse: k for k in (await get_eauto_by_usage(db=db)).klassen}
    assert nutzung["mittel"].durchschnitt_verbrauch_100km is None, (
        "800 km ohne zählende Ladung sind kein Verbrauch je 100 km (vorher 250)"
    )
    assert nutzung["viel"].durchschnitt_verbrauch_100km == pytest.approx(50.0)
    assert nutzung["mittel"].anzahl == 1, "die Kilometer bleiben für die Nutzungsklasse"
    rangliste = await get_ranking("eauto_pv_anteil", limit=10, anlage_hash=None, db=db)
    assert [e.wert for e in rangliste.ranking] == [1.0], "nur die zählende Heimladung (50 / 5 000)"

    # ── Zwei Formen, eine Regel ──
    paare = [
        (mp.wp_strom_zaehlt_sql(), mp.wp_strom_zaehlt_zeile),
        (mp.wallbox_zaehlt_sql(), mp.wallbox_zaehlt_zeile),
        (mp.eauto_ladung_zaehlt_sql(), mp.eauto_ladung_zaehlt_zeile),
        (mp.sonstiges_zaehlt_sql(),
         lambda mw, a: mp.verbraucher_zaehlt_zeile(mw, a, mw.sonstiges_verbrauch_kwh)),
    ]
    zeilen = (await db.execute(select(Monatswert, Anlage).join(Anlage))).all()
    for sql, zeile in paare:
        gesperrt_sql = set((await db.execute(select(Monatswert.id).where(~sql))).scalars())
        gesperrt_zeile = {mw.id for mw, a in zeilen if not zeile(mw, a)}
        assert gesperrt_sql == gesperrt_zeile
    gesperrt_w = set((await db.execute(
        select(Monatswert.id).where(~mp.wp_waerme_zaehlt_sql()))).scalars())
    assert gesperrt_w == {mw.id for mw, _ in zeilen if not mp.wp_waerme_zaehlt_zeile(mw)}


# ══ Heimladung aus der Wallbox (Entscheid Gernot 13.12.2026) ══════════════════


@pytest.mark.asyncio
async def test_heimladung_aus_der_wallbox_ab_stichtag_regel_2_und_beide_formen(db):
    """Regel im Docstring von ``core/mengen_plausibel.py`` (Abschnitt «Quelle der E-Auto-Ladung»).

    Gestellte Lage (erfunden): Wallbox 120 kWh (PV 60), am E-Auto gesamt 30 = extern 30, 336 km. Vorher
    stand «Verbrauch je 100 km» bei 30 ÷ 336 = 8,9; nach der Regel (120 + 30) ÷ 336 = 44,6. Gegenprobe im
    selben Test: dieselbe Zeile einer Anlage, deren letzte Sendung vor dem Stichtag liegt, bleibt bei 8,9.
    """
    from datetime import datetime

    from api.benchmark import berechne_eauto_kpis, get_monats_benchmark
    from api.components import get_eauto_by_usage
    from api.statistics import get_global_totals, get_ranking
    from api.stats import get_regionen_statistiken
    from core import mengen_plausibel as mp
    from dz import bestand as bestand_modul
    from dz import komponenten as kp

    alt = datetime(2026, 9, 1)
    assert alt < mp.STICHTAG_HEIMLADUNG_WALLBOX <= datetime(2026, 9, 27)
    monat = dict(jahr=2025, monat=11, ertrag_kwh=500.0, eigenverbrauch_kwh=400.0,
                 einspeisung_kwh=100.0, netzbezug_kwh=1000.0)
    lage = dict(monat, wallbox_ladung_kwh=120.0, wallbox_ladung_pv_kwh=60.0, eauto_ladung_gesamt_kwh=30.0,
                eauto_ladung_extern_kwh=30.0, eauto_ladung_pv_kwh=0.0, eauto_km=336.0)
    nur_extern = dict(monat, eauto_ladung_gesamt_kwh=30.0, eauto_ladung_extern_kwh=30.0, eauto_km=336.0)
    neu = await _anlage(db, **lage)                                   # Regel 1
    neu_alt = await _anlage(db, aktualisiert_am=alt, **lage)          # Gegenprobe: wie bisher
    regel2 = await _anlage(db, **nur_extern)                          # Regel 2: zählt nicht für den Verbrauch
    regel2_alt = await _anlage(db, aktualisiert_am=alt, **nur_extern)
    ohne_wb = await _anlage(db, hat_wallbox=False, **nur_extern)      # Regel 3: Anlage ohne Wallbox wie bisher
    ohne_ea = await _anlage(db, **monat, wallbox_ladung_kwh=200.0, wallbox_ladung_pv_kwh=100.0)  # nur Wallbox
    await db.commit()

    # ── Je Anlage (alte Route, SQL-Form) ──
    fenster = (2025, 11, 2025, 11)
    ea = await berechne_eauto_kpis(db, neu.id, *fenster)
    assert (ea["ladung_gesamt"], ea["pv_anteil"], ea["verbrauch_100km"]) == (150.0, 40.0, 44.6)
    ea = await berechne_eauto_kpis(db, neu_alt.id, *fenster)
    assert (ea["ladung_gesamt"], ea["verbrauch_100km"]) == (30.0, 8.9), "Gegenprobe: Sendung vor dem Stichtag"
    ea = await berechne_eauto_kpis(db, regel2.id, *fenster)
    assert ea["ladung_gesamt"] == 30.0 and ea["verbrauch_100km"] is None, "Regel 2 nimmt nur den Verbrauch"
    assert (await berechne_eauto_kpis(db, regel2_alt.id, *fenster))["verbrauch_100km"] == 8.9
    assert (await berechne_eauto_kpis(db, ohne_wb.id, *fenster))["verbrauch_100km"] == 8.9
    assert await berechne_eauto_kpis(db, ohne_ea.id, *fenster) is None, "eine Zeile nur mit Wallbox bleibt ohne"

    # ── Nutzungsklassen, Summen, Regionen, Rangliste, Monatsvergleich ──
    (wenig,) = [k for k in (await get_eauto_by_usage(db=db)).klassen if k.klasse == "wenig"]
    assert wenig.anzahl == 5
    assert wenig.durchschnitt_verbrauch_100km == pytest.approx((15000 / 336 + 3 * 3000 / 336) / 4, abs=0.05)
    summen = await get_global_totals(db=db)
    assert summen.eauto_ladung_kwh == pytest.approx(150 + 4 * 30)
    assert summen.eauto_pv_kwh == pytest.approx(60.0)
    assert summen.wallbox_ladung_kwh == pytest.approx(440.0), "die Wallbox bleibt, wie gesendet"
    (st,) = await get_regionen_statistiken(db)
    assert st.avg_eauto_ladung_kwh == pytest.approx(120 / 5), "Ø Heimladung: 120 aus der Wallbox, sonst 0"
    rangliste = await get_ranking("eauto_pv_anteil", limit=10, anlage_hash=None, db=db)
    assert max(e.wert for e in rangliste.ranking) == 40.0, "PV-Teil der Wallbox 60 von 150"
    mv = await get_monats_benchmark(2025, 11, db=db)
    assert (mv.eauto_ladung.anzahl_anlagen, mv.eauto_ladung.max) == (5, 150.0)
    assert mv.eauto_pv_anteil.anzahl_anlagen == 2
    assert mv.eauto_pv_anteil.durchschnitt == pytest.approx(20.0), "(40 + 0) ÷ 2 — vorher (0 + 0) ÷ 2"

    # ── Seite (Zeilen-Form über den Bestand) ──
    bestand_modul.zuruecksetzen()
    b = await bestand_modul.lade_bestand(db)
    m = [(2025, 11)]
    verbrauch = {a.id: kp.wert_je_anlage(b, kp.VERBRAUCH, a.id, m)
                 for a in (neu, neu_alt, regel2, regel2_alt, ohne_wb, ohne_ea)}
    assert verbrauch[neu.id] == pytest.approx(15000 / 336)
    assert verbrauch[neu_alt.id] == verbrauch[regel2_alt.id] == verbrauch[ohne_wb.id] == pytest.approx(3000 / 336)
    assert verbrauch[regel2.id] is None and verbrauch[ohne_ea.id] is None
    assert kp.wert_je_anlage(b, kp.LADUNG_EAUTO, neu.id, m) == 150.0
    assert kp.wert_je_anlage(b, kp.PV_ANTEIL_EAUTO, neu.id, m) == pytest.approx(40.0)
    assert kp.wert_je_anlage(b, kp.LADUNG_EAUTO, regel2.id, m) == 30.0
    assert kp.wert_je_anlage(b, kp.LADUNG_EAUTO, ohne_ea.id, m) is None
    bestand_modul.zuruecksetzen()

    # ── Zwei Formen, eine Regel: je Zeile derselbe Wert ──
    paare = [
        (mp.eauto_heimladung_sql(), mp.eauto_heimladung_zeile),
        (mp.eauto_ladung_sql(), mp.eauto_ladung_zeile),
        (mp.eauto_ladung_pv_sql(), mp.eauto_ladung_pv_zeile),
        (mp.eauto_verbrauch_kwh_sql(), mp.eauto_verbrauch_kwh_zeile),
        (mp.eauto_verbrauch_km_sql(), mp.eauto_verbrauch_km_zeile),
    ]
    zeilen = (await db.execute(select(Monatswert, Anlage).join(Anlage))).all()
    for sql, zeile in paare:
        aus_sql = dict((await db.execute(select(Monatswert.id, sql))).all())
        assert aus_sql == {mw.id: zeile(mw, a) for mw, a in zeilen}
    for sql, zeile in ((mp.wallbox_ist_heimladung_sql(), mp.wallbox_ist_heimladung_zeile),
                       (mp.eauto_verbrauch_zaehlt_sql(), mp.eauto_verbrauch_zaehlt_zeile)):
        aus_sql = set((await db.execute(select(Monatswert.id).where(sql))).scalars())
        assert aus_sql == {mw.id for mw, a in zeilen if zeile(mw, a)}
    assert {mw.anlage_id for mw, a in zeilen if mp.wallbox_ist_heimladung_zeile(mw, a)} == {neu.id}


# ══ Feldpaar «Ladung je 100 km» geht vor (Fachregel E-20, Gernot 13.12. und 16.12.2026) ══════════════


@pytest.mark.asyncio
async def test_feldpaar_geht_vor_null_null_kein_wert_rueckfall_mit_km_beide_formen(db):
    """Regel im Docstring von ``core/mengen_plausibel.py`` (Abschnitt «Verbrauch je 100 km»).

    Lage des Melders #453 (erfunden nachgebaut): Wallbox 126 kWh, am zweiten Auto «Heim: gesamt» 6, 336 km. Ohne Paar
    stand «Verbrauch je 100 km» bei 126 ÷ 336 = 37,5 (Regel 1); mit dem Paar 120 / 336 bei 35,7. Gegenprobe im selben
    Test: dieselbe Zeile ohne Paar bleibt bei 37,5; 0/0 nimmt die Zeile heraus, ein halbes Paar ist kein Paar.
    Rückfall mit km-Bedingung: eine Zeile ohne km trug ihre Ladung bisher in den Zähler (250 ÷ 800 = 31,3), jetzt
    150 ÷ 800 = 18,8. Regel V am Zähler des Paars: 15 000 = genau 10 × Grenze zählt, 15 001 nicht.
    """
    from api.benchmark import berechne_eauto_kpis
    from api.components import get_eauto_by_usage
    from core import mengen_plausibel as mp
    from dz import bestand as bestand_modul
    from dz import komponenten as kp

    # Grenze 1 500: Ertrag 500 (= EV 400 + Einsp. 100), Netzbezug 1 000.
    monat = dict(jahr=2025, monat=11, ertrag_kwh=500.0, eigenverbrauch_kwh=400.0,
                 einspeisung_kwh=100.0, netzbezug_kwh=1000.0)
    lage = dict(monat, wallbox_ladung_kwh=126.0, eauto_ladung_gesamt_kwh=6.0, eauto_km=336.0)
    paar = await _anlage(db, **lage, eauto_verbrauch_basis_kwh=120.0, eauto_verbrauch_basis_km=336.0)
    ohne_paar = await _anlage(db, **lage)                                                # Gegenprobe: wie bisher
    null_null = await _anlage(db, **lage, eauto_verbrauch_basis_kwh=0.0, eauto_verbrauch_basis_km=0.0)
    halb = await _anlage(db, **lage, eauto_verbrauch_basis_kwh=120.0)                    # kein Paar ⇒ Rückfall
    # Nur Wallbox und Extern an der Wallbox-Zeile (Lage r2): ohne Paar kein Wert, mit Paar 150 / 336 = 44,6.
    nur_wb = await _anlage(db, **monat, wallbox_ladung_kwh=120.0,
                           eauto_verbrauch_basis_kwh=150.0, eauto_verbrauch_basis_km=336.0)
    nur_wb_ohne_paar = await _anlage(db, **monat, wallbox_ladung_kwh=120.0)                # Gegenprobe zu r2
    # Paar ohne Kilometer (Auto ohne km): kein Wert, auch wenn die bisherigen Felder einen ergäben.
    paar_ohne_km = await _anlage(db, **lage, eauto_verbrauch_basis_kwh=120.0, eauto_verbrauch_basis_km=0.0)
    v_grenze = await _anlage(db, **monat, eauto_verbrauch_basis_kwh=15000.0, eauto_verbrauch_basis_km=1000.0)
    v_drueber = await _anlage(db, **monat, eauto_verbrauch_basis_kwh=15001.0, eauto_verbrauch_basis_km=1000.0)
    # Rückfall mit km-Bedingung: zwei Monate, der zweite mit Ladung ohne km (Anlage ohne Wallbox, Regel 3).
    ohne_km = await _anlage(db, hat_wallbox=False, **monat, eauto_ladung_gesamt_kwh=150.0, eauto_km=800.0)
    db.add(Monatswert(anlage_id=ohne_km.id, **dict(monat, monat=12), eauto_ladung_gesamt_kwh=100.0))
    await db.commit()

    # ── Je Anlage (alte Route, SQL-Form) ──
    fenster = (2025, 11, 2025, 12)
    vb = {a.id: (await berechne_eauto_kpis(db, a.id, *fenster) or {}).get("verbrauch_100km")
          for a in (paar, ohne_paar, null_null, halb, paar_ohne_km)}
    assert vb[paar.id] == 35.7, "das Paar geht vor"
    assert vb[ohne_paar.id] == vb[halb.id] == 37.5, "Gegenprobe: ohne (vollständiges) Paar die bisherige Regel"
    assert vb[null_null.id] is None and vb[paar_ohne_km.id] is None, "0/0 und Paar ohne km: kein Wert"
    # r2 (nur Wallbox-Feld und Paar): die Kachel bleibt nicht leer, ohne gezählte Ladung keine Ladung (E-20).
    ea = await berechne_eauto_kpis(db, nur_wb.id, *fenster)
    assert ea == {"ladung_gesamt": None, "pv_anteil": None, "km": None, "verbrauch_100km": 44.6, "v2h": None}
    assert await berechne_eauto_kpis(db, nur_wb_ohne_paar.id, *fenster) is None, "Gegenprobe ohne Paar: wie bisher"
    ea = await berechne_eauto_kpis(db, ohne_km.id, *fenster)
    assert (ea["ladung_gesamt"], ea["km"], ea["verbrauch_100km"]) == (250.0, 800.0, 18.8), \
        "km-Bedingung: die Ladung des Monats ohne km zählt als Menge, nicht im Verbrauch (vorher 31,3)"

    # ── Nutzungsklassen: eine Zeile ohne `eauto_km`, die das Paar mit km > 0 trägt, zählt mit den km des Paars ──
    # wenig: paar, ohne_paar, null_null, halb, paar_ohne_km (je 336 km) und nur_wb (336 km des Paars) — nicht
    # nur_wb_ohne_paar (Gegenprobe); mittel: ohne_km (nur der Monat mit km); viel: v_grenze, v_drueber (1 000 km des Paars).
    klassen = {k.klasse: k for k in (await get_eauto_by_usage(db=db)).klassen}
    assert (klassen["wenig"].anzahl, klassen["mittel"].anzahl, klassen["viel"].anzahl) == (6, 1, 2)
    assert klassen["wenig"].durchschnitt_verbrauch_100km == pytest.approx(
        (12000 / 336 + 12600 / 336 + 12600 / 336 + 15000 / 336) / 4, abs=0.05)
    assert klassen["viel"].durchschnitt_verbrauch_100km == 1500.0

    # ── Seite (Zeilen-Form über den Bestand) ──
    bestand_modul.zuruecksetzen()
    b = await bestand_modul.lade_bestand(db)
    m = [(2025, 11)]
    seite = {a.id: kp.wert_je_anlage(b, kp.VERBRAUCH, a.id, m)
             for a in (paar, ohne_paar, null_null, halb, nur_wb, nur_wb_ohne_paar, paar_ohne_km, v_grenze, v_drueber,
                       ohne_km)}
    assert seite[paar.id] == pytest.approx(12000 / 336) and seite[nur_wb.id] == pytest.approx(15000 / 336)
    assert seite[ohne_paar.id] == seite[halb.id] == pytest.approx(12600 / 336)
    assert seite[null_null.id] is None and seite[paar_ohne_km.id] is None and seite[nur_wb_ohne_paar.id] is None
    assert seite[v_grenze.id] == 1500.0 and seite[v_drueber.id] is None, "Regel V am Zähler des Paars"
    assert seite[ohne_km.id] == pytest.approx(15000 / 800)
    assert kp.wert_je_anlage(b, kp.VERBRAUCH, ohne_km.id, [(2025, 12)]) is None
    # Das Paar trägt nur den Verbrauch: Ladung und Kilometer als Menge bleiben die bisherigen.
    assert kp.wert_je_anlage(b, kp.LADUNG_EAUTO, paar.id, m) == kp.wert_je_anlage(b, kp.LADUNG_EAUTO, ohne_paar.id, m) == 126.0
    assert kp.wert_je_anlage(b, kp.KM, null_null.id, m) == 336.0
    bestand_modul.zuruecksetzen()

    # ── Zwei Formen, eine Regel: je Zeile derselbe Wert ──
    zeilen = (await db.execute(select(Monatswert, Anlage).join(Anlage))).all()
    for sql, zeile in ((mp.eauto_verbrauch_kwh_sql(), mp.eauto_verbrauch_kwh_zeile),
                       (mp.eauto_verbrauch_km_sql(), mp.eauto_verbrauch_km_zeile)):
        aus_sql = dict((await db.execute(select(Monatswert.id, sql))).all())
        assert aus_sql == {mw.id: zeile(mw, a) for mw, a in zeilen}
    for sql, zeile in ((mp.eauto_verbrauch_zaehlt_sql(), mp.eauto_verbrauch_zaehlt_zeile),
                       (mp.eauto_verbrauch_paar_sql(), lambda mw, _a: mp.eauto_verbrauch_paar_zeile(mw))):
        aus_sql = set((await db.execute(select(Monatswert.id).where(sql))).scalars())
        assert aus_sql == {mw.id for mw, a in zeilen if zeile(mw, a)}
    zaehlt = {mw.anlage_id for mw, a in zeilen if mp.eauto_verbrauch_zaehlt_zeile(mw, a)}
    assert zaehlt == {paar.id, ohne_paar.id, halb.id, nur_wb.id, v_grenze.id, ohne_km.id}
