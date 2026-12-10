"""Nachmessung an der Kopie des Bestands — «Community-Site: Neu» (Schritt A1, 10.12.2026).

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
# Zwei Prüfungen je Antwort: (1) die Form — kein Wert mit einer Anlagenzahl unter drei, kein Quartil unter
# fünf, kein ``unter_mindestgruppe`` mit Wert oder Zahl, kein Höchst- oder Kleinstwert; (2) jede genannte
# Anlagenzahl gleich einer eigenen Zählung in SQL direkt an der Kopie (nicht über ``dz/bestand.py``). Gezählt
# wird je Zelle (Region × Rohklasse der Größe); eine Gruppe ist die Summe ihrer Zellen. Welche Gruppen einer
# Reihe gezeigt werden und welche im Rest stehen, folgt aus ``dz/gruppen`` — angewandt auf die SQL-Zählungen.
# Der Jahresertrag je Anlage hat keine SQL-Form; er kommt als zweiter Weg direkt aus ``core/spez_ertrag``
# (nicht über den Bestand). Dazu für jede Reihe von Summen: Gesamt minus Gezeigtes ist null oder die Zeile
# «übrige» mit mindestens drei Anlagen.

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

    def zeit_auswahl(self, feld: str, monate: list, r, g) -> dict:
        """Regel 14 auf den SQL-Zählungen: je Monat die eigene Zelle der Gruppe oder der Rest des Monats."""
        from dz.gruppen import MINDESTGRUPPE

        eigen: dict = {}
        rest: dict = {}
        for m in monate:
            zellen = self.z.monat_feld.get(m, {})
            if r is None and g is None:
                if sum(v.get(feld, 0) for v in zellen.values()) >= MINDESTGRUPPE:
                    eigen[m] = (None, None)
                continue
            if r is not None:
                schluessel = self.alle_regionen
                bereich = {x: ({x}, None) for x in schluessel}
            else:
                schluessel = [k.schluessel for k in self.klassen]
                bereich = {k.schluessel: (None, set(range(k.von, k.bis + 1))) for k in self.klassen}

            def n_von(x):
                rr, kk = bereich[x]
                return sum(v.get(feld, 0) for (zr, zk), v in zellen.items()
                           if (rr is None or zr in rr) and (kk is None or zk in kk))

            e = self.g.mit_uebrige([self.g.Zeile(x, 0, n_von(x)) for x in schluessel])
            gefragt = r if r is not None else g
            if gefragt in e.gezeigt:
                eigen[m] = bereich[gefragt]
            elif e.uebrige.n >= MINDESTGRUPPE:
                rr = set().union(*[bereich[x][0] or set() for x in e.im_rest]) if r is not None else None
                kk = set().union(*[bereich[x][1] or set() for x in e.im_rest]) if r is None else None
                rest[m] = (rr, kk)
        return eigen if eigen or (r is None and g is None) else rest

    def reihe_n(self, daten: dict, feld: str, r, g) -> int:
        """Anlagenzahl der Zeile, die eine feste Gruppe in ihrer Reihe trägt (eigene Zeile oder «übrige»)."""
        if r is None and g is None:
            return _summe_zellen(daten, feld, None, None)
        if r is not None:
            zeilen = [self.g.Zeile(x, 0, _summe_zellen(daten, feld, {x}, None)) for x in self.alle_regionen]
            gefragt = r
        else:
            zeilen = [self.g.Zeile(k.schluessel, 0, _summe_zellen(daten, feld, None, (k.von, k.bis)))
                      for k in self.klassen]
            gefragt = g
        zeile, _ = self.g.mit_uebrige(zeilen).zeile_fuer(gefragt)
        return zeile.n


def _vergleich(erwartet: int, ist: dict | None, pfad: str, fehler: list[str]) -> int:
    from dz.gruppen import MINDESTGRUPPE, STATUS_UNTER

    if ist is None:
        fehler.append(f"{pfad}: fehlt")
        return 0
    if erwartet < MINDESTGRUPPE:
        if ist.get("status") != STATUS_UNTER:
            fehler.append(f"{pfad}: erwartet unter_mindestgruppe (SQL {erwartet}), steht {ist}")
    elif ist.get("n") != erwartet:
        fehler.append(f"{pfad}: n={ist.get('n')} gegen SQL {erwartet}")
    return 1


async def _anlagenzahlen_pruefen(d: dict, r, g, z: _Zaehlung, e: _Erwartung, fehler: list[str]) -> int:
    regionen, klassen = e.filter_zellen(r, g)
    fest = r is None or g is None
    n = 0
    zr = d["filter"]["zeitraum"]

    def zelle(daten, feld):
        return _summe_zellen(daten, feld, regionen, klassen)

    for name, feld in (("speicher", "speicher"), ("waermepumpe", "waermepumpe"), ("eauto", "eauto"),
                       ("wallbox", "wallbox"), ("balkonkraftwerk", "balkonkraftwerk")):
        n += _vergleich(zelle(z.zellen, feld), d["ausstattung"][name], f"ausstattung.{name}", fehler)
        if d["ausstattung"][name].get("von") not in (None, zelle(z.zellen, "anlagen")):
            fehler.append(f"ausstattung.{name}.von")
    for eintrag in d["anlagen_mit_daten"]:
        n += _vergleich(zelle(z.monat.get(_monat_aus(eintrag["monat"]), {}), "zeilen"), eintrag,
                        f"anlagen_mit_daten.{eintrag['monat']}", fehler)
    if d["jahresgang"]:
        for eintrag in d["jahresgang"]["monate"] + d["jahresgang"]["vorjahr_monate"]:
            n += _vergleich(zelle(z.monat.get(_monat_aus(eintrag["monat"]), {}), "ertrag"), eintrag,
                            f"jahresgang.{eintrag['monat']}", fehler)
    mz = d["monatszahl"]
    if zr["art"] != "gesamt" and zr["von"]:
        von, bis = _mi(*_monat_aus(zr["von"])), _mi(*_monat_aus(zr["bis"]))
        jetzt, vorher = await z.fenster(von, bis), await z.fenster(von - 12, bis - 12)
        n += _vergleich(zelle(jetzt, "vollstaendig"), mz["ertrag_je_kwp"]["zeitraum"], "monatszahl", fehler)
        n += _vergleich(zelle(vorher, "vollstaendig"), mz["ertrag_je_kwp"]["vorjahr"], "monatszahl.vorjahr", fehler)
        if fest:
            n += _vergleich(e.reihe_n(jetzt, "vollstaendig", r, g), mz["ertrag_je_kwp"].get("mittelwert"),
                            "monatszahl.mittelwert", fehler)
            n += _vergleich(e.reihe_n(vorher, "vollstaendig", r, g), mz["ertrag_je_kwp"].get("mittelwert_vorjahr"),
                            "monatszahl.mittelwert_vorjahr", fehler)
        elif "mittelwert" in mz["ertrag_je_kwp"]:
            fehler.append("monatszahl: Mittelwert bei freier Fläche")
        if zr["art"] == "monat":
            m = _monat_aus(zr["von"])
            for feld, schluessel in (("autarkie", "autarkie_prozent"), ("eigenverbrauch", "eigenverbrauch_prozent")):
                n += _vergleich(zelle(z.monat.get(m, {}), feld), mz[schluessel]["zeitraum"], schluessel, fehler)
                n += _vergleich(zelle(z.monat.get((m[0] - 1, m[1]), {}), feld), mz[schluessel]["vorjahr"],
                                f"{schluessel}.vorjahr", fehler)
        elif mz["autarkie_prozent"] is not None or mz["eigenverbrauch_prozent"] is not None:
            fehler.append("monatszahl: Prozentwerte bei mehreren Monaten")
    elif mz["ertrag_je_kwp"] is not None:
        fehler.append("monatszahl bei gesamt")
    summen = d["summen"]
    if not fest:
        if summen is not None:
            fehler.append("summen bei freier Fläche")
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
    je_region = [e.g.Zeile(x, 0, sum(v for (rr, kk), v in z.jahresertrag.items()
                                    if rr == x and (nur_g is None or nur_g[0] <= kk <= nur_g[1])))
                 for x in e.alle_regionen]
    reihe = e.g.mit_uebrige(je_region)
    gezeigt = {zeile["region"]: zeile for zeile in d["jahresertrag_nach_region"]["regionen"]}
    if set(gezeigt) != set(reihe.gezeigt):
        fehler.append("jahresertrag_nach_region: andere Regionen gezeigt")
    for x, zeile in reihe.gezeigt.items():
        n += _vergleich(zeile.n, gezeigt.get(x), f"jahresertrag.{x}", fehler)
    if reihe.uebrige.n:
        n += _vergleich(reihe.uebrige.n, d["jahresertrag_nach_region"]["uebrige"], "jahresertrag.uebrige", fehler)
    return n


def _rest_pruefen(antworten: dict, fehler: list[str]) -> int:
    """Gesamt minus Gezeigtes je Reihe von Summen: null oder die Zeile «übrige» mit mindestens drei Anlagen.

    Summen aus Monatswerten werden hier nur für einen Monat geprüft. Über mehrere Monate ist jede Summe die
    Summe einzeln gezeigter Monatszellen (:func:`_zeitachse_pruefen`); Gesamt minus Gezeigtes ist dann die Summe
    der Monats-Reste, deren jeder hier je Monat geprüft ist.
    """
    from dz.gruppen import MINDESTGRUPPE, STATUS_UEBRIGE

    geprueft = 0
    felder = ("anlagen", "kwp", "speicher_kwh", "erzeugt_kwh", "selbst_verbraucht_kwh", "wp_waerme_kwh",
              "wp_strom_kwh", "eauto_km")
    zs = sorted({z for z, _, _ in antworten})
    for z in zs:
        gesamt = antworten[(z, None, None)]
        for achse in ("r", "g"):
            if achse == "r":
                schluessel = [x for x in gesamt["filter"]["optionen"]["regionen"] if x != "uebrige"]
                gruppe = {x: antworten[(z, x, None)] for x in schluessel}
                rest = antworten.get((z, "uebrige", None))
            else:
                schluessel = [k["g"] for k in gesamt["filter"]["optionen"]["groessen"]]
                gruppe = {x: antworten[(z, None, x)] for x in schluessel}
                rest = None  # die Größenreihe hat keinen wählbaren Rest; ihr Rest steht in jeder Antwort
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
                if not passend or passend[0]["n"] < MINDESTGRUPPE:
                    fehler.append(f"{z} {achse} {feld}: Gesamt minus Gezeigtes {differenz:.1f} ohne Zeile «übrige»")
    return geprueft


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
    werte = anlagenzahlen = 0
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
                    anlagenzahlen += await _anlagenzahlen_pruefen(d, r, g, zaehlung, erwartung, fehler)
                    for i in range(vorher, len(fehler)):
                        fehler[i] = f"{params} {fehler[i]}"
    kopf = start["kopf"]
    for name, erwartet in (("anlagen", sum(v["anlagen"] for v in zaehlung.zellen.values())),
                           ("monatswerte", zaehlung.monatswerte),
                           ("regionen", len(erwartung.alle_regionen))):
        anlagenzahlen += 1
        if kopf[name] != erwartet:
            fehler.append(f"kopf.{name}: {kopf[name]} gegen SQL {erwartet}")
    juengster = _monat_aus(kopf["juengster_monat"])
    vor = (juengster[0] - 1, 12) if juengster[1] == 1 else (juengster[0], juengster[1] - 1)
    for name, monat in (("juengster_monat_anlagen", juengster), ("vormonat_anlagen", vor)):
        anlagenzahlen += 1
        erwartet = _summe_zellen(zaehlung.monat.get(monat, {}), "zeilen", None, None)
        if kopf[name] != erwartet:
            fehler.append(f"kopf.{name}: {kopf[name]} gegen SQL {erwartet}")
    reihen = _rest_pruefen(antworten, fehler)
    zeitachse = _zeitachse_pruefen(antworten, fehler)
    await engine.dispose()
    dauer = time.monotonic() - beginn
    print(f"dz: {len(antworten)} Aufrufe ({len(zs)} Zeiträume × {len(rs)} Regionen × {len(gs)} Größen), "
          f"{werte} Werte in der Form geprüft, {anlagenzahlen} Anlagenzahlen gegen SQL, "
          f"{reihen} Reihen «Gesamt minus Gezeigtes», {zeitachse} Summen über mehrere Monate gegen ihre "
          f"Monatszellen; {len(fehler)} Fehler; {dauer:.1f} s")
    print(f"  Kopf: {kopf['anlagen']} Anlagen, {kopf['monatswerte']} Monatswerte, {kopf['regionen']} Regionen, "
          f"jüngster Monat {kopf['juengster_monat']} mit {kopf['juengster_monat_anlagen']} "
          f"(Vormonat {kopf['vormonat_anlagen']}), vorläufig {kopf['vorlaeufig']}")
    for f in fehler[:40]:
        print(f"  FEHLER {f}")
    return 0 if not fehler else 1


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
