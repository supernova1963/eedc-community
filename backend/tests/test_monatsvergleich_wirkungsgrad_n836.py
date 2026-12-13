"""Speicher-Wirkungsgrad und PV-Anteil im Monatsvergleich (N-836, Entscheid Gernot 5./6.12.2026).

**Die Lage.** ``GET /api/benchmark/monat/{jahr}/{monat}`` teilte Entladung durch
Ladung je Monatszeile ohne Grenze — gemessen September 2026: Ø 107,4 %,
Höchstwert 1 745,1 % (106 Anlagen). Alle Nachbarstellen (``berechne_speicher_kpis``,
``components.py::get_speicher_by_class``, Ranking ``speicher_effizienz``) lassen
einen Wert außerhalb ``WIRKUNGSGRAD_MIN_PROZENT`` … ``WIRKUNGSGRAD_MAX_PROZENT``
(einschließlich) aus, statt ihn zu klemmen (eedc F-23).

**PV-Anteil (Gernot 6.12.2026):** eine Zeile, deren PV-Ladung größer ist als die
Ladung (Wallbox bzw. E-Auto), geht nicht in den PV-Anteil ein — ausgelassen, nicht
auf 100 % gesetzt; die Ladung zählt weiter, 100 % genau zählt. Gemessen 2026/3:
Wallbox-PV-Anteil Höchstwert 141,3 %.

Eine Welt: eine Zeile über 100 %, eine unter 50 %, Entladung 0, beide Grenzfälle
genau auf der Grenze und eine plausible Zeile; an vier dieser Zeilen je eine
Wallbox- und E-Auto-Ladung (über 100 %, genau 100 %, zwei gewöhnliche). Die
Gegenprobe im selben Test hebt die Wirkungsgrad-Grenze auf bzw. faltet die rohen
PV-Quotienten derselben Zeilen und zeigt, dass die Prüfung den Unterschied erkennt.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from models import Anlage, Monatswert

_ZAEHLER = iter(range(10_000))


async def _anlage(db, **mw) -> None:
    """Eine Anlage mit Speicher und genau einem Monatswert.

    Letzte Sendung vor dem Stichtag der Heimladung aus der Wallbox (13.12.2026, ``core/mengen_plausibel``): sonst wäre
    in den Zeilen mit Wallbox-Wert der PV-Teil der E-Auto-Ladung der der Wallbox, und die E-Auto-Seite dieser Welt
    prüfte nichts Eigenes mehr.
    """
    anlage = Anlage(
        anlage_hash=f"{next(_ZAEHLER):064d}", region="ST", kwp=10.0,
        ausrichtung="süd", neigung_grad=30, installation_jahr=2020, speicher_kwh=10.0,
        aktualisiert_am=datetime(2026, 9, 1),
    )
    db.add(anlage)
    await db.flush()
    db.add(Monatswert(anlage_id=anlage.id, jahr=2026, monat=9, ertrag_kwh=1000.0, **mw))


@pytest.mark.asyncio
async def test_wirkungsgrad_ausserhalb_der_grenze_zaehlt_nicht_grenzfaelle_zaehlen(db, monkeypatch):
    from api import components
    from api.benchmark import get_monats_benchmark

    # PV-Anteil: Wallbox 150 % fällt, 100 % zählt, 40 % und 20 % zählen;
    # E-Auto 125 % fällt, 100 % zählt, 50 % und 30 % zählen.
    await _anlage(db, speicher_ladung_kwh=200.0, speicher_entladung_kwh=180.0,   # 90 % zählt
                  wallbox_ladung_kwh=100.0, wallbox_ladung_pv_kwh=150.0,
                  eauto_ladung_gesamt_kwh=200.0, eauto_ladung_pv_kwh=250.0)
    await _anlage(db, speicher_ladung_kwh=200.0, speicher_entladung_kwh=100.0,   # 50 % genau: zählt
                  wallbox_ladung_kwh=100.0, wallbox_ladung_pv_kwh=100.0,
                  eauto_ladung_gesamt_kwh=200.0, eauto_ladung_pv_kwh=200.0)
    await _anlage(db, speicher_ladung_kwh=200.0, speicher_entladung_kwh=200.0,   # 100 % genau: zählt
                  wallbox_ladung_kwh=100.0, wallbox_ladung_pv_kwh=40.0,
                  eauto_ladung_gesamt_kwh=200.0, eauto_ladung_pv_kwh=100.0)
    await _anlage(db, speicher_ladung_kwh=10.0, speicher_entladung_kwh=174.51,   # 1 745,1 %: fällt
                  wallbox_ladung_kwh=100.0, wallbox_ladung_pv_kwh=20.0,
                  eauto_ladung_gesamt_kwh=200.0, eauto_ladung_pv_kwh=60.0)
    await _anlage(db, speicher_ladung_kwh=200.0, speicher_entladung_kwh=54.0)    # 27 %: fällt
    await _anlage(db, speicher_ladung_kwh=200.0, speicher_entladung_kwh=0.0)     # 0 %: fällt
    await _anlage(db, speicher_ladung_kwh=200.0)                                 # ohne Entladung: kein Quotient
    await _anlage(db, speicher_ladung_kwh=0.0, speicher_entladung_kwh=50.0)      # ohne Ladung: kein Quotient
    await db.commit()

    mv = await get_monats_benchmark(2026, 9, db=db)
    wg = mv.speicher_wirkungsgrad
    assert wg.anzahl_anlagen == 3, "1 745,1 %, 27 % und 0 % zählen nicht"
    assert wg.durchschnitt == pytest.approx(80.0)
    assert wg.median == pytest.approx(90.0)
    assert (wg.min, wg.max) == (50.0, 100.0), "beide Grenzen sind einschließlich"
    # Die Mengen daneben bleiben: jede Zeile mit Ladung bzw. Entladung zählt.
    assert mv.speicher_ladung.anzahl_anlagen == 8
    assert mv.speicher_entladung.anzahl_anlagen == 7
    assert mv.speicher_entladung.max == pytest.approx(200.0)

    # PV-Anteil: die Zeile über 100 % fällt, 100 % genau zählt; die Ladung bleibt.
    wb, ea = mv.wallbox_pv_anteil, mv.eauto_pv_anteil
    assert (wb.anzahl_anlagen, wb.min, wb.median, wb.max) == (3, 20.0, 40.0, 100.0)
    assert wb.durchschnitt == pytest.approx(53.3)
    assert (ea.anzahl_anlagen, ea.min, ea.median, ea.max) == (3, 30.0, 50.0, 100.0)
    assert ea.durchschnitt == pytest.approx(60.0)
    assert mv.wallbox_ladung.anzahl_anlagen == 4, "die Ladung der 150-%-Zeile zählt weiter"
    assert mv.eauto_ladung.anzahl_anlagen == 4, "die Ladung der 125-%-Zeile zählt weiter"

    # ── Gegenprobe PV-Anteil: die rohen Quotienten derselben Zeilen ──
    from sqlalchemy import select

    from api.benchmark import _make_monats_kpi

    zeilen = (await db.execute(select(Monatswert))).scalars().all()
    wb_roh = _make_monats_kpi([m.wallbox_ladung_pv_kwh / m.wallbox_ladung_kwh * 100
                               for m in zeilen if m.wallbox_ladung_kwh])
    ea_roh = _make_monats_kpi([m.eauto_ladung_pv_kwh / m.eauto_ladung_gesamt_kwh * 100
                               for m in zeilen if m.eauto_ladung_gesamt_kwh])
    assert (wb_roh.anzahl_anlagen, wb_roh.max) == (4, 150.0), "die Welt trägt die Zeile über 100 %"
    assert (ea_roh.anzahl_anlagen, ea_roh.max) == (4, 125.0)
    assert (wb_roh.durchschnitt, ea_roh.durchschnitt) != (wb.durchschnitt, ea.durchschnitt)

    # ── Gegenprobe: ohne Grenze ginge der rohe Quotient wieder ein ──
    monkeypatch.setattr(components, "WIRKUNGSGRAD_MIN_PROZENT", float("-inf"))
    monkeypatch.setattr(components, "WIRKUNGSGRAD_MAX_PROZENT", float("inf"))
    roh = (await get_monats_benchmark(2026, 9, db=db)).speicher_wirkungsgrad
    assert roh.anzahl_anlagen == 6
    assert (roh.min, roh.max) == (0.0, 1745.1)
    assert roh.durchschnitt == pytest.approx(335.4), "(90 + 50 + 100 + 1 745,1 + 27 + 0) / 6"
