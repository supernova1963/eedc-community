"""Die eine Form für jeden Wert der neuen Seite (Bau-Konzept §2 Regel 3, 6, 7).

    {"wert": …, "n": …, "status": "ok" | "zusammengelegt" | "uebrige"}      gezeigter Wert
    {"wert": median, "mittelwert": …, "q1": …, "q3": …, "n": …, "status": …}  Lage, Quartile ab ``QUARTILE_AB`` Anlagen
    {"status": "unter_mindestgruppe"}                                      unter ``MINDESTGRUPPE`` Anlagen, auch bei null

Seit Schritt A5b (Gernot 10.12.2026) ist die Mindestgruppe eins und das Band ab zwei Anlagen: ``unter_mindestgruppe``
heißt dann «keine Anlage», und ein Wert kann der einer einzelnen Anlage sein — er trägt seine Anlagenzahl.

Was unter der Mindestgruppe liegt, steht nicht in der Antwort — nicht nur nicht auf der Seite. Kein
Höchst- und kein Kleinstwert, nirgends (§2 Regel 6). Die Schwellen und Regeln kommen aus ``gruppen.py``.
"""

from __future__ import annotations

from typing import Sequence

from dz.gruppen import STATUS_OK, STATUS_UNTER, erreicht_mindestgruppe, traegt_quartile
from dz.kennzahlen import lage

UNTER = {"status": STATUS_UNTER}


def _runden(x: float, stellen: int) -> float | int:
    return int(round(x)) if stellen == 0 else round(float(x), stellen)


def wert(w: float, n: int, status: str = STATUS_OK, *, stellen: int = 2, **zusatz) -> dict:
    """Ein Wert über ``n`` Anlagen — oder ``unter_mindestgruppe`` ohne Wert und ohne Zahl."""
    if not erreicht_mindestgruppe(n):
        return dict(UNTER)
    return {"wert": _runden(w, stellen), "n": n, "status": status, **zusatz}


def anzahl(n: int, status: str = STATUS_OK, **zusatz) -> dict:
    """Eine Anlagenzahl als Wert (Anlagen mit Daten je Monat, Säule einer Klasse); ``zusatz`` (etwa der Name des häufigsten
    Werts) steht nur bei einem gezeigten Wert."""
    return {"wert": n, "n": n, "status": status, **zusatz} if erreicht_mindestgruppe(n) else dict(UNTER)


def verteilung(werte: Sequence[float], status: str = STATUS_OK, *, stellen: int = 2) -> dict:
    """Median (als ``wert``), Durchschnitt (``mittelwert``) und Anlagenzahl; Quartile erst ab ``QUARTILE_AB`` Anlagen.

    Alle Lagewerte mit derselben Zahl von Stellen.
    """
    n = len(werte)
    if not erreicht_mindestgruppe(n):
        return dict(UNTER)
    l = lage(werte)
    aus = {"wert": _runden(l.median, stellen), "mittelwert": _runden(l.mittelwert, stellen), "n": n, "status": status}
    if traegt_quartile(n):
        aus["q1"] = _runden(l.q1, stellen)
        aus["q3"] = _runden(l.q3, stellen)
    return aus
