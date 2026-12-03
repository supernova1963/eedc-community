"""eedc N-833: eine erneut gesendete Anlage wird an ihren wortgleichen Monaten wiedererkannt.

Bis zum 3.12.2026 bildete der Server die Kennung je Sendung aus kWp,
Installationsjahr und Region; änderte sich eines davon, entstand ein zweiter
Eintrag, und der alte blieb stehen (58 von 198 Einträgen in 25 Gruppen). Jetzt:
mitgeschickte Kennung → abgeleitete Kennung (je Eintrag oder Alias) → genau ein
Eintrag mit wortgleichen Monaten → neuer Eintrag. Jede Kennung eines Eintrags
löst für Senden, eigenen Vergleich, Rangliste und Löschen auf.

**Teil 2 (3.12.2026):** eine mitgeschickte Kennung ist maßgeblich — ist sie
unbekannt, wird die abgeleitete nicht benutzt (zwei Haushalte mit gleichem kWp,
Jahr und gleicher Region bleiben getrennt); dazu Version und Herkunft der
Sendung (gespeichert, ein fehlender Wert überschreibt nicht) und ein
freiwilliges Installationsjahr.

**Abgänge (3.12.2026):** Löschen hinterlässt eine Zeile in ``anlagen_abgaenge``
(erstes Senden, Löschen, Herkunft, Version, Grund) ohne Kennung; das
Bereinigungs-Werkzeug schreibt dort nichts.

Die Proben rufen die Endpunkte direkt, mit der In-Memory-DB der ``conftest.py``.
Gegenproben stehen im selben Test auf derselben Datenlage (CLAUDE.md
«Testkosten»).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, inspect, select, text

from api.benchmark import get_anlage_benchmark
from api.statistics import get_ranking
from api.submit import delete_anlage, generate_anlage_hash, submit_anlage
from core.anlage_wiedererkennung import MIN_ANTEIL_GLEICH, MIN_GLEICHE_MONATE
from models import Anlage, AnlageAbgang, AnlageAlias, Monatswert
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


#: Die Spalten von ``anlagen_abgaenge`` — nichts, woran die Anlage wiedererkennbar wäre.
ABGANG_SPALTEN = {"id", "erstmals_geteilt_am", "geloescht_am", "herkunft", "eedc_version",
                  "grund"}


async def _abgaenge(db, kennungen=()) -> list[tuple]:
    """Alle Abgänge als (erstmals_geteilt_am, herkunft, eedc_version, grund); prüft
    nebenbei, dass keine Kennung darin steht."""
    zeilen = (await db.execute(select(AnlageAbgang).order_by(AnlageAbgang.id))).scalars().all()
    for z in zeilen:
        werte = {str(getattr(z, s)) for s in ABGANG_SPALTEN}
        assert not werte & set(kennungen), "keine Kennung im Abgang"
        assert z.geloescht_am >= z.erstmals_geteilt_am
    return [(z.erstmals_geteilt_am, z.herkunft, z.eedc_version, z.grund) for z in zeilen]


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

    # Löschen über die NEUE Kennung (Alias) nimmt Eintrag, Monate und Alias mit
    # und hinterlässt genau einen Abgang ohne Kennung (alter Client: ohne Herkunft/Version)
    erstellt = anlage.erstellt_am
    assert await _abgaenge(db) == []
    geloescht = await delete_anlage(neu, ANFRAGE, db)
    assert geloescht.anzahl_geloeschte_monate == 24
    assert (await _anzahl(db, Anlage), await _anzahl(db, AnlageAlias)) == (1, 0)
    assert await _monate_von(db, anlage.id) == 0
    assert await _abgaenge(db, (alt, neu)) == [(erstellt, None, None, "anwender")]
    # Gegenprobe: dieselbe Kennung noch einmal und eine unbekannte ⇒ 404, kein weiterer Abgang
    for kennung in (neu, alt, "e" * 64):
        with pytest.raises(HTTPException) as fehler:
            await delete_anlage(kennung, ANFRAGE, db)
        assert fehler.value.status_code == 404
    assert (await _anzahl(db, Anlage), await _anzahl(db, AnlageAbgang)) == (1, 1)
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

    # Unbekannte mitgeschickte Kennung, Monate wortgleich mit B ⇒ B über die Monate
    # (die abgeleitete Kennung wird seit Teil 2 nicht mehr benutzt), mitgeschickte wird Alias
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
    assert await _anzahl(db, AnlageAbgang) == 0, "ein Doppel war nie eine eigene Anlage"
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
    alt = [t for n, t in Base.metadata.tables.items()
           if n not in ("anlage_aliase", "anlagen_abgaenge")]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=alt)
        # Stand vor Teil 2: ohne die Herkunfts-Spalten, mit einer Zeile Altbestand
        await conn.execute(text("ALTER TABLE anlagen DROP COLUMN eedc_version"))
        await conn.execute(text("ALTER TABLE anlagen DROP COLUMN herkunft"))
        await conn.execute(text(
            "INSERT INTO anlagen (anlage_hash, region, kwp, ausrichtung, neigung_grad, "
            "installation_jahr, hat_waermepumpe, hat_eauto, hat_wallbox, "
            "hat_balkonkraftwerk, hat_sonstiges, update_count, erstellt_am, aktualisiert_am) "
            "VALUES ('" + "a" * 64 + "', 'NW', 9.9, 'süd', 30, 2021, 0, 0, 0, 0, 0, 0, "
            "'2025-01-01 00:00:00', '2025-01-01 00:00:00')"))
        assert not {"anlage_aliase", "anlagen_abgaenge"} & set(await conn.run_sync(
            lambda c: inspect(c).get_table_names()))

    def _spalten(c):
        return {s["name"] for s in inspect(c).get_columns("anlagen")}

    for _ in range(2):  # zweiter Start ohne Wirkung
        async with engine.begin() as conn:  # wie init_db
            await conn.run_sync(Base.metadata.create_all)
            await run_migrations(conn)
            tabellen = await conn.run_sync(lambda c: inspect(c).get_table_names())
            indizes = await conn.run_sync(
                lambda c: {i["name"] for i in inspect(c).get_indexes("anlage_aliase")})
            spalten = await conn.run_sync(_spalten)
            abgang_spalten = await conn.run_sync(
                lambda c: {s["name"] for s in inspect(c).get_columns("anlagen_abgaenge")})
            zeile = (await conn.execute(text(
                "SELECT kwp, installation_jahr, eedc_version, herkunft FROM anlagen"))).all()
        assert "anlage_aliase" in tabellen
        assert abgang_spalten == ABGANG_SPALTEN
        assert {"ix_anlage_aliase_alias_hash", "ix_anlage_aliase_anlage_id"} <= indizes
        assert {"eedc_version", "herkunft"} <= spalten
        assert zeile == [(9.9, 2021, None, None)], "Altbestand bleibt"
    await engine.dispose()


# --- Teil 2: mitgeschickte Kennung, Version/Herkunft, Installationsjahr freiwillig ---

def _http(db):
    """Der Server über HTTP (ohne Lifespan), auf der In-Memory-DB des Tests."""
    from httpx import ASGITransport, AsyncClient

    import main
    from core.database import get_db

    async def _sitzung():
        yield db

    main.app.dependency_overrides[get_db] = _sitzung
    return main.app, AsyncClient(transport=ASGITransport(app=main.app), base_url="http://t")


def _json(monate: list[dict], **felder) -> dict:
    return {**STAMM, **felder, "monatswerte": monate, "monate_vollstaendig": True}


#: Jede GET-Route des Servers ohne Pfad-Kennung (Stand 3.12.2026, 22 Dekoratoren).
#: Zwei davon rechnen den Speicher-Median mit ``percentile_cont`` (PostgreSQL,
#: ``api/aggregations.py``) und laufen auf SQLite nicht; sie lesen kein
#: Installationsjahr und sind an der Wegwerf-PG mitgefahren (Bericht Teil 2).
NUR_POSTGRES = ["/api/stats", "/api/statistics/global"]
ROUTEN_OHNE_KENNUNG = [
    "/api/stats/verfuegbare-monate", "/api/stats/regionen",
    "/api/stats/monat/2025/6", "/api/benchmark/monat/2025/6",
    "/api/benchmark/vergleich?kwp=10&region=NW",
    "/api/statistics/global/totals",
    "/api/statistics/monthly-averages", "/api/statistics/regional",
    "/api/statistics/regional/NW",
    *[f"/api/statistics/distributions/{m}" for m in
      ("kwp", "spez_ertrag", "speicher_kwh", "autarkie", "neigung")],
    "/api/components/speicher/by-class", "/api/components/waermepumpe/by-region",
    "/api/components/waermepumpe/by-art", "/api/components/eauto/by-usage",
    "/api/trends/12_monate", "/api/trends/24_monate", "/api/trends/gesamt",
    "/api/trends/degradation",
]


@pytest.mark.asyncio
async def test_kennung_ist_massgeblich_version_herkunft_jahr_freiwillig(db):
    import secrets

    app, client = _http(db)
    try:
        async with client:
            async def senden(monate, **felder):
                return await client.post("/api/submit", json=_json(monate, **felder))

            async def eintrag(kennung):
                return (await db.execute(select(Anlage).where(
                    Anlage.anlage_hash == kennung).execution_options(populate_existing=True)
                )).scalar_one()

            # Alter Client (bis 4.3.4): ohne Kennung, Version, Herkunft, mit Jahr — wie bisher
            r = await senden(_reihe(800.0))
            assert r.status_code == 200, r.text
            h1 = r.json()["anlage_hash"]
            assert h1 == generate_anlage_hash(_payload(_reihe(800.0)))
            e1 = await eintrag(h1)
            assert (e1.installation_jahr, e1.eedc_version, e1.herkunft) == (2024, None, None)

            # Zweiter Haushalt, gleiches kWp/Jahr/Region, eigene Kennung ⇒ eigener Eintrag
            # (die abgeleitete Kennung träfe Haushalt 1 — sie wird nicht benutzt)
            k2 = secrets.token_hex(32)
            r = await senden(_reihe(600.0), anlage_hash=k2, eedc_version="4.3.5",
                             herkunft="addon")
            assert r.status_code == 200, r.text
            assert r.json()["anlage_hash"] == k2
            assert await _anzahl(db, Anlage) == 2
            e2 = await eintrag(k2)
            assert (e2.eedc_version, e2.herkunft, e2.installation_jahr) == ("4.3.5", "addon", 2024)
            assert await _monate_von(db, e2.id) == 24 and await _monate_von(db, e1.id) == 24

            # Gegenprobe ohne Kennung: ein dritter Haushalt mit denselben Stammdaten
            # landet wie bisher im Eintrag von Haushalt 1 (abgeleitete Kennung)
            r = await senden(_reihe(400.0))
            assert r.json()["anlage_hash"] == h1
            assert await _anzahl(db, Anlage) == 2

            # Haushalt 1 auf 4.3.5: gespeicherte Kennung, ohne Installationsdatum
            r = await senden(_reihe(800.0), anlage_hash=h1, eedc_version="4.3.5",
                             herkunft="standalone", installation_jahr=None)
            assert r.json()["anlage_hash"] == h1
            e1 = await eintrag(h1)
            assert (e1.installation_jahr, e1.eedc_version, e1.herkunft) == (None, "4.3.5", "standalone")

            # Älteres zweites Gerät desselben Haushalts: fehlende Version/Herkunft
            # überschreiben nicht; das gesendete Jahr gilt (der Client sagt, was gilt)
            r = await senden(_reihe(800.0))
            e1 = await eintrag(h1)
            assert (e1.installation_jahr, e1.eedc_version, e1.herkunft) == (2024, "4.3.5", "standalone")

            # Haushalt 2 neu installiert: neue zufällige Kennung, Monate wortgleich
            # ⇒ weitergeführt, neue Kennung wird Alias, Antwort = Kennung des Eintrags
            k2b = secrets.token_hex(32)
            r = await senden(_reihe(600.0), anlage_hash=k2b, eedc_version="4.3.6",
                             herkunft="addon")
            assert r.json()["anlage_hash"] == k2
            assert await _anzahl(db, Anlage) == 2
            alias = (await db.execute(select(AnlageAlias))).scalar_one()
            assert (alias.alias_hash, alias.anlage_id, alias.quelle) == (k2b, e2.id, "gesendet")
            assert (await eintrag(k2)).eedc_version == "4.3.6"

            # Vierter Haushalt ohne Installationsdatum, neue Kennung, eigene Monate
            k4 = secrets.token_hex(32)
            r = await senden(_reihe(300.0), anlage_hash=k4, eedc_version="4.3.5",
                             herkunft="addon", installation_jahr=None)
            assert r.status_code == 200 and r.json()["anlage_hash"] == k4
            assert (await eintrag(k4)).installation_jahr is None
            assert await _anzahl(db, Anlage) == 3

            # Ungültige Form ⇒ 422, nichts geschrieben
            for falsch in ({"anlage_hash": "F" * 64}, {"anlage_hash": "f" * 63},
                           {"anlage_hash": "g" * 64}, {"anlage_hash": k4 + "0"},
                           {"eedc_version": "4" * 33}, {"herkunft": "homeassistant"},
                           {"installation_jahr": 1999}):
                r = await senden(_reihe(700.0), **falsch)
                assert r.status_code == 422, (falsch, r.status_code)
            assert await _anzahl(db, Anlage) == 3

            # Jede Auswertungs-Route mit einer Anlage ohne Jahr: kein Fehler
            for pfad in ROUTEN_OHNE_KENNUNG:
                r = await client.get(pfad)
                assert r.status_code == 200, (pfad, r.status_code, r.text[:200])
            for kategorie in ("spez_ertrag", "autarkie", "speicher_effizienz", "jaz",
                              "eauto_pv_anteil"):
                r = await client.get(f"/api/statistics/rankings/{kategorie}?anlage_hash={k4}")
                assert r.status_code == 200, (kategorie, r.text[:200])
            for zeitraum in ("letzter_monat", "letzte_12_monate", "letztes_vollstaendiges_jahr",
                             "jahr", "seit_installation"):
                r = await client.get(f"/api/benchmark/anlage/{k4}?zeitraum={zeitraum}&jahr=2025")
                assert r.status_code == 200, (zeitraum, r.text[:200])

            # «Seit Installation» ohne Jahr entfällt: die Antwort nennt, was gerechnet wird
            ohne = (await client.get(f"/api/benchmark/anlage/{k4}?zeitraum=seit_installation")).json()
            assert ohne["anlage"]["installation_jahr"] is None
            assert (ohne["zeitraum"], ohne["zeitraum_label"]) == ("letzte_12_monate", "letzte 12 Monate")
            zwoelf = (await client.get(f"/api/benchmark/anlage/{k4}?zeitraum=letzte_12_monate")).json()
            assert ohne["benchmark_erweitert"] == zwoelf["benchmark_erweitert"]
            # Gegenprobe mit Jahr
            mit = (await client.get(f"/api/benchmark/anlage/{k2}?zeitraum=seit_installation")).json()
            assert (mit["zeitraum"], mit["zeitraum_label"]) == ("seit_installation", "seit 2024")

            # Löschen über HTTP: Antwort wie bisher, ein Abgang mit Herkunft/Version, ohne Kennung
            kennungen = (h1, k2, k2b, k4)
            e4 = await eintrag(k4)
            monate_vorher = await _anzahl(db, Monatswert)
            r = await client.delete(f"/api/submit/{k4}")
            assert r.status_code == 200, r.text
            assert r.json() == {"success": True, "anzahl_geloeschte_monate": 24, "message":
                                "Deine Anlage und alle Monatswerte wurden vollständig gelöscht."}
            assert await _abgaenge(db, kennungen) == [(e4.erstellt_am, "addon", "4.3.5", "anwender")]
            assert (await _anzahl(db, Anlage), await _anzahl(db, AnlageAlias),
                    await _anzahl(db, Monatswert)) == (2, 1, monate_vorher - 24)
            # Gegenprobe: unbekannte Kennung ⇒ 404, nichts geschrieben, nichts gelöscht
            r = await client.delete(f"/api/submit/{'e' * 64}")
            assert r.status_code == 404
            assert (await _anzahl(db, AnlageAbgang), await _anzahl(db, Anlage),
                    await _anzahl(db, Monatswert)) == (1, 2, monate_vorher - 24)
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_anlage_ohne_jahr_zaehlt_nicht_nach_anlagenalter(db):
    from datetime import datetime

    from api.trends import get_degradation

    jetzt = datetime.now()
    # Monate der letzten 12, wie get_degradation sie zählt (laufendes Jahr oder Vorjahr nach dem Monat)
    monate = [(jetzt.year - 1, m) for m in range(jetzt.month + 1, 13)] + [
        (jetzt.year, m) for m in range(1, jetzt.month + 1)]
    alter_2 = jetzt.year - 2
    ids = []
    for i, jahr in enumerate((alter_2, alter_2, alter_2, None)):
        anlage = Anlage(anlage_hash=f"{i}" * 64, region="NW", kwp=10.0, ausrichtung="süd",
                        neigung_grad=30, installation_jahr=jahr)
        db.add(anlage)
        await db.flush()
        ids.append(anlage.id)
        for j, m in monate[-3:]:
            db.add(Monatswert(anlage_id=anlage.id, jahr=j, monat=m, ertrag_kwh=500.0 + i))
    await db.commit()

    nach_alter = {a.alter_jahre: a.anzahl for a in (await get_degradation(db=db)).nach_alter}
    assert nach_alter == {2: 3}, "die Anlage ohne Jahr zählt nicht mit"
    # Gegenprobe: mit Jahr zählt sie
    (await db.get(Anlage, ids[3])).installation_jahr = alter_2
    await db.commit()
    nach_alter = {a.alter_jahre: a.anzahl for a in (await get_degradation(db=db)).nach_alter}
    assert nach_alter == {2: 4}


@pytest.mark.asyncio
async def test_werkzeug_gruppe_erweitert_und_fruehestes_erstellt_am(db):
    from datetime import datetime

    doppel = _reihe(700.0)
    a = await _eintrag(db, "a" * 64, doppel, kwp=9.0, region="SH")
    b = await _eintrag(db, "b" * 64, doppel[:20], kwp=9.2, region="SH")
    c = await _eintrag(db, "c" * 64, _reihe(200.0), kwp=9.4, region="SH")
    erstellt = {a: datetime(2025, 3, 1), b: datetime(2024, 7, 9, 8, 15), c: datetime(2026, 1, 2)}
    aktualisiert = {a: datetime(2026, 11, 30), b: datetime(2025, 1, 1), c: datetime(2026, 2, 1)}
    for i in (a, b, c):
        anlage = await db.get(Anlage, i)
        anlage.erstellt_am, anlage.aktualisiert_am = erstellt[i], aktualisiert[i]
    await db.commit()

    trocken = await werkzeug.lauf(db)
    assert [g.ids for g in trocken["gruppen"] if g.sicher] == [sorted([a, b])]

    # --gruppe b,c erweitert die sichere Gruppe a,b (vorher: ersetzte sie, a blieb stehen)
    trocken = await werkzeug.lauf(db, zusaetzlich=[[b, c]])
    gruppen = [g for g in trocken["gruppen"] if g.sicher]
    assert [(g.ids, g.ausdruecklich) for g in gruppen] == [(sorted([a, b, c]), True)]
    assert trocken["geplant_zu_loeschen"] == 2

    lauf = await werkzeug.lauf(db, schreiben=True, zusaetzlich=[[b, c]])
    assert lauf["nachher"]["anlagen"] == 1 and lauf["nachher"]["aliase"] == 2
    assert await _anzahl(db, AnlageAbgang) == 0, "Bereinigung schreibt keinen Abgang"
    ueberlebender = (await db.execute(select(Anlage).execution_options(
        populate_existing=True))).scalar_one()
    assert ueberlebender.id == a, "jüngster Monat"
    assert ueberlebender.erstellt_am == datetime(2024, 7, 9, 8, 15), "früheste der Gruppe"
    assert ueberlebender.aktualisiert_am == aktualisiert[a], "bleibt, wie es war"
