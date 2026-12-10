"""Router ``dz`` der neuen Seite — eine Route je Seite (Bau-Konzept §3): «Lage» hier, «Photovoltaik»,
«Balkonkraftwerk», «Speicher», «Wärmepumpe» und «E-Mobilität» in eigenen Dateien (``api/dz_photovoltaik.py``,
``api/dz_balkonkraftwerk.py``, ``api/dz_speicher.py``, ``api/dz_waermepumpe.py``, ``api/dz_emobilitaet.py``), alle an
diesem einen Router. Die drei Kurzkarten auf «Lage» (Schritt A4) kommen aus denselben Funktionen wie die drei Seiten
(``dz/komponenten.kurzkarten``).

Bis zum Umschalten (Schritt A8) hängt der Router **nur** unter dem Vorschau-Pfad (``dz/vorschau.py``);
ohne ihn ist keine dieser Routen erreichbar.

Jede Route liefert alle Flächen ihrer Seite in einer Antwort; die Filter wirken auf alle Flächen zugleich (E6).
Jeder Wert hat die Form aus ``dz/antwort.py``; Mindestgruppe, Quartil-Schwelle, Zusammenlegung und Zeile «übrige»
kommen aus ``dz/gruppen.py`` — hier prüft nichts die Mindestgruppe selbst (einfache Regel, Bau-Konzept §2).

Summen ohne Filter, je Region und je Größenklasse, jede als Teil ihrer ganzen Reihe mit Zeile «übrige» (§2 Regel 5,
14); bei Region und Größe zugleich keine Summen, nur Lagewerte (H4).
"""

from __future__ import annotations

from typing import Callable, Iterable

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from api.dz_balkonkraftwerk import get_balkonkraftwerk
from api.dz_emobilitaet import get_emobilitaet
from api.dz_photovoltaik import get_photovoltaik
from api.dz_speicher import get_speicher
from api.dz_waermepumpe import get_waermepumpe
from core.database import get_db
from dz import antwort, gruppen, komponenten
from dz.bestand import AnlageZeile, Bestand, Monat, lade_bestand
from dz.filter import ART_GESAMT, ART_MONAT, Filter, Optionen, pruefen
from dz.seite import (
    ertrag_je_kwp_im_monat, ertrag_je_kwp_im_zeitraum, filter_ausgabe, kopf, monat_str, naechster,
)

router = APIRouter(prefix="/dz", tags=["Community-Site: Neu"])


# ── Summen: die ganze Reihe (Regionen oder Größenklassen), darin die abgefragte Zeile (§2 Regel 5) ─────────────


def _reihe(filt: Filter, bestand: Bestand) -> tuple[list[str], Callable[[AnlageZeile], str], str, dict[str, str]] | None:
    """Die Reihe der Summen: Schlüssel in Reihenfolge, Zuordnung, abgefragte Zeile, Status je Zeile.

    ``None`` für die ganze Community. Regionen stehen nach dem Kürzel, Größenklassen von unten; eine zusammengelegte
    Klasse trägt ihren Status. Mit Region und Größe zugleich ruft niemand die Summen (``Filter.mit_summen``).
    """
    if filt.region is not None:
        schluessel = sorted({a.region for a in bestand.anlagen.values()})
        return schluessel, (lambda a: a.region), filt.region, {}
    if filt.groesse is not None:
        klassen = filt.groessen
        return (
            [k.schluessel for k in klassen],
            lambda a: gruppen.klasse_fuer(klassen, gruppen.GROESSE, a.kwp).schluessel,
            filt.groesse.schluessel,
            {k.schluessel: k.status for k in klassen},
        )
    return None


