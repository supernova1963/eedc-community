"""Löschfrist der IP-Einträge (Tabelle ``rate_limits``) — «Community-Site: Neu», Schritt A8.

**Regel** (Datenschutz-Erklärung, Abschnitte 3.4 und 6): ein Eintrag wird **spätestens eine Stunde nach seinem
Zeitstempel gelöscht, ohne dass eine weitere Anfrage eintreffen muss.** Bis A8 löschte nur
``api.submit.check_rate_limit`` alte Einträge, gerufen allein aus der Lösch-Route — kam keine weitere Lösch-Anfrage,
blieb ein Eintrag beliebig lange stehen.

**Weg** (:func:`hintergrund`, ein Aufruf im ``lifespan`` von ``main.py``):

- **Beim Start**, bevor der Server Anfragen annimmt, ein Lauf: löscht jeden Eintrag, dessen Stunde um ist.
- **Danach eine Aufgabe**: nach jedem Lauf schläft sie bis zum Ablauf des ältesten übrigen Eintrags (Zeitstempel +
  :data:`FRIST`), höchstens :data:`PRUEF_ABSTAND_S` — so sieht sie einen neuen Eintrag, lange bevor seine Stunde um ist,
  und trifft dessen Ablauf auf den Zeitpunkt genau. Ein Fehler beendet die Aufgabe nie; sie versucht es nach
  :data:`FEHLER_ABSTAND_S` erneut.

**Die Begrenzung** (``check_rate_limit``: höchstens ``rate_limit_per_hour`` Lösch-Anfragen je Adresse und Stunde) zählt
unverändert die Einträge der letzten Stunde. Ein Eintrag, der jünger als eine Stunde ist, bleibt und zählt; gelöscht
wird er erst, wenn er auch nicht mehr zählen würde — das Fenster der Begrenzung ist dasselbe wie vorher.

**Grenzen:**

- Steht der Server (die Datenbank läuft weiter), läuft nichts; ein Eintrag, dessen Stunde in dieser Zeit um ist, wird
  beim nächsten Start gelöscht, vor der ersten Anfrage.
- Im Betrieb liegt die Löschung um die Zeit nach dem Ablauf, die die Ereignisschleife braucht, um die Aufgabe zu wecken,
  und die Laufzeit des Löschens (Millisekunden); hält eine Anfrage die Schleife länger auf, entsprechend länger.
  Früher zu löschen hieße, einen Eintrag zu entfernen, der noch zählt — die Begrenzung würde lockerer.
- Schlägt ein Lauf fehl (Datenbank nicht erreichbar), folgt der nächste nach :data:`FEHLER_ABSTAND_S`.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import RateLimit

_LOG = logging.getLogger(__name__)

#: So lange steht ein Eintrag und so lange zählt er für die Begrenzung.
FRIST = timedelta(hours=1)
#: Längster Schlaf der Aufgabe, wenn kein Ablauf näher liegt (muss deutlich unter :data:`FRIST` liegen).
PRUEF_ABSTAND_S = 300.0
#: Abstand nach einem fehlgeschlagenen Lauf.
FEHLER_ABSTAND_S = 60.0
#: Schutz gegen ein Kreisen, wenn ein fälliger Eintrag einen Lauf überlebt hat (sollte nie eintreten).
KEIN_FORTSCHRITT_S = 0.05


def jetzt() -> datetime:
    """Die Uhr der Einträge: UTC ohne Zeitzone, wie ``models.RateLimit.timestamp`` (``datetime.utcnow``)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def abgelaufene_loeschen(db: AsyncSession, zeit: datetime | None = None) -> int:
    """Löscht jeden Eintrag, dessen Stunde um ist (Zeitstempel + :data:`FRIST` ≤ ``zeit``); ohne Commit."""
    grenze = (zeit or jetzt()) - FRIST
    ergebnis = await db.execute(delete(RateLimit).where(RateLimit.timestamp <= grenze))
    return ergebnis.rowcount or 0


async def naechster_ablauf(db: AsyncSession) -> datetime | None:
    """Ablauf des ältesten Eintrags (Zeitstempel + :data:`FRIST`) oder ``None`` bei leerer Tabelle."""
    aeltester = (await db.execute(select(func.min(RateLimit.timestamp)))).scalar()
    return None if aeltester is None else aeltester + FRIST


async def lauf(sitzungen, abstand_s: float = PRUEF_ABSTAND_S) -> float:
    """Ein Lauf: löschen, committen; gibt die Sekunden bis zum nächsten Lauf aus."""
    async with sitzungen() as db:
        geloescht = await abgelaufene_loeschen(db)
        await db.commit()
        ablauf = await naechster_ablauf(db)
    if ablauf is None:
        return abstand_s
    rest = (ablauf - jetzt()).total_seconds()
    if rest <= 0 and geloescht == 0:
        return KEIN_FORTSCHRITT_S
    return min(abstand_s, max(rest, 0.0))


async def _aufgabe(sitzungen, warten_s: float, abstand_s: float) -> None:
    while True:
        await asyncio.sleep(warten_s)
        try:
            warten_s = await lauf(sitzungen, abstand_s)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — ein Fehler beendet die Aufgabe nie
            _LOG.exception("Löschfrist der IP-Einträge: Lauf fehlgeschlagen")
            warten_s = FEHLER_ABSTAND_S


@asynccontextmanager
async def hintergrund(sitzungen=None, abstand_s: float = PRUEF_ABSTAND_S):
    """Lauf beim Start, dann die Aufgabe für die Dauer des ``lifespan`` (ein Aufruf in ``main.py``); die Aufgabe wird
    ausgegeben. ``sitzungen`` und ``abstand_s`` nur für Tests."""
    if sitzungen is None:
        from core.database import async_session as sitzungen
    try:
        warten_s = await lauf(sitzungen, abstand_s)
    except Exception:  # noqa: BLE001 — der Start scheitert daran nicht; die Aufgabe versucht es erneut
        _LOG.exception("Löschfrist der IP-Einträge: Lauf beim Start fehlgeschlagen")
        warten_s = FEHLER_ABSTAND_S
    aufgabe = asyncio.create_task(_aufgabe(sitzungen, warten_s, abstand_s), name="ip-loeschfrist")
    try:
        yield aufgabe
    finally:
        aufgabe.cancel()
        with suppress(asyncio.CancelledError):
            await aufgabe
