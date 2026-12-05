"""Speicher-Wirkungsgrad im Monatsvergleich mit der Grenze der Nachbarstellen (N-836, Entscheid Gernot 5.12.2026).

**Die Lage.** ``GET /api/benchmark/monat/{jahr}/{monat}`` teilte Entladung durch
Ladung je Monatszeile ohne Grenze — gemessen September 2026: Ø 107,4 %,
Höchstwert 1 745,1 % (106 Anlagen). Alle Nachbarstellen (``berechne_speicher_kpis``,
``components.py::get_speicher_by_class``, Ranking ``speicher_effizienz``) lassen
einen Wert außerhalb ``WIRKUNGSGRAD_MIN_PROZENT`` … ``WIRKUNGSGRAD_MAX_PROZENT``
(einschließlich) aus, statt ihn zu klemmen (eedc F-23).

Eine Welt: eine Zeile über 100 %, eine unter 50 %, Entladung 0, beide Grenzfälle
genau auf der Grenze und eine plausible Zeile. Die Gegenprobe im selben Test hebt
die Grenze auf und zeigt, dass die Prüfung den rohen Quotienten erkennt.
"""
from __future__ import annotations

import pytest

from models import Anlage, Monatswert

_ZAEHLER = iter(range(10_000))


async def _anlage(db, **mw) -> None:
    """Eine Anlage mit Speicher und genau einem Monatswert."""
    anlage = Anlage(
        anlage_hash=f"{next(_ZAEHLER):064d}", region="ST", kwp=10.0,
        ausrichtung="süd", neigung_grad=30, installation_jahr=2020, speicher_kwh=10.0,
    )
    db.add(anlage)
    await db.flush()
    db.add(Monatswert(anlage_id=anlage.id, jahr=2026, monat=9, ertrag_kwh=1000.0, **mw))


@pytest.mark.asyncio
async def test_wirkungsgrad_ausserhalb_der_grenze_zaehlt_nicht_grenzfaelle_zaehlen(db, monkeypatch):
    from api import components
    from api.benchmark import get_monats_benchmark

    await _anlage(db, speicher_ladung_kwh=200.0, speicher_entladung_kwh=180.0)   # 90 % zählt
    await _anlage(db, speicher_ladung_kwh=200.0, speicher_entladung_kwh=100.0)   # 50 % genau: zählt
    await _anlage(db, speicher_ladung_kwh=200.0, speicher_entladung_kwh=200.0)   # 100 % genau: zählt
    await _anlage(db, speicher_ladung_kwh=10.0, speicher_entladung_kwh=174.51)   # 1 745,1 %: fällt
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

    # ── Gegenprobe: ohne Grenze ginge der rohe Quotient wieder ein ──
    monkeypatch.setattr(components, "WIRKUNGSGRAD_MIN_PROZENT", float("-inf"))
    monkeypatch.setattr(components, "WIRKUNGSGRAD_MAX_PROZENT", float("inf"))
    roh = (await get_monats_benchmark(2026, 9, db=db)).speicher_wirkungsgrad
    assert roh.anzahl_anlagen == 6
    assert (roh.min, roh.max) == (0.0, 1745.1)
    assert roh.durchschnitt == pytest.approx(335.4), "(90 + 50 + 100 + 1 745,1 + 27 + 0) / 6"