def _summe(beitraege: dict[int, float], filt: Filter, bestand: Bestand, stellen: int = 1) -> dict:
    """Summe der Gruppe aus Beiträgen **aller** Anlagen je Anlage, als Zeile ihrer Reihe mit «übrige» (§2 Regel 5)."""
    reihe = _reihe(filt, bestand)
    if reihe is None:
        return antwort.wert(sum(beitraege.values()), len(beitraege), stellen=stellen)
    schluessel, zuordnung, gefragt, status_je = reihe
    summen = {k: 0.0 for k in schluessel}
    anzahl = {k: 0 for k in schluessel}
    for aid, beitrag in beitraege.items():
        k = zuordnung(bestand.anlagen[aid])
        summen[k] += beitrag
        anzahl[k] += 1
    zeile, status = gruppen.mit_uebrige([gruppen.Zeile(k, summen[k], anzahl[k]) for k in schluessel]).zeile_fuer(gefragt)
    if status == gruppen.STATUS_OK:
        status = status_je.get(gefragt, gruppen.STATUS_OK)
    return antwort.wert(zeile.summe, zeile.n, status, stellen=stellen)


def _je_monat(bestand: Bestand, monate: tuple[Monat, ...], feld: str) -> dict[Monat, dict[int, float]]:
    """Je Monat des Zeitraums die Werte eines Monatsfelds je Anlage (nur Anlagen mit Wert)."""
    aus: dict[Monat, dict[int, float]] = {}
    for monat in monate:
        werte = {z.anlage_id: getattr(z, feld) for z in bestand.je_monat.get(monat, ()) if getattr(z, feld) is not None}
        if werte:
            aus[monat] = werte
    return aus


def _zeitsumme(je_monat: dict[Monat, dict[int, float]], filt: Filter, bestand: Bestand) -> dict:
    """Summe aus Monatswerten: Summe der gezeigten Monatszellen der Gruppe (§2 Regel 14, ``gruppen``)."""
    reihe = _reihe(filt, bestand)
    if reihe is None:
        z = gruppen.reihe_ueber_monate(je_monat)
    else:
        schluessel, zuordnung, gefragt, status_je = reihe
        z = gruppen.reihe_ueber_monate(je_monat, lambda aid: zuordnung(bestand.anlagen[aid]), schluessel, gefragt)
        if z.status == gruppen.STATUS_OK:
            z.status = status_je.get(gefragt, gruppen.STATUS_OK)
    if not z.monate:
        return dict(antwort.UNTER)
    return antwort.wert(z.summe, len(z.anlagen), z.status, stellen=1,
                        monate_gezaehlt=len(z.monate), erster_monat=monat_str(z.monate[0]))


# ── Flächen ───────────────────────────────────────────────────────────────────────────────────────


def _feld_im_monat(bestand: Bestand, ids: Iterable[int], monat: Monat, feld: str) -> list[float]:
    """Werte eines Monatsfelds (``is not None``, auch 0 zählt) der Anlagen ``ids`` in einem Monat."""
    werte = []
    for aid in ids:
        zeile = bestand.je_anlage.get(aid, {}).get(monat)
        if zeile is not None and getattr(zeile, feld) is not None:
            werte.append(getattr(zeile, feld))
    return werte


def _monatszahl(bestand: Bestand, filt: Filter, gruppe_ids: list[int]) -> dict:
    """Ertrag je kWp; bei einem Monat dazu Autarkie und Eigenverbrauch (§2 Regel 11, 13).

    Jede Größe hat dieselbe Form: ``zeitraum`` und ``vorjahr`` (Median, Durchschnitt, Quartile ab fünf,
    Anlagenzahl). Größen, die der Zeitraum nicht trägt, stehen als ``null``.
    """
    zr = filt.zeitraum
    aus: dict = {"ertrag_je_kwp": None, "autarkie_prozent": None, "eigenverbrauch_prozent": None}
    if zr.art != ART_GESAMT and zr.monate:
        aus["ertrag_je_kwp"] = {
            schluessel: antwort.verteilung(list(ertrag_je_kwp_im_zeitraum(bestand, gruppe_ids, monate).values()))
            for schluessel, monate in (("zeitraum", zr.monate), ("vorjahr", zr.vorjahr or ()))
        }
    if zr.art == ART_MONAT:
        for feld in ("autarkie_prozent", "eigenverbrauch_prozent"):
            aus[feld] = {
                schluessel: antwort.verteilung(_feld_im_monat(bestand, gruppe_ids, monat, feld), stellen=1)
                for schluessel, monat in (("zeitraum", zr.monate[0]), ("vorjahr", zr.vorjahr[0]))
            }
    return aus


