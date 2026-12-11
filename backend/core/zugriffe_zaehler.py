"""Zähler der Zugriffe je Tag und Variante — «Community-Site: Bestand» (Gernot 11.12.2026: «Zähler im Community-Server:
je Tag und Variante Anfragen, Sendungen, Zahl der Anlagen»).

Bis zum 19.11.2026 zählte ``scripts/community-zugriffe.py`` (Add-on-Repo) dieselben Zahlen aus dem Zugriffs-Log des
Proxys; der Proxy seit dem 20.11. schreibt für angenommene Anfragen keine Zeilen mehr. Die Zählung steht jetzt hier —
**ohne Adresse, ohne Kennung**, als reine Zähler.

**Regel:**

1. Gezählt wird jede Anfrage auf einen Pfad, der mit ``/api/`` beginnt, je **Tag** (Datum nach der Uhr des Servers in
   UTC, gebildet, wenn die Antwort fertig ist) und **Variante**.
2. **Variante** (:func:`variante`): ``eedc-homeassistant/<Version>`` · ``eedc/<Version>`` (Version nur Ziffern und
   Punkte, höchstens ein Zusatz wie ``-rc12``, zusammen höchstens 24 Zeichen — sonst ``browser``) · ``python-httpx`` ·
   ``browser`` (alles andere). Je Tag höchstens :data:`VERSIONEN_JE_TAG_MAX` verschiedene Varianten mit Version; jede
   weitere zählt unter ``sonstige``. Die festen Namen ``browser``, ``python-httpx`` und ``sonstige`` zählen nicht gegen
   die Grenze — so kann niemand mit erfundenen Versionen die Zählung der Seite verdrängen. Je Tag entstehen also
   höchstens 43 Zeilen.
3. Spalten (``models.ZugriffeTag``): ``anfragen`` · ``sendungen_ok`` (``POST /api/submit`` mit 200) ·
   ``sendungen_fehler`` (dieselbe Route mit jedem anderen Status) · ``anlagen`` (verschiedene Anlagen mit
   ``GET /api/benchmark/anlage/<Kennung>`` und 200) · ``anlagen_gesendet`` (verschiedene Anlagen mit erfolgreicher
   Sendung). «Verschieden» heißt verschiedene Einträge in ``anlagen`` — eine Kennung und ihr Alias sind eine Anlage.
4. Keine Adresse, keine Kennung. Für «verschiedene Anlagen» hält ``models.ZugriffeAnlageTag`` die interne Nummer
   ``anlagen.id`` je Tag, Variante und Art; jeder Schreiblauf löscht die Zeilen vergangener Tage. Die Route meldet die
   Nummer über :func:`anlage_merken` (Kontextvariable je Anfrage); die Kennung selbst sieht die Zählung nie.
5. Die Zählung lässt keine Anfrage scheitern und bremst sie nicht: die Middleware (:class:`ZaehlMiddleware`) reicht jede
   Nachricht unverändert durch und zählt erst nach der Antwort, nur im Speicher (ein Wörterbuch-Zugriff). Geschrieben
   wird von einer Hintergrund-Aufgabe alle :data:`SCHREIB_ABSTAND_S` Sekunden und beim Herunterfahren. Jeder Fehler der
   Zählung wird gefangen und je Art einmal geloggt (nur Stufe und Art des Fehlers, keine Werte); ein fehlgeschlagener
   Schreiblauf legt seine Zahlen zurück in den Speicher, der nächste versucht es erneut.
6. Keine Route gibt die Zähler aus; das Schema der API ändert sich nicht. Gelesen wird lesend aus der Datenbank.

**Warum diese Bauform:** Eine Schreib-Transaktion je Anfrage würde jede Anfrage um einen Datenbank-Umlauf verlängern und
ihre Fehler in den Weg der Antwort legen; im Speicher zu sammeln und gebündelt zu schreiben kostet die Anfrage nur einen
Wörterbuch-Zugriff nach der Antwort. Der Server läuft mit einem Prozess (``uvicorn`` ohne ``--workers``), daher genügt
ein Speicher je Prozess; der Schreiblauf addiert per Upsert, also bliebe die Zahl auch mit mehreren Prozessen richtig
(nur die Grenze der Varianten gälte dann je Prozess und Lauf).

**Grenzen:** Bricht der Prozess hart ab (kein Herunterfahren), fehlen die Zahlen der letzten höchstens
:data:`SCHREIB_ABSTAND_S` Sekunden. Läuft die App ohne ``lifespan`` (Tests, Nachmessung über ASGI), wird gezählt, aber nie
geschrieben.
"""

