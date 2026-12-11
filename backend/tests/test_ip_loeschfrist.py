"""Löschfrist der IP-Einträge (``core/ip_loeschfrist.py``) — «Community-Site: Neu», Schritt A8.

Regel: ein Eintrag der Tabelle ``rate_limits`` wird spätestens eine Stunde nach seinem Zeitstempel gelöscht, ohne dass
eine weitere Lösch-Anfrage eintreffen muss; die Begrenzung (höchstens ``rate_limit_per_hour`` je Adresse und Stunde)
bleibt, wie sie war. Drei Lagen, je mit Gegenprobe im selben Test, auf der In-Memory-Datenbank der ``conftest.py``
(keine eigene Testwelt). Die Aufgabe nutzt die Sitzung des Tests; eine Sperre hält Test und Aufgabe auseinander, solange
die Aufgabe läuft (eine Sitzung verträgt keine zwei gleichzeitigen Zugriffe). Die Adressen stammen aus den
Dokumentations-Netzen (RFC 5737).
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from api.submit import check_rate_limit
from core import ip_loeschfrist as lf
from core import settings
from models import RateLimit

ADRESSE_A = "192.0.2.10"
ADRESSE_B = "198.51.100.20"
ADRESSE_C = "203.0.113.30"


def _sitzungen(db, sperre: asyncio.Lock | None = None):
    @asynccontextmanager
    async def sitzungen():
        if sperre is None:
            yield db
        else:
            async with sperre:
                yield db

    return sitzungen


async def _eintrag(db, ip: str, alter: timedelta) -> RateLimit:
    eintrag = RateLimit(ip_address=ip, timestamp=lf.jetzt() - alter)
    db.add(eintrag)
    await db.commit()
    return eintrag


async def _anzahl(db, ip: str | None = None) -> int:
    abfrage = select(func.count(RateLimit.id))
    if ip is not None:
        abfrage = abfrage.where(RateLimit.ip_address == ip)
    return (await db.execute(abfrage)).scalar()


@pytest.mark.asyncio
async def test_lage1_eintrag_geht_ohne_weitere_loesch_anfrage(db, monkeypatch):
    """Ein Eintrag wird zu seinem Ablauf gelöscht, obwohl keine Lösch-Anfrage mehr kommt. Gegenprobe vorweg: ohne den
    Lauf bleibt ein abgelaufener Eintrag stehen (das Verhalten bis A8). Gemessen wird der Abstand Ablauf → Löschung."""
    alt = await _eintrag(db, ADRESSE_A, lf.FRIST - timedelta(seconds=0.2))
    await asyncio.sleep(0.4)
    assert lf.jetzt() > alt.timestamp + lf.FRIST
    assert await _anzahl(db, ADRESSE_A) == 1, "Gegenprobe: ohne Lauf bleibt der abgelaufene Eintrag"
    await db.delete(alt)
    await db.commit()

    geloescht_um = []
    original = lf.abgelaufene_loeschen

    async def loeschen_und_merken(sitzung, zeit=None):
        anzahl = await original(sitzung, zeit)
        if anzahl:
            geloescht_um.append(lf.jetzt())
        return anzahl

    monkeypatch.setattr(lf, "abgelaufene_loeschen", loeschen_und_merken)
    sperre = asyncio.Lock()
    async with lf.hintergrund(_sitzungen(db, sperre), abstand_s=0.1) as aufgabe:
        # Neuer Eintrag nach dem Start; seine Stunde ist in 0,3 s um. Keine weitere Anfrage.
        async with sperre:
            neu = await _eintrag(db, ADRESSE_A, lf.FRIST - timedelta(seconds=0.3))
            ablauf = neu.timestamp + lf.FRIST
            assert await _anzahl(db, ADRESSE_A) == 1
        for _ in range(100):
            await asyncio.sleep(0.02)
            if geloescht_um:
                break
        assert not aufgabe.done()
    assert await _anzahl(db, ADRESSE_A) == 0
    assert len(geloescht_um) == 1
    abstand = (geloescht_um[0] - ablauf).total_seconds()
    print(f"Abstand Ablauf → Löschung: {abstand * 1000:.1f} ms")
    assert 0 <= abstand < 0.5, abstand   # nie vor dem Ablauf; danach nur die Weck- und Laufzeit


@pytest.mark.asyncio
async def test_lage2_neustart_loescht_zu_alten_eintrag_sofort(db, monkeypatch):
    """Nach einem Neustart ist ein zu alter Eintrag gelöscht, bevor der Server die erste Anfrage annimmt — der Lauf beim
    Start, ohne Lösch-Anfrage, über den ``lifespan`` von ``main.py``. Gegenprobe: vor dem Start steht er."""
    import core.database
    import main

    await _eintrag(db, ADRESSE_B, timedelta(hours=1, minutes=1))
    await _eintrag(db, ADRESSE_B, timedelta(hours=26))
    juenger = await _eintrag(db, ADRESSE_B, timedelta(minutes=59))
    assert await _anzahl(db, ADRESSE_B) == 3, "Gegenprobe: vor dem Start stehen alle drei"

    monkeypatch.setattr(core.database, "async_session", _sitzungen(db))
    async with main.lifespan(main.app):
        assert await _anzahl(db, ADRESSE_B) == 1    # sofort, ohne zu warten
        rest = (await db.execute(select(RateLimit))).scalars().all()
        assert [r.id for r in rest] == [juenger.id]


@pytest.mark.asyncio
async def test_lage3_juengerer_eintrag_bleibt_und_zaehlt(db):
    """Ein Eintrag, der jünger als eine Stunde ist, bleibt über Start und Lauf, und die Begrenzung zählt ihn weiter:
    30 Einträge in der letzten Stunde sperren die Adresse. Gegenproben: 29 sperren nicht (nicht strenger); 30, deren
    Stunde um ist, sperren nicht und sind gelöscht (nicht lockerer, nicht länger gespeichert)."""
    grenze = settings.rate_limit_per_hour
    assert grenze == 30
    for _ in range(grenze):
        await _eintrag(db, ADRESSE_A, timedelta(minutes=59, seconds=50))
    for _ in range(grenze - 1):
        await _eintrag(db, ADRESSE_B, timedelta(minutes=30))
    for _ in range(grenze):
        await _eintrag(db, ADRESSE_C, timedelta(hours=1, seconds=1))

    sperre = asyncio.Lock()
    async with lf.hintergrund(_sitzungen(db, sperre), abstand_s=0.05):
        await asyncio.sleep(0.2)      # mehrere Läufe der Aufgabe
        async with sperre:
            assert await _anzahl(db, ADRESSE_A) == grenze
            assert await _anzahl(db, ADRESSE_B) == grenze - 1
            assert await _anzahl(db, ADRESSE_C) == 0
            assert await check_rate_limit(db, ADRESSE_A) is False    # 30 in der letzten Stunde: gesperrt
            assert await check_rate_limit(db, ADRESSE_B) is True     # 29: frei
            assert await check_rate_limit(db, ADRESSE_C) is True     # Stunde um: frei
            assert await _anzahl(db, ADRESSE_A) == grenze            # das Zählen löscht keinen jüngeren Eintrag
            await db.commit()

    # Ein Start mit der Vorgabe: die Aufgabe läuft; der nächste Lauf ist auf den Ablauf des ältesten Eintrags geplant.
    async with lf.hintergrund(_sitzungen(db)) as aufgabe:
        assert not aufgabe.done()
    rest = await lf.lauf(_sitzungen(db))
    assert 0 < rest <= 10.5, rest         # die ältesten von ADRESSE_A laufen in rund zehn Sekunden ab