def _summen(bestand: Bestand, filt: Filter, gruppe_ids: list[int]) -> dict:
    """Summen der ganzen Community, einer Region oder einer Größenklasse, je Zahlenreihe über die Zeile «übrige».

    Summen aus Stammdaten (Anlagen, kWp, Speicher) haben keine Zeitachse (§2 Regel 5); Summen aus Monatswerten
    sind Summen gezeigter Monatszellen (§2 Regel 14) und nennen ``monate_gezaehlt`` und ``erster_monat``.
    Neben der Speicher-Summe steht der Median der Speicherkapazität der Gruppe.
    """
    alle = bestand.anlagen.values()
    monate = filt.zeitraum.monate
    speicher = [bestand.anlagen[i].speicher_kwh for i in gruppe_ids if bestand.anlagen[i].hat_speicher]
    return {
        "anlagen": _summe({a.id: 1.0 for a in alle}, filt, bestand, stellen=0),
        "kwp": _summe({a.id: a.kwp for a in alle}, filt, bestand),
        "speicher_kwh": _summe({a.id: a.speicher_kwh for a in alle if a.hat_speicher}, filt, bestand),
        "speicher_kwh_median": antwort.verteilung(speicher, stellen=1),
        "erzeugt_kwh": _zeitsumme(_je_monat(bestand, monate, "ertrag_kwh"), filt, bestand),
        "selbst_verbraucht_kwh": _zeitsumme(_je_monat(bestand, monate, "eigenverbrauch_kwh"), filt, bestand),
        "wp_waerme_kwh": _zeitsumme(_je_monat(bestand, monate, "wp_waerme_kwh"), filt, bestand),
        "wp_strom_kwh": _zeitsumme(_je_monat(bestand, monate, "wp_strom_kwh"), filt, bestand),
        "eauto_km": _zeitsumme(_je_monat(bestand, monate, "eauto_km"), filt, bestand),
    }


def _jahresgang(bestand: Bestand, filt: Filter, gruppe_ids: list[int]) -> dict | None:
    """Median des Ertrags je kWp je Monat, bis zum jüngsten Monat mit Daten."""
    jahr = filt.zeitraum.jahr
    if jahr is None:
        return None
    letzter = max(bestand.anzahl_je_monat)

    def reihe(j: int) -> list[dict]:
        aus = []
        for m in range(1, 13):
            if (j, m) > letzter:
                break
            aus.append({"monat": monat_str((j, m)),
                        **antwort.verteilung(ertrag_je_kwp_im_monat(bestand, gruppe_ids, (j, m)))})
        return aus

    return {"jahr": jahr, "monate": reihe(jahr), "vorjahr": jahr - 1, "vorjahr_monate": reihe(jahr - 1)}


def _jahresertrag_nach_region(bestand: Bestand, filt: Filter) -> dict:
    """Median des Jahresertrags je Region (``core/spez_ertrag``), Reihe mit «übrige». ``g`` wirkt, ``r`` nicht."""
    werte: dict[str, list[float]] = {}
    for a in bestand.anlagen.values():
        if filt.groesse is not None and not filt.groesse.enthaelt(gruppen.GROESSE.index(a.kwp)):
            continue
        je = bestand.jahresertrag.get(a.id)
        werte.setdefault(a.region, [])
        if je is not None and je.wert is not None:
            werte[a.region].append(je.wert)
    reihe = gruppen.mit_uebrige([gruppen.Zeile(r, 0.0, len(w)) for r, w in sorted(werte.items())])
    zeilen = [{"region": r, **antwort.verteilung(werte[r], stellen=0)} for r in reihe.gezeigt]
    uebrige = None
    if reihe.uebrige.n:
        rest = [w for r in reihe.im_rest for w in werte[r]]
        uebrige = {"region": gruppen.UEBRIGE, "regionen": sum(1 for r in reihe.im_rest if werte[r]),
                   **antwort.verteilung(rest, gruppen.STATUS_UEBRIGE, stellen=0)}
    return {"regionen": zeilen, "uebrige": uebrige}