from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.dialects import postgresql, sqlite

from models import ZugriffeAnlageTag, ZugriffeTag

_LOG = logging.getLogger(__name__)

#: Abstand der Schreibläufe (Sekunden); so viel geht höchstens verloren, wenn der Prozess hart abbricht.
SCHREIB_ABSTAND_S = 30.0
#: Höchstzahl verschiedener Varianten mit Version je Tag; jede weitere zählt unter :data:`SAMMEL`.
VERSIONEN_JE_TAG_MAX = 40
SAMMEL = "sonstige"
BROWSER = "browser"
HTTPX = "python-httpx"

_MIT_VERSION = re.compile(r"(?:eedc-homeassistant|eedc)/(?=[0-9a-z.\-]{1,24}\Z)\d{1,3}(?:\.\d{1,3}){0,3}(?:-[0-9a-z]{1,8})?")
_SUBMIT = "/api/submit"
_ABRUF = "/api/benchmark/anlage/"
ART_ABRUF = "abruf"
ART_GESENDET = "gesendet"

#: Je Anfrage ein Halter, in den die Route die interne Nummer der Anlage legt (:func:`anlage_merken`).
_ANLAGE: ContextVar[dict | None] = ContextVar("zugriffe_anlage", default=None)


def heute() -> date:
    """Der Tag der Zählung: Datum nach der Uhr des Servers in UTC."""
    return datetime.now(timezone.utc).date()


def variante(ua: str | None) -> str:
    """Die Variante zum User-Agent (Regel 2)."""
    if ua and _MIT_VERSION.fullmatch(ua):
        return ua
    if ua and ua.startswith(HTTPX):
        return HTTPX
    return BROWSER


def _hat_version(v: str) -> bool:
    return v not in (BROWSER, HTTPX, SAMMEL)


def anlage_merken(anlage_id: int) -> None:
    """Die Route meldet die Anlage der laufenden Anfrage (nur die interne Nummer). Ohne Zählung (Aufruf außerhalb einer
    Anfrage, etwa in Tests) ohne Wirkung."""
    halter = _ANLAGE.get()
    if halter is not None:
        halter["anlage_id"] = anlage_id


@dataclass
class _Zeile:
    anfragen: int = 0
    sendungen_ok: int = 0
    sendungen_fehler: int = 0


