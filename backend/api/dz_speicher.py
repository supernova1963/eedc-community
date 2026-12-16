"""Route «Speicher» der neuen Seite (Bau-Konzept §3; Schritt A4) — am Router ``api/dz.py``.

Filter ``z`` (Zeitraum wie «Lage») und ``k`` (Klasse der Kapazität, Reihe ``gruppen.SPEICHER_KAPAZITAET``, zusammengelegt
an allen Anlagen mit Speicher); ``r``, ``g`` und ``b`` kennt diese Route nicht. Die Gruppe sind die Anlagen mit Speicher,
mit ``k`` die der Klasse. Werte je Anlage aus ``dz/komponenten.py`` (Wirkungsgrad mit dem Band aus
``api/components.py``, Vollzyklen als Näherung Entladung ÷ Kapazität). Jeder Wert läuft über die Antwortform
(``dz/antwort.py``): eine Zahl ab der Mindestgruppe, Quartile ab ``QUARTILE_AB``. Kein größter und kein kleinster Speicher, kein
niedrigster und kein höchster Wirkungsgrad (§2 Regel 6); kein Quotient aus den Summen von Ladung und Entladung.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz import antwort, gruppen, komponenten as kp
from dz.bestand import AnlageZeile, Bestand, lade_bestand
from dz.filter import Optionen, Zeitraum, pruefe_zeitraum
from dz.seite import kopf, monat_str, zeit_optionen

REIHE = gruppen.SPEICHER_KAPAZITAET


def _klassen(bestand: Bestand) -> list[gruppen.Klasse]:
    """Klassen der Kapazität, zusammengelegt an allen Anlagen mit Speicher (§5)."""
    return gruppen.zusammengelegte_reihe(REIHE, (a.speicher_kwh for a in bestand.anlagen.values() if a.hat_speicher))


def _in_klasse(a: AnlageZeile, klasse: gruppen.Klasse) -> bool:
    return a.hat_speicher and klasse.enthaelt(REIHE.index(a.speicher_kwh))


def _kennzahlen(bestand: Bestand, zr: Zeitraum, gruppe_ids: list[int]) -> dict:
    mit = sum(1 for a in bestand.anlagen.values() if a.hat_speicher)
    kapazitaet = [bestand.anlagen[i].speicher_kwh for i in gruppe_ids]
    wirkungsgrad = kp.lage_im_zeitraum(bestand, kp.WIRKUNGSGRAD, gruppe_ids, zr)
    if wirkungsgrad is not None:
        wirkungsgrad["ausserhalb"] = kp.ausserhalb_des_bandes(bestand, kp.WIRKUNGSGRAD, gruppe_ids, zr)
    return {
        "anteil": kp.anteil(mit, len(bestand.anlagen)),
        "kapazitaet_kwh": {"lage": kp.kapazitaet_lage(bestand, gruppe_ids),
                           "summe": antwort.wert(sum(kapazitaet), len(kapazitaet), stellen=0)},   # «Kapazität zusammen»
        "speicher_je_kwp": antwort.verteilung(
            [gruppen.speicher_je_kwp(bestand.anlagen[i].speicher_kwh, bestand.anlagen[i].kwp) for i in gruppe_ids
             if bestand.anlagen[i].kwp and bestand.anlagen[i].kwp > 0], stellen=2),
        "wirkungsgrad": wirkungsgrad,
        "zyklen": kp.lage_im_zeitraum(bestand, kp.VOLLZYKLEN, gruppe_ids, zr),
        "geladen_kwh": kp.summe_im_zeitraum(bestand, "speicher_ladung_kwh", gruppe_ids, zr.monate),
        "entladen_kwh": kp.summe_im_zeitraum(bestand, "speicher_entladung_kwh", gruppe_ids, zr.monate),
        # Bau-Konzept §2 Regel 22: «Anlagen mit Netzladung» (Form der Ausstattung über die Gruppe) und «Anteil der
        # Netzladung an der Ladung» (Quote je Anlage über die Monate mit Netzladung, Regel 20); ohne Monate ``None``.
        "netzladung": None if not zr.monate else {
            "anteil": kp.anteil(kp.anlagen_mit_netzladung(bestand, gruppe_ids, zr.monate), len(gruppe_ids)),
            "anteil_an_ladung": kp.lage_im_zeitraum(bestand, kp.NETZLADUNG_ANTEIL, gruppe_ids, zr),
        },
    }


def _mit_speicher(bestand: Bestand) -> dict[int, float]:
    return {a.id: a.speicher_kwh for a in bestand.anlagen.values() if a.hat_speicher}


def _markiert(gewaehlt: gruppen.Klasse | None) -> list[str]:
    """Die Rohklassen der gewählten Klasse der Filterzeile (``k``)."""
    return [] if gewaehlt is None else gruppen.rohschluessel(REIHE, gewaehlt)


def _nach_kapazitaet(bestand: Bestand, zr: Zeitraum, gewaehlt: gruppen.Klasse | None) -> dict:
    """Je Klasse der festen Reihe mit Anlage (Zeilen-Liste, ``gruppen.feste_reihe``; unabhängig von ``k``) Anlagenzahl,
    Wirkungsgrad und Vollzyklen im Zeitraum (Werte je Anlage nach Bau-Konzept §2 Regel 20, auch bei ``gesamt``)."""
    zeilen = []
    for k, ids in gruppen.feste_reihe(REIHE, _mit_speicher(bestand), nur_mit_anlage=True):
        ohne = not zr.monate
        zeilen.append({
            "klasse": k.schluessel, "name": k.name, "anlagen": antwort.anzahl(len(ids), k.status),
            "wirkungsgrad": None if ohne else kp.verteilung(bestand, kp.WIRKUNGSGRAD, ids, zr.monate),
            "zyklen": None if ohne else kp.verteilung(bestand, kp.VOLLZYKLEN, ids, zr.monate),
        })
    return {"klassen": zeilen, "markiert": _markiert(gewaehlt)}


def _kapazitaet_verteilung(bestand: Bestand, gewaehlt: gruppen.Klasse | None) -> dict:
    """Säulen der festen Reihe über alle Anlagen mit Speicher; eine Klasse ohne Anlage ist ein leerer Platz."""
    return {
        "klassen": [{"klasse": k.schluessel, "name": k.name, **antwort.anzahl(len(ids), k.status)}
                    for k, ids in gruppen.feste_reihe(REIHE, _mit_speicher(bestand))],
        "markiert": _markiert(gewaehlt),
    }


def _autarkie_nach_speicher(bestand: Bestand, opt: Optionen, zr: Zeitraum) -> dict | None:
    """Je Monat des Jahres die Autarkie (gesendete Prozentwerte) nach Speicher je kWp — alle Anlagen, auch ohne Speicher,
    eine Linie je Klasse der festen Reihe ``gruppen.SPEICHER_JE_KWP`` mit Anlage im Bestand; unabhängig von ``k``."""
    if zr.jahr is None or opt.juengster is None:
        return None
    merkmal = {a.id: gruppen.speicher_je_kwp(a.speicher_kwh, a.kwp) for a in bestand.anlagen.values()}
    monate = [(zr.jahr, m) for m in range(1, 13) if (zr.jahr, m) <= opt.juengster]
    linien = []
    for k, ids in gruppen.feste_reihe(gruppen.SPEICHER_JE_KWP, merkmal, nur_mit_anlage=True):
        linien.append({"klasse": k.schluessel, "name": k.name, "monate": [
            {"monat": monat_str(m), **kp.autarkie_im_monat(bestand, ids, m)} for m in monate]})
    return {"jahr": zr.jahr, "linien": linien}


async def get_speicher(
    z: str | None = Query(None, description="Zeitraum: JJJJ-MM · 12m · JJJJ · gesamt (ohne: jüngster Monat)"),
    k: str | None = Query(None, description="Klasse der Kapazität des Speichers"),
    db: AsyncSession = Depends(get_db),
):
    """Seite «Speicher»: alle Flächen in einer Antwort."""
    bestand = await lade_bestand(db)
    zr, opt = pruefe_zeitraum(bestand, z)
    klassen = _klassen(bestand)
    klasse = None
    if k is not None:
        klasse = next((x for x in klassen if x.schluessel == k), None)
        if klasse is None:
            raise HTTPException(status_code=422, detail=f"Unbekannte Klasse der Kapazität «{k}».")
    gruppe_ids = [a.id for a in bestand.anlagen.values() if a.hat_speicher and (klasse is None or _in_klasse(a, klasse))]
    return {
        "kopf": kopf(bestand, opt),
        "filter": {
            "z": zr.wert, "k": k, "anlagen": antwort.anzahl(len(gruppe_ids)), "zeitraum": zr.ausgabe(),
            "optionen": {"klassen": [{"k": x.schluessel, "name": x.name, "status": x.status} for x in klassen],
                         **zeit_optionen(opt)},
        },
        "kennzahlen": _kennzahlen(bestand, zr, gruppe_ids),
        "nach_kapazitaet": _nach_kapazitaet(bestand, zr, klasse),
        "kapazitaet_verteilung": _kapazitaet_verteilung(bestand, klasse),
        "autarkie_nach_speicher": _autarkie_nach_speicher(bestand, opt, zr),
        "je_monat": {"wirkungsgrad": kp.jahresgang(bestand, opt, kp.WIRKUNGSGRAD, gruppe_ids, zr.jahr),
                     "zyklen": kp.jahresgang(bestand, opt, kp.VOLLZYKLEN, gruppe_ids, zr.jahr)},
    }
