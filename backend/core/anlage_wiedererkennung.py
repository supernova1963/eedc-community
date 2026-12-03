"""Eine erneut gesendete Anlage wiedererkennen — Kennung, Alias, wortgleiche Monate.

**Anlass: eedc N-833 (3.12.2026).** Der Server bildet die Kennung einer Anlage
je Sendung aus kWp (eine Stelle), Installationsjahr und Region
(``api/submit.py::generate_anlage_hash``); das Add-on schickt bis 4.3.4 keine
mit. Ändert sich eine der drei Angaben — eine kWp-Korrektur, ein nachgetragenes
Installationsdatum (ohne Datum sendet das Add-on das laufende Jahr, am 1.1.2027
also ein neues), ein geänderter Maßstab in einem Release —, entstand ein zweiter
Eintrag, und der alte blieb stehen. Gemessen am 3.12.2026: 58 von 198 Einträgen
in 25 Gruppen mit wortgleichen Monaten.

**Auflösung beim Senden (``api/submit.py::anlage_aufloesen``), in dieser Reihenfolge:**

1. mitgeschickte Kennung → Eintrag über ``anlagen.anlage_hash`` oder Alias; ist
   sie unbekannt, wird die abgeleitete **nicht** benutzt (zwei Haushalte mit
   gleichem kWp, Jahr und gleicher Region bleiben getrennt), weiter mit 3, und
   die mitgeschickte wird Alias bzw. die Kennung des neuen Eintrags;
2. ohne mitgeschickte Kennung (Add-on bis 4.3.4): abgeleitete Kennung → ebenso;
3. kein Treffer → :func:`suche_nach_monaten`; trifft sie **genau einen** Eintrag,
   wird er weitergeführt und die gesendete bzw. abgeleitete Kennung als Alias
   eingetragen;
4. sonst ein neuer Eintrag.

**Die Regel «wortgleiche Monate»** (:func:`ist_dieselbe_anlage`): ein Monat ist
wortgleich, wenn Ertrag, Einspeisung und Netzbezug gleich sind (ein fehlender
Wert gleicht nur einem fehlenden). Dieselbe Anlage heißt: mindestens
``MIN_GLEICHE_MONATE`` wortgleiche Monate **und** mindestens ``MIN_ANTEIL_GLEICH``
der gemeinsamen Monate (gleiches Jahr und gleicher Monat in beiden) wortgleich.

Gemessen am 3.12.2026 an allen 17 404 Paaren mit gemeinsamen Monaten
(198 Einträge, 4 546 Monate): 17 356 Paare ohne einen einzigen wortgleichen
Monat, 1 Paar mit einem, 47 mit zwei und mehr. Der Anteil trennt sauber — alle
Paare liegen unter 0,26 oder bei 0,5 und darüber; dazwischen ist nichts:

* über der Schwelle: die niedrigsten echten Doppel bei 0,556–0,583 (ein Haushalt
  in SH, sechs Einträge; ältere Monate später berichtigt), sonst 0,68–1,0;
* darunter: 0,235/0,258 — Anlage 1 (NW) gegen 82/166 (BY). Beide tragen die
  Demo-Daten des Add-ons (Anlage 1 die Import-Datei
  ``docs/testdata/HA_eedc_DemoDaten.csv``, 28 von 31 Monaten; 82/166 die
  Demo-Anlage aus ``demo_data.py``, deren Ertrag ab 3/2024 das Balkonkraftwerk
  enthält) — acht Monate von 2023 sind gleich, der Rest nicht. Sie dürfen nicht
  zusammenfallen. Ebenso 0,254 (ein Haushalt NI, Ertrag in allen 71 Monaten
  gleich, Einspeisung/Netzbezug in 53 nicht), 0,156, 0,118, 0,073.

Die Schwelle liegt bei 0,5 und nicht in der Mitte der Lücke (≈ 0,41), weil ein
falsches Zusammenführen schwerer wiegt als ein verbliebenes Doppel: das Doppel
ist der Zustand von heute, ein Zusammenführen zweier Anlagen überschreibt einen
fremden Eintrag.

``MIN_GLEICHE_MONATE = 1``: ein einziger wortgleicher Monat genügt, wenn er die
Hälfte der gemeinsamen ist. Gemessen: genau ein Paar hat einen einzelnen
wortgleichen Monat (1 von 2, SN) — und es ist ein Doppel (Ertrag in beiden
Monaten gleich, Einspeisung/Netzbezug im September berichtigt). Ein zufällig
wortgleicher Monat zwischen fremden Anlagen kommt in den 17 404 Paaren nicht vor
(Ertrag allein ist in 31 Paaren gleich, die drei Werte nie). Mit 2 bliebe
der Jahreswechsel offen: eine Anlage ohne Installationsdatum, die bisher einen
Monat geteilt hat, sendet am 1.1.2027 eine neue Kennung und hätte mit dem
Eintrag nur diesen einen Monat gemeinsam (am 3.12.2026: 5 Einträge mit Jahr
2026 und einem Monat).

⚠ **Mehr als ein Treffer ⇒ kein Zusammenführen.** Solange die Doppel von vor dem
3.12.2026 nicht bereinigt sind (``tools/doppelte_bereinigen.py``), trifft eine
Gruppe mehrere Einträge; dann bleibt es bei einem neuen Eintrag wie bisher,
mit einer Protokollzeile.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import Iterable, Protocol

from sqlalchemy import Select, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from models import Anlage, AnlageAlias, Monatswert

logger = logging.getLogger(__name__)

#: Mindestzahl wortgleicher Monate (Begründung im Modul-Docstring).
MIN_GLEICHE_MONATE = 1
#: Mindestanteil wortgleicher an den gemeinsamen Monaten.
MIN_ANTEIL_GLEICH = 0.5


class _MonatLike(Protocol):
    jahr: int
    monat: int
    ertrag_kwh: float
    einspeisung_kwh: float | None
    netzbezug_kwh: float | None


def monats_schluessel(mw: _MonatLike) -> tuple[float, float | None, float | None]:
    """Die drei Werte, an denen ein Monat wortgleich ist."""
    return (mw.ertrag_kwh, mw.einspeisung_kwh, mw.netzbezug_kwh)


def ist_dieselbe_anlage(gemeinsam: int, gleich: int) -> bool:
    """Die Regel: genug wortgleiche Monate und genug Anteil an den gemeinsamen."""
    if gemeinsam <= 0:
        return False
    return gleich >= MIN_GLEICHE_MONATE and gleich / gemeinsam >= MIN_ANTEIL_GLEICH


async def finde_anlage(db: AsyncSession, kennung: str | None) -> Anlage | None:
    """Der Eintrag zu einer Kennung — über die eigene Kennung oder einen Alias."""
    if not kennung:
        return None
    anlage = (await db.execute(
        select(Anlage).where(Anlage.anlage_hash == kennung)
    )).scalar_one_or_none()
    if anlage is not None:
        return anlage
    return (await db.execute(
        select(Anlage)
        .join(AnlageAlias, AnlageAlias.anlage_id == Anlage.id)
        .where(AnlageAlias.alias_hash == kennung)
    )).scalar_one_or_none()


async def kennung_vergeben(db: AsyncSession, kennung: str) -> bool:
    """Steht die Kennung schon als Eintrag oder als Alias?"""
    return await finde_anlage(db, kennung) is not None


async def alias_eintragen(
    db: AsyncSession, anlage: Anlage, kennung: str | None, quelle: str
) -> bool:
    """Trägt ``kennung`` als Alias von ``anlage`` ein, wenn sie noch frei ist.

    Eine Kennung, die schon irgendwo steht (beim selben oder einem anderen
    Eintrag), wird nicht angefasst — sie löst bereits auf, und eine zweite
    Zuordnung wäre ein stiller Umzug. Rückgabe: eingetragen ja/nein.
    """
    if not kennung or kennung == anlage.anlage_hash:
        return False
    if await kennung_vergeben(db, kennung):
        return False
    db.add(AnlageAlias(alias_hash=kennung, anlage_id=anlage.id, quelle=quelle))
    return True


def abfrage_ertrag_treffer(gesendet: dict[tuple[int, int], tuple]) -> Select:
    """Abfrage (1): Zeilen mit gleichem Jahr, Monat und Ertrag wie gesendet."""
    return select(
        Monatswert.anlage_id, Monatswert.jahr, Monatswert.monat,
        Monatswert.ertrag_kwh, Monatswert.einspeisung_kwh, Monatswert.netzbezug_kwh,
    ).where(
        tuple_(Monatswert.jahr, Monatswert.monat, Monatswert.ertrag_kwh).in_(
            [(j, m, werte[0]) for (j, m), werte in gesendet.items()]
        )
    )


def abfrage_gemeinsame_monate(
    kandidaten: list[int], gesendet: dict[tuple[int, int], tuple]
) -> Select:
    """Abfrage (2): je Kandidat die Zahl der Monate, die auch gesendet wurden."""
    return (
        select(Monatswert.anlage_id, func.count())
        .where(Monatswert.anlage_id.in_(kandidaten))
        .where(tuple_(Monatswert.jahr, Monatswert.monat).in_(list(gesendet)))
        .group_by(Monatswert.anlage_id)
    )


async def suche_nach_monaten(
    db: AsyncSession, monate: Iterable[_MonatLike]
) -> Anlage | None:
    """Der eine vorhandene Eintrag, dessen Monate mit den gesendeten wortgleich sind.

    Zwei Abfragen über die gesendeten Monate: (1) :func:`abfrage_ertrag_treffer`
    — gleich sind dabei fast nur echte Doppel; Einspeisung und Netzbezug
    vergleicht Python (``None`` gleicht nur ``None``); (2) für die Kandidaten
    :func:`abfrage_gemeinsame_monate` über den Index ``ix_monatswerte_anlage_zeit``.
    Trifft die Regel keinen oder mehr als einen Eintrag, ist das Ergebnis
    ``None``; mehrere schreiben eine Protokollzeile.
    """
    gesendet = {(mw.jahr, mw.monat): monats_schluessel(mw) for mw in monate}
    if not gesendet:
        return None

    treffer = (await db.execute(abfrage_ertrag_treffer(gesendet))).all()
    gleich: Counter[int] = Counter(
        z.anlage_id for z in treffer
        if (z.ertrag_kwh, z.einspeisung_kwh, z.netzbezug_kwh) == gesendet[(z.jahr, z.monat)]
    )
    kandidaten = [aid for aid, n in gleich.items() if n >= MIN_GLEICHE_MONATE]
    if not kandidaten:
        return None

    zaehler: dict[int, int] = {
        aid: n for aid, n in
        (await db.execute(abfrage_gemeinsame_monate(kandidaten, gesendet))).all()
    }

    passend = sorted(
        aid for aid in kandidaten if ist_dieselbe_anlage(zaehler.get(aid, 0), gleich[aid])
    )
    if not passend:
        return None
    if len(passend) > 1:
        logger.warning(
            "submit: wortgleiche Monate in %d Einträgen (%s) — kein Zusammenführen, "
            "neuer Eintrag wie bisher",
            len(passend),
            ", ".join(f"#{aid} {gleich[aid]}/{zaehler.get(aid, 0)}" for aid in passend),
        )
        return None
    aid = passend[0]
    logger.info(
        "submit: Eintrag #%d über wortgleiche Monate weitergeführt (%d von %d gemeinsamen)",
        aid, gleich[aid], zaehler.get(aid, 0),
    )
    return await db.get(Anlage, aid)
