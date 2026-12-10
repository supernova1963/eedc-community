"""Die eine Form für jeden Wert der neuen Seite (Bau-Konzept §2 Regel 3, 6, 7).

    {"wert": …, "n": …, "status": "ok" | "zusammengelegt" | "uebrige"}      gezeigter Wert
    {"wert": median, "q1": …, "q3": …, "n": …, "status": …}                 Lage, Quartile ab fünf Anlagen
    {"status": "unter_mindestgruppe"}                                      unter drei Anlagen, auch bei null

Was unter der Mindestgruppe liegt, steht nicht in der Antwort — nicht nur nicht auf der Seite. Kein
Höchst- und kein Kleinstwert, kein Mittelwert, nirgends (§2 Regel 4, 6). Die Schwellen und Regeln kommen aus
``gruppen.py``.
"""

from __future__ import annotations

from typing import Iterable, Sequence

from dz import gruppen
from dz.gruppen import STATUS_OK, STATUS_UNTER, erreicht_mindestgruppe, lagewerte_erlaubt, traegt_quartile
from dz.kennzahlen import lage

UNTER = {"status": STATUS_UNTER}


def _runden(x: float, stellen: int) -> float | int:
    return int(round(x)) if stellen == 0 else round(float(x), stellen)


def wert(w: float, n: int, status: str = STATUS_OK, *, stellen: int = 2, **zusatz) -> dict:
    """Ein Wert über ``n`` Anlagen — oder ``unter_mindestgruppe`` ohne Wert und ohne Zahl."""
    if not erreicht_mindestgruppe(n):
        return dict(UNTER)
    return {"wert": _runden(w, stellen), "n": n, "status": status, **zusatz}


def anzahl(n: int) -> dict:
    """Eine Anlagenzahl als Wert (Anlagen mit Daten je Monat)."""
    return {"wert": n, "n": n, "status": STATUS_OK} if erreicht_mindestgruppe(n) else dict(UNTER)


def verteilung(
    werte: Sequence[float], status: str = STATUS_OK, *, stellen: int = 2,
    obergruppen: Iterable[gruppen.Obergruppe | int] = (),
) -> dict:
    """Median (als ``wert``) und Anlagenzahl; Quartile erst ab fünf Anlagen.

    ``obergruppen``: jede Obergruppe in derselben Zahlenreihe mit ihren eigenen Obergruppen (§2 Regel 16,
    ``gruppen.lagewerte_erlaubt``, mehrere Stufen); trifft die Abstandsregel, trägt der Wert
    ``unter_mindestgruppe`` wie eine zu kleine Gruppe. Ohne Filter gibt es keine Obergruppe.
    """
    n = len(werte)
    if not erreicht_mindestgruppe(n) or not lagewerte_erlaubt(n, obergruppen):
        return dict(UNTER)
    l = lage(werte)
    aus = {"wert": _runden(l.median, stellen), "n": n, "status": status}
    if traegt_quartile(n):
        aus["q1"] = _runden(l.q1, stellen)
        aus["q3"] = _runden(l.q3, stellen)
    return aus

