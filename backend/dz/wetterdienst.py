"""Öffentliche Reihen des Deutschen Wetterdienstes — «Community-Site: Neu», Schritt A6 (Gernot 11.12.2026: «Ja, täglich,
ohne Handgriff»).

**Quelle** (gemessen am 11.12.2026): die Gebietsmittel je Monat unter :data:`ADRESSE`, Sonnenscheindauer
(``sunshine_duration/regional_averages_sd_MM.txt``) und Lufttemperatur (``air_temperature_mean/regional_averages_tm_MM.txt``),
je zwölf Dateien (eine je Kalendermonat). Lizenz CC BY 4.0. Format: Zeile 1 Text mit «erstellt am: JJJJMMTT» (Stand der
Quelle), Zeile 2 ``Jahr;Monat;<17 Spalten>;``, dann je Jahr eine Zeile; Werte mit Leerzeichen, Zeilenende ``;``,
Zeichensatz Latin-1; der laufende Monat fehlt, bis er vorbei ist.

**Zuordnung an einer Stelle** (:data:`SPALTE_JE_REGION`, :func:`spalte_fuer`): jedes Land mit eigener Spalte → seine
Spalte · BE → «Brandenburg/Berlin» · HH und HB → «Niedersachsen/Hamburg/Bremen» (gemeinsame Reihe, so benannt) · ohne
Region → «Deutschland» · AT, CH, IT, XX und alles andere → keine Reihe.

**Zwei Tabellen** an ``core.database.Base`` (entstehen mit ``create_all`` beim Start; ``models.py`` bleibt unberührt):
``oeffentliche_reihen`` (eine Zeile je Quelle · Reihe · Region · Jahr · Monat, ab :data:`AB_JAHR`) und
``oeffentliche_quellen`` (eine Zeile je Quelle: Stand, zuletzt abgerufen, zuletzt geprüft, letzter Fehler).

**Abruf** (:func:`abrufen`) mit einsetzbarem Lader (Adresse → Inhalt): erst eine Datei; trägt sie den gespeicherten Stand,
endet der Abruf. Sonst alle 24, und erst wenn alle gelesen und geprüft sind (:func:`lesen`), schreibt **eine** Transaktion
neue und geänderte Werte und den Stand. Schlägt etwas fehl, bleiben die Werte; die Quelle trägt «zuletzt geprüft» und den
Fehler. Der Vorgabe-Lader nutzt httpx mit dessen eigener Kennung — kein Name des Projekts, keine Adresse, keine Daten
einer Anlage in der Anfrage; ohne Weiterleitungen, je Datei :data:`ZEITGRENZE_S` Sekunden.

**Hintergrund** (:func:`hintergrund`, ein Aufruf im ``lifespan``): wartet nach dem Start :data:`WARTEN_NACH_START_S`,
ruft ab, wenn die Quelle nie oder vor mehr als 24 Stunden geprüft wurde, und sieht danach stündlich nach. Der Zeitpunkt
der letzten Prüfung steht in der Tabelle — ein Neustart löst keinen zweiten Abruf am selben Tag aus. Ein Fehler beendet die
Aufgabe nie. Schalter ``DZ_WETTERDIENST_ABRUF`` (Umgebung; Vorgabe an, ``aus`` startet nichts) — Tests, Gate,
Nachmessung und der lokale Server für Bilder laufen mit ``aus``.

**Lesen** (:func:`lade_reihen`): einmal geladen und gehalten; ein erfolgreicher Abruf verwirft den gehaltenen Stand. Keine
Route löst einen Abruf aus und keine wartet auf einen. Das Mittel 1991–2020 je Region, Kalendermonat und Reihe, «Prozent
des Mittels» (über mehrere Monate Σ Stunden ÷ Σ Mittel) und die Abweichung der Temperatur (nur je Monat) entstehen hier,
mit den Formeln aus ``kennzahlen.py``. Werte der Reihe tragen nie ``n`` oder ``status`` der Antwortform (Regel 9: eine
öffentliche Reihe steht als eigene Zahl mit Quelle und Stand, nie mit Werten aus Anlagen verrechnet).
"""

