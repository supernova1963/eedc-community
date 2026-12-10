"""Route «Wärmepumpe» der neuen Seite (Bau-Konzept §3; Schritt A4) — am Router ``api/dz.py``.

Filter ``z`` (Zeitraum wie «Lage») und ``w`` (Bauart, ``anlagen.wp_art``; ohne Angabe der eigene Wert ``ohne``); wählbar
sind die Bauarten mit mindestens drei Anlagen (``gruppen.erreicht_mindestgruppe``), ein unbekannter oder nicht wählbarer
Wert ergibt 422. Die Gruppe sind die Anlagen mit Wärmepumpe, mit ``w`` die der Bauart.

**Arbeitszahl nur aus ``core/wp_jaz.py``** (Zeilen-Form, über ``dz/komponenten.py``): passiv gekühlte Anlagen tragen
keine (Regel A5), ihre Mengen zählen. Strom und Wärme zählen nach Regel W und V (``core/mengen_plausibel``, beim Laden).
**Kein «Wärme je kWh Strom» aus Summen** — das wäre eine zweite Arbeitszahl neben der aus ``core/wp_jaz.py``, genau der
Fehler, den das Kern-Modul als seinen Anlass nennt. Kein höchster Wert (§2 Regel 6).
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz import antwort, gruppen, komponenten as kp
from dz.bestand import AnlageZeile, Bestand, lade_bestand
from dz.filter import ART_GESAMT, Zeitraum, pruefe_zeitraum
from dz.seite import kopf, zeit_optionen

#: Bauarten (Werte von ``wp_art`` aus ``schemas.py``) und ihre Namen — die eine Stelle; ohne Angabe: ``OHNE``.
BAUARTEN: dict[str, str] = {
    "luft_wasser": "Luft-Wasser", "sole_wasser": "Sole-Wasser", "grundwasser": "Grundwasser",
    "luft_luft": "Luft-Luft", "brauchwasser": "Brauchwasser",
}
OHNE = "ohne"
OHNE_NAME = "ohne Angabe"


def bauart(a: AnlageZeile) -> str:
    """Schlüssel der Bauart einer Anlage: ``wp_art`` oder ``ohne``."""
    return a.wp_art if a.wp_art else OHNE


def _reihe(bestand: Bestand) -> list[tuple[str, str, list[int]]]:
    """Alle Bauarten (bekannte in fester Reihenfolge, dann andere gesendete Werte, zuletzt ``ohne``) mit ihren Anlagen."""
    mit = [a for a in bestand.anlagen.values() if a.hat_waermepumpe]
    andere = sorted({bauart(a) for a in mit} - set(BAUARTEN) - {OHNE})
    schluessel = [*BAUARTEN, *andere, OHNE]
    return [(s, BAUARTEN.get(s, OHNE_NAME if s == OHNE else s), [a.id for a in mit if bauart(a) == s])
            for s in schluessel]


def _kennzahlen(bestand: Bestand, zr: Zeitraum, gruppe_ids: list[int]) -> dict:
    mit = sum(1 for a in bestand.anlagen.values() if a.hat_waermepumpe)
    return {
        "anteil": kp.anteil(mit, len(bestand.anlagen)),
        "arbeitszahl": kp.lage_im_zeitraum(bestand, kp.ARBEITSZAHL, gruppe_ids, zr),
        "strom_kwh": {"lage": kp.lage_im_zeitraum(bestand, kp.WP_STROM, gruppe_ids, zr),
                      "summe": kp.summe_im_zeitraum(bestand, "wp_strom_kwh", gruppe_ids, zr.monate)},
        "waerme_kwh": {"lage": kp.lage_im_zeitraum(bestand, kp.WP_WAERME, gruppe_ids, zr),
                       "summe": kp.summe_im_zeitraum(bestand, "wp_waerme_kwh", gruppe_ids, zr.monate)},
    }


def _nach_bauart(bestand: Bestand, zr: Zeitraum, reihe, gewaehlt: str | None) -> dict:
    """Je Bauart mit Anlagenzahl (ab der Mindestgruppe, ``gruppen.erreicht_mindestgruppe``; unabhängig von ``w``) die
    Anlagenzahl und die Lage der Arbeitszahl. Eine Bauart unter der Mindestgruppe (auch ohne Anlage) ist keine Zeile;
    eine Bauart mit Anlagenzahl, aber ohne Wert der Arbeitszahl bleibt eine."""
    ohne = zr.art == ART_GESAMT or not zr.monate
    return {
        "bauarten": [{"w": s, "name": name, "anlagen": antwort.anzahl(len(ids)),
                      "arbeitszahl": None if ohne else kp.verteilung(bestand, kp.ARBEITSZAHL, ids, zr.monate)}
                     for s, name, ids in reihe if gruppen.erreicht_mindestgruppe(len(ids))],
        "markiert": gewaehlt,
    }


async def get_waermepumpe(
    z: str | None = Query(None, description="Zeitraum: JJJJ-MM · 12m · JJJJ · gesamt (ohne: jüngster Monat)"),
    w: str | None = Query(None, description="Bauart der Wärmepumpe (wählbar ab drei Anlagen; «ohne» ohne Angabe)"),
    db: AsyncSession = Depends(get_db),
):
    """Seite «Wärmepumpe»: alle Flächen in einer Antwort."""
    bestand = await lade_bestand(db)
    zr, opt = pruefe_zeitraum(bestand, z)
    reihe = _reihe(bestand)
    waehlbar = [(s, name) for s, name, ids in reihe if gruppen.erreicht_mindestgruppe(len(ids))]
    if w is not None and w not in {s for s, _ in waehlbar}:
        raise HTTPException(status_code=422, detail=f"Unbekannte oder nicht wählbare Bauart «{w}».")
    gruppe_ids = [a.id for a in bestand.anlagen.values() if a.hat_waermepumpe and (w is None or bauart(a) == w)]
    ohne = zr.art == ART_GESAMT or not zr.monate
    return {
        "kopf": kopf(bestand, opt),
        "filter": {
            "z": zr.wert, "w": w, "anlagen": antwort.anzahl(len(gruppe_ids)), "zeitraum": zr.ausgabe(),
            "optionen": {"bauarten": [{"w": s, "name": name} for s, name in waehlbar], **zeit_optionen(opt)},
        },
        "kennzahlen": _kennzahlen(bestand, zr, gruppe_ids),
        "nach_bauart": _nach_bauart(bestand, zr, reihe, w),
        "nach_region": None if ohne else kp.nach_region(
            bestand, gruppe_ids, kp.werte(bestand, kp.ARBEITSZAHL, gruppe_ids, zr.monate), kp.ARBEITSZAHL.stellen),
        "arbeitszahl_je_monat": kp.jahresgang(bestand, opt, kp.ARBEITSZAHL, gruppe_ids, zr.jahr),
        "strom_je_monat": kp.jahresgang(bestand, opt, kp.WP_STROM, gruppe_ids, zr.jahr),
    }
