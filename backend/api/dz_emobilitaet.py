"""Route «E-Mobilität» der neuen Seite (Bau-Konzept §3; Schritt A4) — am Router ``api/dz.py``.

Nur der Filter ``z`` (Zeitraum wie «Lage»). Zwei Gruppen: Anlagen mit E-Auto (Kilometer, Ladung des E-Autos, ihr
PV-Anteil, Verbrauch je 100 km) und Anlagen mit Wallbox (Ladung an der Wallbox, ihr PV-Anteil, Ladevorgänge). eedc
sendet nur privat genutzte Fahrzeuge (``schemas.py``). Ladung samt PV-Teil zählt nur nach Regel V
(``core/mengen_plausibel``, beim Laden); die Kilometer bleiben als Menge stehen. Werte je Anlage aus
``dz/komponenten.py``. Kein Quotient aus Summen («aus PV» als Summe ÷ Summe), keine «unterwegs geladen»-Fläche (ein
fehlender Wert ist von null nicht unterscheidbar), keine Rückspeisung aus dem Auto.
"""

from __future__ import annotations

from fastapi import Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz import antwort, gruppen, komponenten as kp
from dz.bestand import Bestand, lade_bestand
from dz.filter import ART_GESAMT, Zeitraum, pruefe_zeitraum
from dz.seite import kopf, zeit_optionen


def _kennzahlen(bestand: Bestand, zr: Zeitraum, eauto: list[int], wallbox: list[int]) -> dict:
    alle = len(bestand.anlagen)
    lage = kp.lage_im_zeitraum
    return {
        "anteil_eauto": kp.anteil(len(eauto), alle),
        "anteil_wallbox": kp.anteil(len(wallbox), alle),
        "km": kp.summe_im_zeitraum(bestand, "eauto_km", eauto, zr.monate),
        "ladung_wallbox_kwh": kp.summe_im_zeitraum(bestand, "wallbox_ladung_kwh", wallbox, zr.monate),
        "ladung_eauto_kwh": kp.summe_im_zeitraum(bestand, "eauto_ladung_kwh", eauto, zr.monate),
        "km_je_anlage": lage(bestand, kp.KM, eauto, zr),
        "ladung_eauto_kwh_je_anlage": lage(bestand, kp.LADUNG_EAUTO, eauto, zr),
        "pv_anteil_eauto": lage(bestand, kp.PV_ANTEIL_EAUTO, eauto, zr),
        "ladung_wallbox_kwh_je_anlage": lage(bestand, kp.LADUNG_WALLBOX, wallbox, zr),
        "pv_anteil_wallbox": lage(bestand, kp.PV_ANTEIL_WALLBOX, wallbox, zr),
        "verbrauch_je_100km": lage(bestand, kp.VERBRAUCH, eauto, zr),
        "ladevorgaenge": lage(bestand, kp.LADEVORGAENGE, wallbox, zr),
        "energie_je_ladevorgang_kwh": lage(bestand, kp.ENERGIE_JE_LADEVORGANG, wallbox, zr),
    }


def _nach_fahrleistung(bestand: Bestand, zr: Zeitraum, eauto: list[int]) -> dict:
    """Klassen der Fahrleistung (``gruppen.FAHRLEISTUNG``), zusammengelegt an den Anlagen mit E-Auto und Monaten mit
    Kilometern; je Klasse die Anlagenzahl und im Zeitraum die Lage von PV-Anteil und Verbrauch je 100 km."""
    reihe = gruppen.FAHRLEISTUNG
    merkmal = {aid: w for aid in eauto if (w := kp.fahrleistung_je_monat(bestand, aid)) is not None}
    klassen = gruppen.zusammengelegte_reihe(reihe, merkmal.values())
    ohne = zr.art == ART_GESAMT or not zr.monate
    zeilen = []
    for k in klassen:
        ids = [aid for aid, w in merkmal.items() if k.enthaelt(reihe.index(w))]
        zeilen.append({
            "klasse": k.schluessel, "name": k.name, "anlagen": antwort.anzahl(len(ids), k.status),
            "pv_anteil_eauto": None if ohne else kp.verteilung(bestand, kp.PV_ANTEIL_EAUTO, ids, zr.monate),
            "verbrauch_je_100km": None if ohne else kp.verteilung(bestand, kp.VERBRAUCH, ids, zr.monate),
        })
    return {"klassen": zeilen}


async def get_emobilitaet(
    z: str | None = Query(None, description="Zeitraum: JJJJ-MM · 12m · JJJJ · gesamt (ohne: jüngster Monat)"),
    db: AsyncSession = Depends(get_db),
):
    """Seite «E-Mobilität»: alle Flächen in einer Antwort."""
    bestand = await lade_bestand(db)
    zr, opt = pruefe_zeitraum(bestand, z)
    eauto = [a.id for a in bestand.anlagen.values() if a.hat_eauto]
    wallbox = [a.id for a in bestand.anlagen.values() if a.hat_wallbox]
    jg = kp.jahresgang
    return {
        "kopf": kopf(bestand, opt),
        "filter": {"z": zr.wert, "zeitraum": zr.ausgabe(), "optionen": zeit_optionen(opt)},
        "kennzahlen": _kennzahlen(bestand, zr, eauto, wallbox),
        "nach_fahrleistung": _nach_fahrleistung(bestand, zr, eauto),
        "pv_anteil_wallbox_je_monat": jg(bestand, opt, kp.PV_ANTEIL_WALLBOX, wallbox, zr.jahr),
        "verbrauch_je_monat": jg(bestand, opt, kp.VERBRAUCH, eauto, zr.jahr),
        "ladevorgaenge_je_monat": {"ladevorgaenge": jg(bestand, opt, kp.LADEVORGAENGE, wallbox, zr.jahr),
                                   "energie_je_ladevorgang": jg(bestand, opt, kp.ENERGIE_JE_LADEVORGANG, wallbox, zr.jahr)},
    }