class Zaehler:
    """Der Speicher der Zählung (ein Exemplar je Prozess: :data:`ZAEHLER`)."""

    def __init__(self) -> None:
        self.verwerfen()

    def verwerfen(self) -> None:
        """Leert den Speicher (beim Start und in Tests)."""
        self._zeilen: dict[tuple[date, str], _Zeile] = {}
        self._anlagen: set[tuple[date, str, str, int]] = set()
        self._versionen: dict[date, set[str]] = {}
        self._gemeldet: set[str] = set()

    # ── im Weg der Anfrage: nur Speicher ──────────────────────────────────────────────────────────────

    def _im_speicher(self, tag: date, v: str) -> str:
        """Grenze der Varianten im Speicher (der Schreiblauf prüft sie noch einmal gegen die Tabelle)."""
        if not _hat_version(v):
            return v
        bekannt = self._versionen.setdefault(tag, set())
        if v in bekannt:
            return v
        if len(bekannt) >= VERSIONEN_JE_TAG_MAX:
            return SAMMEL
        bekannt.add(v)
        return v

    def zaehlen(self, methode: str, pfad: str, status: int, ua: str | None, anlage_id: int | None) -> None:
        """Eine fertige Anfrage zählen (Regeln 1–3). Wirft bei einem Fehler — :meth:`nach_antwort` fängt."""
        if not pfad.startswith("/api/"):
            return
        tag = heute()
        v = self._im_speicher(tag, variante(ua))
        zeile = self._zeilen.setdefault((tag, v), _Zeile())
        zeile.anfragen += 1
        if methode == "POST" and pfad == _SUBMIT:
            if status == 200:
                zeile.sendungen_ok += 1
                if anlage_id is not None:
                    self._anlagen.add((tag, v, ART_GESENDET, anlage_id))
            else:
                zeile.sendungen_fehler += 1
        elif methode == "GET" and pfad.startswith(_ABRUF) and status == 200 and anlage_id is not None:
            self._anlagen.add((tag, v, ART_ABRUF, anlage_id))

    def nach_antwort(self, scope: dict, status: int, anlage_id: int | None) -> None:
        """Aufruf der Middleware nach der Antwort; fängt jeden Fehler (Regel 5)."""
        try:
            ua = None
            for name, wert in scope.get("headers") or ():
                if name == b"user-agent":
                    ua = wert.decode("latin-1")
                    break
            self.zaehlen(scope.get("method", ""), scope.get("path", ""), status, ua, anlage_id)
        except Exception as exc:  # noqa: BLE001 — die Zählung lässt keine Anfrage scheitern
            self.melden("zaehlen", exc)

    def melden(self, stufe: str, exc: BaseException) -> None:
        """Einmal je Stufe und Art des Fehlers loggen — ohne Werte (keine Kennung, keine Adresse)."""
        art = f"{stufe}:{type(exc).__name__}"
        if art in self._gemeldet:
            return
        self._gemeldet.add(art)
        _LOG.warning("Zählung der Zugriffe: %s fehlgeschlagen (%s); weitere Fehler dieser Art werden nicht geloggt",
                     stufe, type(exc).__name__)

    # ── Schreiben ─────────────────────────────────────────────────────────────────────────────────────

    def _abnehmen(self):
        zeilen, anlagen = self._zeilen, self._anlagen
        self._zeilen, self._anlagen, self._versionen = {}, set(), {}
        return zeilen, anlagen

    def _zuruecklegen(self, zeilen: dict, anlagen: set) -> None:
        for (tag, v), z in zeilen.items():
            ziel = self._zeilen.setdefault((tag, self._im_speicher(tag, v)), _Zeile())
            ziel.anfragen += z.anfragen
            ziel.sendungen_ok += z.sendungen_ok
            ziel.sendungen_fehler += z.sendungen_fehler
        for tag, v, art, anlage_id in anlagen:
            self._anlagen.add((tag, self._im_speicher(tag, v), art, anlage_id))

    async def schreiben(self, sitzungen) -> bool:
        """Ein Schreiblauf: Zähler addieren, neue Anlagen zählen, Hilfszeilen vergangener Tage löschen — eine
        Transaktion. Bei einem Fehler gehen die Zahlen zurück in den Speicher; ``False``."""
        zeilen, anlagen = self._abnehmen()
        geschrieben = False
        try:
            async with sitzungen() as db:
                await _schreiben(db, zeilen, anlagen)
                await db.commit()
                geschrieben = True
            return True
        except asyncio.CancelledError:
            if not geschrieben:
                self._zuruecklegen(zeilen, anlagen)
            raise
        except Exception as exc:  # noqa: BLE001 — ein Fehler beendet die Zählung nie
            if not geschrieben:
                self._zuruecklegen(zeilen, anlagen)
            self.melden("schreiben", exc)
            return False


#: Der Speicher dieses Prozesses.
ZAEHLER = Zaehler()


def _insert(db):
    dialekt = db.get_bind().dialect.name
    if dialekt == "postgresql":
        return postgresql.insert
    if dialekt == "sqlite":
        return sqlite.insert
    raise NotImplementedError(f"Upsert für {dialekt}")


def _zuordnen(vorhanden: set[str], varianten: set[str]) -> dict[str, str]:
    """Grenze der Varianten gegen die Tabelle: was es am Tag schon gibt, bleibt; Neue mit Version nur bis zur Grenze."""
    zahl = sum(1 for v in vorhanden if _hat_version(v))
    zuordnung = {}
    for v in sorted(varianten):
        if not _hat_version(v) or v in vorhanden:
            zuordnung[v] = v
        elif zahl < VERSIONEN_JE_TAG_MAX:
            zuordnung[v] = v
            zahl += 1
        else:
            zuordnung[v] = SAMMEL
    return zuordnung


