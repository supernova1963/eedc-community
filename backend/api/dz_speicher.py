"""Route «Speicher» der neuen Seite (Bau-Konzept §3; Schritt A4) — am Router ``api/dz.py``.

Filter ``z`` (Zeitraum wie «Lage») und ``k`` (Klasse der Kapazität, Reihe ``gruppen.SPEICHER_KAPAZITAET``, zusammengelegt
an allen Anlagen mit Speicher); ``r``, ``g`` und ``b`` kennt diese Route nicht. Die Gruppe sind die Anlagen mit Speicher,
mit ``k`` die der Klasse. Werte je Anlage aus ``dz/komponenten.py`` (Wirkungsgrad mit dem Band aus
``api/components.py``, Vollzyklen als Näherung Entladung ÷ Kapazität). Jeder Wert läuft über die Antwortform
(``dz/antwort.py``): eine Zahl ab drei Anlagen, Quartile ab fünf. Kein größter und kein kleinster Speicher, kein
niedrigster und kein höchster Wirkungsgrad (§2 Regel 6); kein Quotient aus den Summen von Ladung und Entladung.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz import antwort, gruppen, komponenten as kp
from dz.bestand import AnlageZeile, Bestand, lade_bestand
from dz.filter import ART_GESAMT, Optionen, Zeitraum, pruefe_zeitraum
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
                           "summe": antwort.wert(sum(kapazitaet), len(kapazitaet), stellen=1)},
        "speicher_je_kwp": antwort.verteilung(
            [gruppen.speicher_je_kwp(bestand.anlagen[i].speicher_kwh, bestand.anlagen[i].kwp) for i in gruppe_ids
             if bestand.anlagen[i].kwp and bestand.anlagen[i].kwp > 0], stellen=2),
        "wirkungsgrad": wirkungsgrad,
        "zyklen": kp.lage_im_zeitraum(bestand, kp.VOLLZYKLEN, gruppe_ids, zr),
        "geladen_kwh": kp.summe_im_zeitraum(bestand, "speicher_ladung_kwh", gruppe_ids, zr.monate),
        "entladen_kwh": kp.summe_im_zeitraum(bestand, "speicher_entladung_kwh", gruppe_ids, zr.monate),
    }


def _nach_kapazitaet(bestand: Bestand, zr: Zeitraum, klassen: list[gruppen.Klasse], gewaehlt) -> dict:
    """Je Klasse (zusammengelegt an allen Anlagen mit Speicher, unabhängig von ``k``) Anlagenzahl, Wirkungsgrad und
    Vollzyklen im Zeitraum; bei ``gesamt`` ohne Lagen."""
    zeilen = []
    for k in klassen:
        ids = [a.id for a in bestand.anlagen.values() if _in_klasse(a, k)]
        ohne = zr.art == ART_GESAMT or not zr.monate
        zeilen.append({
            "klasse": k.schluessel, "name": k.name, "anlagen": antwort.anzahl(len(ids), k.status),
            "wirkungsgrad": None if ohne else kp.verteilung(bestand, kp.WIRKUNGSGRAD, ids, zr.monate),
            "zyklen": None if ohne else kp.verteilung(bestand, kp.VOLLZYKLEN, ids, zr.monate),
        })
    return {"klassen": zeilen, "markiert": gewaehlt.schluessel if gewaehlt else None}


def _kapazitaet_verteilung(bestand: Bestand, klassen: list[gruppen.Klasse], gewaehlt) -> dict:
    return {
        "klassen": [{"klasse": k.schluessel, "name": k.name,
                     **antwort.anzahl(sum(1 for a in bestand.anlagen.values() if _in_klasse(a, k)), k.status)}
                    for k in klassen],
        "markiert": gewaehlt.schluessel if gewaehlt else None,
    }


def _autarkie_nach_speicher(bestand: Bestand, opt: Optionen, zr: Zeitraum) -> dict | None:
    """Je Monat des Jahres die Autarkie (gesendete Prozentwerte) nach Speicher je kWp — alle Anlagen, auch ohne Speicher,
    Klassen ``gruppen.SPEICHER_JE_KWP`` zusammengelegt am ganzen Bestand; unabhängig von ``k``."""
    if zr.jahr is None or opt.juengster is None:
        return None
    reihe = gruppen.SPEICHER_JE_KWP
    merkmal = {a.id: gruppen.speicher_je_kwp(a.speicher_kwh, a.kwp) for a in bestand.anlagen.values()}
    klassen = gruppen.zusammengelegte_reihe(reihe, merkmal.values())
    je_klasse = {k.schluessel: {aid for aid, w in merkmal.items() if k.enthaelt(reihe.index(w))} for k in klassen}
    monate = [(zr.jahr, m) for m in range(1, 13) if (zr.jahr, m) <= opt.juengster]
    linien = []
    for k in klassen:
        ids = je_klasse[k.schluessel]
        linien.append({"klasse": k.schluessel, "name": k.name, "monate": [
            {"monat": monat_str(m), **antwort.verteilung(
                [z.autarkie_prozent for z in bestand.je_monat.get(m, ())
                 if z.anlage_id in ids and z.autarkie_prozent is not None], stellen=1)}
            for m in monate]})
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
        "nach_kapazitaet": _nach_kapazitaet(bestand, zr, klassen, klasse),
        "kapazitaet_verteilung": _kapazitaet_verteilung(bestand, klassen, klasse),
        "autarkie_nach_speicher": _autarkie_nach_speicher(bestand, opt, zr),
        "je_monat": {"wirkungsgrad": kp.jahresgang(bestand, opt, kp.WIRKUNGSGRAD, gruppe_ids, zr.jahr),
                     "zyklen": kp.jahresgang(bestand, opt, kp.VOLLZYKLEN, gruppe_ids, zr.jahr)},
    }