def _anlagen_mit_daten(bestand: Bestand, opt: Optionen, gruppe_ids: list[int]) -> list[dict]:
    """Anlagen mit Daten je Monat, ab dem ersten wählbaren Monat (§2 Regel 19: leer und klein gleich)."""
    if not opt.monate:
        return []
    menge = set(gruppe_ids)
    erster, letzter = opt.monate[0], max(bestand.anzahl_je_monat)
    aus = []
    m = erster
    while m <= letzter:
        n = sum(1 for z in bestand.je_monat.get(m, []) if z.anlage_id in menge)
        aus.append({"monat": monat_str(m), **antwort.anzahl(n)})
        m = naechster(m)
    return aus


_AUSSTATTUNG = (
    ("speicher", "hat_speicher"), ("waermepumpe", "hat_waermepumpe"), ("eauto", "hat_eauto"),
    ("wallbox", "hat_wallbox"), ("balkonkraftwerk", "hat_balkonkraftwerk"),
)


def _ausstattung(bestand: Bestand, gruppe_ids: list[int]) -> dict:
    """Anteil der Anlagen mit einem Merkmal; verborgen, wenn weniger als drei es haben (§2 Regel 12)."""
    von = len(gruppe_ids)
    aus = {}
    for name, feld in _AUSSTATTUNG:
        c = sum(1 for i in gruppe_ids if getattr(bestand.anlagen[i], feld))
        aus[name] = antwort.wert(100.0 * c / von if von else 0.0, c, stellen=1, von=von)
    return aus


@router.get("/lage")
async def get_lage(
    z: str | None = Query(None, description="Zeitraum: JJJJ-MM · 12m · JJJJ · gesamt (ohne: jüngster Monat)"),
    r: str | None = Query(None, description="Region (gezeigte Region oder «uebrige»)"),
    g: str | None = Query(None, description="Größenklasse der zusammengelegten Reihe"),
    db: AsyncSession = Depends(get_db),
):
    """Seite «Lage»: alle Flächen in einer Antwort."""
    bestand = await lade_bestand(db)
    filt, opt = pruefen(bestand, z, r, g)
    gruppe_ids = [a.id for a in bestand.anlagen.values() if filt.enthaelt(a)]
    return {
        "kopf": kopf(bestand, opt),
        "filter": filter_ausgabe(filt, opt, gruppe_ids),
        "monatszahl": _monatszahl(bestand, filt, gruppe_ids),
        "summen": _summen(bestand, filt, gruppe_ids) if filt.mit_summen else None,
        "jahresgang": _jahresgang(bestand, filt, gruppe_ids),
        "jahresertrag_nach_region": _jahresertrag_nach_region(bestand, filt),
        "anlagen_mit_daten": _anlagen_mit_daten(bestand, opt, gruppe_ids),
        "ausstattung": _ausstattung(bestand, gruppe_ids),
        "kurzkarten": komponenten.kurzkarten(bestand, filt.zeitraum, gruppe_ids),
    }


router.add_api_route("/photovoltaik", get_photovoltaik, methods=["GET"])
router.add_api_route("/balkonkraftwerk", get_balkonkraftwerk, methods=["GET"])
router.add_api_route("/speicher", get_speicher, methods=["GET"])
router.add_api_route("/waermepumpe", get_waermepumpe, methods=["GET"])
router.add_api_route("/emobilitaet", get_emobilitaet, methods=["GET"])
