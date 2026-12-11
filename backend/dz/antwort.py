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

from decimal import ROUND_HALF_UP, Decimal
from typing import Sequence

from dz.gruppen import STATUS_OK, STATUS_UNTER, erreicht_mindestgruppe, traegt_quartile
from dz.kennzahlen import lage

UNTER = {"status": STATUS_UNTER}


#: Rechen-Rauschen: vor der Entscheidung wird auf so viele gültige Ziffern gerundet (ein Rohwert 841,4999999999 aus
#: einer Summe von Gleitkommazahlen ist 841,5). Ein double trägt rund 15 gültige Ziffern; zwölf lassen Abstand.
_GUELTIGE_ZIFFERN = 12


def _runden(x: float, stellen: int) -> float | int:
    """Die eine Rundung jedes Werts der neuen Seite (Schritt A7, Gernot 11.12.2026: «Ganze Prozent» — der Server
    rundet einmal auf die Stellen, die die Seite zeigt).

    Regel: **kaufmännisch**, eine genaue Hälfte geht weg von der Null (512,5 → 513, −512,5 → −513), wie die Seite
    (``Intl.NumberFormat``). Vorher wird Rechen-Rauschen entfernt: der Rohwert wird auf ``_GUELTIGE_ZIFFERN`` gültige
    Ziffern gebracht (841,4999999999 → 841,5 → 842). Bei ``stellen == 0`` ist das Ergebnis ein ``int``.
    """
    d = Decimal(repr(float(x)))
    if d.is_zero():
        return 0 if stellen == 0 else 0.0
    d = d.quantize(Decimal(1).scaleb(d.adjusted() - _GUELTIGE_ZIFFERN + 1), rounding=ROUND_HALF_UP)
    gerundet = d.quantize(Decimal(1).scaleb(-stellen), rounding=ROUND_HALF_UP)
    return int(gerundet) if stellen == 0 else float(gerundet) + 0.0   # + 0.0: keine «−0,0»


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
