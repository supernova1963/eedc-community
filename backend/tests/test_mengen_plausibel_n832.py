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


async def _anlage(db, *, hat_sonstiges=False, region="ST", **mw) -> Anlage:
    """Eine Anlage mit genau einem Monatswert."""
    anlage = Anlage(
        anlage_hash=f"{next(_ZAEHLER):064d}", region=region, kwp=10.0,
        ausrichtung="süd", neigung_grad=30, installation_jahr=2020,
        hat_waermepumpe=True, wp_art="luft_wasser", hat_eauto=True,
        hat_wallbox=True, hat_sonstiges=hat_sonstiges,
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