async def _schreiben(db, zeilen: dict, anlagen: set) -> None:
    insert = _insert(db)
    zuordnung: dict[date, dict[str, str]] = {}
    for tag in {t for t, _ in zeilen} | {t for t, *_ in anlagen}:
        vorhanden = set((await db.execute(select(ZugriffeTag.variante).where(ZugriffeTag.tag == tag))).scalars())
        varianten = {v for t, v in zeilen if t == tag} | {v for t, v, *_ in anlagen if t == tag}
        zuordnung[tag] = _zuordnen(vorhanden, varianten)

    summen: dict[tuple[date, str], dict[str, int]] = {}

    def _summe(tag: date, v: str) -> dict[str, int]:
        return summen.setdefault((tag, zuordnung[tag][v]), dict.fromkeys(
            ("anfragen", "sendungen_ok", "sendungen_fehler", "anlagen", "anlagen_gesendet"), 0))

    for (tag, v), z in zeilen.items():
        s = _summe(tag, v)
        s["anfragen"] += z.anfragen
        s["sendungen_ok"] += z.sendungen_ok
        s["sendungen_fehler"] += z.sendungen_fehler
    for tag, v, art, anlage_id in sorted(anlagen):
        ziel = zuordnung[tag][v]
        neu = await db.execute(insert(ZugriffeAnlageTag).values(
            tag=tag, variante=ziel, art=art, anlage_id=anlage_id).on_conflict_do_nothing())
        if neu.rowcount == 1:
            _summe(tag, v)["anlagen" if art == ART_ABRUF else "anlagen_gesendet"] += 1

    for (tag, v), s in sorted(summen.items()):
        stmt = insert(ZugriffeTag).values(tag=tag, variante=v, **s)
        await db.execute(stmt.on_conflict_do_update(
            index_elements=["tag", "variante"],
            set_={k: getattr(ZugriffeTag, k) + getattr(stmt.excluded, k) for k in s}))

    await db.execute(delete(ZugriffeAnlageTag).where(ZugriffeAnlageTag.tag < heute()))


class ZaehlMiddleware:
    """Reicht jede Nachricht unverändert durch und zählt nach der Antwort (Regel 5). Reines ASGI: kein Puffern der
    Antwort, kein Eingriff in Kopf oder Körper."""

    def __init__(self, app, zaehler: Zaehler | None = None) -> None:
        self.app = app
        self.zaehler = zaehler or ZAEHLER

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api/"):
            await self.app(scope, receive, send)
            return
        status = 500   # bleibt, wenn eine Ausnahme die Antwort verhindert (ServerErrorMiddleware antwortet dann mit 500)
        halter: dict = {}
        token = _ANLAGE.set(halter)

        async def senden(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, senden)
        finally:
            _ANLAGE.reset(token)
            self.zaehler.nach_antwort(scope, status, halter.get("anlage_id"))


async def _aufgabe(sitzungen, abstand_s: float) -> None:
    while True:
        await asyncio.sleep(abstand_s)
        await ZAEHLER.schreiben(sitzungen)


@asynccontextmanager
async def hintergrund(sitzungen=None, abstand_s: float = SCHREIB_ABSTAND_S):
    """Für die Dauer des ``lifespan`` (ein Aufruf in ``main.py``): beim Start ein Lauf (löscht Hilfszeilen vergangener
    Tage, auch nach einem Stillstand), dann alle ``abstand_s`` Sekunden, beim Herunterfahren ein letzter. Die Aufgabe
    wird ausgegeben. ``sitzungen`` und ``abstand_s`` nur für Tests."""
    if sitzungen is None:
        from core.database import async_session as sitzungen
    await ZAEHLER.schreiben(sitzungen)
    aufgabe = asyncio.create_task(_aufgabe(sitzungen, abstand_s), name="zugriffe-zaehler")
    try:
        yield aufgabe
    finally:
        aufgabe.cancel()
        with suppress(asyncio.CancelledError):
            await aufgabe
        await ZAEHLER.schreiben(sitzungen)
