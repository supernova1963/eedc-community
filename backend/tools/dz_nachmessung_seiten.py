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


def wert_pruefen(ist: dict, median: float | None, mittel: float | None, stellen: int, pfad: str,
                 fehler: list[str]) -> int:
    """Median und Durchschnitt einer Lage gegen SQL; Toleranz die Rundung der Antwort. Ohne Wert nichts zu prüfen."""
    if "wert" not in ist:
        return 0
    toleranz = 0.5 * 10 ** -stellen + 1e-6
    if median is None or mittel is None or "mittelwert" not in ist or abs(ist["wert"] - median) > toleranz or \
            abs(ist["mittelwert"] - mittel) > toleranz:
        fehler.append(f"{pfad}: Median oder Durchschnitt weicht von SQL ab")   # ohne Werte in der Ausgabe
    return 1
