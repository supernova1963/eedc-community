"""Eigene Zählung an der Kopie für die Seiten «Photovoltaik» und «Balkonkraftwerk» (Schritt A3) — gemeinsam genutzt von
``tools/dz_nachmessung_pv.py`` und ``tools/dz_nachmessung_bkw.py``.

Geladen wird direkt in SQL (nicht über ``dz/bestand.py``): je Anlage die Stammdaten, je Anlage und abgeschlossenem Monat
Ertrag, Soll und Erzeugung des Balkonkraftwerks. Gezählt wird in Python auf diesen Zeilen; welche Klassen
zusammengelegt werden, folgt aus ``dz/gruppen`` — angewandt auf diese Zählungen. Der Jahresertrag je Anlage hat keine
SQL-Form; er kommt als zweiter Weg direkt aus ``core/spez_ertrag`` (wie bei «Lage»). Mediane und Durchschnitte der
Stichproben rechnet PostgreSQL (``percentile_cont``, ``avg``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class AnlageSQL:
    id: int
    region: str
    kwp: float
    ausrichtung: str
    neigung_grad: int | None
    installation_jahr: int | None
    hat_bkw: bool
    bkw_wp: float | None


@dataclass
class Daten:
    anlagen: dict[int, AnlageSQL]
    #: je Anlage und Monat: (ertrag_kwh, soll_ertrag_kwh, bkw_erzeugung_kwh)
    monate: dict[tuple[int, tuple[int, int]], tuple]
    #: je Anlage mit Jahresertrag: (Wert, hochgerechnet)
    jahresertrag: dict[int, tuple[float, bool]]
    je_monat: dict[tuple[int, int], list[int]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for aid, m in self.monate:
            self.je_monat.setdefault(m, []).append(aid)


async def laden(engine, jetzt_index: int) -> Daten:
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession

    from core.spez_ertrag import lade_spez_jahresertraege
    from models import Anlage, Monatswert

    mi = Monatswert.jahr * 12 + Monatswert.monat - 1
    async with engine.connect() as conn:
        anlagen = {
            r[0]: AnlageSQL(*r) for r in (await conn.execute(select(
                Anlage.id, Anlage.region, Anlage.kwp, Anlage.ausrichtung, Anlage.neigung_grad, Anlage.installation_jahr,
                Anlage.hat_balkonkraftwerk, Anlage.bkw_wp))).all()
        }
        monate = {
            (aid, (j, m)): (e, s, b) for aid, j, m, e, s, b in (await conn.execute(select(
                Monatswert.anlage_id, Monatswert.jahr, Monatswert.monat, Monatswert.ertrag_kwh,
                Monatswert.soll_ertrag_kwh, Monatswert.bkw_erzeugung_kwh).where(mi < jetzt_index))).all()
        }
    async with AsyncSession(engine) as db:
        ertraege = await lade_spez_jahresertraege(db)
    jahresertrag = {aid: (je.wert, je.basis_monate < 12) for aid, je in ertraege.items() if je.wert is not None}
    return Daten(anlagen=anlagen, monate=monate, jahresertrag=jahresertrag)


def monat_aus(text: str) -> tuple[int, int]:
    j, m = text.split("-")
    return int(j), int(m)


def text(m: tuple[int, int]) -> str:
    return "%04d-%02d" % m


def vergleich(erwartet: int, ist: dict | None, pfad: str, fehler: list[str]) -> int:
    """Anlagenzahl einer Antwort gegen die eigene Zählung: unter der Mindestgruppe ``unter_mindestgruppe``, sonst ``n``
    gleich."""
    from dz.gruppen import MINDESTGRUPPE, STATUS_UNTER

    if ist is None:
        fehler.append(f"{pfad}: fehlt")
        return 0
    if erwartet < MINDESTGRUPPE:
        if ist.get("status") != STATUS_UNTER:
            fehler.append(f"{pfad}: erwartet unter_mindestgruppe (eigene Zählung {erwartet}), steht n={ist.get('n')}")
    elif ist.get("n") != erwartet:
        fehler.append(f"{pfad}: n={ist.get('n')} gegen eigene Zählung {erwartet}")
    return 1


def rohklasse(reihe, w: float) -> int:
    """Eigene Einordnung in die Rohklasse: Zahl der Grenzen, über denen der Wert liegt (obere Grenze gehört nach unten)."""
    return sum(1 for g in reihe.grenzen if w > g)


def saeulen(reihe, werte: list[float], nur_mit_anlage: bool = False) -> list[tuple[str, int]]:
    """Die feste Reihe auf den eigenen Zählungen (Schritt A6, «Nicht mehr zusammenlegen»): je Rohklasse (Schlüssel,
    Anlagen); mit ``nur_mit_anlage`` die Zeilen-Liste ohne leere Klasse."""
    roh = [0] * reihe.anzahl
    for w in werte:
        roh[rohklasse(reihe, w)] += 1
    return [(reihe.spanne(i, i).schluessel, n) for i, n in enumerate(roh) if n or not nur_mit_anlage]


def ohne_zusammenlegung(ist: list[dict], pfad: str, fehler: list[str]) -> None:
    """Keine Klasse «alle», keine zusammengelegte Klasse in einer festen Reihe."""
    for s in ist:
        if s.get("klasse") == "alle" or "zusammengelegt" in json.dumps(s):
            fehler.append(f"{pfad}: Klasse «{s.get('klasse')}» zusammengelegt oder «alle»")


def saeulen_pruefen(erwartet: list[tuple[str, int]], ist: list[dict], pfad: str, fehler: list[str]) -> int:
    ohne_zusammenlegung(ist, pfad, fehler)
    if [k for k, _ in erwartet] != [s.get("klasse") for s in ist]:
        fehler.append(f"{pfad}: Klassen {[s.get('klasse') for s in ist]} gegen die eigene feste Reihe "
                      f"{[k for k, _ in erwartet]}")
        return 1
    return sum(vergleich(n, s, f"{pfad}.{k}", fehler) for (k, n), s in zip(erwartet, ist))


#: Stellen, die die Seite zeigt (Schritt A7, Punkt 2) — hier eigens festgehalten, nicht aus ``dz/seite.py`` gelesen:
#: ändert der Server sie, wird die Nachmessung rot.
STELLEN_QUOTE = 0              # Ertrag gegen Soll, Prozent
STELLEN_ERTRAG_MONAT = 1       # Ertrag je kWp in einem Monat (große Zahl, Jahresgang, bester/schwächster Monat, Tabelle)
STELLEN_ERTRAG_ZEITRAUM = 0    # Ertrag je kWp über mehrere Monate
STELLEN_KM = 0                 # Kilometer («Lage», «E-Mobilität»)
STELLEN_KAPAZITAET = 0         # «Kapazität zusammen»


def kaufmaennisch(x: float, stellen: int) -> float:
    """Die eigene Rundung der Nachmessung (Schritt A7, Punkt 3) — bewusst nicht ``dz.antwort._runden``: der Rohwert über
    seine Textform auf zwölf gültige Ziffern (Rechen-Rauschen weg), dann einmal auf ``stellen`` Stellen, Hälfte weg von
    der Null."""
    return float(Decimal(format(x, ".12g")).quantize(Decimal(1).scaleb(-stellen), rounding=ROUND_HALF_UP)) + 0.0


def gleich_gerundet(ist, roh: float | None, stellen: int) -> bool:
    """Trägt die Antwort genau den einmal kaufmännisch gerundeten Rohwert?"""
    return roh is not None and isinstance(ist, (int, float)) and ist == kaufmaennisch(roh, stellen)


def wert_pruefen(ist: dict, median: float | None, mittel: float | None, stellen: int, pfad: str,
                 fehler: list[str], genau: bool = False) -> int:
    """Median und Durchschnitt einer Lage gegen SQL; Toleranz die Rundung der Antwort. Ohne Wert nichts zu prüfen.
    Mit ``genau`` (die Größen aus Punkt 2 von Schritt A7): gleich dem einmal kaufmännisch gerundeten Rohwert."""
    if "wert" not in ist:
        return 0
    toleranz = 0.5 * 10 ** -stellen + 1e-6
    if median is None or mittel is None or "mittelwert" not in ist:
        abweichung = True
    elif genau:
        abweichung = not (gleich_gerundet(ist["wert"], median, stellen) and gleich_gerundet(ist["mittelwert"], mittel,
                                                                                             stellen))
    else:
        abweichung = abs(ist["wert"] - median) > toleranz or abs(ist["mittelwert"] - mittel) > toleranz
    if abweichung:
        fehler.append(f"{pfad}: Median oder Durchschnitt weicht von SQL ab")   # ohne Werte in der Ausgabe
    return 1


def zwischenrundung(roh: float, stellen: int) -> float | None:
    """Gestellter Fehler (Schritt A7, Punkt 3): der Rohwert erst auf eine Stelle mehr, dann auf ``stellen`` gerundet —
    ``None``, wenn die Zwischenrundung bei diesem Rohwert nichts ändert."""
    zwei = kaufmaennisch(kaufmaennisch(roh, stellen + 1), stellen)
    return zwei if zwei != kaufmaennisch(roh, stellen) else None
