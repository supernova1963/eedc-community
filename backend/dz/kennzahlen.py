"""Kennzahlen der neuen Seite — jede Formel an genau einer Stelle, in Python (Bau-Konzept §2 Regel 8).

Läuft auf SQLite (Tests) und PostgreSQL (Betrieb) gleich. Quartile mit linearer Interpolation zwischen den
Werten (``statistics.quantiles(..., method="inclusive")``) — dieselbe Lage wie ``percentile_cont`` in SQL; der
Durchschnitt ist das arithmetische Mittel derselben Werteliste (Werte je Anlage, nicht «Summe ÷ Summe»).
Der Jahresertrag je Anlage kommt aus ``core/spez_ertrag`` (geladen in ``bestand.py``); hier steht keine
eigene Formel dafür. Kein Höchst- und kein Kleinstwert (§2 Regel 6).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class Lage:
    """Median, Quartile und Durchschnitt einer Werteliste."""

    n: int
    median: float
    q1: float
    q3: float
    mittelwert: float


def lage(werte: Sequence[float]) -> Lage | None:
    """Median, Quartile und Durchschnitt; ``None`` ohne Werte. Ob sie gezeigt werden, entscheidet ``antwort.py``."""
    if not werte:
        return None
    mittel = statistics.fmean(werte)
    if len(werte) == 1:
        return Lage(1, float(werte[0]), float(werte[0]), float(werte[0]), mittel)
    q1, median, q3 = statistics.quantiles(werte, n=4, method="inclusive")
    return Lage(len(werte), median, q1, q3, mittel)


def je_kwp(kwh: float, kwp: float) -> float:
    """Energie je kWp Leistung (Ertrag je kWp; beim Balkonkraftwerk je kWp Modulleistung)."""
    return kwh / kwp


def quote_gegen_soll(ertrag_kwh: float, soll_kwh: float) -> float:
    """Ertrag gegen das langjährige Soll der Anlage, in Prozent (Soll über null; der Aufrufer wählt die Zeilen)."""
    return 100.0 * ertrag_kwh / soll_kwh
