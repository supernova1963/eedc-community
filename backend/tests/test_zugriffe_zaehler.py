"""Zähler der Zugriffe je Tag und Variante (``core/zugriffe_zaehler.py``) — «Community-Site: Bestand», 11.12.2026.

Je Regel ein Test mit Gegenprobe im selben Test, auf der In-Memory-Datenbank der ``conftest.py`` (keine eigene Testwelt).
Die Anfragen gehen über HTTP in den Server (ASGI, ohne Lifespan); geschrieben wird über ``ZAEHLER.schreiben`` bzw. die
Hintergrund-Aufgabe mit der Sitzung des Tests. Alle Werte sind erfunden; Adressen aus den Dokumentations-Netzen
(RFC 5737).
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import inspect, select

from core import zugriffe_zaehler as zz
from models import ZugriffeAnlageTag, ZugriffeTag

TAG = date(2030, 4, 2)
ADDON = "eedc-homeassistant/4.3.7"
STANDALONE = "eedc/4.3.8-rc12"
HTTPX = "python-httpx/0.28.1"
BROWSER = "Mozilla/5.0 (X11; Linux x86_64) Gestellt/1.0"
ADRESSE = "203.0.113.7"
NAH = "198.51.100.20"

STAMM = {"region": "NW", "ausrichtung": "süd", "neigung_grad": 30, "installation_jahr": 2024,
         "monate_vollstaendig": True}


def _monate(basis: float) -> list[dict]:
    return [{"jahr": 2025, "monat": m, "ertrag_kwh": basis + m, "einspeisung_kwh": 200.0 + m,
             "netzbezug_kwh": 50.0 + m, "autarkie_prozent": 70.0} for m in range(1, 7)]


@pytest.fixture(autouse=True)
def _frischer_zaehler(monkeypatch):
    """Leerer Speicher je Test und ein fester Tag (die übrigen Tests zählen über ASGI mit, schreiben aber nie)."""
    zz.ZAEHLER.verwerfen()
    monkeypatch.setattr(zz, "heute", lambda: TAG)
    yield
    zz.ZAEHLER.verwerfen()


@pytest.fixture
def http(db):
    """Der Server über HTTP, auf der Datenbank des Tests."""
    import main
    from core.database import get_db

    async def _sitzung():
        yield db

    main.app.dependency_overrides[get_db] = _sitzung
    yield main.app
    main.app.dependency_overrides.pop(get_db, None)


def _sitzungen(db, sperre: asyncio.Lock | None = None):
    @asynccontextmanager
    async def sitzungen():
        if sperre is None:
            yield db
        else:
            async with sperre:
                yield db

    return sitzungen


@contextmanager
def _ohne_zaehlung(app):
    """Dieselbe App ohne die Zähl-Middleware — der Stand vor dem Bau (Gegenproben)."""
    vorher = list(app.user_middleware)
    app.user_middleware = [m for m in vorher if m.cls is not zz.ZaehlMiddleware]
    app.middleware_stack = None
    try:
        yield app
    finally:
        app.user_middleware = vorher
        app.middleware_stack = None


async def _anfragen(app, liste: list[tuple]) -> list:
    """``(methode, pfad, user_agent[, json])`` je Anfrage; Antworten als Liste."""
    antworten = []
    async with AsyncClient(transport=ASGITransport(app=app, client=(NAH, 4711)), base_url="http://t") as c:
        for methode, pfad, ua, *rest in liste:
            kopf = {"user-agent": ua, "x-forwarded-for": ADRESSE}
            antworten.append(await c.request(methode, pfad, headers=kopf, json=rest[0] if rest else None))
    return antworten


async def _zeilen(db) -> dict[tuple[date, str], tuple]:
    alle = (await db.execute(select(ZugriffeTag))).scalars().all()
    return {(z.tag, z.variante): (z.anfragen, z.sendungen_ok, z.sendungen_fehler, z.anlagen, z.anlagen_gesendet)
            for z in alle}


async def _hilfszeilen(db) -> list[tuple]:
    alle = (await db.execute(select(ZugriffeAnlageTag))).scalars().all()
    return sorted((z.tag, z.variante, z.art, z.anlage_id) for z in alle)


# ── Regel 1: jede /api/-Anfrage, je Tag (UTC) ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_regel1_jede_api_anfrage_je_tag_utc_geschrieben_im_abstand_und_beim_ende(db, http, monkeypatch):
    satz = [("GET", "/api/health", BROWSER), ("GET", "/api/stats/regionen", BROWSER),
            ("GET", "/api/gibt-es-nicht", BROWSER),           # unbekannter /api/-Pfad (die Seite, 200) zählt auch
            ("GET", "/apix", BROWSER), ("GET", "/api", BROWSER),        # kein /api/-Pfad
            ("GET", "/sitemap.xml", BROWSER), ("GET", "/", BROWSER)]

    # Gegenprobe: ohne die Middleware (Stand vor dem Bau) zählt nichts.
    with _ohne_zaehlung(http):
        await _anfragen(http, satz)
    assert await zz.ZAEHLER.schreiben(_sitzungen(db))
    assert await _zeilen(db) == {}

    # Geschrieben von der Aufgabe im Abstand, ohne Aufruf von außen; der Rest beim Herunterfahren.
    sperre = asyncio.Lock()
    async with zz.hintergrund(_sitzungen(db, sperre), abstand_s=0.05) as aufgabe:
        await _anfragen(http, satz)
        monkeypatch.setattr(zz, "heute", lambda: TAG + timedelta(days=1))
        await _anfragen(http, [("GET", "/api/health", BROWSER)])
        await asyncio.sleep(0.2)
        async with sperre:
            assert await _zeilen(db) == {(TAG, "browser"): (3, 0, 0, 0, 0),
                                         (TAG + timedelta(days=1), "browser"): (1, 0, 0, 0, 0)}
        # Abstand für den Rest groß: was jetzt kommt, schreibt erst das Herunterfahren.
        aufgabe.cancel()
        await _anfragen(http, [("GET", "/api/health", BROWSER)])
        async with sperre:
            assert (await _zeilen(db))[(TAG + timedelta(days=1), "browser")][0] == 1
    assert (await _zeilen(db))[(TAG + timedelta(days=1), "browser")][0] == 2

    # Der Tag nach der Uhr des Servers in UTC: 23:30 UTC ist in Berlin schon der nächste Tag.
    monkeypatch.undo()

    class _Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            utc = datetime(2030, 4, 2, 23, 30, tzinfo=timezone.utc)
            return utc.astimezone(tz) if tz else datetime(2030, 4, 3, 1, 30)   # naive Ortszeit (Berlin, MESZ)

    monkeypatch.setattr(zz, "datetime", _Uhr)
    assert zz.heute() == date(2030, 4, 2)
    assert _Uhr.now().date() != zz.heute(), "Gegenprobe: die Ortszeit läge schon am nächsten Tag"


# ── Regel 2: Varianten und ihre Grenze ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_regel2_varianten_streng_und_grenze_gegen_erfundene(db, http, monkeypatch):
    assert zz.variante(ADDON) == ADDON and zz.variante(STANDALONE) == STANDALONE
    assert zz.variante(HTTPX) == "python-httpx" and zz.variante(BROWSER) == "browser" and zz.variante(None) == "browser"
    for falsch in ("eedc/4.3.7; x", "eedc/4.3.7\n", "eedc-homeassistant/1.2.3.4.5", "eedc/", "eedc/4.3.7-RC1",
                   "eedc/4.3.7-rc123456789", "eedc/4.3.7 (Linux)", "eedc-homeassistant/" + "1" * 40):
        assert zz.variante(falsch) == "browser", falsch

    erfunden = [f"eedc/1.0.{n}" for n in range(100)]
    await _anfragen(http, [("GET", "/api/health", ua) for ua in [ADDON, STANDALONE, HTTPX, BROWSER, *erfunden]])
    assert await zz.ZAEHLER.schreiben(_sitzungen(db))
    zeilen = await _zeilen(db)
    mit_version = [v for _, v in zeilen if v.startswith("eedc")]
    assert len(mit_version) == zz.VERSIONEN_JE_TAG_MAX == 40
    assert {ADDON, STANDALONE} <= set(mit_version)
    assert zeilen[(TAG, "sonstige")][0] == 100 + 2 - 40
    assert zeilen[(TAG, "browser")][0] == 1 and zeilen[(TAG, "python-httpx")][0] == 1
    assert sum(z[0] for z in zeilen.values()) == 104
    assert len(zeilen) == 43

    # Nach einem Neustart (Speicher leer) hält die Grenze an der Tabelle: neue Erfundene → «sonstige»; Bekannte bleiben.
    zz.ZAEHLER.verwerfen()
    await _anfragen(http, [("GET", "/api/health", ua) for ua in ["eedc/7.7.7", "eedc/7.7.8", ADDON]])
    assert await zz.ZAEHLER.schreiben(_sitzungen(db))
    nach = await _zeilen(db)
    assert len(nach) == 43
    assert nach[(TAG, "sonstige")][0] == 62 + 2 and nach[(TAG, ADDON)][0] == 2

    # Gegenprobe: ohne Grenze wüchse die Tabelle mit jeder erfundenen Version.
    monkeypatch.setattr(zz, "VERSIONEN_JE_TAG_MAX", 10_000)
    monkeypatch.setattr(zz, "heute", lambda: TAG + timedelta(days=1))
    await _anfragen(http, [("GET", "/api/health", ua) for ua in erfunden])
    assert await zz.ZAEHLER.schreiben(_sitzungen(db))
    assert len([k for k in await _zeilen(db) if k[0] == TAG + timedelta(days=1)]) == 100


# ── Regel 3: Spalten je Tag und Variante ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_regel3_sendungen_und_verschiedene_anlagen(db, http):
    a, b = await _anfragen(http, [("POST", "/api/submit", ADDON, {**STAMM, "kwp": 10.0, "monatswerte": _monate(700)}),
                                  ("POST", "/api/submit", ADDON, {**STAMM, "kwp": 12.0, "monatswerte": _monate(900)})])
    assert a.status_code == b.status_code == 200
    ka, kb = a.json()["anlage_hash"], b.json()["anlage_hash"]
    unbekannt = "f" * 64
    antworten = await _anfragen(http, [
        ("POST", "/api/submit", ADDON, {**STAMM, "kwp": 10.0, "monatswerte": _monate(700)}),   # A ein zweites Mal
        ("POST", "/api/submit", ADDON, {"region": "NW"}),                                     # 422
        ("GET", f"/api/benchmark/anlage/{ka}", ADDON), ("GET", f"/api/benchmark/anlage/{ka}", ADDON),
        ("GET", f"/api/benchmark/anlage/{kb}", ADDON),
        ("GET", f"/api/benchmark/anlage/{unbekannt}", ADDON),                                  # 404
        ("GET", f"/api/benchmark/anlage/{ka}?zeitraum=falsch", ADDON),                         # 422
        ("GET", f"/api/benchmark/anlage/{ka}", BROWSER),
        ("POST", "/api/submit", BROWSER, {"region": "NW"}),                                   # 422
    ])
    assert [r.status_code for r in antworten] == [200, 422, 200, 200, 200, 404, 422, 200, 422]
    assert await zz.ZAEHLER.schreiben(_sitzungen(db))
    assert await _zeilen(db) == {
        #                 anfragen  ok  fehler  anlagen  anlagen_gesendet
        (TAG, ADDON):     (9,       3,  1,      2,       2),
        (TAG, "browser"): (2,       0,  1,      1,       0),
    }
    # Gegenprobe: die bloße Zahl der Abrufe mit 200 (3) und der Sendungen mit 200 (3) wäre größer — gezählt werden
    # verschiedene Anlagen, auch über Schreibläufe hinweg.
    await _anfragen(http, [("GET", f"/api/benchmark/anlage/{ka}", ADDON),
                           ("POST", "/api/submit", ADDON, {**STAMM, "kwp": 12.0, "monatswerte": _monate(900)})])
    assert await zz.ZAEHLER.schreiben(_sitzungen(db))
    assert (await _zeilen(db))[(TAG, ADDON)] == (11, 4, 1, 2, 2)


# ── Regel 4: keine Adresse, keine Kennung; Hilfszeilen vergangener Tage gehen ──────────────────────────


@pytest.mark.asyncio
async def test_regel4_keine_adresse_keine_kennung_hilfszeilen_gehen(db, http, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    (a,) = await _anfragen(http, [("POST", "/api/submit", ADDON, {**STAMM, "kwp": 10.0, "monatswerte": _monate(700)})])
    kennung = a.json()["anlage_hash"]
    await _anfragen(http, [("GET", f"/api/benchmark/anlage/{kennung}", ADDON)])
    assert await zz.ZAEHLER.schreiben(_sitzungen(db))

    spalten = {t: {c["name"] for c in cols} for t, cols in (await db.run_sync(lambda s: {
        t: inspect(s.connection()).get_columns(t) for t in ("zugriffe_tag", "zugriffe_anlagen_tag")})).items()}
    assert spalten == {"zugriffe_tag": {"tag", "variante", "anfragen", "sendungen_ok", "sendungen_fehler", "anlagen",
                                        "anlagen_gesendet"},
                       "zugriffe_anlagen_tag": {"tag", "variante", "art", "anlage_id"}}
    werte = " ".join(map(str, [*(await _zeilen(db)).items(), *await _hilfszeilen(db)]))
    for verboten in (kennung, kennung[:12], ADRESSE, NAH):
        assert verboten not in werte
        assert verboten not in " ".join(r.getMessage() for r in caplog.records if r.name == zz.__name__)
    anlage_id = (await _hilfszeilen(db))[0][3]
    assert await _hilfszeilen(db) == [(TAG, ADDON, "abruf", anlage_id), (TAG, ADDON, "gesendet", anlage_id)]

    # Am Folgetag löscht der nächste Schreiblauf die Hilfszeilen; die Zahl bleibt in der Zähler-Zeile.
    folgetag = TAG + timedelta(days=1)
    monkeypatch.setattr(zz, "heute", lambda: folgetag)
    await _anfragen(http, [("GET", f"/api/benchmark/anlage/{kennung}", STANDALONE)])
    assert await _hilfszeilen(db) != [], "Gegenprobe: vor dem Lauf stehen die Zeilen des Vortags"
    assert await zz.ZAEHLER.schreiben(_sitzungen(db))
    assert await _hilfszeilen(db) == [(folgetag, STANDALONE, "abruf", anlage_id)]   # die des Tages bleiben
    assert (await _zeilen(db))[(TAG, ADDON)][3:] == (1, 1)

    # Nach einem Stillstand: der Lauf beim Start löscht sie, bevor eine Anfrage kommt.
    monkeypatch.setattr(zz, "heute", lambda: folgetag + timedelta(days=3))
    async with zz.hintergrund(_sitzungen(db, asyncio.Lock()), abstand_s=60):
        assert await _hilfszeilen(db) == []


# ── Regel 5: die Zählung lässt keine Anfrage scheitern ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_regel5_fehler_der_zaehlung_antwort_bleibt_einmal_geloggt(db, http, monkeypatch, caplog):
    caplog.set_level(logging.WARNING, logger=zz.__name__)
    satz = [("GET", "/api/health", ADDON), ("GET", "/api/stats/regionen", ADDON)]
    with _ohne_zaehlung(http):
        erwartet = [(r.status_code, r.content) for r in await _anfragen(http, satz)]

    def kaputt(ua):
        raise RuntimeError("gestellter Fehler")

    monkeypatch.setattr(zz, "variante", kaputt)
    with pytest.raises(RuntimeError):     # Gegenprobe: ungefangen ließe dieser Fehler die Anfrage scheitern
        zz.ZAEHLER.zaehlen("GET", "/api/health", 200, ADDON, None)
    antworten = await _anfragen(http, satz + satz)
    assert [(r.status_code, r.content) for r in antworten] == erwartet + erwartet
    meldungen = [r.getMessage() for r in caplog.records if r.name == zz.__name__]
    assert meldungen == ["Zählung der Zugriffe: zaehlen fehlgeschlagen (RuntimeError); weitere Fehler dieser Art "
                         "werden nicht geloggt"]
    monkeypatch.undo()
    monkeypatch.setattr(zz, "heute", lambda: TAG)

    # Schreiben scheitert (Datenbank weg): zweimal gefangen, einmal geloggt, die Zahlen bleiben im Speicher.
    await _anfragen(http, satz)

    @asynccontextmanager
    async def weg():
        raise ConnectionError("gestellt")
        yield  # pragma: no cover

    assert await zz.ZAEHLER.schreiben(weg) is False
    await _anfragen(http, satz)
    assert await zz.ZAEHLER.schreiben(weg) is False
    assert sum("schreiben fehlgeschlagen" in r.getMessage() for r in caplog.records) == 1
    assert await zz.ZAEHLER.schreiben(_sitzungen(db))
    assert await _zeilen(db) == {(TAG, ADDON): (4, 0, 0, 0, 0)}


# ── Regel 6 und Bytegleichheit ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_kein_abruf_der_zaehler_und_antworten_bytegleich(db, http):
    (a,) = await _anfragen(http, [("POST", "/api/submit", ADDON, {**STAMM, "kwp": 10.0, "monatswerte": _monate(700)})])
    kennung = a.json()["anlage_hash"]
    pfade = {getattr(r, "path", "") for r in http.routes}
    assert not [p for p in pfade if "zugriff" in p or "zaehl" in p]
    schema = http.openapi()
    assert not [p for p in schema["paths"] if "zugriff" in p or "zaehl" in p]

    satz = [("GET", "/api/health", ADDON), ("GET", "/api/stats/regionen", BROWSER),
            ("GET", f"/api/benchmark/anlage/{kennung}", ADDON), ("GET", f"/api/benchmark/anlage/{'e' * 64}", ADDON),
            ("GET", f"/api/benchmark/anlage/{kennung}?zeitraum=jahr&jahr=2025", ADDON),
            ("POST", "/api/submit", ADDON, {"region": "NW"}),
            ("POST", "/api/submit", HTTPX, {**STAMM, "kwp": 10.0, "monatswerte": _monate(700)}),
            ("GET", "/api/gibt-es-nicht", BROWSER), ("OPTIONS", "/api/health", BROWSER), ("GET", "/", BROWSER)]
    mit = await _anfragen(http, satz)
    with _ohne_zaehlung(http):
        ohne = await _anfragen(http, satz)
        assert http.openapi() is schema

    def _form(r):
        return r.status_code, r.headers.raw, r.content

    assert [_form(r) for r in mit] == [_form(r) for r in ohne]
    assert [r.status_code for r in mit] == [200, 200, 200, 404, 200, 422, 200, 200, 405, 200]
