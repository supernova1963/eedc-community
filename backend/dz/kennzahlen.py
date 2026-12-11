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


# ── Schritt A4: Speicher, E-Mobilität (die Arbeitszahl steht nur in core/wp_jaz.py) ──────────────────────


def prozent_von(teil: float, ganzes: float) -> float:
    """Ein Teil gegen sein Ganzes in Prozent (Ganzes über null; der Aufrufer wählt die Zeilen): Speicher-Wirkungsgrad
    (Entladung ÷ Ladung) und PV-Anteil einer Ladung (PV-Teil ÷ Ladung)."""
    return 100.0 * teil / ganzes


def vollzyklen(entladung_kwh: float, kapazitaet_kwh: float) -> float:
    """Vollzyklen als Näherung: Entladung ÷ Kapazität des Speichers (Kapazität über null)."""
    return entladung_kwh / kapazitaet_kwh


def verbrauch_je_100km(ladung_kwh: float, km: float) -> float:
    """Verbrauch des E-Autos aus Ladung und Kilometern, kWh je 100 km (Kilometer über null; mit Ladeverlusten)."""
    return 100.0 * ladung_kwh / km


def energie_je_ladevorgang(ladung_kwh: float, ladevorgaenge: float) -> float:
    """Ladung an der Wallbox je Ladevorgang, kWh (Ladevorgänge über null)."""
    return ladung_kwh / ladevorgaenge


def mittel_je_monat(werte: Sequence[float]) -> float:
    """Durchschnitt einer Monatsmenge über die Monate, die sie tragen (Fahrleistung je Monat einer Anlage)."""
    return statistics.fmean(werte)


# ── Schritt A6: öffentliche Reihen (Deutscher Wetterdienst) und die Hochrechnung des laufenden Jahres ─────────────


def mittel_der_jahre(werte: Sequence[float]) -> float:
    """Mittel einer Reihe über die Jahre des Bezugszeitraums (je Region, Kalendermonat und Reihe; der Aufrufer wählt die
    Jahre — ``wetterdienst.BEZUG``)."""
    return statistics.fmean(werte)


def abweichung(wert: float, mittel: float) -> float:
    """Abweichung eines Monatswerts vom Mittel des Bezugszeitraums (Temperatur, je Monat): Wert − Mittel."""
    return wert - mittel


def hochrechnung_je_kwp(ertrag_bisher_kwh: float, soll_bisher_kwh: float, soll_jahr_kwh: float | None,
                        kwp: float) -> float | None:
    """Hochrechnung des laufenden Jahres je kWp (Gernot 11.12.2026: «Ertrag plus Soll der fehlenden Monate»):
    (Σ Ertrag + Jahres-Soll − Σ Soll bis zum Ende) ÷ kWp.

    ``None`` ohne Jahres-Soll (``None`` oder nicht über null) und bei negativem Rest (Jahres-Soll kleiner als das Soll bis
    zum Ende) — eine solche Anlage zählt in der Hochrechnung nicht; nichts wird auf null gesetzt. kWp über null wählt der
    Aufrufer.
    """
    if soll_jahr_kwh is None or soll_jahr_kwh <= 0:
        return None
    rest = soll_jahr_kwh - soll_bisher_kwh
    if rest < 0:
        return None
    return je_kwp(ertrag_bisher_kwh + rest, kwp)
