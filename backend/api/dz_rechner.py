"""Route «Anlage wie meine» der neuen Seite (Bau-Konzept §3; Schritt A5) — am Router ``api/dz.py``.

Filter ``z`` (Zeitraum wie jede Seite), ``g`` Größe und ``r`` Region (wie «Lage», ``filter.pruefen``) und die Merkmale
``a`` Ausrichtung, ``sp`` Speicher, ``wp`` Wärmepumpe, ``ea`` E-Auto. Merkmale, Gruppe, Erweiterung und Zeilen stehen in
``dz/rechner.py``; Mindestgruppe, Quartil-Schwelle, Zusammenlegung und Erweiterung kommen allein aus ``dz/gruppen.py``
und ``dz/antwort.py`` — hier prüft nichts davon selbst. ``b``, ``k`` und ``w`` der anderen Seiten kennt die Route nicht.
"""

from __future__ import annotations

from fastapi import Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz.bestand import lade_bestand
from dz.filter import pruefen
from dz.rechner import antwort_rechner
from dz.seite import kopf


async def get_rechner(
    z: str | None = Query(None, description="Zeitraum: JJJJ-MM · 12m · JJJJ · gesamt (ohne: jüngster Monat)"),
    g: str | None = Query(None, description="Größenklasse (ohne: die Klasse mit den meisten Anlagen)"),
    r: str | None = Query(None, description="Region (gezeigte Region oder «uebrige»; ohne: egal)"),
    a: str | None = Query(None, description="Ausrichtung (wählbar ab der Mindestgruppe; ohne: egal)"),
    sp: str | None = Query(None, description="Speicher: ohne · bis-10 · ueber-10 (ohne Angabe: egal)"),
    wp: str | None = Query(None, description="Wärmepumpe: ja · nein (ohne Angabe: egal)"),
    ea: str | None = Query(None, description="E-Auto: ja · nein (ohne Angabe: egal)"),
    db: AsyncSession = Depends(get_db),
):
    """Seite «Anlage wie meine»: Gruppe zu den gewählten Merkmalen, ihre Erweiterung und ihre Zeilen in einer Antwort."""
    bestand = await lade_bestand(db)
    filt, opt = pruefen(bestand, z, r, g)
    return {"kopf": kopf(bestand, opt), **antwort_rechner(bestand, filt, opt, {"a": a, "sp": sp, "wp": wp, "ea": ea})}