from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Awaitable, Callable, Iterable

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Date, DateTime, Float, Integer, String, Text, UniqueConstraint, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base
from dz import antwort
from dz.kennzahlen import abweichung, mittel_der_jahre, prozent_von

_LOG = logging.getLogger("uvicorn.error")

QUELLE = "dwd_gebietsmittel"
NAME = "Deutscher Wetterdienst"
LIZENZ = "CC BY 4.0"
#: Adresse der Reihe (Verzeichnis der Monatswerte der Gebietsmittel).
ADRESSE = "https://opendata.dwd.de/climate_environment/CDC/regional_averages_DE/monthly/"

SONNENSCHEIN, TEMPERATUR = "sonnenschein", "temperatur"
#: Reihe → (Verzeichnis, Kürzel im Dateinamen).
REIHEN: dict[str, tuple[str, str]] = {
    SONNENSCHEIN: ("sunshine_duration", "sd"),
    TEMPERATUR: ("air_temperature_mean", "tm"),
}

DEUTSCHLAND = "Deutschland"
#: Die 17 Spalten der Quelle, in ihrer Reihenfolge.
SPALTEN: tuple[str, ...] = (
    "Brandenburg/Berlin", "Brandenburg", "Baden-Wuerttemberg", "Bayern", "Hessen", "Mecklenburg-Vorpommern",
    "Niedersachsen", "Niedersachsen/Hamburg/Bremen", "Nordrhein-Westfalen", "Rheinland-Pfalz", "Schleswig-Holstein",
    "Saarland", "Sachsen", "Sachsen-Anhalt", "Thueringen/Sachsen-Anhalt", "Thueringen", DEUTSCHLAND,
)
#: Region der Seite → Spalte der Quelle. Fehlt eine Region hier, hat sie keine Reihe (AT, CH, IT, XX).
SPALTE_JE_REGION: dict[str, str] = {
    "BW": "Baden-Wuerttemberg", "BY": "Bayern", "BB": "Brandenburg", "BE": "Brandenburg/Berlin", "HB":
    "Niedersachsen/Hamburg/Bremen", "HE": "Hessen", "HH": "Niedersachsen/Hamburg/Bremen", "MV": "Mecklenburg-Vorpommern",
    "NI": "Niedersachsen", "NW": "Nordrhein-Westfalen", "RP": "Rheinland-Pfalz", "SH": "Schleswig-Holstein",
    "SL": "Saarland", "SN": "Sachsen", "ST": "Sachsen-Anhalt", "TH": "Thueringen",
}
#: Regionen, deren Reihe sie mit anderen teilen (gemeinsame Reihe, so benannt).
GEMEINSAM: frozenset[str] = frozenset({"BE", "HB", "HH"})
#: Die 13 Länder mit eigener Reihe.
EIGENE: tuple[str, ...] = tuple(sorted(r for r in SPALTE_JE_REGION if r not in GEMEINSAM))

#: Gespeichert ab diesem Jahr (Bezugszeitraum und alles, was die Seite zeigt).
AB_JAHR = 1991
#: Bezugszeitraum des Mittels (erstes und letztes Jahr).
BEZUG = (1991, 2020)

ZEITGRENZE_S = 20.0
WARTEN_NACH_START_S = 30.0
PRUEF_ABSTAND_S = 3600.0
ABRUF_NACH = timedelta(hours=24)

_ERSTELLT = re.compile(r"erstellt am:\s*(\d{8})")

Lader = Callable[[str], Awaitable[bytes]]


# ── Tabellen ───────────────────────────────────────────────────────────────────────────────────────────


