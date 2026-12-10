"""Was jede Route der neuen Seite gleich trägt: Kopf, Filter-Ausgabe und die Werte je Anlage, die mehrere Seiten
lesen (Ertrag je kWp im Monat und über einen Zeitraum). Die Formeln selbst stehen in ``kennzahlen.py``, die Regeln
der Gruppen in ``gruppen.py``; hier wird nur gesammelt.
"""

from __future__ import annotations

from typing import Iterable

from dz import antwort, gruppen
from dz.bestand import Bestand, Monat
from dz.filter import Filter, Optionen
from dz.kennzahlen import je_kwp


def monat_str(m: Monat) -> str:
    return f"{m[0]:04d}-{m[1]:02d}"


def naechster(m: Monat) -> Monat:
    return (m[0] + 1, 1) if m[1] == 12 else (m[0], m[1] + 1)


def kopf(bestand: Bestand, opt: Optionen) -> dict:
    """Kopf jeder Antwort. Anlagenzahlen über die Antwortform (§2 Regel 19) — außer ``juengster_monat_anlagen``:
    der jüngste Monat der Seite ist der jüngste mit Mindestgruppe, seine Zahl ist nie unter drei.

    ``regionen`` zählt die Regionen des Bestands ohne «ohne Zuordnung» (``gruppen.OHNE_ZUORDNUNG``).
    """
    juengster = opt.juengster
    return {
        "stand": bestand.geladen_am.isoformat(timespec="seconds"),
        "mindestgruppe": gruppen.MINDESTGRUPPE,
        "quartile_ab": gruppen.QUARTILE_AB,
        "anlagen": antwort.anzahl(len(bestand.anlagen)),
        "monatswerte": len(bestand.monate),
        "regionen": len({a.region for a in bestand.anlagen.values()} - {gruppen.OHNE_ZUORDNUNG}),
        "juengster_monat": monat_str(juengster) if juengster else None,
        "juengster_monat_anlagen": bestand.anzahl_je_monat[juengster] if juengster else None,
        "vormonat_anlagen": antwort.anzahl(bestand.anzahl_je_monat.get(gruppen.vormonat(juengster), 0))
        if juengster else None,
        "vorlaeufig": gruppen.ist_vorlaeufig(bestand.anzahl_je_monat),
    }


def zeit_optionen(opt: Optionen) -> dict:
    """Wählbare Monate und Jahre (§2 Regel 19, Regel 11)."""
    return {"monate": [monat_str(m) for m in opt.monate], "jahre": [str(j) for j in opt.jahre]}


def filter_ausgabe(filt: Filter, opt: Optionen, gruppe_ids: list[int]) -> dict:
    """Gewählte Filter ``z``, ``r``, ``g``, Anlagenzahl der Gruppe (Antwortform) und die wählbaren Werte."""
    return {
        "z": filt.zeitraum.wert, "r": filt.region, "g": filt.groesse.schluessel if filt.groesse else None,
        "mit_summen": filt.mit_summen,
        "anlagen": antwort.anzahl(len(gruppe_ids)),
        "zeitraum": filt.zeitraum.ausgabe(),
        "optionen": {
            "regionen": [*opt.regionen.gezeigt, *([gruppen.UEBRIGE] if opt.regionen.uebrige.n else [])],
            "groessen": [{"g": k.schluessel, "name": k.name, "status": k.status} for k in opt.groessen],
            **zeit_optionen(opt),
        },
    }


def ertrag_je_kwp_im_zeitraum(bestand: Bestand, ids: Iterable[int], monate: tuple[Monat, ...]) -> dict[int, float]:
    """Ertrag je kWp im Zeitraum — nur Anlagen mit jedem Monat des Zeitraums, nichts hochgerechnet (§2 Regel 11)."""
    aus = {}
    for aid in ids:
        anlage = bestand.anlagen[aid]
        zeilen = bestand.je_anlage.get(aid, {})
        if not monate or not anlage.kwp or anlage.kwp <= 0:
            continue
        if all(m in zeilen and zeilen[m].ertrag_kwh is not None for m in monate):
            aus[aid] = je_kwp(sum(zeilen[m].ertrag_kwh for m in monate), anlage.kwp)
    return aus


def ertrag_je_kwp_im_monat(bestand: Bestand, ids: Iterable[int], monat: Monat) -> list[float]:
    """Ertrag je kWp der Anlagen ``ids`` in einem Monat (Anlagen mit Ertrag und kWp über null)."""
    menge = set(ids)
    return [
        je_kwp(z.ertrag_kwh, bestand.anlagen[z.anlage_id].kwp)
        for z in bestand.je_monat.get(monat, [])
        if z.anlage_id in menge and z.ertrag_kwh is not None and bestand.anlagen[z.anlage_id].kwp > 0
    ]
