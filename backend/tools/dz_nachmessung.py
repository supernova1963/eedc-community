"""Nachmessung an der Kopie des Bestands — «Community-Site: Neu» (Schritt A1, erweitert in A2b, 10.12.2026).

Läuft **nur** gegen die lokale PostgreSQL-Kopie (Zugang ``~/.config/eedc-community-kopie/zugang.env``,
Start ``bash ~/claude/eedc-werkzeug/community-kopie/kopie-ziehen.sh start``). Die Kennungen der Kopie sind
Zufallswerte; das Werkzeug gibt trotzdem keine aus (Ausgabe und Aufnahme tragen ``<kennung:Nummer>``).
Die Routen werden im Prozess über ASGI gerufen (kein Port, kein Lifespan — also kein ``create_all`` und
keine Migration an der Kopie); gelesen wird nur.

Aufruf (in ``backend/``, mit ``backend/venv``)::

    python -m tools.dz_nachmessung alt-aufnehmen     # alle alten GET-Routen aufnehmen (am unveränderten Stand)
    python -m tools.dz_nachmessung alt-vergleichen   # dieselben Aufrufe noch einmal, bytegleich vergleichen
    python -m tools.dz_nachmessung dz                # Route «Lage» über das ganze Raster der Filterwerte

**alt-aufnehmen / alt-vergleichen.** Die Liste der Aufrufe steht unten (:func:`_alte_aufrufe`); Routen mit
Kennung laufen an fünf fest gewählten Anlagen (Stelle 1, ¼, ½, ¾ und letzte in der Reihenfolge der
Nummern). Verglichen wird Status, Inhaltstyp und Rumpf, bytegleich — mit einer Ausnahme: vier Routen
schreiben die Uhrzeit des Aufrufs als ``"stand"`` in die Antwort (``api/statistics.py``); dieser eine Wert
wird vor dem Vergleich durch ``<jetzt>`` ersetzt (die Zahl der Ersetzungen steht in der Ausgabe). Mehrere
Routen rechnen ab «heute» (laufender Monat, Fenster); deshalb gilt eine Aufnahme nur am Tag ihres Entstehens.
Ablage: ``~/claude/eedc-werkzeug-daten/community-kopie/alt-aufnahme-<Datum>.json`` (außerhalb des Repos).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Iterable

_BACKEND = Path(__file__).resolve().parent.parent
_ZUGANG = Path.home() / ".config" / "eedc-community-kopie" / "zugang.env"
_ABLAGE = Path.home() / "claude" / "eedc-werkzeug-daten" / "community-kopie"
_KOPIE_ADRESSE = "@127.0.0.1:55432/"
_START_HINWEIS = "bash ~/claude/eedc-werkzeug/community-kopie/kopie-ziehen.sh start"

#: Fester Vorschau-Pfad nur für diese Nachmessung (im Prozess, nirgends veröffentlicht).
VORSCHAU_PFAD_MESSUNG = "nachmessung-vorschau-a1"

_STAND_MUSTER = re.compile(rb'"stand":"\d{4}-\d{2}-\d{2}T[0-9:.]+Z"')
_KENNUNG_MUSTER = re.compile(rb"[0-9a-f]{64}")


class KopieFehlt(RuntimeError):
    """Die Kopie läuft nicht oder der Zugang fehlt."""


def _zugang_setzen(vorschau: bool) -> str:
    """``DATABASE_URL`` aus dem Zugang der Kopie setzen — **vor** dem ersten Import von ``core``.

    ``vorschau``: den Vorschau-Pfad der Messung setzen (``dz``) oder ausdrücklich entfernen (alte Routen —
    dort prüft der Vergleich mit, dass ohne Pfad nichts Neues erreichbar ist).
    """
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
    if vorschau:
        os.environ["DZ_VORSCHAU_PFAD"] = VORSCHAU_PFAD_MESSUNG
    else:
        os.environ.pop("DZ_VORSCHAU_PFAD", None)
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
    # Alte Oberfläche und Catch-all — auch «ohne Vorschau-Pfad ist nichts Neues erreichbar».
    statisch = _BACKEND / "static"
    for pfad in ("/", "/favicon.svg", "/deutschland-bundeslaender.geo.json", "/robots.txt",
                 "/sitemap.xml", "/irgendwas/tief", "/?anlage=x", "/api/dz/lage", "/api/dz/lage?z=gesamt",
                 f"/{VORSCHAU_PFAD_MESSUNG}/api/dz/lage"):
        dazu(pfad)
    if (statisch / "assets").is_dir():
        for datei in sorted((statisch / "assets").iterdir()):
            dazu(f"/assets/{datei.name}")
    return aufrufe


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
    _zugang_setzen(vorschau=False)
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
    vorher = {e["schluessel"]: e for e in json.loads(quelle.read_text())["aufrufe"]}
    nachher = {e["schluessel"]: e for e in ergebnisse}
    fehlt = sorted(set(vorher) - set(nachher))
    neu = sorted(set(nachher) - set(vorher))
    anders = [s for s in vorher if s in nachher and vorher[s] != nachher[s]]
    gleich = len(vorher) - len(fehlt) - len(anders)
    print(f"alte Routen: {len(vorher)} Aufrufe aufgenommen, {gleich} bytegleich, {len(anders)} anders, "
          f"{len(fehlt)} fehlen, {len(neu)} neu; {staende} Stände ersetzt")
    for s in anders:
        print(f"  ANDERS {s}: {vorher[s]['status']}→{nachher[s]['status']} "
              f"{vorher[s]['laenge']}→{nachher[s]['laenge']} Bytes")
    for s in fehlt + neu:
        print(f"  LISTE {s}")
    return 0 if not (anders or fehlt or neu) else 1


# ══ dz: Route «Lage» über das ganze Raster ═══════════════════════════════════════════════════════════
#
# Prüfungen je Antwort: (1) die Form — kein Wert mit einer Anlagenzahl unter drei, kein Quartil unter
# fünf, kein ``unter_mindestgruppe`` mit Wert oder Zahl, kein Höchst- oder Kleinstwert; (2) jede genannte
# Anlagenzahl gleich einer eigenen Zählung in SQL direkt an der Kopie (nicht über ``dz/bestand.py``). Gezählt
# wird je Zelle (Region × Rohklasse der Größe); eine Gruppe ist die Summe ihrer Zellen. Welche Gruppen einer
# Reihe gezeigt werden und welche im Rest stehen, folgt aus ``dz/gruppen`` — angewandt auf die SQL-Zählungen.
# Der Jahresertrag je Anlage hat keine SQL-Form; er kommt als zweiter Weg direkt aus ``core/spez_ertrag``
# (nicht über den Bestand). Dazu für jede Reihe von Summen (nur Regionen, §2 Regel 4): Gesamt minus Gezeigtes
# ist null oder die Zeile «übrige» mit mindestens drei Anlagen.
#
# Seit A2b dazu, je mit einem gestellten Fehler an einer Kopie einer echten Antwort (:func:`_gegenproben`): kein
# Mittelwert in irgendeiner Antwort, ``summen`` null bei ``g`` (Regel 4) · kein Paar Gruppe/Obergruppe mit Lagewerten
# im Abstand eins oder zwei (Regel 16) · keine Summe neben ihrem Median unter acht Anlagen (Regel 17) · keine nackte
# Anlagenzahl unter drei (Regel 19) · Ein-Monats-Summen ohne Filter und je Region gegen eine eigene SQL-Summe.
# Entfallen mit A2b: die Prüfungen der Größen-Achse für Summen (Reihe der Größenklassen in «Gesamt minus
# Gezeigtes», Summen und Mittelwert je Größenklasse gegen SQL).

_VERBOTEN = ("max", "min_", "hoechst", "kleinst")
#: Summen aus Monatswerten — Regel 14 (Summen gezeigter Monatszellen).
SUMMEN_AUS_MONATEN = ("erzeugt_kwh", "selbst_verbraucht_kwh", "eauto_km", "wp_strom_kwh", "wp_waerme_kwh")


def _form_pruefen(obj, pfad: str, fehler: list[str]) -> int:
    from dz.gruppen import MINDESTGRUPPE, QUARTILE_AB, STATUS_UNTER

    werte = 0
    if isinstance(obj, dict):
        for k in obj:
            if any(v in k.lower() for v in _VERBOTEN):
                fehler.append(f"{pfad}: Schlüssel {k}")
        if obj.get("status") == STATUS_UNTER and set(obj) - {"monat", "region"} != {"status"}:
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
        self.monat_summe: dict = {}
        self.stamm_summe: dict = {}
        async with self.engine.connect() as conn:
            for jahr, monat, region, kk, *summen in (await conn.execute(q)).all():
                self.monat_summe.setdefault((jahr, monat), {})[(region, kk)] = {
                    f: float(v or 0.0) for f, v in zip(("erzeugt_kwh", "selbst_verbraucht_kwh", "eauto_km"), summen)}
            for region, kk, kwp, speicher in (await conn.execute(qa)).all():
                self.stamm_summe[(region, kk)] = {"kwp": float(kwp or 0.0), "speicher_kwh": float(speicher or 0.0)}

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
        """Je Zelle: Anlagen mit jedem Monat des Fensters (Ertrag) — Monatszahl über mehrere Monate."""
        if (von, bis) in self.fenster_cache:
            return self.fenster_cache[(von, bis)]
        from sqlalchemy import func, select

        from models import Anlage, Monatswert

        k = self._k().label("k")
        mi = Monatswert.jahr * 12 + Monatswert.monat - 1
        im_fenster = mi.between(von, bis) & (mi < self._jetzt_index())
        vollstaendig = (
            select(Monatswert.anlage_id).where(im_fenster, Monatswert.ertrag_kwh.isnot(None))
            .group_by(Monatswert.anlage_id).having(func.count() == bis - von + 1).subquery()
        )
        qv = (select(Anlage.region, k, func.count()).join(vollstaendig, vollstaendig.c.anlage_id == Anlage.id)
              .where(Anlage.kwp > 0).group_by(Anlage.region, k))
        aus: dict = {}
        async with self.engine.connect() as conn:
            for region, kk, n in (await conn.execute(qv)).all():
                aus.setdefault((region, kk), {})["vollstaendig"] = n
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

    def ober_baum(self, r, g) -> list:
        """Obergruppen der Auswahl (§2 Regel 16) als Zellen-Filter mit ihren eigenen Obergruppen (bis zur Community):
        ``[((Regionen, Klassen), [ … ])]`` — dieselbe Auswahl mit einem Merkmal weniger."""
        aus = []
        if r is not None:
            aus.append((self.filter_zellen(None, g), self.ober_baum(None, g)))
        if g is not None:
            aus.append((self.filter_zellen(r, None), self.ober_baum(r, None)))
        return aus

    def zeit_auswahl(self, feld: str, monate: list, r) -> dict:
        """Regel 14 auf den SQL-Zählungen: je Monat die eigene Zelle der Region oder der Rest des Monats.

        Summen gibt es nur für die ganze Community und je Region (§2 Regel 4); die Größen-Achse entfällt.
        """
        from dz.gruppen import MINDESTGRUPPE

        eigen: dict = {}
        rest: dict = {}
        for m in monate:
            zellen = self.z.monat_feld.get(m, {})
            if r is None:
                if sum(v.get(feld, 0) for v in zellen.values()) >= MINDESTGRUPPE:
                    eigen[m] = (None, None)
                continue

            def n_von(x):
                return sum(v.get(feld, 0) for (zr, _), v in zellen.items() if zr == x)

            e = self.g.mit_uebrige([self.g.Zeile(x, 0, n_von(x)) for x in self.alle_regionen])
            if r in e.gezeigt:
                eigen[m] = ({r}, None)
            elif e.uebrige.n >= MINDESTGRUPPE:
                rest[m] = (set(e.im_rest), None)
        return eigen if eigen or r is None else rest

    def reihe_regionen(self, daten: dict, feld: str, r, schwelle: int | None = None) -> set | None:
        """Regionen der Zeile, die eine Region in ihrer Reihe von Summen trägt (eigene Zeile oder «übrige»).

        ``schwelle``: Mindestgruppe, für die Speicher-Summe acht (§2 Regel 17)."""
        if r is None:
            return None
        e = self.g.mit_uebrige([self.g.Zeile(x, 0, _summe_zellen(daten, feld, {x}, None)) for x in self.alle_regionen],
                               schwelle or self.g.MINDESTGRUPPE)
        return {r} if r in e.gezeigt else set(e.im_rest)

    def reihe_n(self, daten: dict, feld: str, r, schwelle: int | None = None) -> int:
        """Anlagenzahl der Zeile, die eine Region in ihrer Reihe trägt (eigene Zeile oder «übrige»)."""
        return _summe_zellen(daten, feld, self.reihe_regionen(daten, feld, r, schwelle), None)


def _abstand_trifft(n: int, ober: Iterable) -> bool:
    """Eigene Fassung der Regel 16 mit mehreren Stufen. ``ober``: ``[(Anlagenzahl, [Obergruppen …])]``.

    Trifft, wenn eine Obergruppe eine oder zwei Anlagen mehr hat — oder wenn eine Obergruppe selbst getroffen ist und
    eine ihrer Obergruppen gegen ``n`` trifft."""
    from dz.gruppen import MINDESTGRUPPE

    return any(0 < o - n < MINDESTGRUPPE or (_abstand_trifft(o, kinder) and _abstand_trifft(n, kinder))
               for o, kinder in ober)


def _verborgen_erwartet(erwartet: int, ober: Iterable = ()) -> bool:
    """Eigene Fassung der Regeln 3 und 16: unter drei, oder die Abstandsregel trifft (Zahl oder ``(Zahl, [ … ])``)."""
    from dz.gruppen import MINDESTGRUPPE

    baum = [o if isinstance(o, tuple) else (o, []) for o in ober]
    return erwartet < MINDESTGRUPPE or _abstand_trifft(erwartet, baum)


def _vergleich(erwartet: int, ist: dict | None, pfad: str, fehler: list[str], ober: Iterable[int] = ()) -> int:
    from dz.gruppen import STATUS_UNTER

    if ist is None:
        fehler.append(f"{pfad}: fehlt")
        return 0
    if _verborgen_erwartet(erwartet, ober):
        if ist.get("status") != STATUS_UNTER:
            fehler.append(f"{pfad}: erwartet unter_mindestgruppe (SQL {erwartet}, Obergruppen {list(ober)}), "
                          f"steht n={ist.get('n')}")
    elif ist.get("n") != erwartet:
        fehler.append(f"{pfad}: n={ist.get('n')} gegen SQL {erwartet}")
    return 1


class _Verborgen:
    """Zählt, was die Abstandsregel (Regel 16, auch über mehrere Stufen) an der Kopie verbirgt — nur Anzahlen, je Fläche.

    Gezählt wird je Stelle einmal (``(Fläche, Gruppe, Zeitraum oder Monat)``), nicht je Aufruf: «Jahresertrag nach
    Region» steht in jeder Antwort derselben Größe, ein Monat des Jahresgangs in jeder Antwort desselben Jahres.
    """

    def __init__(self):
        self.regel16: dict[str, set] = {}
        #: davon nur über mehrere Stufen verborgen (eine Stufe hätte gezeigt)
        self.mehrstufig: dict[str, set] = {}


    def r16(self, flaeche: str, schluessel) -> None:
        self.regel16.setdefault(flaeche, set()).add(schluessel)


async def _anlagenzahlen_pruefen(d: dict, r, g, z: _Zaehlung, e: _Erwartung, fehler: list[str],
                                 verborgen: _Verborgen) -> int:
    from dz.gruppen import MINDESTGRUPPE, SUMME_NEBEN_LAGE_AB

    regionen, klassen = e.filter_zellen(r, g)
    ober = e.ober_baum(r, g)
    n = 0
    zr = d["filter"]["zeitraum"]

    def zelle(daten, feld, rr=regionen, kk=klassen):
        return _summe_zellen(daten, feld, rr, kk)

    def gezaehlt(daten, feld, baum):
        return [(zelle(daten, feld, *f), gezaehlt(daten, feld, kinder)) for f, kinder in baum]

    def lage(daten, feld, ist, pfad, flaeche, schluessel) -> tuple[int, int]:
        """Lagewerte einer Zahlenreihe: Anlagenzahl der Gruppe und der Obergruppen aus SQL (Regel 3 und 16)."""
        erwartet = zelle(daten, feld)
        obz = gezaehlt(daten, feld, ober)
        if erwartet >= MINDESTGRUPPE and _verborgen_erwartet(erwartet, obz):
            verborgen.r16(flaeche, schluessel)
            if not _verborgen_erwartet(erwartet, [o for o, _ in obz]):
                verborgen.mehrstufig.setdefault(flaeche, set()).add(schluessel)
        return _vergleich(erwartet, ist, pfad, fehler, obz), (0 if _verborgen_erwartet(erwartet, obz) else erwartet)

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
            n += lage(z.monat.get(_monat_aus(eintrag["monat"]), {}), "ertrag", eintrag,
                      f"jahresgang.{eintrag['monat']}", "Jahresgang", (r, g, eintrag["monat"]))[0]
    mz = d["monatszahl"]
    if zr["art"] != "gesamt" and zr["von"]:
        von, bis = _mi(*_monat_aus(zr["von"])), _mi(*_monat_aus(zr["bis"]))
        jetzt, vorher = await z.fenster(von, bis), await z.fenster(von - 12, bis - 12)
        n += lage(jetzt, "vollstaendig", mz["ertrag_je_kwp"]["zeitraum"], "monatszahl", "Monatszahl Ertrag je kWp",
                  (zr["wert"], r, g, "zeitraum"))[0]
        n += lage(vorher, "vollstaendig", mz["ertrag_je_kwp"]["vorjahr"], "monatszahl.vorjahr",
                  "Monatszahl Ertrag je kWp", (zr["wert"], r, g, "vorjahr"))[0]
        if set(mz["ertrag_je_kwp"]) != {"zeitraum", "vorjahr"}:
            fehler.append(f"monatszahl: Schlüssel {sorted(mz['ertrag_je_kwp'])}")
        if zr["art"] == "monat":
            m = _monat_aus(zr["von"])
            for feld, schluessel in (("autarkie", "autarkie_prozent"), ("eigenverbrauch", "eigenverbrauch_prozent")):
                flaeche = "Monatszahl " + ("Autarkie" if feld == "autarkie" else "Eigenverbrauch")
                n += lage(z.monat.get(m, {}), feld, mz[schluessel]["zeitraum"], schluessel, flaeche,
                          (zr["wert"], r, g, "zeitraum"))[0]
                n += lage(z.monat.get((m[0] - 1, m[1]), {}), feld, mz[schluessel]["vorjahr"], f"{schluessel}.vorjahr",
                          flaeche, (zr["wert"], r, g, "vorjahr"))[0]
        elif mz["autarkie_prozent"] is not None or mz["eigenverbrauch_prozent"] is not None:
            fehler.append("monatszahl: Prozentwerte bei mehreren Monaten")
    elif mz["ertrag_je_kwp"] is not None:
        fehler.append("monatszahl bei gesamt")
    summen = d["summen"]
    if g is None and summen is None:
        fehler.append("summen fehlen ohne g")
    elif g is None:
        n += _vergleich(e.reihe_n(z.zellen, "anlagen", r), summen["anlagen"], "summen.anlagen", fehler)
        n += _vergleich(e.reihe_n(z.zellen, "anlagen", r), summen["kwp"], "summen.kwp", fehler)
        n += lage(z.zellen, "speicher", summen["speicher_kwh_median"], "summen.speicher_median",
                  "Median der Speicherkapazität", (r,))[0]
        # Regel 17: die Reihe der Speicher-Summe entsteht mit der Schwelle acht; eine Zeile darunter steht nicht da.
        summe_n = e.reihe_n(z.zellen, "speicher", r, SUMME_NEBEN_LAGE_AB)
        if summe_n < SUMME_NEBEN_LAGE_AB:
            n += 1
            if summen["speicher_kwh"].get("status") != "unter_mindestgruppe":
                fehler.append(f"summen.speicher_kwh: Zeile unter acht Anlagen gezeigt (SQL {summe_n})")
        else:
            n += _vergleich(summe_n, summen["speicher_kwh"], "summen.speicher_kwh", fehler)
        if zr["von"]:
            monate = _monate_von_bis(zr["von"], zr["bis"])
            for feld in SUMMEN_AUS_MONATEN:
                auswahl = e.zeit_auswahl(feld, monate, r)
                erwartet = await z.verschiedene(feld, auswahl) if auswahl else 0
                n += _vergleich(erwartet, summen[feld], f"summen.{feld}", fehler)
                if "wert" in summen[feld]:
                    gezaehlt = sorted(auswahl)
                    if summen[feld].get("monate_gezaehlt") != len(gezaehlt) or \
                            summen[feld].get("erster_monat") != "%04d-%02d" % gezaehlt[0]:
                        fehler.append(f"summen.{feld}: gezählte Monate {summen[feld].get('monate_gezaehlt')} "
                                      f"ab {summen[feld].get('erster_monat')} gegen SQL {len(gezaehlt)}")
    # Jahresertrag nach Region: g wirkt, r nicht. Obergruppen je Zeile (Regel 16): ohne g die ganze Community;
    # mit g die Region(en) der Zeile ohne g und die Größenklasse über alle Regionen.
    _, nur_g = e.filter_zellen(None, g)

    def je(x, mit_g=True):
        return sum(v for (rr, kk), v in z.jahresertrag.items()
                   if rr == x and (not mit_g or nur_g is None or nur_g[0] <= kk <= nur_g[1]))

    je_region = [e.g.Zeile(x, 0, je(x)) for x in e.alle_regionen]
    alle_n = sum(je(x, False) for x in e.alle_regionen)
    klasse_n = sum(je(x) for x in e.alle_regionen)

    def ober_je(xs):
        alle = (alle_n, [])
        return [alle] if g is None else [(sum(je(x, False) for x in xs), [alle]), (klasse_n, [alle])]

    reihe = e.g.mit_uebrige(je_region)
    gezeigt = {zeile["region"]: zeile for zeile in d["jahresertrag_nach_region"]["regionen"]}
    if set(gezeigt) != set(reihe.gezeigt):
        fehler.append("jahresertrag_nach_region: andere Regionen gezeigt")
    for x, zeile in reihe.gezeigt.items():
        obz = ober_je([x])
        if zeile.n >= MINDESTGRUPPE and _verborgen_erwartet(zeile.n, obz):
            verborgen.r16("Jahresertrag nach Region", (g, x))
        n += _vergleich(zeile.n, gezeigt.get(x), f"jahresertrag.{x}", fehler, obz)
    if reihe.uebrige.n:
        obz = ober_je(reihe.im_rest)
        if reihe.uebrige.n >= MINDESTGRUPPE and _verborgen_erwartet(reihe.uebrige.n, obz):
            verborgen.r16("Jahresertrag nach Region", (g, "uebrige"))
        n += _vergleich(reihe.uebrige.n, d["jahresertrag_nach_region"]["uebrige"], "jahresertrag.uebrige", fehler,
                        obz)
    return n


def _rest_pruefen(antworten: dict, fehler: list[str]) -> int:
    """Gesamt minus Gezeigtes je Reihe von Summen: null oder die Zeile «übrige» mit mindestens drei Anlagen (bei der
    Speicher-Summe mindestens acht, §2 Regel 17).

    Summen gibt es nur in einer Aufteilung, der Regionen (§2 Regel 4); die Größen-Achse entfällt. Summen aus
    Monatswerten werden hier nur für einen Monat geprüft. Über mehrere Monate ist jede Summe die Summe einzeln
    gezeigter Monatszellen (:func:`_zeitachse_pruefen`); Gesamt minus Gezeigtes ist dann die Summe der
    Monats-Reste, deren jeder hier je Monat geprüft ist.
    """
    from dz.gruppen import MINDESTGRUPPE, STATUS_UEBRIGE, SUMME_NEBEN_LAGE_AB

    geprueft = 0
    felder = ("anlagen", "kwp", "speicher_kwh", "erzeugt_kwh", "selbst_verbraucht_kwh", "wp_waerme_kwh",
              "wp_strom_kwh", "eauto_km")
    zs = sorted({z for z, _, _ in antworten})
    for z in zs:
        gesamt = antworten[(z, None, None)]
        schluessel = [x for x in gesamt["filter"]["optionen"]["regionen"] if x != "uebrige"]
        gruppe = {x: antworten[(z, x, None)] for x in schluessel}
        rest = antworten.get((z, "uebrige", None))
        for feld in felder:
            if feld in SUMMEN_AUS_MONATEN and gesamt["filter"]["zeitraum"]["art"] != "monat":
                continue
            g_wert = gesamt["summen"][feld]
            if "wert" not in g_wert:
                continue
            gezeigt = [a["summen"][feld] for a in gruppe.values() if a["summen"][feld].get("status") != STATUS_UEBRIGE]
            gezeigt = [w for w in gezeigt if "wert" in w]
            differenz = g_wert["wert"] - sum(w["wert"] for w in gezeigt)
            toleranz = 0.05 * (len(gezeigt) + 2) + 1e-9
            rest_zeilen = [a["summen"][feld] for a in gruppe.values()
                           if a["summen"][feld].get("status") == STATUS_UEBRIGE]
            if rest is not None and rest["summen"][feld].get("status") == STATUS_UEBRIGE:
                rest_zeilen.append(rest["summen"][feld])
            geprueft += 1
            if abs(differenz) <= toleranz:
                continue
            passend = [w for w in rest_zeilen if abs(w["wert"] - differenz) <= toleranz]
            # Speicher-Summe (Regel 17): der Rest gehört zu mindestens acht Anlagen, sonst zu mindestens drei.
            mindest = SUMME_NEBEN_LAGE_AB if feld == "speicher_kwh" else MINDESTGRUPPE
            if not passend or passend[0]["n"] < mindest:
                fehler.append(f"{z} r {feld}: Gesamt minus Gezeigtes {differenz:.1f} ohne Zeile «übrige» "
                              f"ab {mindest} Anlagen")
    return geprueft


# ── Prüfungen aus Schritt A2b (je mit gestelltem Fehler in :func:`_gegenproben`) ─────────────────────────


def _mittelwert_pruefen(obj, fehler: list[str], pfad: str = "") -> int:
    """§2 Regel 4: kein Schlüssel mit «mittelwert» (gleich welcher Schreibung) in irgendeiner Antwort. Zählt Schlüssel."""
    n = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            n += 1
            if "mittelwert" in k.lower():
                fehler.append(f"{pfad}.{k}: Mittelwert")
            n += _mittelwert_pruefen(v, fehler, f"{pfad}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            n += _mittelwert_pruefen(v, fehler, f"{pfad}[{i}]")
    return n


def _summen_g_pruefen(d: dict, g, fehler: list[str]) -> int:
    """§2 Regel 4: ``summen`` ist ``null``, sobald ``g`` gesetzt ist; ``filter.mit_summen`` sagt dasselbe."""
    if d["filter"].get("mit_summen") is not (g is None):
        fehler.append(f"filter.mit_summen {d['filter'].get('mit_summen')} bei g={g}")
    if g is None:
        return 0
    if d["summen"] is not None:
        fehler.append(f"summen bei g={g}")
    return 1


def _lage_stellen(d: dict) -> dict:
    """Jede Stelle mit Lagewerten einer Antwort, je Zahlenreihe benannt (gleicher Name = gleiche Zahlenreihe)."""
    aus = {}
    for groesse, w in d["monatszahl"].items():
        if w:
            for teil in ("zeitraum", "vorjahr"):
                aus[f"monatszahl.{groesse}.{teil}"] = w[teil]
    if d["jahresgang"]:
        for e in d["jahresgang"]["monate"] + d["jahresgang"]["vorjahr_monate"]:
            aus[f"jahresgang.{e['monat']}"] = e
    if d["summen"]:
        aus["summen.speicher_kwh_median"] = d["summen"]["speicher_kwh_median"]
    for zeile in d["jahresertrag_nach_region"]["regionen"]:   # «übrige» trägt je g andere Regionen: über SQL geprüft
        aus[f"jahresertrag.{zeile['region']}"] = zeile
    return aus


def _ober_schluessel(z, r, g) -> list:
    """Obergruppen einer Auswahl als Aufruf-Schlüssel: dieselbe Auswahl mit einem Merkmal weniger — und bei Region und
    Größe zugleich auch die ganze Community (mehrere Stufen, Regel 16: zeigen Zelle und Community Lagewerte, darf ihr
    Abstand nicht eins oder zwei sein, gleich ob die Stufe dazwischen gezeigt oder verborgen ist)."""
    aus = [k for k, gilt in (((z, None, g), r is not None), ((z, r, None), g is not None)) if gilt]
    return aus + [(z, None, None)] if r is not None and g is not None else aus


def _abstand_pruefen(antworten: dict, fehler: list[str], e: _Erwartung | None = None) -> tuple[int, int]:
    """§2 Regel 16 an den Antworten: kein Paar Gruppe und Obergruppe, das in derselben Zahlenreihe beide Lagewerte
    trägt und sich um eine oder zwei Anlagen unterscheidet. Obergruppen ohne eigene Antwort (die Größenklasse über
    alle Regionen und die ganze Community bei «Jahresertrag nach Region») zählt SQL (``e``).

    Ergebnis: (Paare aus zwei Antworten, Zeilen «Jahresertrag nach Region» gegen SQL).
    """
    from dz.gruppen import MINDESTGRUPPE

    paare = 0
    for (z, r, g), d in antworten.items():
        stellen = _lage_stellen(d)
        for ok in _ober_schluessel(z, r, g):
            o = antworten.get(ok)
            if o is None:
                continue
            ostellen = _lage_stellen(o)
            for pfad, w in stellen.items():
                ow = ostellen.get(pfad)
                if "wert" in w and ow is not None and "wert" in ow:
                    paare += 1
                    if 0 < ow["n"] - w["n"] < MINDESTGRUPPE:
                        fehler.append(f"z={z} r={r} g={g} {pfad}: Lagewerte bei Abstand {ow['n'] - w['n']} "
                                      f"zur Obergruppe {ok[1:]}")
    zeilen = 0
    if e is not None:
        je_g: dict = {}
        for (z, r, g), d in antworten.items():
            je_g.setdefault(g, d)   # «Jahresertrag nach Region» hängt nur von g ab
        for g, d in je_g.items():
            _, nur_g = e.filter_zellen(None, g)

            def je(x, mit_g=True):
                return sum(v for (rr, kk), v in e.z.jahresertrag.items()
                           if rr == x and (not mit_g or nur_g is None or nur_g[0] <= kk <= nur_g[1]))

            reihe = e.g.mit_uebrige([e.g.Zeile(x, 0, je(x)) for x in e.alle_regionen])
            alle = sum(je(x, False) for x in e.alle_regionen)
            klasse = sum(je(x) for x in e.alle_regionen)
            jnr = d["jahresertrag_nach_region"]
            for zeile in [*jnr["regionen"], *([jnr["uebrige"]] if jnr["uebrige"] else [])]:
                if "wert" not in zeile:
                    continue
                xs = reihe.im_rest if zeile["region"] == e.g.UEBRIGE else [zeile["region"]]
                ober = [alle] if g is None else [sum(je(x, False) for x in xs), klasse, alle]
                zeilen += 1
                if any(0 < o - zeile["n"] < MINDESTGRUPPE for o in ober):
                    fehler.append(f"g={g} jahresertrag.{zeile['region']}: Lagewerte bei Abstand zur Obergruppe {ober}")
    return paare, zeilen


def _regel17_pruefen(d: dict, fehler: list[str]) -> int:
    """§2 Regel 17: nirgends Summe und Median derselben Größe für eine Gruppe unter acht Anlagen. Zählt Antworten.

    Eine gezeigte Speicher-Summe hat mindestens acht Anlagen; trägt sie die eigene Zeile der Gruppe (nicht «übrige»),
    hat auch der Median daneben mindestens acht."""
    from dz.gruppen import STATUS_UEBRIGE, SUMME_NEBEN_LAGE_AB

    if not d["summen"]:
        return 0
    s, m = d["summen"]["speicher_kwh"], d["summen"]["speicher_kwh_median"]
    if "wert" in s and (s["n"] < SUMME_NEBEN_LAGE_AB or (
            s["status"] != STATUS_UEBRIGE and "wert" in m and m["n"] < SUMME_NEBEN_LAGE_AB)):
        fehler.append(f"summen.speicher_kwh neben Median: n={s['n']} und {m.get('n')}")
    return 1


#: Schlüssel, unter denen eine Anlagenzahl ohne Antwortform stehen darf (nachweislich nie unter drei).
NACKTE_ANLAGENZAHLEN = ("juengster_monat_anlagen", "von")


def _nackt_pruefen(obj, fehler: list[str], pfad: str = "") -> int:
    """§2 Regel 19: jede Anlagenzahl läuft über die Antwortform oder ist nie unter drei.

    Eine Anlagenzahl ohne Form ist jede Zahl unter einem Schlüssel, der auf «anlagen» endet, und unter ``von``
    (Ausstattung). Sie muss mindestens drei sein; ``juengster_monat_anlagen`` und ``von`` sind die erlaubten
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
                    fehler.append(f"{pfad}.{k}: nackte Anlagenzahl {v if isinstance(v, int) and v >= 3 else '<3'}")
            n += _nackt_pruefen(v, fehler, f"{pfad}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            n += _nackt_pruefen(v, fehler, f"{pfad}[{i}]")
    return n


#: Ein-Monats-Summen, deren Wert gegen eine eigene SQL-Summe geprüft wird (Spalte im Bestand).
WERTE_MONAT = ("erzeugt_kwh", "selbst_verbraucht_kwh", "eauto_km")


def _werte_pruefen(d: dict, r, z: _Zaehlung, e: _Erwartung, fehler: list[str]) -> int:
    """Werte, nicht nur Anzahlen: Ein-Monats-Summen ohne Filter und je Region gegen eine eigene SQL-Summe.

    Die Zeile, die eine Region trägt (eigene oder «übrige»), folgt aus ``gruppen.mit_uebrige`` auf den SQL-Zählungen;
    die Summe selbst ist eine eigene Summe in SQL. Toleranz: die Rundung der Antwort (eine Stelle).
    """
    zr = d["filter"]["zeitraum"]
    if zr["art"] != "monat" or d["summen"] is None:
        return 0
    m = _monat_aus(zr["von"])
    n = 0
    for feld in WERTE_MONAT:
        w = d["summen"][feld]
        if "wert" not in w:
            continue
        regionen, _ = e.zeit_auswahl(feld, [m], r)[m]
        soll = sum(v[feld] for (rr, _), v in z.monat_summe.get(m, {}).items() if regionen is None or rr in regionen)
        n += 1
        if abs(w["wert"] - soll) > 0.05 + 1e-6:
            fehler.append(f"summen.{feld}: weicht von der eigenen SQL-Summe ab")   # ohne Werte in der Ausgabe
    for feld, zaehl, schwelle in (("kwp", "anlagen", None), ("speicher_kwh", "speicher", e.g.SUMME_NEBEN_LAGE_AB)):
        w = d["summen"][feld]
        if "wert" not in w:
            continue
        regionen = e.reihe_regionen(z.zellen, zaehl, r, schwelle)
        soll = sum(v[feld] for (rr, _), v in z.stamm_summe.items() if regionen is None or rr in regionen)
        n += 1
        if abs(w["wert"] - soll) > 0.05 + 1e-6:
            fehler.append(f"summen.{feld}: weicht von der eigenen SQL-Summe ab")   # ohne Werte in der Ausgabe
    return n


def _gegenproben(antworten: dict, z: _Zaehlung, e: _Erwartung) -> list[tuple[str, bool]]:
    """Je Prüfung aus A2b ein gestellter Fehler an einer Kopie einer echten Antwort: schlägt die Prüfung an?"""
    import copy

    from dz.gruppen import SUMME_NEBEN_LAGE_AB

    ergebnis: list[tuple[str, bool]] = []

    def probe(name: str, pruefung) -> None:
        fehler: list[str] = []
        pruefung(fehler)
        ergebnis.append((name, bool(fehler)))

    def erste(bedingung):
        return next((k for k, d in antworten.items() if bedingung(k, d)), None)

    k = erste(lambda k, d: d["monatszahl"]["ertrag_je_kwp"] is not None)
    d = copy.deepcopy(antworten[k])
    d["monatszahl"]["ertrag_je_kwp"]["mittelwert"] = {"wert": 1.0, "n": 50, "status": "ok"}
    probe("kein Mittelwert", lambda f: _mittelwert_pruefen(d, f))

    kg = erste(lambda k, d: k[2] is not None)
    dg = copy.deepcopy(antworten[kg])
    dg["summen"] = copy.deepcopy(antworten[(kg[0], None, None)]["summen"])
    probe("summen null bei g", lambda f: _summen_g_pruefen(dg, kg[2], f))

    pfad = "monatszahl.ertrag_je_kwp.zeitraum"
    kr = erste(lambda k, d: k[1] is not None and k[2] is None and "wert" in _lage_stellen(d).get(pfad, {})
               and "wert" in _lage_stellen(antworten[(k[0], None, None)]).get(pfad, {}))
    gemeinschaft = antworten[(kr[0], None, None)]
    dr = copy.deepcopy(antworten[kr])
    dr["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["n"] = gemeinschaft["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["n"] - 1
    probe("Regel 16 (Paar aus zwei Antworten)",
          lambda f: _abstand_pruefen({(kr[0], None, None): gemeinschaft, kr: dr}, f))
    kc = erste(lambda k, d: k[1] is not None and k[2] is not None and "wert" in _lage_stellen(d).get(pfad, {})
               and "wert" in _lage_stellen(antworten[(k[0], None, None)]).get(pfad, {}))
    gem_c = antworten[(kc[0], None, None)]
    dc = copy.deepcopy(antworten[kc])
    dc["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["n"] = gem_c["monatszahl"]["ertrag_je_kwp"]["zeitraum"]["n"] - 2
    probe("Regel 16 (Zelle gegen Community, mehrere Stufen)",
          lambda f: _abstand_pruefen({(kc[0], None, None): gem_c, kc: dc}, f))
    kj = erste(lambda k, d: k[2] is not None and any("wert" in z_ for z_ in d["jahresertrag_nach_region"]["regionen"]))
    dj = copy.deepcopy(antworten[kj])
    zeile = next(z_ for z_ in dj["jahresertrag_nach_region"]["regionen"] if "wert" in z_)
    _, nur_g = e.filter_zellen(None, kj[2])
    klasse = sum(v for (rr, kk), v in z.jahresertrag.items() if nur_g[0] <= kk <= nur_g[1])
    zeile["n"] = klasse - 1
    probe("Regel 16 (Jahresertrag gegen SQL)", lambda f: _abstand_pruefen({kj: dj}, f, e))

    # Regel 17 gegen Regel 5: eine Region mit eigener Speicher-Summe verborgen, ohne sie in den Rest zu legen.
    kz = erste(lambda k, d: k[1] is not None and k[2] is None and d["summen"]["speicher_kwh"].get("status") == "ok")
    reihe = {k: v for k, v in antworten.items() if k[0] == kz[0] and k[2] is None}
    verborgen = copy.deepcopy(reihe[kz])
    verborgen["summen"]["speicher_kwh"] = {"status": "unter_mindestgruppe"}
    probe("Rest der Speicher-Summe ab acht", lambda f: _rest_pruefen({**reihe, kz: verborgen}, f))

    ks = erste(lambda k, d: d["summen"] is not None and "wert" in d["summen"]["speicher_kwh_median"])
    ds = copy.deepcopy(antworten[ks])
    ds["summen"]["speicher_kwh_median"]["n"] = SUMME_NEBEN_LAGE_AB - 1
    ds["summen"]["speicher_kwh"] = {"wert": 70.0, "n": SUMME_NEBEN_LAGE_AB - 1, "status": "ok"}
    probe("Regel 17", lambda f: _regel17_pruefen(ds, f))

    dn = copy.deepcopy(antworten[k])
    dn["kopf"]["vormonat_anlagen"] = 2
    probe("nackte Anlagenzahl", lambda f: _nackt_pruefen(dn, f))

    kw = erste(lambda k, d: k[1] is not None and d["summen"] is not None and d["filter"]["zeitraum"]["art"] == "monat"
               and "wert" in d["summen"]["erzeugt_kwh"])
    dw = copy.deepcopy(antworten[kw])
    dw["summen"]["erzeugt_kwh"]["wert"] += 1.0
    probe("Werte gegen SQL", lambda f: _werte_pruefen(dw, kw[1], z, e, f))
    return ergebnis


async def _dz() -> int:
    import time

    import httpx

    _zugang_setzen(vorschau=True)
    from core.database import engine
    import main

    await _kopie_pruefen(engine)
    beginn = time.monotonic()
    zaehlung = _Zaehlung(engine)
    await zaehlung.laden()
    erwartung = _Erwartung(zaehlung)
    basis = f"/{VORSCHAU_PFAD_MESSUNG}/api/dz/lage"
    fehler: list[str] = []
    antworten: dict = {}
    verborgen = _Verborgen()
    werte = anlagenzahlen = 0
    zahl = dict.fromkeys(("mittelwert", "summen_g", "regel17", "nackt", "werte"), 0)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://kopie") as client:
        start = (await client.get(basis)).json()
        opt = start["filter"]["optionen"]
        zs = [*opt["monate"], "12m", *opt["jahre"], "gesamt"]
        rs = [None, *opt["regionen"]]
        gs = [None, *(k["g"] for k in opt["groessen"])]
        for z in zs:
            for r in rs:
                for g in gs:
                    params = {k: v for k, v in (("z", z), ("r", r), ("g", g)) if v is not None}
                    antwort = await client.get(basis, params=params)
                    if antwort.status_code != 200:
                        fehler.append(f"{params}: Status {antwort.status_code}")
                        continue
                    if antwort.headers.get("x-robots-tag") != "noindex, nofollow":
                        fehler.append(f"{params}: Kopfzeile fehlt")
                    d = antwort.json()
                    antworten[(z, r, g)] = d
                    vorher = len(fehler)
                    werte += _form_pruefen(d, "", fehler)
                    anlagenzahlen += await _anlagenzahlen_pruefen(d, r, g, zaehlung, erwartung, fehler, verborgen)
                    zahl["mittelwert"] += _mittelwert_pruefen(d, fehler)
                    zahl["summen_g"] += _summen_g_pruefen(d, g, fehler)
                    zahl["regel17"] += _regel17_pruefen(d, fehler)
                    zahl["nackt"] += _nackt_pruefen(d, fehler)
                    if g is None:
                        zahl["werte"] += _werte_pruefen(d, r, zaehlung, erwartung, fehler)
                    for i in range(vorher, len(fehler)):
                        fehler[i] = f"{params} {fehler[i]}"
        # §2 Regel 19: ein Monat unter der Mindestgruppe antwortet wie ein Monat ohne Daten (und sein Jahr ebenso).
        klein = [m for m, v in sorted(zaehlung.monat.items()) if 0 < sum(x["zeilen"] for x in v.values()) < 3]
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
    for name, erwartet in (("monatswerte", zaehlung.monatswerte), ("regionen", len(erwartung.alle_regionen))):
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
    paare, jnr_zeilen = _abstand_pruefen(antworten, fehler, erwartung)
    gegenproben = _gegenproben(antworten, zaehlung, erwartung)
    for name, schlaegt_an in gegenproben:
        if not schlaegt_an:
            fehler.append(f"Gegenprobe «{name}»: der gestellte Fehler wird nicht erkannt")
    await engine.dispose()
    dauer = time.monotonic() - beginn
    print(f"dz: {len(antworten)} Aufrufe ({len(zs)} Zeiträume × {len(rs)} Regionen × {len(gs)} Größen), "
          f"{werte} Werte in der Form geprüft, {anlagenzahlen} Anlagenzahlen gegen SQL, "
          f"{reihen} Reihen «Gesamt minus Gezeigtes» (Regionen), {zeitachse} Summen über mehrere Monate gegen ihre "
          f"Monatszellen; {len(fehler)} Fehler; {dauer:.1f} s")
    print(f"  A2b: kein Mittelwert {zahl['mittelwert']} Schlüssel · summen null bei g {zahl['summen_g']} Antworten · "
          f"Regel 16 {paare} Paare Gruppe/Obergruppe mit Lagewerten und {jnr_zeilen} Zeilen «Jahresertrag nach Region» "
          f"gegen SQL · Regel 17 {zahl['regel17']} Antworten mit Speicher-Summe und -Median · nackte Anlagenzahlen "
          f"{zahl['nackt']} · Werte gegen SQL {zahl['werte']} Summen · Regel 19 {regel19} Monate und Jahre unter der "
          f"Mindestgruppe")
    print("  Gegenproben (gestellter Fehler erkannt): "
          + " · ".join(f"{name} {'ja' if an else 'NEIN'}" for name, an in gegenproben))
    print("  An der Kopie verborgen (Stellen, je einmal gezählt): Abstandsregel "
          + (" · ".join(f"{f} {len(s)}" for f, s in sorted(verborgen.regel16.items())) or "keine")
          + "; davon nur über mehrere Stufen: "
          + (" · ".join(f"{f} {len(s_)}" for f, s_ in sorted(verborgen.mehrstufig.items())) or "keine"))
    speicher = [erwartung.g.Zeile(x, 0, _summe_zellen(zaehlung.zellen, "speicher", {x}, None))
                for x in erwartung.alle_regionen]
    rest8 = erwartung.g.mit_uebrige(speicher, erwartung.g.SUMME_NEBEN_LAGE_AB)
    rest3 = erwartung.g.mit_uebrige(speicher)
    print(f"  Speicher-Summe (Regel 17, Schwelle acht): {len(rest8.im_rest)} von {len(speicher)} Regionen im Rest "
          f"(mit der Mindestgruppe wären es {len(rest3.im_rest)}), {len(rest8.gezeigt)} mit eigener Zeile")
    print(f"  Kopf: {kopf['anlagen'].get('wert')} Anlagen, {kopf['monatswerte']} Monatswerte, {kopf['regionen']} "
          f"Regionen, jüngster Monat {kopf['juengster_monat']} mit {kopf['juengster_monat_anlagen']} "
          f"(Vormonat {kopf['vormonat_anlagen'].get('wert', 'unter 3')}), vorläufig {kopf['vorlaeufig']}")
    for f in fehler[:40]:
        print(f"  FEHLER {f}")
    return 0 if not fehler else 1


def _zeitachse_pruefen(antworten: dict, fehler: list[str]) -> int:
    """§2 Regel 14: jede Summe aus Monatswerten über mehrere Monate = Summe der einzeln gezeigten Monatszellen.

    Je Gruppe (ohne, jede Region, ``uebrige``, jede Größenklasse) und Zeitraum aus mehreren Monaten: die Summe
    mit eigener Zeile ist die Summe der Monatsantworten derselben Gruppe mit eigener Zelle; die Zeile «übrige»
    ist die Summe der Monatsantworten mit Status ``uebrige``. Toleranz: die Rundung je Zelle (0,05).
    """
    from dz.gruppen import STATUS_UEBRIGE

    geprueft = 0
    for (z, r, g), d in antworten.items():
        zr = d["filter"]["zeitraum"]
        if zr["art"] == "monat" or d["summen"] is None or not zr["von"]:
            continue
        monate = ["%04d-%02d" % m for m in _monate_von_bis(zr["von"], zr["bis"])]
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
            if abs(wert["wert"] - summe) > 0.05 * (len(teile) + 1) + 1e-9:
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
