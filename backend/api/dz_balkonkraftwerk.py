"""Route «Balkonkraftwerk» der neuen Seite (Bau-Konzept §3; Schritt A3) — am Router ``api/dz.py``.

Filter ``z`` (Zeitraum wie «Lage») und ``b`` (Klasse der Modulleistung, Reihe ``gruppen.BALKONKRAFTWERK``, zusammengelegt
an allen Anlagen mit Balkonkraftwerk und Modulleistung über null); ``r`` und ``g`` kennt diese Route nicht. Die Gruppe
sind die Anlagen mit Balkonkraftwerk, mit ``b`` die der Klasse. Jeder Wert läuft über die Antwortform
(``dz/antwort.py``): eine Zahl ab der Mindestgruppe, Quartile ab ``QUARTILE_AB``. Kein höchster Monatswert (§2 Regel 6).

``ertrag_kwh`` enthält bei Anlagen mit Balkonkraftwerk dessen Erzeugung (``schemas.py``); die Linie «Dach» liest
deshalb nur Anlagen ohne Balkonkraftwerk.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz import antwort, gruppen
from dz.bestand import AnlageZeile, Bestand, Monat, lade_bestand
from dz.filter import Optionen, Zeitraum, pruefe_zeitraum
from dz.kennzahlen import je_kwp, mittel_je_monat
from dz.seite import ertrag_je_kwp_im_monat, kopf, monat_str, zeit_optionen


def _modul_kwp(a: AnlageZeile) -> float | None:
    """Modulleistung des Balkonkraftwerks in kWp (Einheit), ``None`` ohne Angabe."""
    return a.bkw_wp / 1000 if a.bkw_wp is not None and a.bkw_wp > 0 else None


def _klassen(bestand: Bestand) -> list[gruppen.Klasse]:
    """Klassen der Modulleistung, zusammengelegt an allen Anlagen mit Balkonkraftwerk und Modulleistung über null."""
    return gruppen.zusammengelegte_reihe(
        gruppen.BALKONKRAFTWERK,
        (a.bkw_wp for a in bestand.anlagen.values() if a.hat_balkonkraftwerk and _modul_kwp(a) is not None))


def _in_klasse(a: AnlageZeile, klasse: gruppen.Klasse) -> bool:
    return _modul_kwp(a) is not None and klasse.enthaelt(gruppen.BALKONKRAFTWERK.index(a.bkw_wp))


def _bkw_je_anlage(bestand: Bestand, ids: list[int], monate: tuple[Monat, ...], je_modul_kwp: bool) -> list[float]:
    """Erzeugung je Anlage als Mittel je Monat (je kWp Modulleistung, wenn ``je_modul_kwp``) — Bau-Konzept §2 Regel 20:
    jede Anlage mit Erzeugung des Balkonkraftwerks in mindestens einem Monat, über diese Monate
    (``kennzahlen.mittel_je_monat``); je kWp nur mit Modulleistung."""
    aus = []
    for aid in ids:
        zeilen = bestand.je_anlage.get(aid, {})
        werte = [zeilen[m].bkw_erzeugung_kwh for m in monate if m in zeilen and zeilen[m].bkw_erzeugung_kwh is not None]
        if not werte:
            continue
        mittel = mittel_je_monat(werte)
        if not je_modul_kwp:
            aus.append(mittel)
        elif (kwp := _modul_kwp(bestand.anlagen[aid])) is not None:
            aus.append(je_kwp(mittel, kwp))
    return aus


def _zeitraum_lage(bestand: Bestand, zr: Zeitraum, ids: list[int], je_modul_kwp: bool) -> dict | None:
    """Form der Monatszahl auf «Lage»: ``zeitraum`` und ``vorjahr`` (bei ``gesamt`` ``None``); ohne Monate ``null``."""
    if not zr.monate:
        return None
    return {schluessel: None if monate is None else antwort.verteilung(
                _bkw_je_anlage(bestand, ids, monate, je_modul_kwp), stellen=1)
            for schluessel, monate in (("zeitraum", zr.monate), ("vorjahr", zr.vorjahr))}


def _kennzahlen(bestand: Bestand, zr: Zeitraum, gruppe_ids: list[int]) -> dict:
    alle = len(bestand.anlagen)
    mit = sum(1 for a in bestand.anlagen.values() if a.hat_balkonkraftwerk)
    menge = set(gruppe_ids)
    je_monat = {}
    for m in zr.monate:
        werte = {z.anlage_id: z.bkw_erzeugung_kwh for z in bestand.je_monat.get(m, ())
                 if z.anlage_id in menge and z.bkw_erzeugung_kwh is not None}
        if werte:
            je_monat[m] = werte
    summe = gruppen.reihe_ueber_monate(je_monat)   # eine Monatszelle zählt ab der Mindestgruppe (§2 Regel 14)
    return {
        "anteil": antwort.wert(100.0 * mit / alle if alle else 0.0, mit, stellen=1, von=alle),
        "erzeugt_kwh": antwort.wert(summe.summe, len(summe.anlagen), stellen=1, monate_gezaehlt=len(summe.monate),
                                    erster_monat=monat_str(summe.monate[0])) if summe.monate else dict(antwort.UNTER),
        "erzeugung_je_geraet": _zeitraum_lage(bestand, zr, gruppe_ids, je_modul_kwp=False),
        "ertrag_je_kwp": _zeitraum_lage(bestand, zr, gruppe_ids, je_modul_kwp=True),
    }


def _jahr_monate(bestand: Bestand, jahr: int) -> list[Monat]:
    letzter = max(bestand.anzahl_je_monat)
    return [(jahr, m) for m in range(1, 13) if (jahr, m) <= letzter]


def _erzeugung_im_monat(bestand: Bestand, ids: list[int], monat: Monat) -> list[float]:
    menge = set(ids)
    return [z.bkw_erzeugung_kwh for z in bestand.je_monat.get(monat, ())
            if z.anlage_id in menge and z.bkw_erzeugung_kwh is not None]


def _erzeugung_je_monat(bestand: Bestand, zr: Zeitraum, gruppe_ids: list[int]) -> dict | None:
    """Lage der Erzeugung je Gerät je Monat im Jahr des Zeitraums und im Vorjahr (Form wie ``jahresgang`` auf «Lage»)."""
    if zr.jahr is None:
        return None

    def reihe(j: int) -> list[dict]:
        return [{"monat": monat_str(m), **antwort.verteilung(_erzeugung_im_monat(bestand, gruppe_ids, m), stellen=1)}
                for m in _jahr_monate(bestand, j)]

    return {"jahr": zr.jahr, "monate": reihe(zr.jahr), "vorjahr": zr.jahr - 1, "vorjahr_monate": reihe(zr.jahr - 1)}


def _balkon_gegen_dach(bestand: Bestand, zr: Zeitraum, gruppe_ids: list[int]) -> dict | None:
    """Je Monat des Jahres: Median je kWp Modulleistung der Gruppe gegen Ertrag je kWp der Anlagen ohne Balkonkraftwerk."""
    if zr.jahr is None:
        return None
    dach = [a.id for a in bestand.anlagen.values() if not a.hat_balkonkraftwerk]
    menge = set(gruppe_ids)
    monate = []
    for m in _jahr_monate(bestand, zr.jahr):
        balkon = [je_kwp(z.bkw_erzeugung_kwh, kwp) for z in bestand.je_monat.get(m, ())
                  if z.anlage_id in menge and z.bkw_erzeugung_kwh is not None
                  and (kwp := _modul_kwp(bestand.anlagen[z.anlage_id])) is not None]
        monate.append({"monat": monat_str(m), "balkon": antwort.verteilung(balkon, stellen=1),
                       "dach": antwort.verteilung(ertrag_je_kwp_im_monat(bestand, dach, m), stellen=1)})
    return {"jahr": zr.jahr, "monate": monate}


def _verbreitung_nach_region(bestand: Bestand, opt: Optionen) -> dict:
    """Anteil mit Balkonkraftwerk je Zeile der Regionen-Reihe (gezeigte Regionen und «übrige»), unabhängig von ``z``
    und ``b``; verborgen unter der Mindestgruppe mit Balkonkraftwerk (§2 Regel 12).

    ``regionen_ohne_wert`` (Schritt A4): die Zahl der Regionen, deren Zeile keinen Wert trägt — gezeigte Regionen unter
    der Mindestgruppe und, wenn «übrige» keinen Wert trägt, deren Regionen; «ohne Zuordnung» (``gruppen.OHNE_ZUORDNUNG``)
    zählt nicht mit, wie im Kopf (``kopf.regionen``). Eine Zahl der Regionen, keine Anlagenzahl; die Oberfläche lässt die
    Zeilen ohne Wert weg und nennt diese Zahl.
    """

    def anteil(regionen: set[str], **zusatz) -> dict:
        von = sum(1 for a in bestand.anlagen.values() if a.region in regionen)
        mit = sum(1 for a in bestand.anlagen.values() if a.region in regionen and a.hat_balkonkraftwerk)
        return antwort.wert(100.0 * mit / von if von else 0.0, mit, stellen=1, von=von, **zusatz)

    zeilen = [{"region": r, **anteil({r})} for r in opt.regionen.gezeigt]
    ohne_wert = sum(1 for z in zeilen if "wert" not in z and z["region"] != gruppen.OHNE_ZUORDNUNG)
    uebrige = None
    if opt.regionen.uebrige.n:
        uebrige = {"region": gruppen.UEBRIGE, "regionen": len(opt.regionen.im_rest),
                   **anteil(set(opt.regionen.im_rest))}
        if "wert" not in uebrige:
            ohne_wert += sum(1 for r in opt.regionen.im_rest if r != gruppen.OHNE_ZUORDNUNG)
    return {"regionen": zeilen, "uebrige": uebrige, "regionen_ohne_wert": ohne_wert}


def _nach_groesse(bestand: Bestand, gewaehlt: gruppen.Klasse | None) -> dict:
    """Geräte je Klasse der festen Reihe ``gruppen.BALKONKRAFTWERK`` (eine Klasse ohne Gerät ist ein leerer Platz);
    ``markiert`` nennt die Rohklassen der gewählten Klasse ``b``."""
    mit = [a for a in bestand.anlagen.values() if a.hat_balkonkraftwerk]
    reihe = gruppen.BALKONKRAFTWERK
    return {
        "klassen": [{"klasse": k.schluessel, "name": k.name, **antwort.anzahl(len(ids), k.status)}
                    for k, ids in gruppen.feste_reihe(reihe, {a.id: a.bkw_wp for a in mit if _modul_kwp(a) is not None})],
        "ohne_angabe": antwort.anzahl(sum(1 for a in mit if _modul_kwp(a) is None)),
        "markiert": [] if gewaehlt is None else gruppen.rohschluessel(reihe, gewaehlt),
    }


def _allein_oder_zusaetzlich(bestand: Bestand, gruppe_ids: list[int]) -> dict:
    """«nur Balkonkraftwerk» nach ``gruppen.nur_balkonkraftwerk``; ohne Modulleistung «ohne Angabe»."""
    anlagen = [bestand.anlagen[i] for i in gruppe_ids]
    mit_angabe = [a for a in anlagen if _modul_kwp(a) is not None]
    nur = sum(1 for a in mit_angabe if gruppen.nur_balkonkraftwerk(a.kwp, a.bkw_wp))
    return {"nur_balkonkraftwerk": antwort.anzahl(nur), "zusaetzlich": antwort.anzahl(len(mit_angabe) - nur),
            "ohne_angabe": antwort.anzahl(len(anlagen) - len(mit_angabe))}


async def get_balkonkraftwerk(
    z: str | None = Query(None, description="Zeitraum: JJJJ-MM · 12m · JJJJ · gesamt (ohne: jüngster Monat)"),
    b: str | None = Query(None, description="Klasse der Modulleistung des Balkonkraftwerks"),
    db: AsyncSession = Depends(get_db),
):
    """Seite «Balkonkraftwerk»: alle Flächen in einer Antwort."""
    bestand = await lade_bestand(db)
    zr, opt = pruefe_zeitraum(bestand, z)
    klassen = _klassen(bestand)
    klasse = None
    if b is not None:
        klasse = next((k for k in klassen if k.schluessel == b), None)
        if klasse is None:
            raise HTTPException(status_code=422, detail=f"Unbekannte Klasse der Modulleistung «{b}».")
    gruppe_ids = [a.id for a in bestand.anlagen.values()
                  if a.hat_balkonkraftwerk and (klasse is None or _in_klasse(a, klasse))]
    return {
        "kopf": kopf(bestand, opt),
        "filter": {
            "z": zr.wert, "b": b, "anlagen": antwort.anzahl(len(gruppe_ids)), "zeitraum": zr.ausgabe(),
            "optionen": {"klassen": [{"b": k.schluessel, "name": k.name, "status": k.status} for k in klassen],
                         **zeit_optionen(opt)},
        },
        "kennzahlen": _kennzahlen(bestand, zr, gruppe_ids),
        "erzeugung_je_monat": _erzeugung_je_monat(bestand, zr, gruppe_ids),
        "balkon_gegen_dach": _balkon_gegen_dach(bestand, zr, gruppe_ids),
        "verbreitung_nach_region": _verbreitung_nach_region(bestand, opt),
        "nach_groesse": _nach_groesse(bestand, klasse),
        "allein_oder_zusaetzlich": _allein_oder_zusaetzlich(bestand, gruppe_ids),
    }
