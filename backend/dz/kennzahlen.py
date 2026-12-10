"""Kennzahlen der neuen Seite: Median und Quartile — eine Stelle, in Python (Bau-Konzept §2 Regel 8).

Läuft auf SQLite (Tests) und PostgreSQL (Betrieb) gleich. Quartile mit linearer Interpolation zwischen den
Werten (``statistics.quantiles(..., method="inclusive")``) — dieselbe Lage wie ``percentile_cont`` in SQL.
Der Jahresertrag je Anlage kommt aus ``core/spez_ertrag`` (geladen in ``bestand.py``); hier steht keine
eigene Formel dafür. Kein Höchst- und kein Kleinstwert (§2 Regel 6).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class Lage:
    """Median und Quartile einer Werteliste."""

    n: int
    median: float
    q1: float
    q3: float


def lage(werte: Sequence[float]) -> Lage | None:
    """Median und Quartile; ``None`` ohne Werte. Ob sie gezeigt werden, entscheidet ``antwort.py``."""
    if not werte:
        return None
    if len(werte) == 1:
        return Lage(1, float(werte[0]), float(werte[0]), float(werte[0]))
    q1, median, q3 = statistics.quantiles(werte, n=4, method="inclusive")
    return Lage(len(werte), median, q1, q3)
