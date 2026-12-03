"""eedc N-833: eine erneut gesendete Anlage wird an ihren wortgleichen Monaten wiedererkannt.

Bis zum 3.12.2026 bildete der Server die Kennung je Sendung aus kWp,
Installationsjahr und Region; änderte sich eines davon, entstand ein zweiter
Eintrag, und der alte blieb stehen (58 von 198 Einträgen in 25 Gruppen). Jetzt:
mitgeschickte Kennung → abgeleitete Kennung (je Eintrag oder Alias) → genau ein
Eintrag mit wortgleichen Monaten → neuer Eintrag. Jede Kennung eines Eintrags
löst für Senden, eigenen Vergleich, Rangliste und Löschen auf.

Die Proben rufen die Endpunkte direkt, mit der In-Memory-DB der ``conftest.py``.
Gegenproben stehen im selben Test auf derselben Datenlage (CLAUDE.md
«Testkosten»).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, inspect, select

from api.benchmark import get_anlage_benchmark
from api.statistics import get_ranking
from api.submit import delete_anlage, generate_anlage_hash, submit_anlage
from core.anlage_wiedererkennung import MIN_ANTEIL_GLEICH, MIN_GLEICHE_MONATE
from models import Anlage, AnlageAlias, Monatswert
from schemas import AnlageSubmitInput
from tools import doppelte_bereinigen as werkzeug

ANFRAGE = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))
STAMM = {"region": "NW", "kwp": 10.0, "ausrichtung": "süd", "neigung_grad": 30,
         "installation_jahr": 2024}

# 2024-01 … 2025-12: vergangene Monate, plausibel für 10 kWp (≤ 180 kWh/kWp)
MONATE = [(2024 + i // 12, i % 12 + 1) for i in range(24)]


def _monat(j: int, m: int, ertrag: float, einsp: float = 300.0, netz: float = 100.0) -> dict:
    return {"jahr": j, "monat": m, "ertrag_kwh": ertrag, "einspeisung_kwh": einsp,
            "netzbezug_kwh": netz, "autarkie_prozent": 70.0}


def _reihe(basis: float, monate=MONATE) -> list[dict]:
    """Eine Monatsreihe mit unverwechselbaren Werten je Basis."""
    return [_monat(j, m, basis + j % 100 + m / 10, 200.0 + m, 50.0 + m) for j, m in monate]


def _payload(monate: list[dict], **stamm) -> AnlageSubmitInput:
    return AnlageSubmitInput(**{**STAMM, **stamm}, monatswerte=monate,
                             monate_vollstaendig=True)


async def _anzahl(db, modell) -> int:
    return (await db.execute(select(func.count(modell.id)))).scalar_one()


async def _monate_von(db, anlage_id: int) -> int:
    return (await db.execute(
        select(func.count(Monatswert.id)).where(Monatswert.anlage_id == anlage_id)
    )).scalar_one()


async def _vergleich(db, kennung: str) -> dict:
    return await get_anlage_benchmark(kennung, zeitraum="letzte_12_monate",
                                      jahr=None, monat=None, db=db)


def test_die_schwelle_steht_wie_gemessen():
    # Begründung und Paar-Verteilung im Docstring von core/anlage_wiedererkennung.py
    assert (MIN_GLEICHE_MONATE, MIN_ANTEIL_GLEICH) == (1, 0.5)


@pytest.mark.asyncio
async def test_geaenderte_stammdaten_fuehren_den_eintrag_weiter(db):
    reihe = _reihe(800.0)
    erst = await submit_anlage(_payload(reihe[:20]), ANFRAGE, db)
    alt = erst.anlage_hash

    # kWp korrigiert, Installationsjahr nachgetragen, ein Monat berichtigt, vier neu
    reihe[3] = {**reihe[3], "ertrag_kwh": reihe[3]["ertrag_kwh"] + 5}
    zweit_daten = _payload(reihe, kwp=10.4, installation_jahr=2023)
    neu = generate_anlage_hash(zweit_daten)
    assert neu != alt
    zweit = await submit_anlage(zweit_daten, ANFRAGE, db)

    assert await _anzahl(db, Anlage) == 1, "kein zweiter Eintrag"
    assert zweit.anlage_hash == alt, "Antwort trägt die Kennung des Eintrags"
    anlage = (await db.execute(select(Anlage))).scalar_one()
    assert (anlage.kwp, anlage.installation_jahr) == (10.4, 2023)
    assert await _monate_von(db, anlage.id) == 24
    berichtigt = (await db.execute(select(Monatswert.ertrag_kwh).where(
        Monatswert.anlage_id == anlage.id, Monatswert.jahr == 2024, Monatswert.monat == 4,
    ))).scalar_one()
    assert berichtigt == reihe[3]["ertrag_kwh"]
    alias = (await db.execute(select(AnlageAlias))).scalar_one()
    assert (alias.alias_hash, alias.anlage_id, alias.quelle) == (neu, anlage.id, "monate")

    # Beide Kennungen lesen denselben Vergleich und dieselbe Rangliste
    for kennung in (alt, neu):
        assert (await _vergleich(db, kennung))["anlage"].anlage_hash == alt
        rang = await get_ranking("autarkie", limit=10, anlage_hash=kennung, db=db)
        assert rang.eigener_rang == 1

    # Dritte Sendung mit den neuen Stammdaten: löst über den Alias auf, kein weiterer Alias
    await submit_anlage(_payload(reihe, kwp=10.4, installation_jahr=2023), ANFRAGE, db)
    assert (await _anzahl(db, Anlage), await _anzahl(db, AnlageAlias)) == (1, 1)

    # Gegenprobe: andere Anlage, zwei von zwölf gemeinsamen Monaten zufällig gleich
    fremd = _reihe(500.0, MONATE[12:])
    fremd[0] = reihe[12]
    fremd[1] = reihe[13]
    fremd_antwort = await submit_anlage(_payload(fremd, kwp=7.0, region="BY"), ANFRAGE, db)
    assert await _anzahl(db, Anlage) == 2, "2 von 12 wortgleich (< 50 %) fällt nicht zusammen"

    # Löschen über die NEUE Kennung nimmt Eintrag, Monate und Alias mit
    geloescht = await delete_anlage(neu, ANFRAGE, db)
    assert geloescht.anzahl_geloeschte_monate == 24
    assert (await _anzahl(db, Anlage), await _anzahl(db, AnlageAlias)) == (1, 0)
    for kennung in (alt, neu):
        with pytest.raises(HTTPException) as fehler:
            await _vergleich(db, kennung)
        assert fehler.value.status_code == 404
    assert (await _vergleich(db, fremd_antwort.anlage_hash))["anlage"].region == "BY"


@pytest.mark.asyncio
async def test_mitgeschickte_kennung_hat_vorrang(db):
    a = await submit_anlage(_payload(_reihe(800.0)), ANFRAGE, db)
    b = await submit_anlage(_payload(_reihe(600.0), kwp=12.0), ANFRAGE, db)
    assert await _anzahl(db, Anlage) == 2

    # Stammdaten von B, Kennung von A ⇒ geht an A (Stammdaten werden übernommen)
    await submit_anlage(_payload(_reihe(800.0), kwp=12.0, anlage_hash=a.anlage_hash), ANFRAGE, db)
    kwp = dict((await db.execute(select(Anlage.anlage_hash, Anlage.kwp))).all())
    assert kwp[a.anlage_hash] == 12.0 and kwp[b.anlage_hash] == 12.0
    assert await _monate_von(db, (await (db.execute(
        select(Anlage.id).where(Anlage.anlage_hash == b.anlage_hash)))).scalar_one()) == 24
    assert await _anzahl(db, AnlageAlias) == 0

    # Unbekannte mitgeschickte Kennung, abgeleitete trifft B ⇒ B, mitgeschickte wird Alias
    antwort = await submit_anlage(
        _payload(_reihe(600.0), kwp=12.0, anlage_hash="f" * 64), ANFRAGE, db)
    assert antwort.anlage_hash == b.anlage_hash
    alias = (await db.execute(select(AnlageAlias))).scalar_one()
    assert (alias.alias_hash, alias.quelle) == ("f" * 64, "gesendet")
    assert (await _vergleich(db, "f" * 64))["anlage"].anlage_hash == b.anlage_hash


@pytest.mark.asyncio
async def test_jahreswechsel_ohne_installationsdatum_mit_einem_monat(db):
    """Ohne Installationsdatum sendet das Add-on das laufende Jahr; am 1.1. ändert
    sich die Kennung. Ein Eintrag mit nur einem Monat wird trotzdem weitergeführt."""
    nov, dez = _monat(2025, 11, 240.5, 80.1, 310.2), _monat(2025, 12, 150.3, 20.4, 390.9)
    erst = await submit_anlage(_payload([nov], installation_jahr=2025), ANFRAGE, db)
    zweit = await submit_anlage(_payload([nov, dez], installation_jahr=2026), ANFRAGE, db)
    assert zweit.anlage_hash == erst.anlage_hash
    assert (await _anzahl(db, Anlage), await _anzahl(db, Monatswert)) == (1, 2)
    # Gegenprobe: beide gemeinsamen Monate berichtigt ⇒ 0 von 2 ⇒ neuer Eintrag
    dez_b = _monat(2025, 12, 150.3, 20.4, 391.0)
    nov_b = {**nov, "netzbezug_kwh": 311.0}
    await submit_anlage(_payload([nov_b, dez_b], kwp=10.6, installation_jahr=2026), ANFRAGE, db)
    assert await _anzahl(db, Anlage) == 2


async def _eintrag(db, kennung: str, monate: list[dict], kwp: float = 20.0,
                   region: str = "BY") -> int:
    """Ein Eintrag wie aus der Zeit vor N-833 — direkt angelegt, eigene Kennung; gibt die Nummer."""
    anlage = Anlage(anlage_hash=kennung, region=region, kwp=kwp, ausrichtung="süd",
                    neigung_grad=30, installation_jahr=2023)
    db.add(anlage)
    await db.flush()
    for mw in monate:
        db.add(Monatswert(anlage_id=anlage.id, **mw))
    await db.commit()
    return anlage.id


@pytest.mark.asyncio
async def test_demo_fall_zwei_kandidaten_und_bereinigung(db, monkeypatch):
    # Nachgestellt Anlage 1 ↔ 82/166: acht Monate gleich (Demo-Daten), der Rest nicht
    demo = _reihe(900.0)
    eigen = demo[:8] + [
        _monat(x["jahr"], x["monat"], x["ertrag_kwh"] * 1.04, x["einspeisung_kwh"], x["netzbezug_kwh"])
        for x in demo[8:]
    ]
    demo_id = await _eintrag(db, "d" * 64, demo)
    anlage_1 = await submit_anlage(_payload(eigen, kwp=12.3), ANFRAGE, db)
    assert await _anzahl(db, Anlage) == 2, "8 von 24 wortgleich fällt nicht zusammen"

    # Zwei Doppel aus der Zeit vor N-833 ⇒ die Suche trifft zwei ⇒ neuer Eintrag wie bisher
    doppel = _reihe(700.0)
    p_id = await _eintrag(db, "p" * 64, doppel, kwp=9.0, region="SH")
    q_id = await _eintrag(db, "q" * 64, doppel[:20], kwp=9.2, region="SH")
    r_antwort = await submit_anlage(_payload(doppel, kwp=9.5, region="SH"), ANFRAGE, db)
    assert await _anzahl(db, Anlage) == 5
    assert await _anzahl(db, AnlageAlias) == 0

    # Bereinigung — Trockenlauf schreibt nichts
    trocken = await werkzeug.lauf(db, schreiben=False)
    sicher = [g for g in trocken["gruppen"] if g.sicher]
    neuer = (await db.execute(select(Anlage.id).where(
        Anlage.anlage_hash == r_antwort.anlage_hash))).scalar_one()
    assert [g.ids for g in sicher] == [sorted([p_id, q_id, neuer])]
    assert sicher[0].ueberlebender == neuer, "jüngster Monat, dann aktualisiert_am"
    eigen_id = (await db.execute(select(Anlage.id).where(
        Anlage.anlage_hash == anlage_1.anlage_hash))).scalar_one()
    assert [(x.a, x.b, x.gleich, x.gemeinsam) for x in trocken["lose"]] == [
        (demo_id, eigen_id, 8, 24)], "Demo-Fall nur gelistet, nicht gefaltet"
    assert "d" * 64 not in trocken["bericht"] and "p" * 64 not in trocken["bericht"]
    assert trocken["nachher"] is None
    assert (await _anzahl(db, Anlage), await _anzahl(db, AnlageAlias)) == (5, 0)

    # Schreibend, aber ein Fehler mitten im Lauf ⇒ alles zurück (eine Transaktion)
    echt = werkzeug.zusammenfuehren

    async def bricht_ab(db_, gruppe):
        await echt(db_, gruppe)
        raise RuntimeError("Abbruch nach dem Falten")

    monkeypatch.setattr(werkzeug, "zusammenfuehren", bricht_ab)
    with pytest.raises(RuntimeError):
        await werkzeug.lauf(db, schreiben=True)
    assert (await _anzahl(db, Anlage), await _anzahl(db, AnlageAlias)) == (5, 0)
    monkeypatch.setattr(werkzeug, "zusammenfuehren", echt)

    # Schreibend: zwei Einträge weg, ihre Kennungen werden Aliasse des Überlebenden
    lauf = await werkzeug.lauf(db, schreiben=True)
    assert lauf["vorher"]["anlagen"] == 5 and lauf["nachher"]["anlagen"] == 3
    assert lauf["nachher"]["monatswerte"] == lauf["vorher"]["monatswerte"] - 24 - 20
    assert lauf["nachher"]["aliase"] == 2
    for kennung in ("p" * 64, "q" * 64, r_antwort.anlage_hash):
        assert (await _vergleich(db, kennung))["anlage"].anlage_hash == r_antwort.anlage_hash
    assert (await _vergleich(db, anlage_1.anlage_hash))["anlage"].kwp == 12.3
    assert (await _vergleich(db, "d" * 64))["anlage"].kwp == 20.0

    # Nach der Bereinigung: erneutes Senden mit wieder anderen Stammdaten ⇒ ein Treffer ⇒ weitergeführt
    await submit_anlage(_payload(doppel, kwp=9.9, region="SH"), ANFRAGE, db)
    assert (await _anzahl(db, Anlage), await _anzahl(db, AnlageAlias)) == (3, 3)
    # Zweiter Lauf findet nichts mehr
    assert [g for g in (await werkzeug.lauf(db))["gruppen"] if g.sicher] == []


@pytest.mark.asyncio
async def test_alias_tabelle_entsteht_auf_einer_bestehenden_datenbank():
    """Der Server legt die Tabelle beim Start an (``init_db``: ``create_all`` +
    ``run_migrations``) — auf einer Datenbank, die sie noch nicht hat."""
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import StaticPool

    from core.database import Base, run_migrations

    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool,
                                 connect_args={"check_same_thread": False})
    alt = [t for n, t in Base.metadata.tables.items() if n != "anlage_aliase"]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=alt)
        assert "anlage_aliase" not in await conn.run_sync(
            lambda c: inspect(c).get_table_names())
    async with engine.begin() as conn:  # wie init_db
        await conn.run_sync(Base.metadata.create_all)
        await run_migrations(conn)
        tabellen = await conn.run_sync(lambda c: inspect(c).get_table_names())
        indizes = await conn.run_sync(
            lambda c: {i["name"] for i in inspect(c).get_indexes("anlage_aliase")})
    await engine.dispose()
    assert "anlage_aliase" in tabellen
    assert {"ix_anlage_aliase_alias_hash", "ix_anlage_aliase_anlage_id"} <= indizes
