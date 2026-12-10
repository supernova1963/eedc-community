"""Nachmessung der Arbeitszahl an der Kopie (Schritt A4, Auftrag Punkt 5) — gerufen aus ``python -m tools.dz_nachmessung dz``.

Für **jede** Anlage mit Wärmepumpe und die Fenster «gesamte Zeit» (erster bis letzter Monat der Kopie), «12 Monate»
(wie die Seite: zwölf Monate bis zum Ende ohne vorläufigen Monat), jedes Jahr und jeden der letzten zwölf
abgeschlossenen Monate: die Zeilen-Form (``core/wp_jaz.traegt_arbeitszahl_zeile`` + ``jaz_aus_zeilen`` auf den
geladenen Zeilen) gleich der Abfrage-Form ``anlagen_jaz``. Dazu das Anlagen-Prädikat: ``anlage_zaehlt_zeile`` gleich
``anlagen_filter``. Gegenprobe: ein gestellter Fehler (eine Arbeitszahl verschoben) wird erkannt.

Liefert außerdem die Arbeitszahl je Anlage und Monat aus der Abfrage-Form (``monatswerte``) für die Nachmessung der
Route «Wärmepumpe» (``tools/dz_nachmessung_komponenten.py``) — ein zweiter Weg neben der Zeilen-Form der Route.
"""

from __future__ import annotations

#: Abweichung, ab der zwei Arbeitszahlen als verschieden gelten (Gleitkomma-Summen in anderer Reihenfolge).
TOLERANZ = 1e-9


def _gleich(a: float | None, b: float | None) -> bool:
    return (a is None) == (b is None) and (a is None or abs(a - b) <= TOLERANZ)


def _mi(m: tuple[int, int]) -> int:
    return m[0] * 12 + m[1] - 1


def _aus_mi(i: int) -> tuple[int, int]:
    return (i // 12, i % 12 + 1)


async def pruefen(engine, ende: tuple[int, int], jetzt_index: int) -> tuple[list[str], dict]:
    """Prüft Punkt 5 und gibt ``(fehler, monatswerte)`` zurück: ``monatswerte[(anlage_id, monat)]`` ist ``anlagen_jaz``
    für den einzelnen Monat (nur Monate mit Zeile, nur Anlagen mit Wärmepumpe, nur abgeschlossene Monate)."""
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession

    from core.wp_jaz import anlage_zaehlt_zeile, anlagen_filter, anlagen_jaz, jaz_aus_zeilen, traegt_arbeitszahl_zeile
    from models import Anlage, Monatswert

    fehler: list[str] = []
    async with AsyncSession(engine) as db:
        anlagen = {a.id: a for a in (await db.execute(select(Anlage))).scalars()}
        wp = sorted(aid for aid, a in anlagen.items() if a.hat_waermepumpe)
        zeilen: dict[int, list] = {}
        for z in (await db.execute(select(Monatswert).where(Monatswert.anlage_id.in_(wp)))).scalars():
            zeilen.setdefault(z.anlage_id, []).append(z)
        alle_monate = sorted({(z.jahr, z.monat) for zs in zeilen.values() for z in zs})
        fenster: dict[str, tuple[tuple[int, int], tuple[int, int]]] = {}
        if alle_monate:
            fenster["gesamte Zeit"] = (alle_monate[0], alle_monate[-1])
        fenster["12 Monate"] = (_aus_mi(_mi(ende) - 11), ende)
        for jahr in sorted({m[0] for m in alle_monate}):
            fenster[f"Jahr {jahr}"] = ((jahr, 1), (jahr, 12))
        for k in range(12, 0, -1):
            m = _aus_mi(jetzt_index - k)
            fenster[f"Monat {m[0]:04d}-{m[1]:02d}"] = (m, m)

        vergleiche = mit_wert = abweichungen = 0
        groesste = 0.0
        beispiel = None   # ein Paar mit Wert für die Gegenprobe
        je_fenster: dict[str, int] = {}
        for name, (von, bis) in fenster.items():
            je_fenster[name] = 0
            for aid in wp:
                tragend = [z for z in zeilen.get(aid, []) if von <= (z.jahr, z.monat) <= bis
                           and traegt_arbeitszahl_zeile(z, anlagen[aid])]
                zeilenform = jaz_aus_zeilen(tragend)
                abfrage = await anlagen_jaz(db, aid, von_jahr=von[0], von_monat=von[1], bis_jahr=bis[0], bis_monat=bis[1])
                vergleiche += 1
                if not _gleich(zeilenform, abfrage):
                    abweichungen += 1
                    fehler.append(f"Arbeitszahl {name}, Anlage <{aid}>: Zeilen-Form weicht von anlagen_jaz ab")
                elif abfrage is not None:
                    mit_wert += 1
                    je_fenster[name] += 1
                    groesste = max(groesste, abs(zeilenform - abfrage))
                    beispiel = beispiel or (zeilenform, abfrage)
        sql_filter = set((await db.execute(anlagen_filter())).scalars())
        zeilen_filter = {aid for aid, a in anlagen.items() if anlage_zaehlt_zeile(a)}
        if sql_filter != zeilen_filter:
            fehler.append(f"anlage_zaehlt_zeile gegen anlagen_filter: {len(sql_filter ^ zeilen_filter)} Anlagen verschieden")

        monatswerte: dict = {}
        for aid in wp:
            for z in zeilen.get(aid, []):
                if _mi((z.jahr, z.monat)) < jetzt_index:
                    monatswerte[(aid, (z.jahr, z.monat))] = await anlagen_jaz(
                        db, aid, von_jahr=z.jahr, von_monat=z.monat, bis_jahr=z.jahr, bis_monat=z.monat)

    # Gegenprobe: eine echte Zeilen-Form, um 0,01 verschoben, und ein fehlender Wert fallen auf (dieselbe Regel wie oben).
    erkannt = beispiel is not None and not _gleich(beispiel[0] + 0.01, beispiel[1]) and not _gleich(None, beispiel[1])
    if not erkannt:
        fehler.append("Gegenprobe Arbeitszahl: der gestellte Fehler wird nicht erkannt")
    print(f"dz arbeitszahl (Punkt 5): {len(wp)} Anlagen mit Wärmepumpe × {len(fenster)} Fenster = {vergleiche} Vergleiche, "
          f"{mit_wert} mit Wert, {abweichungen} Abweichungen (größte gleiche Abweichung {groesste:.1e}); "
          f"gesamte Zeit {je_fenster.get('gesamte Zeit', 0)} Anlagen mit Wert, 12 Monate {je_fenster.get('12 Monate', 0)}; "
          f"anlagen_filter {len(sql_filter)} = Zeilen-Form {len(zeilen_filter)}; "
          f"{len(monatswerte)} Monats-Arbeitszahlen für die Route; Gegenprobe {'ja' if erkannt else 'NEIN'}")
    return fehler, monatswerte
