"""Der Bestand der neuen Seite: Anlagen und Monatswerte, einmal geladen, zehn Minuten gehalten (Bau-Konzept §2 Regel 8).

* **Nur abgeschlossene Monate** — derselbe Filter wie die Monatsreihen der alten Routen
  (``core/spez_ertrag.nur_abgeschlossene_monate``).
* **Unmögliche Mengen zählen nicht** — über die ``…_zaehlt_zeile``-Prädikate aus ``core/mengen_plausibel``
  (Regel W und V; keine Regel ist hier kopiert): Wärmepumpen-Strom nur, wo ``wp_strom_zaehlt_zeile``,
  Wärme (Heizung + Warmwasser) nur, wo ``wp_waerme_zaehlt_zeile`` gilt; die Ladung der Wallbox nur, wo
  ``wallbox_zaehlt_zeile``, die Ladung des E-Autos nur, wo ``eauto_ladung_zaehlt_zeile`` gilt (Schritt A4); woraus die
  Ladung des E-Autos und Zähler und Kilometer von «Verbrauch je 100 km» gebildet werden (Heimladung aus der Wallbox,
  13.12.2026), steht nur dort (``eauto_ladung_zeile``, ``eauto_ladung_pv_zeile``, ``eauto_verbrauch_*_zeile``). Ein Feld,
  das nicht zählt, steht hier als ``None`` und mit ihm seine Teilmengen (PV-Teil der Wallbox-Ladung, PV-Teil der
  E-Auto-Ladung). Gespeichert bleibt alles. Für ``autarkie_prozent`` und ``eigenverbrauch_prozent`` gibt es dort kein
  Prädikat; jede Zeile mit Wert zählt. Erzeugung, Eigenverbrauch, **Kilometer** (sie bleiben als Menge stehen, auch
  wenn die Ladung des Monats nicht zählt), Soll, Erzeugung des Balkonkraftwerks, Ladung und Entladung des Speichers
  und die Zahl der Ladevorgänge sind keine Regel-Felder (Docstring des Moduls).
* **Arbeitszahl** (Schritt A4): ``wp_jaz`` trägt die Teile der Zeile nur, wo ``core/wp_jaz.traegt_arbeitszahl_zeile``
  gilt (P12, Plausibilität, Zeitraum, N-832); die Arbeitszahl selbst bildet nur ``core/wp_jaz.jaz_aus_zeilen``.
* **Jahresertrag je Anlage** aus ``core/spez_ertrag.lade_spez_jahresertraege`` — keine eigene Formel.

Der Speicher ist je Prozess; ``zuruecksetzen()`` leert ihn (Tests).
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.mengen_plausibel import (
    eauto_ladung_pv_zeile, eauto_ladung_zaehlt_zeile, eauto_ladung_zeile, eauto_verbrauch_km_zeile,
    eauto_verbrauch_kwh_zeile, wallbox_zaehlt_zeile, wp_strom_zaehlt_zeile, wp_waerme_zaehlt_zeile,
)
from core.spez_ertrag import SpezJahresertrag, lade_spez_jahresertraege, nur_abgeschlossene_monate
from core.wp_jaz import traegt_arbeitszahl_zeile
from models import Anlage, Monatswert

#: So lange gilt ein geladener Bestand (Sekunden).
HALTEZEIT_S = 600

Monat = tuple[int, int]


@dataclass(frozen=True)
class AnlageZeile:
    id: int
    region: str
    kwp: float
    speicher_kwh: float | None
    bkw_wp: float | None
    ausrichtung: str
    neigung_grad: int | None
    installation_jahr: int | None
    hat_speicher: bool
    hat_waermepumpe: bool
    hat_eauto: bool
    hat_wallbox: bool
    hat_balkonkraftwerk: bool
    #: Bauart der Wärmepumpe (``luft_wasser`` …), ``None`` ohne Angabe.
    wp_art: str | None = None
    #: ``keine`` · ``aktiv`` · ``passiv``; ``None`` Altbestand (zählt nicht als passiv).
    kuehlung_art: str | None = None
    #: Jahres-Soll der Anlage (PVGIS, von eedc gesendet; ``None`` ohne Angabe) — Schritt A6, Hochrechnung des Jahres.
    soll_jahr_kwh: float | None = None


@dataclass(frozen=True)
class JazZeile:
    """Die Teile einer Monatszeile, aus denen ``core/wp_jaz.jaz_aus_zeilen`` die Arbeitszahl bildet (Namen wie im
    Modell, damit ``funktionsfremd_abzug_zeile`` sie liest)."""

    wp_stromverbrauch_kwh: float | None
    wp_heizwaerme_kwh: float | None
    wp_warmwasser_kwh: float | None
    wp_strom_funktionsfremd_abzug_kwh: float | None
    wp_strom_kuehlen_kwh: float | None


@dataclass(frozen=True)
class MonatsZeile:
    anlage_id: int
    monat: Monat
    ertrag_kwh: float | None
    eigenverbrauch_kwh: float | None
    #: ``None``, wenn nicht gesendet oder nach Regel W/V nicht zählend.
    wp_strom_kwh: float | None
    #: Heizung + Warmwasser; ``None``, wenn beides fehlt oder nach Regel W nicht zählend.
    wp_waerme_kwh: float | None
    eauto_km: float | None
    autarkie_prozent: float | None
    eigenverbrauch_prozent: float | None
    #: Langjähriges Soll des Monats (PVGIS, von eedc je Anlage gesendet).
    soll_ertrag_kwh: float | None
    #: Erzeugung des Balkonkraftwerks (in ``ertrag_kwh`` enthalten, ``schemas.py``).
    bkw_erzeugung_kwh: float | None
    # ── Schritt A4 ──
    speicher_ladung_kwh: float | None = None
    speicher_entladung_kwh: float | None = None
    #: Teile der Arbeitszahl, nur wenn die Zeile eine trägt (``core/wp_jaz.traegt_arbeitszahl_zeile``).
    wp_jaz: JazZeile | None = None
    #: Ladung des E-Autos (gesamt) und ihr PV-Teil — ``None``, wenn die Ladung nach Regel V nicht zählt. Woraus sie
    #: gebildet wird (Heimladung aus der Wallbox, 13.12.2026), steht in ``core/mengen_plausibel`` (``eauto_ladung_zeile``).
    eauto_ladung_kwh: float | None = None
    eauto_ladung_pv_kwh: float | None = None
    #: Zähler und Kilometer von «Verbrauch je 100 km» — ``None``, wo die Zeile dafür nicht zählt
    #: (``core/mengen_plausibel.eauto_verbrauch_*_zeile``: Regel V und Regel 2).
    eauto_verbrauch_kwh: float | None = None
    eauto_verbrauch_km: float | None = None
    #: Ladung an der Wallbox und ihr PV-Teil — ``None``, wenn die Ladung nach Regel V nicht zählt.
    wallbox_ladung_kwh: float | None = None
    wallbox_ladung_pv_kwh: float | None = None
    wallbox_ladevorgaenge: int | None = None
    # ── Bau-Konzept §2 Regel 21 und 22 ──
    #: Netzbezug des Hauses (Nenner der Autarkie über mehrere Monate, ``komponenten.AUTARKIE``).
    netzbezug_kwh: float | None = None
    #: Netzladung des Speichers, wie gesendet (der Client sendet sie nur über null; Regel 22, ohne Ausschluss).
    speicher_ladung_netz_kwh: float | None = None


@dataclass
class Bestand:
    anlagen: dict[int, AnlageZeile]
    monate: list[MonatsZeile]
    jahresertrag: dict[int, SpezJahresertrag]
    geladen_am: datetime

    def __post_init__(self) -> None:
        self.je_anlage: dict[int, dict[Monat, MonatsZeile]] = {}
        for z in self.monate:
            self.je_anlage.setdefault(z.anlage_id, {})[z.monat] = z
        self.je_monat: dict[Monat, list[MonatsZeile]] = {}
        for z in self.monate:
            self.je_monat.setdefault(z.monat, []).append(z)
        self.anzahl_je_monat: dict[Monat, int] = {m: len(zs) for m, zs in self.je_monat.items()}

    @property
    def alle_monate(self) -> list[Monat]:
        return sorted(self.anzahl_je_monat)


def _waerme(mw) -> float | None:
    if mw.wp_heizwaerme_kwh is None and mw.wp_warmwasser_kwh is None:
        return None
    return (mw.wp_heizwaerme_kwh or 0.0) + (mw.wp_warmwasser_kwh or 0.0)


async def _laden(db: AsyncSession) -> Bestand:
    anlagen_orm = (await db.execute(select(Anlage))).scalars().all()
    anlagen = {
        a.id: AnlageZeile(
            id=a.id, region=a.region, kwp=a.kwp, speicher_kwh=a.speicher_kwh, bkw_wp=a.bkw_wp,
            ausrichtung=a.ausrichtung, neigung_grad=a.neigung_grad, installation_jahr=a.installation_jahr,
            hat_speicher=a.speicher_kwh is not None and a.speicher_kwh > 0,
            hat_waermepumpe=bool(a.hat_waermepumpe), hat_eauto=bool(a.hat_eauto),
            hat_wallbox=bool(a.hat_wallbox), hat_balkonkraftwerk=bool(a.hat_balkonkraftwerk),
            wp_art=a.wp_art, kuehlung_art=a.kuehlung_art, soll_jahr_kwh=a.soll_jahr_kwh,
        )
        for a in anlagen_orm
    }
    orm_je_id = {a.id: a for a in anlagen_orm}
    zeilen = (await db.execute(select(Monatswert).where(nur_abgeschlossene_monate()))).scalars().all()
    monate = []
    for mw in zeilen:
        anlage = orm_je_id.get(mw.anlage_id)
        strom = mw.wp_stromverbrauch_kwh if wp_strom_zaehlt_zeile(mw, anlage) else None
        waerme = _waerme(mw) if wp_waerme_zaehlt_zeile(mw) else None
        wallbox = wallbox_zaehlt_zeile(mw, anlage)
        eauto = eauto_ladung_zaehlt_zeile(mw, anlage)
        jaz = JazZeile(mw.wp_stromverbrauch_kwh, mw.wp_heizwaerme_kwh, mw.wp_warmwasser_kwh,
                       mw.wp_strom_funktionsfremd_abzug_kwh, mw.wp_strom_kuehlen_kwh) \
            if traegt_arbeitszahl_zeile(mw, anlage) else None
        monate.append(MonatsZeile(
            anlage_id=mw.anlage_id, monat=(mw.jahr, mw.monat), ertrag_kwh=mw.ertrag_kwh,
            eigenverbrauch_kwh=mw.eigenverbrauch_kwh, wp_strom_kwh=strom, wp_waerme_kwh=waerme,
            eauto_km=mw.eauto_km, autarkie_prozent=mw.autarkie_prozent,
            eigenverbrauch_prozent=mw.eigenverbrauch_prozent, soll_ertrag_kwh=mw.soll_ertrag_kwh,
            bkw_erzeugung_kwh=mw.bkw_erzeugung_kwh,
            speicher_ladung_kwh=mw.speicher_ladung_kwh, speicher_entladung_kwh=mw.speicher_entladung_kwh,
            wp_jaz=jaz,
            eauto_ladung_kwh=eauto_ladung_zeile(mw, anlage) if eauto else None,
            eauto_ladung_pv_kwh=eauto_ladung_pv_zeile(mw, anlage) if eauto else None,
            eauto_verbrauch_kwh=eauto_verbrauch_kwh_zeile(mw, anlage),
            eauto_verbrauch_km=eauto_verbrauch_km_zeile(mw, anlage),
            wallbox_ladung_kwh=mw.wallbox_ladung_kwh if wallbox else None,
            wallbox_ladung_pv_kwh=mw.wallbox_ladung_pv_kwh if wallbox else None,
            wallbox_ladevorgaenge=mw.wallbox_ladevorgaenge,
            netzbezug_kwh=mw.netzbezug_kwh,
            speicher_ladung_netz_kwh=mw.speicher_ladung_netz_kwh,
        ))
    jahresertrag = await lade_spez_jahresertraege(db)
    return Bestand(anlagen=anlagen, monate=monate, jahresertrag=jahresertrag,
                   geladen_am=datetime.now(timezone.utc))


_speicher: tuple[float, Bestand] | None = None
_sperre = asyncio.Lock()


async def lade_bestand(db: AsyncSession) -> Bestand:
    """Den gehaltenen Bestand oder einen frisch geladenen (älter als ``HALTEZEIT_S``)."""
    global _speicher
    async with _sperre:
        if _speicher is None or time.monotonic() - _speicher[0] > HALTEZEIT_S:
            _speicher = (time.monotonic(), await _laden(db))
        return _speicher[1]


def zuruecksetzen() -> None:
    """Den gehaltenen Bestand verwerfen (Tests)."""
    global _speicher
    _speicher = None
