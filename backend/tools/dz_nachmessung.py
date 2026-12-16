"""Nachmessung an der Kopie des Bestands — «Community-Site: Neu» (Schritt A1, erweitert in A2b, A3 und A4, 10.12.2026).

Läuft **nur** gegen die lokale PostgreSQL-Kopie (Zugang ``~/.config/eedc-community-kopie/zugang.env``,
Start ``bash ~/claude/eedc-werkzeug/community-kopie/kopie-ziehen.sh start``). Die Kennungen der Kopie sind
Zufallswerte; das Werkzeug gibt trotzdem keine aus (Ausgabe und Aufnahme tragen ``<kennung:Nummer>``).
Die Routen werden im Prozess über ASGI gerufen (kein Port, kein Lifespan — also kein ``create_all`` und
keine Migration an der Kopie); gelesen wird nur.

Aufruf (in ``backend/``, mit ``backend/venv``)::

    python -m tools.dz_nachmessung alt-aufnehmen     # alle alten GET-Routen aufnehmen (am unveränderten Stand)
    python -m tools.dz_nachmessung alt-vergleichen   # dieselben Aufrufe noch einmal, bytegleich vergleichen
    python -m tools.dz_nachmessung dz                # die dz-Routen über das Raster ihrer Filterwerte

**alt-aufnehmen / alt-vergleichen.** Die Liste der Aufrufe steht unten (:func:`_alte_aufrufe`); Routen mit
Kennung laufen an fünf fest gewählten Anlagen (Stelle 1, ¼, ½, ¾ und letzte in der Reihenfolge der
Nummern). Verglichen wird Status, Inhaltstyp und Rumpf, bytegleich — mit einer Ausnahme: vier Routen
schreiben die Uhrzeit des Aufrufs als ``"stand"`` in die Antwort (``api/statistics.py``); dieser eine Wert
wird vor dem Vergleich durch ``<jetzt>`` ersetzt (die Zahl der Ersetzungen steht in der Ausgabe). Mehrere
Routen rechnen ab «heute» (laufender Monat, Fenster); deshalb gilt eine Aufnahme nur am Tag ihres Entstehens.
Seit dem Umschalten (Schritt A8) stehen nur die Routen der App in der Liste (``/api/…`` außer ``/api/dz/…``); eine
Aufnahme von vor dem Umschalten trägt auch Seite und Dateien der alten Oberfläche — die vergleicht das Werkzeug nicht
und nennt ihre Zahl. Ablage: ``~/claude/eedc-werkzeug-daten/community-kopie/alt-aufnahme-<Datum>.json`` (außerhalb des Repos).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import statistics
import sys
from datetime import date
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent.parent
_ZUGANG = Path.home() / ".config" / "eedc-community-kopie" / "zugang.env"
_ABLAGE = Path.home() / "claude" / "eedc-werkzeug-daten" / "community-kopie"
_KOPIE_ADRESSE = "@127.0.0.1:55432/"
_START_HINWEIS = "bash ~/claude/eedc-werkzeug/community-kopie/kopie-ziehen.sh start"

#: Anfang der Routen der Seite (seit dem Umschalten, Schritt A8, fest unter ``/api/dz/…``).
ROUTEN = "/api/dz"

_STAND_MUSTER = re.compile(rb'"stand":"\d{4}-\d{2}-\d{2}T[0-9:.]+Z"')
_KENNUNG_MUSTER = re.compile(rb"[0-9a-f]{64}")


class KopieFehlt(RuntimeError):
    """Die Kopie läuft nicht oder der Zugang fehlt."""


def _zugang_setzen() -> str:
    """``DATABASE_URL`` aus dem Zugang der Kopie setzen — **vor** dem ersten Import von ``core``."""
    if not _ZUGANG.is_file():
        raise KopieFehlt(f"Zugang der Kopie fehlt ({_ZUGANG}).")
    werte = {}
    for zeile in _ZUGANG.read_text().splitlines():
        if "=" in zeile and not zeile.lstrip().startswith("#"):
            schluessel, _, wert = zeile.partition("=")
            werte[schluessel.strip()] = wert.strip()
    url = werte.get("DATABASE_URL", "")
    if _KOPIE_ADRESSE not in url:
        raise KopieFehlt("DATABASE_URL des Zugangs zeigt nicht auf die lokale Kopie (127.0.0.1:55432).")
    os.environ["DATABASE_URL"] = url
    os.environ["DZ_WETTERDIENST_ABRUF"] = "aus"   # Schritt A6: die Nachmessung ruft nie den Wetterdienst
    if str(_BACKEND) not in sys.path:
        sys.path.insert(0, str(_BACKEND))
    return url


async def _kopie_pruefen(engine) -> None:
    from sqlalchemy import text

    try:
        async with engine.connect() as conn:
            await conn.execute(text("select 1"))
    except Exception as fehler:  # noqa: BLE001 — jede Verbindungsart meldet anders
        raise KopieFehlt(f"Kopie nicht erreichbar ({type(fehler).__name__}).") from None


# ── Kennungen: nie ausgeben ──────────────────────────────────────────────────────────────────────


async def _kennungen(engine) -> tuple[dict[bytes, int], list[tuple[int, str]]]:
    """``{kennung: anlage_id}`` (Eintrag und Aliasse) und die fünf fest gewählten Anlagen."""
    from sqlalchemy import text

    async with engine.connect() as conn:
        anlagen = (await conn.execute(text("select id, anlage_hash from anlagen order by id"))).all()
        aliase = (await conn.execute(text("select anlage_id, alias_hash from anlage_aliase"))).all()
    zuordnung = {h.encode(): aid for aid, h in anlagen}
    zuordnung.update({h.encode(): aid for aid, h in aliase})
    n = len(anlagen)
    stellen = sorted({0, n // 4, n // 2, (3 * n) // 4, n - 1})
    gewaehlt = [(anlagen[i][0], anlagen[i][1]) for i in stellen]
    return zuordnung, gewaehlt


def _maskieren(rumpf: bytes, zuordnung: dict[bytes, int]) -> tuple[bytes, int]:
    """Kennungen durch ``<kennung:Nummer>`` ersetzen, ``"stand"`` durch ``<jetzt>``; Zahl der Stände."""
    rumpf = _KENNUNG_MUSTER.sub(
        lambda m: b"<kennung:%s>" % str(zuordnung.get(m.group(0), "?")).encode(), rumpf
    )
    rumpf, staende = _STAND_MUSTER.subn(b'"stand":"<jetzt>"', rumpf)
    return rumpf, staende


# ── Liste der alten Aufrufe ──────────────────────────────────────────────────────────────────────


async def _alte_aufrufe(engine, gewaehlt: list[tuple[int, str]]) -> list[tuple[str, str]]:
    """``[(Schlüssel ohne Kennung, URL)]`` — jede bestehende GET-Route, Parameter fest gewählt."""
    from sqlalchemy import text

    async with engine.connect() as conn:
        regionen = [r for (r,) in (await conn.execute(text("select distinct region from anlagen order by 1"))).all()]

    aufrufe: list[tuple[str, str]] = []

    def dazu(url: str, schluessel: str | None = None) -> None:
        aufrufe.append((schluessel or url, url))

    dazu("/api/health")
    for pfad in ("", "/verfuegbare-monate", "/regionen"):
        dazu(f"/api/stats{pfad}")
    monate = [(2019, 11), (2025, 11), (2026, 6), (2026, 10), (2026, 11), (2026, 12)]
    for jahr, monat in monate:
        dazu(f"/api/stats/monat/{jahr}/{monat}")
        dazu(f"/api/benchmark/monat/{jahr}/{monat}")
    dazu("/api/benchmark/monat/2026/13")
    for kwp, region in ((10, "NW"), (5.5, "BY"), (25, "XX"), (100, "AT")):
        dazu(f"/api/benchmark/vergleich?kwp={kwp}&region={region}")
    zeitraeume = (
        "zeitraum=letzter_monat", "zeitraum=letzte_12_monate", "zeitraum=letztes_vollstaendiges_jahr",
        "zeitraum=seit_installation", "zeitraum=jahr&jahr=2025", "zeitraum=monat&jahr=2026&monat=10",
    )
    for nr, (aid, kennung) in enumerate(gewaehlt, start=1):
        for z in zeitraeume:
            dazu(f"/api/benchmark/anlage/{kennung}?{z}", f"/api/benchmark/anlage/<anlage {nr}>?{z}")
    for pfad in ("global", "global/totals", "regional", "monthly-averages",
                 "monthly-averages?monate=1", "monthly-averages?monate=24", "monthly-averages?monate=60"):
        dazu(f"/api/statistics/{pfad}")
    for region in [*regionen, "ZZ"]:
        dazu(f"/api/statistics/regional/{region}")
    for metrik in ("kwp", "spez_ertrag", "speicher_kwh", "autarkie", "neigung", "unbekannt"):
        dazu(f"/api/statistics/distributions/{metrik}")
    kategorien = ("spez_ertrag", "autarkie", "speicher_effizienz", "jaz", "eauto_pv_anteil")
    for kat in kategorien:
        dazu(f"/api/statistics/rankings/{kat}")
        dazu(f"/api/statistics/rankings/{kat}?limit=50")
        for nr, (aid, kennung) in enumerate(gewaehlt, start=1):
            dazu(f"/api/statistics/rankings/{kat}?anlage_hash={kennung}",
                 f"/api/statistics/rankings/{kat}?anlage_hash=<anlage {nr}>")
    dazu("/api/statistics/rankings/unbekannt")
    for pfad in ("speicher/by-class", "waermepumpe/by-region", "waermepumpe/by-art", "eauto/by-usage"):
        dazu(f"/api/components/{pfad}")
    for periode in ("degradation", "12_monate", "24_monate", "gesamt", "unbekannt"):
        dazu(f"/api/trends/{periode}")
    # Seit dem Umschalten (Schritt A8) gehören Seite, Dateien und Catch-all der neuen Oberfläche — sie stehen nicht mehr
    # in der Liste (geprüft in tests/test_dz_wurzel.py und tests/test_spa_catchall.py).
    return aufrufe


def ist_alte_route(schluessel: str) -> bool:
    """Ein Aufruf einer Route der App (``/api/…`` außer den Routen der Seite unter ``/api/dz/…``)."""
    return schluessel.startswith("/api/") and not schluessel.startswith(ROUTEN + "/")


async def _rufen(app, aufrufe, zuordnung) -> tuple[list[dict], int]:
    import httpx

    ergebnisse = []
    staende_gesamt = 0
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://kopie") as client:
        for schluessel, url in aufrufe:
            antwort = await client.get(url)
            rumpf, staende = _maskieren(antwort.content, zuordnung)
            staende_gesamt += staende
            ergebnisse.append({
                "schluessel": schluessel,
                "status": antwort.status_code,
                "inhaltstyp": antwort.headers.get("content-type", ""),
                "sha256": hashlib.sha256(rumpf).hexdigest(),
                "laenge": len(rumpf),
            })
    return ergebnisse, staende_gesamt


def _ablage_heute() -> Path:
    return _ABLAGE / f"alt-aufnahme-{date.today().isoformat()}.json"


async def _alt(modus: str) -> int:
    _zugang_setzen()
    from core.database import engine
    import main

    await _kopie_pruefen(engine)
    zuordnung, gewaehlt = await _kennungen(engine)
    aufrufe = await _alte_aufrufe(engine, gewaehlt)
    ergebnisse, staende = await _rufen(main.app, aufrufe, zuordnung)
    await engine.dispose()

    if modus == "aufnehmen":
        _ABLAGE.mkdir(parents=True, exist_ok=True)
        ziel = _ablage_heute()
        ziel.write_text(json.dumps({"datum": date.today().isoformat(), "aufrufe": ergebnisse},
                                   ensure_ascii=False, indent=1))
        os.chmod(ziel, 0o600)
        print(f"aufgenommen: {len(ergebnisse)} Aufrufe, {staende} Stände ersetzt → {ziel}")
        return 0

    quelle = _ablage_heute()
    if not quelle.is_file():
        print(f"keine Aufnahme von heute ({quelle.name}) — erst alt-aufnehmen am unveränderten Stand", file=sys.stderr)
        return 2
    aufgenommen = json.loads(quelle.read_text())["aufrufe"]
    # Eine Aufnahme vor dem Umschalten trägt auch Seite und Dateien der alten Oberfläche: nicht verglichen.
    vorher = {e["schluessel"]: e for e in aufgenommen if ist_alte_route(e["schluessel"])}
    oberflaeche = len(aufgenommen) - len(vorher)
    nachher = {e["schluessel"]: e for e in ergebnisse}
    fehlt = sorted(set(vorher) - set(nachher))
    neu = sorted(set(nachher) - set(vorher))
    anders = [s for s in vorher if s in nachher and vorher[s] != nachher[s]]
    gleich = len(vorher) - len(fehlt) - len(anders)
    print(f"alte Routen: {len(vorher)} Aufrufe aufgenommen, {gleich} bytegleich, {len(anders)} anders, "
          f"{len(fehlt)} fehlen, {len(neu)} neu; {staende} Stände ersetzt"
          + (f"; {oberflaeche} Aufrufe der alten Oberfläche in der Aufnahme nicht verglichen" if oberflaeche else ""))
    for s in anders:
        print(f"  ANDERS {s}: {vorher[s]['status']}→{nachher[s]['status']} "
              f"{vorher[s]['laenge']}→{nachher[s]['laenge']} Bytes")
    for s in fehlt + neu:
        print(f"  LISTE {s}")
    return 0 if not (anders or fehlt or neu) else 1


# ══ dz: Route «Lage» über das ganze Raster ═══════════════════════════════════════════════════════════
#
# Prüfungen je Antwort (Bau-Konzept §2; die Schwellen lesen ``gruppen.MINDESTGRUPPE`` und ``gruppen.QUARTILE_AB``, seit
# Schritt A5b eins und zwei): (1) die Form — kein Wert mit einer Anlagenzahl unter der Mindestgruppe, kein Quartil unter
# ``QUARTILE_AB``, kein ``unter_mindestgruppe`` mit Wert oder Zahl, kein Höchst- oder Kleinstwert; (2) jede genannte
# Anlagenzahl gleich einer eigenen Zählung in SQL direkt an der Kopie (nicht über ``dz/bestand.py``). Gezählt wird je
# Zelle (Region × Rohklasse der Größe); eine Gruppe ist die Summe ihrer Zellen. Welche Gruppen einer Reihe gezeigt
# werden und welche im Rest stehen, folgt aus ``dz/gruppen`` — angewandt auf die SQL-Zählungen. Der Jahresertrag je
# Anlage hat keine SQL-Form; er kommt als zweiter Weg direkt aus ``core/spez_ertrag`` (nicht über den Bestand). Dazu für
# jede Reihe von Summen (Regionen und Größenklassen): Gesamt minus Gezeigtes ist null oder die Zeile «übrige» mit
# Mindestgruppe.
#
# Weitere Prüfungen, je mit einem gestellten Fehler an einer Kopie einer echten Antwort (:func:`_gegenproben`): keine
# nackte Anlagenzahl unter der Mindestgruppe (Regel 19) · Summen aus Monatswerten (Ein-Monats-Summen ohne Filter, je
# Region, je Größe, bei Region und Größe auch über mehrere Monate) und aus Stammdaten gegen eine eigene SQL-Summe · der
# Durchschnitt (Autarkie, Eigenverbrauch, Ertrag je kWp im Monat) gegen ``avg`` in SQL · das Ende des Zeitraums (§2
# Regel 11) gegen die eigene Bestimmung aus den SQL-Zählungen · die Zeitachse (Regel 14) · Größen-Achse · die
# eingeschränkte Auswahl Region × Größe (Schritt A5b: jede angebotene Kombination hat eine Anlage, jede nicht angebotene
# keine, gezählt in SQL an den Stammdaten).
# Entfallen mit A3 (einfache Regel): Abstandsregel (Regel 16), Summe neben Median ab acht (Regel 17), «kein
# Mittelwert», «Summen null bei gewählter Größe»; mit A5b: «keine Summen bei Region und Größe zugleich».
#
# Raster (Schritt A5b ausgedünnt, damit das Gate unter vier Minuten bleibt): jeder Zeitraum ohne Filter, je Region und je
# Größe; Region × Größe nur für die Zeiträume aus :func:`rg_zeitraeume` (jüngster Monat, Ende von «12 Monate», «12 Monate»,
# «Gesamt»).

_VERBOTEN = ("max", "min_", "hoechst", "kleinst")
#: Beschriftungen neben einem Wert (kein Wert, keine Anlagenzahl): dürfen auch neben ``unter_mindestgruppe`` stehen.
_BESCHRIFTUNG = {"monat", "region", "regionen", "klasse", "name", "ausrichtung", "jahr", "bis"}
#: Summen aus Monatswerten — Regel 14 (Summen gezeigter Monatszellen).
SUMMEN_AUS_MONATEN = ("erzeugt_kwh", "selbst_verbraucht_kwh", "eauto_km", "wp_strom_kwh", "wp_waerme_kwh")
#: Schritt A7: Summen, die die Seite ohne Stelle zeigt, trägt die Antwort ohne Stelle; alle übrigen mit einer.
_SUMMEN_OHNE_STELLE = ("eauto_km",)


def _halbe_einheit(feld: str) -> float:
    """Die halbe letzte Stelle einer Summe — der Rundungsfehler, den eine gerundete Zelle tragen kann."""
    return 0.5 if feld in _SUMMEN_OHNE_STELLE else 0.05


def _form_pruefen(obj, pfad: str, fehler: list[str]) -> int:
    from dz.gruppen import MINDESTGRUPPE, QUARTILE_AB, STATUS_UNTER

    werte = 0
    if isinstance(obj, dict):
        for k in obj:
            if any(v in k.lower() for v in _VERBOTEN):
                fehler.append(f"{pfad}: Schlüssel {k}")
        if obj.get("status") == STATUS_UNTER and set(obj) - _BESCHRIFTUNG != {"status"}:
            fehler.append(f"{pfad}: unter_mindestgruppe mit Wert oder Zahl")
        if "wert" in obj and "n" in obj:
            werte += 1
            if obj["n"] < MINDESTGRUPPE:
                fehler.append(f"{pfad}: Wert mit n={obj['n']}")
        if ("q1" in obj or "q3" in obj) and obj.get("n", 0) < QUARTILE_AB:
            fehler.append(f"{pfad}: Quartile mit n={obj.get('n')}")
        for k, v in obj.items():
            werte += _form_pruefen(v, f"{pfad}.{k}", fehler)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            werte += _form_pruefen(v, f"{pfad}[{i}]", fehler)
    return werte


def _mi(jahr: int, monat: int) -> int:
    return jahr * 12 + monat - 1


def _monate_von_bis(von: str, bis: str) -> list[tuple[int, int]]:
    a, b = _mi(*_monat_aus(von)), _mi(*_monat_aus(bis))
    return [(i // 12, i % 12 + 1) for i in range(a, b + 1)]


def _monat_aus(text: str) -> tuple[int, int]:
    j, m = text.split("-")
    return int(j), int(m)


class _Zaehlung:
    """Eigene Zählungen in SQL je Zelle (Region, Rohklasse der Größe)."""

    def __init__(self, engine):
        self.engine = engine
        self.zellen: dict[str, dict] = {}
        self.monat: dict[tuple[int, int], dict] = {}
        self.fenster_cache: dict[tuple[int, int], dict] = {}

    def _k(self):
        from sqlalchemy import case

        from dz.gruppen import GROESSE
        from models import Anlage

        return case(*[(Anlage.kwp <= g, i) for i, g in enumerate(GROESSE.grenzen)], else_=len(GROESSE.grenzen))

    def _jetzt_index(self) -> int:
        from datetime import datetime, timezone

        jetzt = datetime.now(timezone.utc)
        return _mi(jetzt.year, jetzt.month)

    async def laden(self) -> None:
        from sqlalchemy import Integer, cast, func, select

        from models import Anlage, Monatswert

        k = self._k().label("k")
        def ja(spalte):
            return func.sum(cast(spalte, Integer))
        q = select(
            Anlage.region, k, func.count(), func.count().filter(Anlage.speicher_kwh > 0),
            ja(Anlage.hat_waermepumpe), ja(Anlage.hat_eauto), ja(Anlage.hat_wallbox), ja(Anlage.hat_balkonkraftwerk),
        ).group_by(Anlage.region, k)
        mi = Monatswert.jahr * 12 + Monatswert.monat - 1
        qm = (
            select(Monatswert.jahr, Monatswert.monat, Anlage.region, k, func.count(),
                   func.count(Monatswert.ertrag_kwh).filter(Anlage.kwp > 0),
                   func.count(Monatswert.autarkie_prozent), func.count(Monatswert.eigenverbrauch_prozent))
            .join(Anlage, Anlage.id == Monatswert.anlage_id)
            .where(mi < self._jetzt_index())
            .group_by(Monatswert.jahr, Monatswert.monat, Anlage.region, k)
        )
        async with self.engine.connect() as conn:
            for region, kk, n, sp, wp, ea, wb, bkw in (await conn.execute(q)).all():
                self.zellen[(region, kk)] = dict(anlagen=n, speicher=sp, waermepumpe=wp or 0, eauto=ea or 0,
                                                 wallbox=wb or 0, balkonkraftwerk=bkw or 0)
            for jahr, monat, region, kk, n, ertrag, aut, ev in (await conn.execute(qm)).all():
                self.monat.setdefault((jahr, monat), {})[(region, kk)] = dict(
                    zeilen=n, ertrag=ertrag, autarkie=aut, eigenverbrauch=ev)
            self.monatswerte = int((await conn.execute(
                select(func.count()).select_from(Monatswert).where(mi < self._jetzt_index()))).scalar())
        await self._jahresertrag()
        await self.monat_felder()
        await self._summen()

    async def _summen(self) -> None:
        """Eigene SQL-Summen je Zelle: Ein-Monats-Summen (Erzeugung, Eigenverbrauch, km) und Stammdaten (kWp, Speicher)."""
        from sqlalchemy import func, select

        from models import Anlage, Monatswert

        k = self._k().label("k")
        mi = Monatswert.jahr * 12 + Monatswert.monat - 1
        q = (
            select(Monatswert.jahr, Monatswert.monat, Anlage.region, k, func.sum(Monatswert.ertrag_kwh),
                   func.sum(Monatswert.eigenverbrauch_kwh), func.sum(Monatswert.eauto_km))
            .join(Anlage, Anlage.id == Monatswert.anlage_id).where(mi < self._jetzt_index())
            .group_by(Monatswert.jahr, Monatswert.monat, Anlage.region, k)
        )
        qa = select(Anlage.region, k, func.sum(Anlage.kwp),
                    func.sum(Anlage.speicher_kwh).filter(Anlage.speicher_kwh > 0)).group_by(Anlage.region, k)
        # Durchschnitt (``avg``) je Zelle als Summe und Zahl, damit sich Zellen zu einer Gruppe zusammensetzen lassen.
        je_kwp = Monatswert.ertrag_kwh / Anlage.kwp
        qd = (
            select(Monatswert.jahr, Monatswert.monat, Anlage.region, k,
                   func.sum(Monatswert.autarkie_prozent), func.count(Monatswert.autarkie_prozent),
                   func.sum(Monatswert.eigenverbrauch_prozent), func.count(Monatswert.eigenverbrauch_prozent),
                   func.sum(je_kwp).filter(Anlage.kwp > 0), func.count(je_kwp).filter(Anlage.kwp > 0),
                   func.avg(Monatswert.autarkie_prozent))
            .join(Anlage, Anlage.id == Monatswert.anlage_id).where(mi < self._jetzt_index())
            .group_by(Monatswert.jahr, Monatswert.monat, Anlage.region, k)
        )
        self.monat_summe: dict = {}
        self.stamm_summe: dict = {}
        self.monat_mittel: dict = {}
        async with self.engine.connect() as conn:
            for jahr, monat, region, kk, *summen in (await conn.execute(q)).all():
                self.monat_summe.setdefault((jahr, monat), {})[(region, kk)] = {
                    f: float(v or 0.0) for f, v in zip(("erzeugt_kwh", "selbst_verbraucht_kwh", "eauto_km"), summen)}
            for region, kk, kwp, speicher in (await conn.execute(qa)).all():
                self.stamm_summe[(region, kk)] = {"kwp": float(kwp or 0.0), "speicher_kwh": float(speicher or 0.0)}
            for jahr, monat, region, kk, sa, na, se, ne, sk, nk, _ in (await conn.execute(qd)).all():
                self.monat_mittel.setdefault((jahr, monat), {})[(region, kk)] = {
                    "autarkie_prozent": (float(sa or 0.0), na), "eigenverbrauch_prozent": (float(se or 0.0), ne),
                    "ertrag_je_kwp": (float(sk or 0.0), nk)}

    async def _jahresertrag(self) -> None:
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession

        from core.spez_ertrag import lade_spez_jahresertraege
        from dz.gruppen import GROESSE
        from models import Anlage

        async with AsyncSession(self.engine) as db:
            ertraege = await lade_spez_jahresertraege(db)
            zeilen = (await db.execute(select(Anlage.id, Anlage.region, Anlage.kwp))).all()
        self.jahresertrag: dict = {}
        for aid, region, kwp in zeilen:
            if ertraege.get(aid) is not None and ertraege[aid].wert is not None:
                zelle = (region, GROESSE.index(kwp))
                self.jahresertrag[zelle] = self.jahresertrag.get(zelle, 0) + 1

    async def fenster(self, von: int, bis: int) -> dict:
        """Je Zelle: Anlagen mit kWp über null und Ertrag in mindestens einem Monat des Fensters — Monatszahl über mehrere
        Monate (Bau-Konzept §2 Regel 20: jede Anlage mit ihren Monaten); dazu je Anlage Autarkie und Eigenverbrauch aus
        den kWh über die Monate, die sie tragen (Regel 21, eigene Rechnung in SQL: Σ ÷ Σ), als Listen ``autarkie_werte``
        und ``eigenverbrauch_werte``."""
        if (von, bis) in self.fenster_cache:
            return self.fenster_cache[(von, bis)]
        from sqlalchemy import func, select

        from models import Anlage, Monatswert

        k = self._k().label("k")
        mi = Monatswert.jahr * 12 + Monatswert.monat - 1
        im_fenster = mi.between(von, bis) & (mi < self._jetzt_index())
        mit_ertrag = (
            select(Monatswert.anlage_id).where(im_fenster, Monatswert.ertrag_kwh.isnot(None))
            .group_by(Monatswert.anlage_id).subquery()
        )
        qv = (select(Anlage.region, k, func.count()).join(mit_ertrag, mit_ertrag.c.anlage_id == Anlage.id)
              .where(Anlage.kwp > 0).group_by(Anlage.region, k))
        ev, nb, ert = Monatswert.eigenverbrauch_kwh, Monatswert.netzbezug_kwh, Monatswert.ertrag_kwh
        qa = (select(Anlage.region, k, func.sum(ev), func.sum(nb)).join(Monatswert, Monatswert.anlage_id == Anlage.id)
              .where(im_fenster, ev.isnot(None), nb.isnot(None), ev + nb > 0)
              .group_by(Monatswert.anlage_id, Anlage.region, k))
        qe = (select(Anlage.region, k, func.sum(ev), func.sum(ert)).join(Monatswert, Monatswert.anlage_id == Anlage.id)
              .where(im_fenster, ev.isnot(None), ert > 0)
              .group_by(Monatswert.anlage_id, Anlage.region, k))
        aus: dict = {}
        async with self.engine.connect() as conn:
            for region, kk, n in (await conn.execute(qv)).all():
                aus.setdefault((region, kk), {})["mit_ertrag"] = n
            for region, kk, s_ev, s_nb in (await conn.execute(qa)).all():
                zelle = aus.setdefault((region, kk), {})
                zelle.setdefault("autarkie_werte", []).append(100.0 * float(s_ev) / (float(s_ev) + float(s_nb)))
                zelle["mit_autarkie"] = zelle.get("mit_autarkie", 0) + 1
            for region, kk, s_ev, s_ert in (await conn.execute(qe)).all():
                zelle = aus.setdefault((region, kk), {})
                zelle.setdefault("eigenverbrauch_werte", []).append(min(100.0, 100.0 * float(s_ev) / float(s_ert)))
                zelle["mit_eigenverbrauch"] = zelle.get("mit_eigenverbrauch", 0) + 1
        self.fenster_cache[(von, bis)] = aus
        return aus

    @staticmethod
    def _feld_bedingung(feld: str):
        """Wann eine Monatszeile zu einer Summe aus Monatswerten beiträgt — WP über die SQL-Form von mengen_plausibel."""
        from core.mengen_plausibel import wp_strom_zaehlt_sql, wp_waerme_zaehlt_sql
        from models import Monatswert

        return {
            "erzeugt_kwh": Monatswert.ertrag_kwh.isnot(None),
            "selbst_verbraucht_kwh": Monatswert.eigenverbrauch_kwh.isnot(None),
            "eauto_km": Monatswert.eauto_km.isnot(None),
            "wp_strom_kwh": Monatswert.wp_stromverbrauch_kwh.isnot(None) & wp_strom_zaehlt_sql(),
            "wp_waerme_kwh": (Monatswert.wp_heizwaerme_kwh.isnot(None) | Monatswert.wp_warmwasser_kwh.isnot(None))
            & wp_waerme_zaehlt_sql(),
        }[feld]

    async def monat_felder(self) -> None:
        """Je Monat und Zelle: Anlagen mit Wert je Summenfeld (eine Zeile je Anlage und Monat)."""
        from sqlalchemy import func, select

        from models import Anlage, Monatswert

        k = self._k().label("k")
        mi = Monatswert.jahr * 12 + Monatswert.monat - 1
        q = (
            select(Monatswert.jahr, Monatswert.monat, Anlage.region, k,
                   *[func.count().filter(self._feld_bedingung(f)) for f in SUMMEN_AUS_MONATEN])
            .join(Anlage, Anlage.id == Monatswert.anlage_id).where(mi < self._jetzt_index())
            .group_by(Monatswert.jahr, Monatswert.monat, Anlage.region, k)
        )
        self.monat_feld: dict = {}
        async with self.engine.connect() as conn:
            for jahr, monat, region, kk, *zahlen in (await conn.execute(q)).all():
                self.monat_feld.setdefault((jahr, monat), {})[(region, kk)] = dict(zip(SUMMEN_AUS_MONATEN, zahlen))
        self.distinct_cache: dict = {}

    async def verschiedene(self, feld: str, auswahl: dict) -> int:
        """Verschiedene Anlagen mit Wert in den ausgewählten Monatszellen — ``{Monat: (Regionen|None, Rohklassen|None)}``."""
        if len(auswahl) == 1:   # ein Monat: eine Zeile je Anlage, die Zellenzählung ist die Zahl
            (monat, (regionen, klassen)), = auswahl.items()
            return sum(v.get(feld, 0) for (rr, kk), v in self.monat_feld.get(monat, {}).items()
                       if (regionen is None or rr in regionen) and (klassen is None or kk in klassen))
        schluessel = (feld, tuple(sorted((m, tuple(sorted(r)) if r else None, tuple(sorted(k)) if k else None)
                                         for m, (r, k) in auswahl.items())))
        if schluessel in self.distinct_cache:
            return self.distinct_cache[schluessel]
        from sqlalchemy import and_, distinct, func, or_, select, true

        from models import Anlage, Monatswert

        k = self._k()
        teile = [
            and_(Monatswert.jahr == m[0], Monatswert.monat == m[1],
                 Anlage.region.in_(sorted(r)) if r else true(), k.in_(sorted(kl)) if kl else true())
            for m, (r, kl) in auswahl.items()
        ]
        q = (select(func.count(distinct(Monatswert.anlage_id))).join(Anlage, Anlage.id == Monatswert.anlage_id)
             .where(self._feld_bedingung(feld), or_(*teile)))
        async with self.engine.connect() as conn:
            n = int((await conn.execute(q)).scalar())
        self.distinct_cache[schluessel] = n
        return n


def _liste_zellen(daten: dict, feld: str, regionen, klassen) -> list[float]:
    return [w for (region, k), werte in daten.items()
            if (regionen is None or region in regionen) and (klassen is None or klassen[0] <= k <= klassen[1])
            for w in werte.get(feld, [])]


def _summe_zellen(daten: dict, feld: str, regionen, klassen) -> int:
    return sum(
        werte.get(feld, 0) for (region, k), werte in daten.items()
        if (regionen is None or region in regionen) and (klassen is None or klassen[0] <= k <= klassen[1])
    )


class _Erwartung:
    """Erwartete Anlagenzahlen einer Antwort aus den SQL-Zählungen."""

    def __init__(self, zaehlung: _Zaehlung):
        from dz import gruppen

        self.z = zaehlung
        self.g = gruppen
        alle_regionen = sorted({r for r, _ in zaehlung.zellen})
        self.alle_regionen = alle_regionen
        je_region = [gruppen.Zeile(r, 0, _summe_zellen(zaehlung.zellen, "anlagen", {r}, None)) for r in alle_regionen]
        self.regionen = gruppen.mit_uebrige(je_region)
        roh = [_summe_zellen(zaehlung.zellen, "anlagen", None, (i, i)) for i in range(gruppen.GROESSE.anzahl)]
        self.klassen = gruppen.zusammenlegen(gruppen.GROESSE, roh)
        self.ende = self._ende()

    def _ende(self) -> tuple:
        """Eigene Bestimmung aus den SQL-Zählungen: jüngster Monat mit Mindestgruppe, «vorläufig» (unter 80 % des
        Vormonats), Ende von «12 Monate» und laufendem Jahr (§2 Regel 11)."""
        je_monat = {m: sum(v["zeilen"] for v in zellen.values()) for m, zellen in self.z.monat.items()}
        juengster = max(m for m, n in je_monat.items() if n >= self.g.MINDESTGRUPPE)
        vor = (juengster[0] - 1, 12) if juengster[1] == 1 else (juengster[0], juengster[1] - 1)
        vorlaeufig = je_monat[juengster] * 5 < je_monat.get(vor, 0) * 4
        return juengster, vorlaeufig, (vor if vorlaeufig else juengster)

    def filter_zellen(self, r, g):
        regionen = None
        if r == self.g.UEBRIGE:
            regionen = set(self.regionen.im_rest)
        elif r is not None:
            regionen = {r}
        klassen = None
        if g is not None:
            k = next(k for k in self.klassen if k.schluessel == g)
            klassen = (k.von, k.bis)
        return regionen, klassen

    def _bereich(self, r, g=None):
        """Reihe der Summen: Schlüssel und je Schlüssel (Regionen, Rohklassen) — Regionen bei ``r`` (bei ``r`` und ``g``
        die Regionen innerhalb der Klasse ``g``, Schritt A5b), sonst Klassen."""
        if r is not None:
            nur = None
            if g is not None:
                k = next(k for k in self.klassen if k.schluessel == g)
                nur = set(range(k.von, k.bis + 1))
            return self.alle_regionen, {x: ({x}, nur) for x in self.alle_regionen}
        return ([k.schluessel for k in self.klassen],
                {k.schluessel: (None, set(range(k.von, k.bis + 1))) for k in self.klassen})

    def zeit_auswahl(self, feld: str, monate: list, r, g) -> dict:
        """Regel 14 auf den SQL-Zählungen: je Monat die eigene Zelle der Gruppe oder der Rest des Monats.

        Summen gibt es ohne Filter, je Region, je Größenklasse und (Schritt A5b) bei Region und Größe zugleich."""
        from dz.gruppen import MINDESTGRUPPE

        eigen: dict = {}
        rest: dict = {}
        for m in monate:
            zellen = self.z.monat_feld.get(m, {})
            if r is None and g is None:
                if sum(v.get(feld, 0) for v in zellen.values()) >= MINDESTGRUPPE:
                    eigen[m] = (None, None)
                continue
            schluessel, bereich = self._bereich(r, g)

            def n_von(x):
                rr, kk = bereich[x]
                return sum(v.get(feld, 0) for (zr, zk), v in zellen.items()
                           if (rr is None or zr in rr) and (kk is None or zk in kk))

            e = self.g.mit_uebrige([self.g.Zeile(x, 0, n_von(x)) for x in schluessel])
            gefragt = r if r is not None else g
            if gefragt in e.gezeigt:
                eigen[m] = bereich[gefragt]
            elif e.uebrige.n >= MINDESTGRUPPE:
                rest[m] = self._vereinigt(bereich, e.im_rest, r)
        return eigen if eigen or (r is None and g is None) else rest

    def reihe_zellen(self, daten: dict, feld: str, r, g) -> tuple:
        """(Regionen, Rohklassen) der Zeile, die eine Gruppe in ihrer Reihe von Summen trägt (eigene oder «übrige»)."""
        if r is None and g is None:
            return None, None
        schluessel, bereich = self._bereich(r, g)

        def n_von(x):
            rr, kk = bereich[x]
            return sum(v.get(feld, 0) for (zr, zk), v in daten.items()
                       if (rr is None or zr in rr) and (kk is None or zk in kk))

        e = self.g.mit_uebrige([self.g.Zeile(x, 0, n_von(x)) for x in schluessel])
        gefragt = r if r is not None else g
        teile = [gefragt] if gefragt in e.gezeigt else e.im_rest
        return self._vereinigt(bereich, teile, r)

    @staticmethod
    def _vereinigt(bereich: dict, teile: list, r) -> tuple:
        """(Regionen, Rohklassen) mehrerer Zeilen einer Reihe: in der Regionen-Reihe die Regionen vereinigt (die Klasse
        bleibt die gewählte oder keine), in der Klassen-Reihe die Rohklassen."""
        if r is not None:
            nur = next(iter(bereich.values()))[1] if bereich else None
            return set().union(*[bereich[x][0] or set() for x in teile]), nur
        return None, set().union(*[bereich[x][1] or set() for x in teile])

    def reihe_n(self, daten: dict, feld: str, r, g) -> int:
        """Anlagenzahl der Zeile, die eine Gruppe in ihrer Reihe trägt (eigene Zeile oder «übrige»)."""
        rr, kk = self.reihe_zellen(daten, feld, r, g)
        return sum(v.get(feld, 0) for (zr, zk), v in daten.items()
                   if (rr is None or zr in rr) and (kk is None or zk in kk))


def _vergleich(erwartet: int, ist: dict | None, pfad: str, fehler: list[str]) -> int:
    from dz.gruppen import MINDESTGRUPPE, STATUS_UNTER

    if ist is None:
        fehler.append(f"{pfad}: fehlt")
        return 0
    if erwartet < MINDESTGRUPPE:
        if ist.get("status") != STATUS_UNTER:
            fehler.append(f"{pfad}: erwartet unter_mindestgruppe (SQL {erwartet}), steht n={ist.get('n')}")
    elif ist.get("n") != erwartet:
        fehler.append(f"{pfad}: n={ist.get('n')} gegen SQL {erwartet}")
    return 1


async def _anlagenzahlen_pruefen(d: dict, r, g, z: _Zaehlung, e: _Erwartung, fehler: list[str]) -> int:
    regionen, klassen = e.filter_zellen(r, g)
    n = 0
    zr = d["filter"]["zeitraum"]

    def zelle(daten, feld):
        return _summe_zellen(daten, feld, regionen, klassen)

    for name in ("speicher", "waermepumpe", "eauto", "wallbox", "balkonkraftwerk"):
        n += _vergleich(zelle(z.zellen, name), d["ausstattung"][name], f"ausstattung.{name}", fehler)
        if d["ausstattung"][name].get("von") not in (None, zelle(z.zellen, "anlagen")):
            fehler.append(f"ausstattung.{name}.von")
    n += _vergleich(zelle(z.zellen, "anlagen"), d["filter"].get("anlagen"), "filter.anlagen", fehler)
    # §2 Regel 19: «Gesamt» und «Anlagen mit Daten» beginnen am ersten wählbaren Monat.
    erster = d["filter"]["optionen"]["monate"][0]
    if d["anlagen_mit_daten"] and d["anlagen_mit_daten"][0]["monat"] != erster:
        fehler.append(f"anlagen_mit_daten beginnt {d['anlagen_mit_daten'][0]['monat']} statt am ersten wählbaren Monat")
    if zr["art"] == "gesamt" and zr["von"] != erster:
        fehler.append(f"gesamt beginnt {zr['von']} statt am ersten wählbaren Monat")
    for eintrag in d["anlagen_mit_daten"]:
        n += _vergleich(zelle(z.monat.get(_monat_aus(eintrag["monat"]), {}), "zeilen"), eintrag,
                        f"anlagen_mit_daten.{eintrag['monat']}", fehler)
    if d["jahresgang"]:
        for eintrag in d["jahresgang"]["monate"] + d["jahresgang"]["vorjahr_monate"]:
            n += _vergleich(zelle(z.monat.get(_monat_aus(eintrag["monat"]), {}), "ertrag"), eintrag,
                            f"jahresgang.{eintrag['monat']}", fehler)
    mz = d["monatszahl"]
    if zr["von"]:
        # Regel 20: jede Anlage mit Ertrag in mindestens einem Monat, auch bei «Gesamt» (dort ohne Vorjahr).
        von, bis = _mi(*_monat_aus(zr["von"])), _mi(*_monat_aus(zr["bis"]))
        n += _vergleich(zelle(await z.fenster(von, bis), "mit_ertrag"), mz["ertrag_je_kwp"]["zeitraum"], "monatszahl",
                        fehler)
        if zr["art"] == "gesamt":
            if mz["ertrag_je_kwp"]["vorjahr"] is not None:
                fehler.append("monatszahl.vorjahr bei gesamt")
        else:
            n += _vergleich(zelle(await z.fenster(von - 12, bis - 12), "mit_ertrag"), mz["ertrag_je_kwp"]["vorjahr"],
                            "monatszahl.vorjahr", fehler)
        if zr["art"] == "monat":
            m = _monat_aus(zr["von"])
            for feld, schluessel in (("autarkie", "autarkie_prozent"), ("eigenverbrauch", "eigenverbrauch_prozent")):
                n += _vergleich(zelle(z.monat.get(m, {}), feld), mz[schluessel]["zeitraum"], schluessel, fehler)
                n += _vergleich(zelle(z.monat.get((m[0] - 1, m[1]), {}), feld), mz[schluessel]["vorjahr"],
                                f"{schluessel}.vorjahr", fehler)
        else:
            # Regel 21: über mehrere Monate je Anlage aus den kWh (eigene Rechnung in SQL), Anlagen, Median, Durchschnitt.
            fenster = [("zeitraum", von, bis)] + ([] if zr["art"] == "gesamt" else [("vorjahr", von - 12, bis - 12)])
            for feld, schluessel in (("autarkie", "autarkie_prozent"), ("eigenverbrauch", "eigenverbrauch_prozent")):
                if mz[schluessel] is None:
                    fehler.append(f"{schluessel}: fehlt bei mehreren Monaten")
                    continue
                if zr["art"] == "gesamt" and mz[schluessel]["vorjahr"] is not None:
                    fehler.append(f"{schluessel}.vorjahr bei gesamt")
                for teil, a, b in fenster:
                    daten = await z.fenster(a, b)
                    n += _vergleich(zelle(daten, f"mit_{feld}"), mz[schluessel][teil], f"{schluessel}.{teil}", fehler)
                    werte = _liste_zellen(daten, f"{feld}_werte", regionen, klassen)
                    ist = mz[schluessel][teil]
                    if "wert" in ist and werte and (abs(ist["wert"] - statistics.median(werte)) > 0.05 + 1e-6
                                                    or abs(ist["mittelwert"] - statistics.fmean(werte)) > 0.05 + 1e-6):
                        fehler.append(f"{schluessel}.{teil}: Median oder Durchschnitt gegen die eigene Rechnung")
    summen = d["summen"]
    if "mit_summen" in d["filter"]:
        fehler.append("filter.mit_summen steht noch in der Antwort (entfällt mit Schritt A5b)")
    if summen is None:
        fehler.append("summen fehlen")
    else:
        n += _vergleich(e.reihe_n(z.zellen, "anlagen", r, g), summen["anlagen"], "summen.anlagen", fehler)
        n += _vergleich(e.reihe_n(z.zellen, "anlagen", r, g), summen["kwp"], "summen.kwp", fehler)
        n += _vergleich(e.reihe_n(z.zellen, "speicher", r, g), summen["speicher_kwh"], "summen.speicher_kwh", fehler)
        n += _vergleich(zelle(z.zellen, "speicher"), summen["speicher_kwh_median"], "summen.speicher_median", fehler)
        if zr["von"]:
            monate = _monate_von_bis(zr["von"], zr["bis"])
            for feld in SUMMEN_AUS_MONATEN:
                auswahl = e.zeit_auswahl(feld, monate, r, g)
                erwartet = await z.verschiedene(feld, auswahl) if auswahl else 0
                n += _vergleich(erwartet, summen[feld], f"summen.{feld}", fehler)
                if "wert" in summen[feld]:
                    gezaehlt = sorted(auswahl)
                    if summen[feld].get("monate_gezaehlt") != len(gezaehlt) or \
                            summen[feld].get("erster_monat") != "%04d-%02d" % gezaehlt[0]:
                        fehler.append(f"summen.{feld}: gezählte Monate {summen[feld].get('monate_gezaehlt')} "
                                      f"ab {summen[feld].get('erster_monat')} gegen SQL {len(gezaehlt)}")
    # Jahresertrag nach Region: g wirkt, r nicht.
    _, nur_g = e.filter_zellen(None, g)

    def je(x):
        return sum(v for (rr, kk), v in z.jahresertrag.items()
                   if rr == x and (nur_g is None or nur_g[0] <= kk <= nur_g[1]))

    reihe = e.g.mit_uebrige([e.g.Zeile(x, 0, je(x)) for x in e.alle_regionen])
    gezeigt = {zeile["region"]: zeile for zeile in d["jahresertrag_nach_region"]["regionen"]}
    if set(gezeigt) != set(reihe.gezeigt):
        fehler.append("jahresertrag_nach_region: andere Regionen gezeigt")
    for x, zeile in reihe.gezeigt.items():
        n += _vergleich(zeile.n, gezeigt.get(x), f"jahresertrag.{x}", fehler)
    if reihe.uebrige.n:
        n += _vergleich(reihe.uebrige.n, d["jahresertrag_nach_region"]["uebrige"], "jahresertrag.uebrige", fehler)
    return n


def _rest_pruefen(antworten: dict, fehler: list[str]) -> int:
    """Gesamt minus Gezeigtes je Reihe von Summen (Regionen und Größenklassen): null oder die Zeile «übrige» mit
    Mindestgruppe.

    Summen aus Monatswerten werden hier nur für einen Monat geprüft. Über mehrere Monate ist jede Summe die Summe
    einzeln gezeigter Monatszellen (:func:`_zeitachse_pruefen`); Gesamt minus Gezeigtes ist dann die Summe der
    Monats-Reste, deren jeder hier je Monat geprüft ist.
    """
    from dz.gruppen import MINDESTGRUPPE, STATUS_UEBRIGE

    geprueft = 0
    felder = ("anlagen", "kwp", "speicher_kwh", "erzeugt_kwh", "selbst_verbraucht_kwh", "wp_waerme_kwh",
              "wp_strom_kwh", "eauto_km")
    zs = sorted({z for z, _, _ in antworten})
    for z in zs:
        gesamt = antworten.get((z, None, None))
        if gesamt is None:
            continue
        for achse in ("r", "g"):
            if achse == "r":
                schluessel = [x for x in gesamt["filter"]["optionen"]["regionen"] if x != "uebrige"]
                gruppe = {x: antworten.get((z, x, None)) for x in schluessel}
                rest = antworten.get((z, "uebrige", None))
            else:
                schluessel = [k["g"] for k in gesamt["filter"]["optionen"]["groessen"]]
                gruppe = {x: antworten.get((z, None, x)) for x in schluessel}
                rest = None  # die Größenreihe hat keinen wählbaren Rest; ihr Rest steht in jeder Antwort der Reihe
            if any(a is None for a in gruppe.values()):
                continue
            for feld in felder:
                if feld in SUMMEN_AUS_MONATEN and gesamt["filter"]["zeitraum"]["art"] != "monat":
                    continue
                g_wert = gesamt["summen"][feld]
                if "wert" not in g_wert:
                    continue
                gezeigt = [a["summen"][feld] for a in gruppe.values()
                           if a["summen"][feld].get("status") != STATUS_UEBRIGE]
                gezeigt = [w for w in gezeigt if "wert" in w]
                differenz = g_wert["wert"] - sum(w["wert"] for w in gezeigt)
                toleranz = _halbe_einheit(feld) * (len(gezeigt) + 2) + 1e-9
                rest_zeilen = [a["summen"][feld] for a in gruppe.values()
                               if a["summen"][feld].get("status") == STATUS_UEBRIGE]
                if rest is not None and rest["summen"][feld].get("status") == STATUS_UEBRIGE:
                    rest_zeilen.append(rest["summen"][feld])
                geprueft += 1
                if abs(differenz) <= toleranz:
                    continue
                passend = [w for w in rest_zeilen if abs(w["wert"] - differenz) <= toleranz]
                if not passend or passend[0]["n"] < MINDESTGRUPPE:
                    fehler.append(f"{z} {achse} {feld}: Gesamt minus Gezeigtes {differenz:.1f} ohne Zeile «übrige» "
                                  f"mit Mindestgruppe")
    return geprueft


#: Schlüssel, unter denen eine Anlagenzahl ohne Antwortform stehen darf (nachweislich nie unter der Mindestgruppe).
NACKTE_ANLAGENZAHLEN = ("juengster_monat_anlagen", "von")


def _nackt_pruefen(obj, fehler: list[str], pfad: str = "") -> int:
    """§2 Regel 19: jede Anlagenzahl läuft über die Antwortform oder ist nie unter der Mindestgruppe.

    Eine Anlagenzahl ohne Form ist jede Zahl unter einem Schlüssel, der auf «anlagen» endet, und unter ``von``
    (Ausstattung). Sie muss die Mindestgruppe haben; ``juengster_monat_anlagen`` und ``von`` sind die erlaubten
    nackten Zahlen, jede andere muss eine Wert-Form sein. Zählt die geprüften Zahlen.
    """
    from dz.gruppen import MINDESTGRUPPE

    n = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            zahl = isinstance(v, (int, float)) and not isinstance(v, bool)
            if (k.endswith("anlagen") or k == "von") and zahl:   # ``zeitraum.von`` ist ein Monat, keine Zahl
                n += 1
                if v < MINDESTGRUPPE or k not in NACKTE_ANLAGENZAHLEN:
                    zeigbar = isinstance(v, int) and v >= MINDESTGRUPPE
                    fehler.append(f"{pfad}.{k}: nackte Anlagenzahl {v if zeigbar else f'<{MINDESTGRUPPE}'}")
            n += _nackt_pruefen(v, fehler, f"{pfad}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            n += _nackt_pruefen(v, fehler, f"{pfad}[{i}]")
    return n


#: Ein-Monats-Summen, deren Wert gegen eine eigene SQL-Summe geprüft wird (Spalte im Bestand).
WERTE_MONAT = ("erzeugt_kwh", "selbst_verbraucht_kwh", "eauto_km")


def _werte_pruefen(d: dict, r, g, z: _Zaehlung, e: _Erwartung, fehler: list[str]) -> int:
    """Werte, nicht nur Anzahlen: Summen gegen eine eigene SQL-Summe.

    Summen aus Monatswerten bei einem Monat (ohne Filter, je Region, je Größe, bei Region und Größe) und — bei Region und
    Größe zugleich (Schritt A5b) — auch über mehrere Monate: die Summe der SQL-Summen der Zellen in den Monaten, in denen
    die Gruppe nach ``gruppen.mit_uebrige`` auf den SQL-Zählungen ihre eigene Zelle (oder die Zeile «übrige») hat. Dazu
    die Summen aus Stammdaten (kWp, Speicher). Toleranz: die Rundung der Antwort (eine Stelle).
    """
    zr = d["filter"]["zeitraum"]
    if not zr["von"] or d["summen"] is None or (zr["art"] != "monat" and (r is None or g is None)):
        return 0
    monate = _monate_von_bis(zr["von"], zr["bis"])
    n = 0
    for feld in WERTE_MONAT:
        w = d["summen"][feld]
        if "wert" not in w:
            continue
        soll = 0.0
        for m, (regionen, klassen) in e.zeit_auswahl(feld, monate, r, g).items():
            soll += sum(v[feld] for (rr, kk), v in z.monat_summe.get(m, {}).items()
                        if (regionen is None or rr in regionen) and (klassen is None or kk in klassen))
        n += 1
        if feld in _SUMMEN_OHNE_STELLE:   # Schritt A7: genau der einmal kaufmännisch gerundete Rohwert
            from tools.dz_nachmessung_seiten import STELLEN_KM, gleich_gerundet

            abweichung = not gleich_gerundet(w["wert"], soll, STELLEN_KM)
        else:
            abweichung = abs(w["wert"] - soll) > 0.05 + 1e-6
        if abweichung:
            fehler.append(f"summen.{feld}: weicht von der eigenen SQL-Summe ab")   # ohne Werte in der Ausgabe
    for feld, zaehl in (("kwp", "anlagen"), ("speicher_kwh", "speicher")):
        w = d["summen"][feld]
        if "wert" not in w:
            continue
        regionen, klassen = e.reihe_zellen(z.zellen, zaehl, r, g)
        soll = sum(v[feld] for (rr, kk), v in z.stamm_summe.items()
                   if (regionen is None or rr in regionen) and (klassen is None or kk in klassen))
        n += 1
        if abs(w["wert"] - soll) > 0.05 + 1e-6:
            fehler.append(f"summen.{feld}: weicht von der eigenen SQL-Summe ab")   # ohne Werte in der Ausgabe
    return n


def auswahl_pruefen(d: dict, r, g, e: _Erwartung, fehler: list[str]) -> int:
    """Schritt A5b: die Listen der Filterzeile («Lage», «Photovoltaik») gegen die eigene Zählung an den Stammdaten (SQL je
    Zelle). Ist ``r`` gewählt, nennt die Liste der Größen genau die Klassen mit Mindestgruppe in dieser Region (dazu die
    gewählte Klasse); ist ``g`` gewählt, die Liste der Regionen genau die Regionen mit Mindestgruppe in dieser Klasse (dazu
    die gewählte Region); ohne Wahl die ganze Reihe. Gibt die Zahl der geprüften Kombinationen zurück."""
    from dz.gruppen import MINDESTGRUPPE

    opt = d["filter"]["optionen"]
    alle_r = [*e.regionen.gezeigt, *([e.g.UEBRIGE] if e.regionen.uebrige.n else [])]
    regionen_von = {x: (set(e.regionen.im_rest) if x == e.g.UEBRIGE else {x}) for x in alle_r}

    def n(regionen, k) -> int:
        return _summe_zellen(e.z.zellen, "anlagen", regionen, (k.von, k.bis))

    gepr = 0
    soll_g = [k.schluessel for k in e.klassen]
    if r is not None:
        soll_g = [k.schluessel for k in e.klassen if k.schluessel == g or n(regionen_von[r], k) >= MINDESTGRUPPE]
        gepr += len(e.klassen)
    soll_r = alle_r
    if g is not None:
        k = next(k for k in e.klassen if k.schluessel == g)
        soll_r = [x for x in alle_r if x == r or n(regionen_von[x], k) >= MINDESTGRUPPE]
        gepr += len(alle_r)
    if [k["g"] for k in opt["groessen"]] != soll_g:
        fehler.append(f"optionen.groessen bei r={r}: {[k['g'] for k in opt['groessen']]} gegen eigene Zählung {soll_g}")
    if opt["regionen"] != soll_r:
        fehler.append(f"optionen.regionen bei g={g}: andere Regionen als die eigene Zählung")
    return gepr


def _avg_sql(r, g, z: _Zaehlung, e: _Erwartung, monat, feld: str) -> float | None:
    """``avg`` in SQL je Zelle, für die gewählte Gruppe zusammengeführt (Summe ÷ Zahl)."""
    regionen, klassen = e.filter_zellen(r, g)
    teile = [v[feld] for (rr, kk), v in z.monat_mittel.get(monat, {}).items()
             if (regionen is None or rr in regionen) and (klassen is None or klassen[0] <= kk <= klassen[1])]
    anzahl = sum(c for _, c in teile)
    return sum(s_ for s_, _ in teile) / anzahl if anzahl else None


def _mittel_pruefen(d: dict, r, g, z: _Zaehlung, e: _Erwartung, fehler: list[str]) -> int:
    """Durchschnitt gegen ``avg`` in SQL — Stichprobe: Autarkie und Eigenverbrauch eines Monats (Monatszahl) und der
    Ertrag je kWp jedes Monats im Jahresgang, für die gewählte Gruppe. Toleranz: die Rundung der Antwort; der Ertrag je
    kWp im Jahresgang (Schritt A7) genau: der einmal kaufmännisch gerundete Wert aus SQL."""

    def avg(monat, feld):
        return _avg_sql(r, g, z, e, monat, feld)

    from tools.dz_nachmessung_seiten import STELLEN_ERTRAG_MONAT, gleich_gerundet

    def pruefe(w, soll, stellen, pfad, genau=False) -> int:
        if "mittelwert" not in w:
            if "wert" in w:
                fehler.append(f"{pfad}: Lage ohne Durchschnitt")
            return 0
        if soll is None or (not gleich_gerundet(w["mittelwert"], soll, stellen) if genau
                            else abs(w["mittelwert"] - soll) > 0.5 * 10 ** -stellen + 1e-6):
            fehler.append(f"{pfad}: Durchschnitt weicht von avg in SQL ab")   # ohne Werte in der Ausgabe
        return 1

    n = 0
    zr = d["filter"]["zeitraum"]
    if zr["art"] == "monat":
        m = _monat_aus(zr["von"])
        for feld in ("autarkie_prozent", "eigenverbrauch_prozent"):
            n += pruefe(d["monatszahl"][feld]["zeitraum"], avg(m, feld), 1, f"monatszahl.{feld}")
    if d["jahresgang"]:
        for eintrag in d["jahresgang"]["monate"]:
            n += pruefe(eintrag, avg(_monat_aus(eintrag["monat"]), "ertrag_je_kwp"), STELLEN_ERTRAG_MONAT,
                        f"jahresgang.{eintrag['monat']}", genau=True)
    return n


def _ende_pruefen(d: dict, e: _Erwartung, fehler: list[str]) -> int:
    """Zeitraum-Ende (§2 Regel 11) gegen die eigene Bestimmung aus den SQL-Zählungen: «12 Monate» und das Jahr des
    Endes enden am letzten nicht vorläufigen Monat und nennen den ausgelassenen Monat; ein einzelner Monat, ein
    vergangenes Jahr und «Gesamt» lassen nichts aus; kein wählbares Jahr nach dem Ende."""
    juengster, vorlaeufig, ende = e.ende
    zr = d["filter"]["zeitraum"]
    text = "%04d-%02d"
    ohne = text % juengster if vorlaeufig else None
    if zr["art"] == "12m":
        start = (ende[0] - 1, ende[1] + 1) if ende[1] < 12 else (ende[0], 1)
        soll = (text % start, text % ende, 12, ohne)
    elif zr["art"] == "jahr" and int(zr["wert"]) == ende[0]:
        soll = (f"{ende[0]:04d}-01", text % ende, ende[1], ohne if juengster[0] == ende[0] else None)
    elif zr["art"] == "jahr":
        soll = (f"{zr['wert']}-01", f"{zr['wert']}-12", 12, None)
    elif zr["art"] == "gesamt":
        soll = (zr["von"], text % juengster, zr["monate"], None)
    else:
        soll = (zr["wert"], zr["wert"], 1, None)
    ist = (zr["von"], zr["bis"], zr["monate"], zr.get("ohne_vorlaeufigen_monat", "fehlt"))
    if ist != soll:
        fehler.append(f"zeitraum {zr['wert']}: {ist} gegen eigene Bestimmung {soll}")
    if any(int(j) > ende[0] for j in d["filter"]["optionen"]["jahre"]):
        fehler.append("optionen.jahre: ein Jahr nach dem Ende ist wählbar")
    return 1


async def _gegenproben(antworten: dict, z: _Zaehlung, e: _Erwartung) -> list[tuple[str, bool]]:
    """Je Prüfung ein gestellter Fehler an einer Kopie einer echten Antwort: schlägt die Prüfung an?"""
    import copy

    ergebnis: list[tuple[str, bool]] = []

    def probe(name: str, pruefung) -> None:
        fehler: list[str] = []
        pruefung(fehler)
        ergebnis.append((name, bool(fehler)))

    def erste(bedingung):
        return next((k for k, d in antworten.items() if bedingung(k, d)), None)

    k = erste(lambda k, d: d["monatszahl"]["ertrag_je_kwp"] is not None and "q1" in d["monatszahl"]["ertrag_je_kwp"][
        "zeitraum"])
    d = copy.deepcopy(antworten[k])
    d["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["n"] = e.g.MINDESTGRUPPE - 1
    probe("kein Wert unter der Mindestgruppe", lambda f: _form_pruefen(d, "", f))
    dq = copy.deepcopy(antworten[k])
    dq["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["n"] = e.g.QUARTILE_AB - 1
    probe("kein Quartil unter QUARTILE_AB", lambda f: _form_pruefen(dq, "", f))

    dn = copy.deepcopy(antworten[k])
    dn["kopf"]["vormonat_anlagen"] = 2
    probe("nackte Anlagenzahl", lambda f: _nackt_pruefen(dn, f))

    ka = erste(lambda k, d: k[1] is not None and k[2] is not None and "wert" in d["filter"]["anlagen"])
    da = copy.deepcopy(antworten[ka])
    da["filter"]["anlagen"]["n"] += 1
    fehler_a: list[str] = []
    await _anlagenzahlen_pruefen(da, ka[1], ka[2], z, e, fehler_a)
    ergebnis.append(("Anlagenzahl gegen SQL", bool(fehler_a)))
    # Regel 21: Autarkie über mehrere Monate gegen die eigene Rechnung aus den kWh (Median verschoben, Anlagenzahl).
    for name, aendern in (("Autarkie über mehrere Monate: Median", lambda x: x.__setitem__("wert", x["wert"] + 1.0)),
                          ("Autarkie über mehrere Monate: Anlagen", lambda x: x.__setitem__("n", x["n"] + 1))):
        kt = erste(lambda k, d: k[1] is None and k[2] is None and d["filter"]["zeitraum"]["art"] in ("12m", "jahr")
                   and "wert" in d["monatszahl"]["autarkie_prozent"]["zeitraum"])
        dt = copy.deepcopy(antworten[kt])
        aendern(dt["monatszahl"]["autarkie_prozent"]["zeitraum"])
        fehler_t: list[str] = []
        await _anlagenzahlen_pruefen(dt, kt[1], kt[2], z, e, fehler_t)
        ergebnis.append((name, bool(fehler_t)))

    # Schritt A5b: eingeschränkte Auswahl — eine Klasse ohne Anlage in der Region angeboten, eine mit Anlage weggelassen.
    kb = erste(lambda k, d: k[1] is not None and k[2] is None
               and len(d["filter"]["optionen"]["groessen"]) < len(e.klassen))
    db_ = copy.deepcopy(antworten[kb])
    da_ = {k_.schluessel for k_ in e.klassen} - {x["g"] for x in db_["filter"]["optionen"]["groessen"]}
    db_["filter"]["optionen"]["groessen"].append({"g": sorted(da_)[0], "name": "x", "status": "ok"})
    probe("Auswahl: Kombination ohne Anlage angeboten", lambda f: auswahl_pruefen(db_, kb[1], kb[2], e, f))
    kc = erste(lambda k, d: k[1] is None and k[2] is not None and len(d["filter"]["optionen"]["regionen"]) > 1)
    dc_ = copy.deepcopy(antworten[kc])
    dc_["filter"]["optionen"]["regionen"] = [x for x in dc_["filter"]["optionen"]["regionen"]][1:]
    probe("Auswahl: Kombination mit Anlage fehlt", lambda f: auswahl_pruefen(dc_, kc[1], kc[2], e, f))

    kg = erste(lambda k, d: k[1] is None and k[2] is not None and d["filter"]["zeitraum"]["art"] == "monat"
               and "wert" in d["summen"]["kwp"] and d["summen"]["kwp"]["status"] != "uebrige")
    reihe = {kk: v for kk, v in antworten.items() if kk[0] == kg[0]}
    falsch = copy.deepcopy(reihe[kg])
    falsch["summen"]["kwp"]["wert"] += 1.0
    probe("Größen-Achse der Summen", lambda f: _rest_pruefen({**reihe, kg: falsch}, f))

    kw = erste(lambda k, d: k[1] is not None and k[2] is None and d["filter"]["zeitraum"]["art"] == "monat"
               and "wert" in d["summen"]["erzeugt_kwh"])
    dw = copy.deepcopy(antworten[kw])
    dw["summen"]["erzeugt_kwh"]["wert"] += 1.0
    probe("Werte gegen SQL", lambda f: _werte_pruefen(dw, kw[1], kw[2], z, e, f))
    for name, art in (("Summen bei Region und Größe gegen SQL", lambda a: a == "monat"),
                      ("Summen bei Region und Größe über mehrere Monate gegen SQL", lambda a: a != "monat")):
        kr = erste(lambda k, d, art=art: k[1] is not None and k[2] is not None and art(d["filter"]["zeitraum"]["art"])
                   and "wert" in d["summen"]["erzeugt_kwh"])
        dr = copy.deepcopy(antworten[kr])
        dr["summen"]["erzeugt_kwh"]["wert"] += 1.0
        probe(name, lambda f, dr=dr, kr=kr: _werte_pruefen(dr, kr[1], kr[2], z, e, f))

    km = erste(lambda k, d: k[2] is None and d["filter"]["zeitraum"]["art"] == "monat"
               and "mittelwert" in d["monatszahl"]["autarkie_prozent"]["zeitraum"])
    dm = copy.deepcopy(antworten[km])
    dm["monatszahl"]["autarkie_prozent"]["zeitraum"]["mittelwert"] += 1.0
    probe("Durchschnitt gegen SQL", lambda f: _mittel_pruefen(dm, km[1], km[2], z, e, f))
    ergebnis.append(_zwischenrundungen(antworten, z, e))

    kz = erste(lambda k, d: d["filter"]["zeitraum"]["art"] == "12m")
    dz_ = copy.deepcopy(antworten[kz])
    dz_["filter"]["zeitraum"]["bis"] = "%04d-%02d" % e.ende[0]
    probe("Zeitraum-Ende", lambda f: _ende_pruefen(dz_, e, f))

    kt = erste(lambda k, d: d["filter"]["zeitraum"]["art"] == "jahr" and d["summen"] is not None
               and "wert" in d["summen"]["erzeugt_kwh"] and d["summen"]["erzeugt_kwh"]["monate_gezaehlt"] > 1)
    zeit = {kk: v for kk, v in antworten.items() if kk[1:] == kt[1:]}
    dt = copy.deepcopy(zeit[kt])
    dt["summen"]["erzeugt_kwh"]["wert"] += 1.0
    probe("Zeitachse (Regel 14)", lambda f: _zeitachse_pruefen({**zeit, kt: dt}, f))
    return ergebnis


def _zwischenrundungen(antworten: dict, z: _Zaehlung, e: _Erwartung) -> tuple[str, bool]:
    """Schritt A7, gestellter Fehler: der Durchschnitt des Ertrags je kWp im Jahresgang erst auf zwei Stellen, dann auf
    eine gerundet — an der ersten Antwort, bei der das etwas ändert."""
    import copy

    from tools.dz_nachmessung_seiten import STELLEN_ERTRAG_MONAT, zwischenrundung

    for (_, r, g), d in antworten.items():
        for i, eintrag in enumerate((d["jahresgang"] or {}).get("monate", [])):
            roh = _avg_sql(r, g, z, e, _monat_aus(eintrag["monat"]), "ertrag_je_kwp")
            zw = None if roh is None or "mittelwert" not in eintrag else zwischenrundung(roh, STELLEN_ERTRAG_MONAT)
            if zw is not None:
                x = copy.deepcopy(d)
                x["jahresgang"]["monate"][i]["mittelwert"] = zw
                f: list[str] = []
                _mittel_pruefen(x, r, g, z, e, f)
                return "Zwischenrundung Jahresgang", bool(f)
    return "Zwischenrundung Jahresgang: keine Antwort, an der sie etwas ändert", False


def rg_zeitraeume(e: _Erwartung) -> list:
    """Zeiträume, für die das Raster «Lage» Region × Größe ganz fährt (Schritt A5b): der jüngste Monat (die Vorgabe der
    Seite), das Ende von «12 Monate», wenn es ein anderer Monat ist, «12 Monate» und «Gesamt»."""
    juengster, _, ende = e.ende
    return list(dict.fromkeys(["%04d-%02d" % juengster, "%04d-%02d" % ende, "12m", "gesamt"]))


def raster(zs: list, rs: list, gs: list, rg_zs: list) -> list[tuple]:
    """Das Raster einer Seite mit ``z``, ``r``, ``g``: jeder Zeitraum aus ``zs`` ohne Filter, je Region und je Größe;
    Region × Größe nur für die Zeiträume, die auch in ``rg_zs`` stehen."""
    aus = []
    for z in zs:
        voll = z in rg_zs
        for r in rs:
            for g in gs:
                if voll or r is None or g is None:
                    aus.append((z, r, g))
    return aus


async def _lage(client, zaehlung: _Zaehlung, erwartung: _Erwartung) -> list[str]:
    """Route «Lage» über das Raster (:func:`raster`); gibt die Fehler zurück, druckt die Zahlen."""
    basis = f"{ROUTEN}/lage"
    fehler: list[str] = []
    antworten: dict = {}
    werte = anlagenzahlen = 0
    zahl = dict.fromkeys(("nackt", "werte", "mittel", "ende", "auswahl", "rg"), 0)
    start = (await client.get(basis)).json()
    opt = start["filter"]["optionen"]
    zs = [*opt["monate"], "12m", *opt["jahre"], "gesamt"]
    rs = [None, *opt["regionen"]]
    gs = [None, *(k["g"] for k in opt["groessen"])]
    rg_zs = rg_zeitraeume(erwartung)
    for z, r, g in raster(zs, rs, gs, rg_zs):
        if True:
            if True:
                params = {k: v for k, v in (("z", z), ("r", r), ("g", g)) if v is not None}
                antwort = await client.get(basis, params=params)
                if antwort.status_code != 200:
                    fehler.append(f"{params}: Status {antwort.status_code}")
                    continue
                if "x-robots-tag" in antwort.headers:
                    fehler.append(f"{params}: Kopfzeile X-Robots-Tag steht (seit dem Umschalten nicht mehr)")
                d = antwort.json()
                antworten[(z, r, g)] = d
                vorher = len(fehler)
                werte += _form_pruefen(d, "", fehler)
                anlagenzahlen += await _anlagenzahlen_pruefen(d, r, g, zaehlung, erwartung, fehler)
                zahl["nackt"] += _nackt_pruefen(d, fehler)
                zahl["mittel"] += _mittel_pruefen(d, r, g, zaehlung, erwartung, fehler)
                zahl["ende"] += _ende_pruefen(d, erwartung, fehler)
                zahl["auswahl"] += auswahl_pruefen(d, r, g, erwartung, fehler)
                zahl["werte"] += _werte_pruefen(d, r, g, zaehlung, erwartung, fehler)
                zahl["rg"] += r is not None and g is not None
                for i in range(vorher, len(fehler)):
                    fehler[i] = f"{params} {fehler[i]}"
    # §2 Regel 19: ein Monat unter der Mindestgruppe antwortet wie ein Monat ohne Daten (und sein Jahr ebenso).
    klein = [m for m, v in sorted(zaehlung.monat.items())
             if 0 < sum(x["zeilen"] for x in v.values()) < erwartung.g.MINDESTGRUPPE]
    leer_satz = (await client.get(basis, params={"z": "1999-01"})).json().get("detail", "")
    regel19 = 0
    for m in klein:
        text = "%04d-%02d" % m
        antwort = await client.get(basis, params={"z": text})
        regel19 += 1
        if antwort.status_code != 422 or antwort.json().get("detail") != leer_satz.replace("1999-01", text):
            fehler.append(f"z={text}: Monat unter der Mindestgruppe antwortet anders als ein leerer Monat")
        if text in opt["monate"]:
            fehler.append(f"z={text}: Monat unter der Mindestgruppe in filter.optionen.monate")
    for jahr in sorted({m[0] for m in klein} - {int(j) for j in opt["jahre"]}):
        regel19 += 1
        if (await client.get(basis, params={"z": str(jahr)})).status_code != 422:
            fehler.append(f"z={jahr}: Jahr ohne wählbaren Monat ist wählbar")
    kopf = start["kopf"]
    regionen_ohne_xx = len(set(erwartung.alle_regionen) - {erwartung.g.OHNE_ZUORDNUNG})
    for name, erwartet in (("monatswerte", zaehlung.monatswerte), ("regionen", regionen_ohne_xx)):
        anlagenzahlen += 1
        if kopf[name] != erwartet:
            fehler.append(f"kopf.{name}: {kopf[name]} gegen SQL {erwartet}")
    anlagenzahlen += _vergleich(sum(v["anlagen"] for v in zaehlung.zellen.values()), kopf["anlagen"], "kopf.anlagen",
                                fehler)
    juengster = _monat_aus(kopf["juengster_monat"])
    vor = (juengster[0] - 1, 12) if juengster[1] == 1 else (juengster[0], juengster[1] - 1)
    anlagenzahlen += 1
    erwartet = _summe_zellen(zaehlung.monat.get(juengster, {}), "zeilen", None, None)
    if kopf["juengster_monat_anlagen"] != erwartet:
        fehler.append(f"kopf.juengster_monat_anlagen: {kopf['juengster_monat_anlagen']} gegen SQL {erwartet}")
    anlagenzahlen += _vergleich(_summe_zellen(zaehlung.monat.get(vor, {}), "zeilen", None, None),
                                kopf["vormonat_anlagen"], "kopf.vormonat_anlagen", fehler)
    reihen = _rest_pruefen(antworten, fehler)
    zeitachse = _zeitachse_pruefen(antworten, fehler)
    gegenproben = await _gegenproben(antworten, zaehlung, erwartung)
    for name, schlaegt_an in gegenproben:
        if not schlaegt_an:
            fehler.append(f"Gegenprobe «{name}»: der gestellte Fehler wird nicht erkannt")
    print(f"dz lage: {len(antworten)} Aufrufe ({len(zs)} Zeiträume × ({len(rs)} Regionen + {len(gs) - 1} Größen); "
          f"Region × Größe {zahl['rg']} Aufrufe über {[z or 'Vorgabe' for z in rg_zs]}), "
          f"{werte} Werte in der Form geprüft, {anlagenzahlen} Anlagenzahlen gegen SQL, "
          f"{reihen} Reihen «Gesamt minus Gezeigtes» (Regionen und Größenklassen), {zeitachse} Summen über mehrere "
          f"Monate gegen ihre Monatszellen; {len(fehler)} Fehler")
    print(f"  nackte Anlagenzahlen {zahl['nackt']} · Ein-Monats-Summen gegen SQL {zahl['werte']} · Durchschnitt gegen "
          f"avg in SQL {zahl['mittel']} · Zeitraum-Ende {zahl['ende']} Antworten · Auswahl Region × Größe "
          f"{zahl['auswahl']} Kombinationen gegen SQL · Regel 19 {regel19} Monate und Jahre unter der Mindestgruppe")
    print("  Gegenproben (gestellter Fehler erkannt): "
          + " · ".join(f"{name} {'ja' if an else 'NEIN'}" for name, an in gegenproben))
    juengster_e, vorlaeufig_e, ende_e = erwartung.ende
    print(f"  Kopf: {kopf['anlagen'].get('wert')} Anlagen, {kopf['monatswerte']} Monatswerte, {kopf['regionen']} "
          f"Regionen, jüngster Monat {kopf['juengster_monat']} mit {kopf['juengster_monat_anlagen']} "
          f"(Vormonat {kopf['vormonat_anlagen'].get('wert', 'unter der Mindestgruppe')}), vorläufig {kopf['vorlaeufig']}; "
          f"Ende von «12 Monate» und laufendem Jahr {'%04d-%02d' % ende_e}")
    return fehler


async def _dz() -> int:
    import time

    import httpx

    _zugang_setzen()
    from core.database import engine
    import main

    await _kopie_pruefen(engine)
    beginn = time.monotonic()
    zaehlung = _Zaehlung(engine)
    await zaehlung.laden()
    erwartung = _Erwartung(zaehlung)
    fehler: list[str] = []
    from tools import (
        dz_nachmessung_bkw, dz_nachmessung_export, dz_nachmessung_jaz, dz_nachmessung_komponenten, dz_nachmessung_pv,
        dz_nachmessung_rechner, dz_nachmessung_wetter,
    )

    zeiten: list[str] = []

    def zeit(name: str, ab: float) -> float:
        jetzt = time.monotonic()
        zeiten.append(f"{name} {jetzt - ab:.0f}")
        return jetzt

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://kopie") as client:
        ab = zeit("laden", beginn)
        fehler += await _lage(client, zaehlung, erwartung)
        ab = zeit("lage", ab)
        fehler += await dz_nachmessung_pv.pruefen(client, engine, zaehlung, erwartung, ROUTEN)
        ab = zeit("photovoltaik", ab)
        fehler += await dz_nachmessung_bkw.pruefen(client, engine, zaehlung, erwartung, ROUTEN)
        ab = zeit("balkonkraftwerk", ab)
        jaz_fehler, jaz_monat = await dz_nachmessung_jaz.pruefen(engine, erwartung.ende[2], zaehlung._jetzt_index())
        fehler += jaz_fehler
        fehler += await dz_nachmessung_komponenten.pruefen(client, engine, zaehlung, erwartung, ROUTEN,
                                                           jaz_monat)
        ab = zeit("komponenten", ab)
        fehler += await dz_nachmessung_rechner.pruefen(client, engine, zaehlung, erwartung, ROUTEN)
        ab = zeit("rechner", ab)
        fehler += await dz_nachmessung_wetter.pruefen(client, engine, zaehlung, erwartung, ROUTEN)
        ab = zeit("wetter", ab)
        fehler += await dz_nachmessung_export.pruefen(client, engine, zaehlung, erwartung, ROUTEN)
        zeit("offene daten", ab)
    await engine.dispose()
    print(f"dz: {len(fehler)} Fehler; {time.monotonic() - beginn:.1f} s (Sekunden je Teil: {' · '.join(zeiten)})")
    for f in fehler[:40]:
        print(f"  FEHLER {f}")
    return 0 if not fehler else 1


def _zeitachse_pruefen(antworten: dict, fehler: list[str]) -> int:
    """§2 Regel 14: jede Summe aus Monatswerten über mehrere Monate = Summe der einzeln gezeigten Monatszellen.

    Je Gruppe (ohne, jede Region, ``uebrige``, jede Größenklasse) und Zeitraum aus mehreren Monaten: die Summe
    mit eigener Zeile ist die Summe der Monatsantworten derselben Gruppe mit eigener Zelle; die Zeile «übrige»
    ist die Summe der Monatsantworten mit Status ``uebrige``. Toleranz: die Rundung je Zelle (0,05). Geprüft nur, wo das
    Raster jeden Monat des Zeitraums für dieselbe Gruppe trägt (Region × Größe läuft nur für einzelne Zeiträume; deren
    Summen über mehrere Monate prüft ``_werte_pruefen`` gegen SQL).
    """
    from dz.gruppen import STATUS_UEBRIGE

    geprueft = 0
    im_raster = {k[0] for k in antworten}
    for (z, r, g), d in antworten.items():
        zr = d["filter"]["zeitraum"]
        if zr["art"] == "monat" or d["summen"] is None or not zr["von"]:
            continue
        monate = ["%04d-%02d" % m for m in _monate_von_bis(zr["von"], zr["bis"])]
        if not all((m, r, g) in antworten for m in monate if m in im_raster):
            continue
        for feld in SUMMEN_AUS_MONATEN:
            wert = d["summen"][feld]
            zellen = [(m, antworten[(m, r, g)]["summen"][feld]) for m in monate if (m, r, g) in antworten]
            geprueft += 1
            if "wert" not in wert:
                sichtbar = [m for m, c in zellen if "wert" in c]
                if sichtbar:
                    fehler.append(f"{z} r={r} g={g} {feld}: verborgen, aber Monatszellen gezeigt ({sichtbar[0]} …)")
                continue
            if wert["status"] == STATUS_UEBRIGE:
                teile = [(m, c) for m, c in zellen if c.get("status") == STATUS_UEBRIGE]
            else:
                teile = [(m, c) for m, c in zellen if "wert" in c and c["status"] != STATUS_UEBRIGE]
            summe = sum(c["wert"] for _, c in teile)
            if abs(wert["wert"] - summe) > _halbe_einheit(feld) * (len(teile) + 1) + 1e-9:
                fehler.append(f"{z} r={r} g={g} {feld}: Summe {wert['wert']} gegen Monatszellen {summe:.1f}")
            if wert.get("monate_gezaehlt") != len(teile) or (teile and wert.get("erster_monat") != teile[0][0]):
                fehler.append(f"{z} r={r} g={g} {feld}: {wert.get('monate_gezaehlt')} Monate ab "
                              f"{wert.get('erster_monat')} gegen {len(teile)} gezeigte Monatszellen")
    return geprueft


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.dz_nachmessung", description=__doc__.splitlines()[0])
    parser.add_argument("befehl", choices=["alt-aufnehmen", "alt-vergleichen", "dz"])
    args = parser.parse_args(argv)
    try:
        if args.befehl == "alt-aufnehmen":
            return asyncio.run(_alt("aufnehmen"))
        if args.befehl == "alt-vergleichen":
            return asyncio.run(_alt("vergleichen"))
        return asyncio.run(_dz())
    except KopieFehlt as fehler:
        print(f"{fehler} Start: {_START_HINWEIS}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