class OeffentlicheReihe(Base):
    """Ein Monatswert einer öffentlichen Reihe (Region wie die Spalte der Quelle)."""

    __tablename__ = "oeffentliche_reihen"
    __table_args__ = (UniqueConstraint("quelle", "reihe", "region", "jahr", "monat", name="uq_oeffentliche_reihen"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    quelle: Mapped[str] = mapped_column(String(40))
    reihe: Mapped[str] = mapped_column(String(20))
    region: Mapped[str] = mapped_column(String(40))
    jahr: Mapped[int] = mapped_column(Integer)
    monat: Mapped[int] = mapped_column(Integer)
    wert: Mapped[float] = mapped_column(Float)
    abgerufen_am: Mapped[datetime] = mapped_column(DateTime)


class OeffentlicheQuelle(Base):
    """Eine Zeile je Quelle: Stand der Quelle («erstellt am»), zuletzt erfolgreich abgerufen, zuletzt geprüft, letzter
    Fehler (``None`` nach einer erfolgreichen Prüfung)."""

    __tablename__ = "oeffentliche_quellen"

    quelle: Mapped[str] = mapped_column(String(40), primary_key=True)
    stand: Mapped[date | None] = mapped_column(Date, nullable=True)
    zuletzt_abgerufen: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    zuletzt_geprueft: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    letzter_fehler: Mapped[str | None] = mapped_column(Text, nullable=True)


# ── Zuordnung ──────────────────────────────────────────────────────────────────────────────────────────


def spalte_fuer(region: str | None) -> str | None:
    """Die Spalte der Quelle für eine Region der Seite; ohne Region «Deutschland»; ``None``: keine Reihe."""
    if region is None:
        return DEUTSCHLAND
    return SPALTE_JE_REGION.get(region)


def reihe_ausgabe(region: str | None) -> dict:
    """Welche Reihe eine Region hat: ``reihe`` (Name der Spalte), ``gemeinsam`` und ``ohne_reihe``."""
    spalte = spalte_fuer(region)
    return {"reihe": spalte, "gemeinsam": region in GEMEINSAM, "ohne_reihe": spalte is None}


# ── Lesen und Prüfen einer Datei ───────────────────────────────────────────────────────────────────────


class Pruefungsfehler(ValueError):
    """Eine Datei der Quelle hat nicht die erwartete Form."""


def adressen() -> list[tuple[str, int, str]]:
    """Die 24 Dateien: (Reihe, Kalendermonat, Adresse) — Sonnenschein Januar zuerst."""
    return [(reihe, monat, f"{ADRESSE}{verzeichnis}/regional_averages_{kurz}_{monat:02d}.txt")
            for reihe, (verzeichnis, kurz) in REIHEN.items() for monat in range(1, 13)]


def stand_aus(inhalt: bytes) -> date:
    """Der Stand der Quelle aus Zeile 1 («erstellt am: JJJJMMTT»)."""
    erste = inhalt.decode("latin-1").split("\n", 1)[0]
    treffer = _ERSTELLT.search(erste)
    if treffer is None:
        raise Pruefungsfehler("Kopfzeile ohne «erstellt am»")
    try:
        return datetime.strptime(treffer.group(1), "%Y%m%d").date()
    except ValueError:
        raise Pruefungsfehler("Kopfzeile: «erstellt am» ist kein Datum") from None


def _spalten_index(zeile: str) -> dict[str, int]:
    kopf = [k.strip() for k in zeile.split(";")]
    if kopf[:2] != ["Jahr", "Monat"]:
        raise Pruefungsfehler("Zeile 2 beginnt nicht mit «Jahr;Monat»")
    index = {name: i for i, name in enumerate(kopf) if i >= 2 and name}
    fehlt = [s for s in SPALTEN if s not in index]
    if fehlt:
        raise Pruefungsfehler(f"Spalte fehlt: {', '.join(fehlt)}")
    return index


def _zahl(text: str, wo: str) -> float:
    try:
        return float(text)
    except ValueError:
        raise Pruefungsfehler(f"{wo}: kein Zahlenwert") from None


def lesen(inhalt: bytes, monat: int) -> tuple[date, dict[tuple[str, int], float]]:
    """Eine Datei lesen und prüfen: Stand und ``{(Spalte, Jahr): Wert}`` ab :data:`AB_JAHR`.

    Geprüft: Kopfzeile mit «erstellt am», Zeile 2 mit allen 17 Spalten dem Namen nach, Monat jeder Zeile gleich dem Monat
    der Datei, Werte sind Zahlen, im Bezugszeitraum fehlt kein Wert. Ein leeres Feld nach dem Bezugszeitraum ist kein
    Wert (nichts gespeichert); der laufende Monat fehlt, bis er vorbei ist.
    """
    zeilen = inhalt.decode("latin-1").splitlines()
    if len(zeilen) < 2:
        raise Pruefungsfehler("Datei ohne Kopf")
    stand = stand_aus(inhalt)
    index = _spalten_index(zeilen[1])
    werte: dict[tuple[str, int], float] = {}
    for nr, zeile in enumerate(zeilen[2:], start=3):
        if not zeile.strip():
            continue
        teile = [t.strip() for t in zeile.split(";")]
        if len(teile) < 2 or not teile[0].isdigit() or not teile[1].isdigit():
            raise Pruefungsfehler(f"Zeile {nr}: ohne Jahr und Monat")
        jahr, monat_der_zeile = int(teile[0]), int(teile[1])
        if monat_der_zeile != monat:
            raise Pruefungsfehler(f"Zeile {nr}: Monat {monat_der_zeile} in der Datei des Monats {monat}")
        if jahr < AB_JAHR:
            continue
        for spalte in SPALTEN:
            i = index[spalte]
            text = teile[i] if i < len(teile) else ""
            if text:
                werte[(spalte, jahr)] = _zahl(text, f"Zeile {nr}, {spalte}")
    luecken = [(s, j) for s in SPALTEN for j in range(BEZUG[0], BEZUG[1] + 1) if (s, j) not in werte]
    if luecken:
        s, j = luecken[0]
        raise Pruefungsfehler(f"Lücke im Bezugszeitraum: {s} {j}-{monat:02d} (und {len(luecken) - 1} weitere)")
    return stand, werte


# ── Abruf ──────────────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Ergebnis:
    """Ausgang eines Abrufs: ``neu`` (geschrieben), ``unveraendert`` (gleicher Stand) oder ``fehler``."""

    ausgang: str
    anfragen: int
    stand: date | None = None
    neu: int = 0
    geaendert: int = 0
    fehler: str | None = None


async def _vorgabe_lader(adresse: str) -> bytes:
    """Eine Datei über httpx (eigene Kennung von httpx, ohne Weiterleitungen, :data:`ZEITGRENZE_S`)."""
    import httpx

    async with httpx.AsyncClient(timeout=ZEITGRENZE_S, follow_redirects=False) as client:
        antwort = await client.get(adresse)
        antwort.raise_for_status()   # auch eine Weiterleitung ist ein Fehler
        return antwort.content


def _jetzt() -> datetime:
    """Jetzt in UTC, ohne Zeitzone (wie die übrigen Zeitstempel des Servers)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _quelle(db: AsyncSession) -> OeffentlicheQuelle:
    zeile = await db.get(OeffentlicheQuelle, QUELLE)
    if zeile is None:
        zeile = OeffentlicheQuelle(quelle=QUELLE)
        db.add(zeile)
    return zeile


async def _alle_lesen(lader: Lader, erste: bytes) -> tuple[date, dict[tuple[str, str, int, int], float], int]:
    """Alle 24 Dateien laden und prüfen (die erste ist schon geladen); alle müssen denselben Stand tragen."""
    werte: dict[tuple[str, str, int, int], float] = {}
    staende: set[date] = set()
    anfragen = 0
    for nr, (reihe, monat, adresse) in enumerate(adressen()):
        if nr == 0:
            inhalt = erste
        else:
            inhalt = await lader(adresse)
            anfragen += 1
        try:
            stand, je = lesen(inhalt, monat)
        except Pruefungsfehler as fehler:
            raise Pruefungsfehler(f"{REIHEN[reihe][1]}_{monat:02d}: {fehler}") from None
        staende.add(stand)
        for (spalte, jahr), w in je.items():
            werte[(reihe, spalte, jahr, monat)] = w
    if len(staende) != 1:
        raise Pruefungsfehler(f"Die Dateien tragen verschiedene Stände ({len(staende)})")
    return staende.pop(), werte, anfragen


async def _schreiben(db: AsyncSession, werte: dict[tuple[str, str, int, int], float], jetzt: datetime) -> tuple[int, int]:
    """Neue und geänderte Werte in die offene Transaktion legen (je eine Sammelanweisung); (neu, geändert)."""
    t = OeffentlicheReihe
    vorhanden = {(r, s, j, m): (i, w) for i, r, s, j, m, w in (await db.execute(
        select(t.id, t.reihe, t.region, t.jahr, t.monat, t.wert).where(t.quelle == QUELLE))).all()}
    neu = [{"quelle": QUELLE, "reihe": r, "region": s, "jahr": j, "monat": m, "wert": w, "abgerufen_am": jetzt}
           for (r, s, j, m), w in werte.items() if (r, s, j, m) not in vorhanden]
    geaendert = [{"id": vorhanden[k][0], "wert": w, "abgerufen_am": jetzt}
                 for k, w in werte.items() if k in vorhanden and vorhanden[k][1] != w]
    if neu:
        await db.execute(insert(t), neu)
    if geaendert:
        await db.execute(update(t), geaendert)
    return len(neu), len(geaendert)


async def abrufen(db: AsyncSession, lader: Lader | None = None) -> Ergebnis:
    """Die Reihen abrufen — alles oder nichts (Docstring des Moduls). ``lader`` nur für Tests und das Werkzeug
    ``tools/dz_wetter_laden.py``; ohne ihn der Vorgabe-Lader über das Netz."""
    lader = lader or _vorgabe_lader
    jetzt = _jetzt()
    anfragen = 0
    try:
        quelle = await _quelle(db)
        gespeichert = quelle.stand
        erste = await lader(adressen()[0][2])
        anfragen = 1
        stand = stand_aus(erste)
        if stand == gespeichert:
            quelle.zuletzt_geprueft = jetzt
            quelle.letzter_fehler = None
            await db.commit()
            return Ergebnis("unveraendert", anfragen, stand)
        stand, werte, weitere = await _alle_lesen(lader, erste)
        anfragen += weitere
        neu, geaendert = await _schreiben(db, werte, jetzt)
        quelle.stand = stand
        quelle.zuletzt_abgerufen = jetzt
        quelle.zuletzt_geprueft = jetzt
        quelle.letzter_fehler = None
        await db.commit()
    except asyncio.CancelledError:
        await db.rollback()
        raise
    except Exception as fehler:  # noqa: BLE001 — jeder Fehler bleibt an der Quelle stehen, die Werte bleiben
        await db.rollback()
        text = f"{type(fehler).__name__}: {fehler}"[:500]
        quelle = await _quelle(db)
        quelle.zuletzt_geprueft = jetzt
        quelle.letzter_fehler = text
        await db.commit()
        _LOG.warning("Wetterdienst: Abruf fehlgeschlagen (%s)", text)
        return Ergebnis("fehler", anfragen, fehler=text)
    verwerfen()
    _LOG.info("Wetterdienst: Stand %s gespeichert (%d neu, %d geändert)", stand.isoformat(), neu, geaendert)
    return Ergebnis("neu", anfragen, stand, neu, geaendert)


# ── Hintergrund ────────────────────────────────────────────────────────────────────────────────────────


class _Einstellung(BaseSettings):
    dz_wetterdienst_abruf: str = "an"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


def abruf_an() -> bool:
    """``DZ_WETTERDIENST_ABRUF`` (Vorgabe an); ``aus`` schaltet den täglichen Abruf ab."""
    return _Einstellung().dz_wetterdienst_abruf.strip().lower() != "aus"


async def faellig(db: AsyncSession) -> bool:
    """Nie geprüft oder vor mehr als 24 Stunden."""
    quelle = await db.get(OeffentlicheQuelle, QUELLE)
    return quelle is None or quelle.zuletzt_geprueft is None or _jetzt() - quelle.zuletzt_geprueft > ABRUF_NACH


async def _aufgabe(sitzungen, lader: Lader | None, warten_s: float, abstand_s: float) -> None:
    await asyncio.sleep(warten_s)
    while True:
        try:
            async with sitzungen() as db:
                if await faellig(db):
                    await abrufen(db, lader)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — ein Fehler beendet die Aufgabe nie
            _LOG.exception("Wetterdienst: Prüfung fehlgeschlagen")
        await asyncio.sleep(abstand_s)


@asynccontextmanager
async def hintergrund(sitzungen=None, lader: Lader | None = None, warten_s: float = WARTEN_NACH_START_S,
                      abstand_s: float = PRUEF_ABSTAND_S):
    """Die tägliche Aufgabe für die Dauer des ``lifespan`` (ein Aufruf in ``main.py``). Mit ``aus`` startet nichts; die
    Aufgabe (oder ``None``) wird ausgegeben. ``sitzungen``, ``lader`` und die Zeiten nur für Tests."""
    aufgabe = None
    if abruf_an():
        if sitzungen is None:
            from core.database import async_session as sitzungen
        aufgabe = asyncio.create_task(_aufgabe(sitzungen, lader, warten_s, abstand_s), name="wetterdienst")
    else:
        _LOG.info("Wetterdienst: täglicher Abruf aus (DZ_WETTERDIENST_ABRUF=aus)")
    try:
        yield aufgabe
    finally:
        if aufgabe is not None:
            aufgabe.cancel()
            with suppress(asyncio.CancelledError):
                await aufgabe


# ── Lesen: die gehaltenen Reihen ───────────────────────────────────────────────────────────────────────


def _r1(x: float) -> float:
    """Stunden, Grad und Mittel mit einer Stelle, wie die Seite sie zeigt — über die eine Rundung (``antwort._runden``,
    kaufmännisch; Schritt A7)."""
    return antwort._runden(x, 1)


def _r0(x: float) -> int:
    """Prozent des Mittels ganzzahlig (``antwort._runden``)."""
    return antwort._runden(x, 0)


@dataclass
class Reihen:
    """Die gespeicherten Werte (``{(Reihe, Spalte, Jahr, Monat): Wert}``) und der Stand der Quelle."""

    werte: dict[tuple[str, str, int, int], float]
    stand: date | None
    abgerufen: datetime | None
    _mittel: dict[tuple[str, str, int], float | None] = field(default_factory=dict)

    @property
    def status(self) -> str:
        """``ok`` mit gespeicherten Werten, sonst ``fehlt``."""
        return "ok" if self.werte else "fehlt"

    def quelle(self) -> dict:
        """Block ``quelle`` jeder Antwort mit einer Reihe."""
        return {"name": NAME, "lizenz": LIZENZ, "adresse": ADRESSE,
                "stand": self.stand.isoformat() if self.stand else None,
                "abgerufen": self.abgerufen.replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
                if self.abgerufen else None,
                "status": self.status}

    def wert(self, reihe: str, spalte: str, m: tuple[int, int]) -> float | None:
        return self.werte.get((reihe, spalte, m[0], m[1]))

    def mittel(self, reihe: str, spalte: str, monat: int) -> float | None:
        """Mittel 1991–2020 des Kalendermonats (``None``, wenn ein Jahr des Bezugszeitraums fehlt)."""
        schluessel = (reihe, spalte, monat)
        if schluessel not in self._mittel:
            werte = [self.werte.get((reihe, spalte, j, monat)) for j in range(BEZUG[0], BEZUG[1] + 1)]
            self._mittel[schluessel] = None if any(w is None for w in werte) else mittel_der_jahre(werte)
        return self._mittel[schluessel]

    def hat_monat(self, m: tuple[int, int]) -> bool:
        """Führt die Reihe (Sonnenschein, «Deutschland») einen Wert für den Monat? Alle Spalten tragen dieselben Monate."""
        return (SONNENSCHEIN, DEUTSCHLAND, m[0], m[1]) in self.werte

    def sonnenschein_im_monat(self, spalte: str | None, m: tuple[int, int]) -> dict | None:
        """Stunden, Mittel und Prozent des Mittels für einen Monat; ``None`` ohne Reihe oder Wert."""
        if spalte is None:
            return None
        w, mittel = self.wert(SONNENSCHEIN, spalte, m), self.mittel(SONNENSCHEIN, spalte, m[1])
        if w is None or not mittel:
            return None
        return {"stunden": _r1(w), "mittel": _r1(mittel), "prozent": _r0(prozent_von(w, mittel))}

    def temperatur_im_monat(self, spalte: str | None, m: tuple[int, int]) -> dict | None:
        """Temperatur, Mittel und Abweichung (Wert − Mittel) für einen Monat; ``None`` ohne Reihe oder Wert."""
        if spalte is None:
            return None
        w, mittel = self.wert(TEMPERATUR, spalte, m), self.mittel(TEMPERATUR, spalte, m[1])
        if w is None or mittel is None:
            return None
        return {"grad": _r1(w), "mittel": _r1(mittel), "abweichung": _r1(abweichung(w, mittel))}

    def sonnenschein_ueber(self, spalte: str | None, monate: Iterable[tuple[int, int]]) -> dict | None:
        """Σ Stunden, Σ Mittel und Prozent (Σ Stunden ÷ Σ Mittel) über die Monate, für die die Reihe Werte führt; dazu,
        welche Monate gezählt sind. ``None`` ohne Reihe oder ohne einen Monat mit Wert."""
        if spalte is None:
            return None
        gezaehlt = [m for m in monate
                    if self.wert(SONNENSCHEIN, spalte, m) is not None and self.mittel(SONNENSCHEIN, spalte, m[1])]
        if not gezaehlt:
            return None
        stunden = sum(self.wert(SONNENSCHEIN, spalte, m) for m in gezaehlt)
        mittel = sum(self.mittel(SONNENSCHEIN, spalte, m[1]) for m in gezaehlt)
        return {"stunden": _r1(stunden), "mittel": _r1(mittel), "prozent": _r0(prozent_von(stunden, mittel)),
                "monate_gezaehlt": len(gezaehlt), "von": "%04d-%02d" % gezaehlt[0], "bis": "%04d-%02d" % gezaehlt[-1]}


_gehalten: Reihen | None = None
_sperre = asyncio.Lock()


async def _laden(db: AsyncSession) -> Reihen:
    quelle = await db.get(OeffentlicheQuelle, QUELLE)
    zeilen = (await db.execute(select(OeffentlicheReihe.reihe, OeffentlicheReihe.region, OeffentlicheReihe.jahr,
                                      OeffentlicheReihe.monat, OeffentlicheReihe.wert)
                               .where(OeffentlicheReihe.quelle == QUELLE))).all()
    return Reihen(werte={(r, s, j, m): w for r, s, j, m, w in zeilen},
                  stand=quelle.stand if quelle else None, abgerufen=quelle.zuletzt_abgerufen if quelle else None)


async def lade_reihen(db: AsyncSession) -> Reihen:
    """Die gehaltenen Reihen oder frisch geladene (nach einem erfolgreichen Abruf). Löst nie einen Abruf aus."""
    global _gehalten
    async with _sperre:
        if _gehalten is None:
            _gehalten = await _laden(db)
        return _gehalten


def verwerfen() -> None:
    """Den gehaltenen Stand verwerfen (nach einem erfolgreichen Abruf; Tests)."""
    global _gehalten
    _gehalten = None
