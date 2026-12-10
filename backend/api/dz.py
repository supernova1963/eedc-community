"""Router ``dz`` der neuen Seite — eine Route je Seite (Bau-Konzept §3). Schritt A1: «Lage».

Bis zum Umschalten (Schritt A8) hängt der Router **nur** unter dem Vorschau-Pfad (``dz/vorschau.py``);
ohne ihn ist keine dieser Routen erreichbar.

Jede Route liefert alle Flächen ihrer Seite in einer Antwort; die Filter ``z``, ``r``, ``g`` wirken auf alle
Flächen zugleich (E6). Jeder Wert hat die Form aus ``dz/antwort.py``; Mindestgruppe, Quartil-Schwelle,
Zusammenlegung und Zeile «übrige» kommen aus ``dz/gruppen.py`` — hier prüft nichts die Mindestgruppe selbst.
"""

from __future__ import annotations

from typing import Callable, Iterable

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz import antwort, gruppen
from dz.bestand import AnlageZeile, Bestand, Monat, lade_bestand
from dz.filter import ART_GESAMT, ART_MONAT, Filter, Optionen, pruefen

router = APIRouter(prefix="/dz", tags=["Community-Site: Neu"])


def _monat_str(m: Monat) -> str:
    return f"{m[0]:04d}-{m[1]:02d}"


# ── feste Gruppe: die ganze Reihe, darin die abgefragte Zeile (§2 Regel 5) ─────────────────────────


def _reihe(filt: Filter, bestand: Bestand) -> tuple[list[str], Callable[[AnlageZeile], str], str, dict[str, str]] | None:
    """Die Reihe der festen Gruppe: Schlüssel in Reihenfolge, Zuordnung, abgefragte Zeile, Status je Zeile.

    ``None`` für die ganze Community. Regionen stehen nach dem Kürzel, Größenklassen von unten.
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


def _feste_zeile(beitraege: dict[int, float], filt: Filter, bestand: Bestand) -> tuple[float, int, str]:
    """Summe, Anlagenzahl und Status der festen Gruppe aus Beiträgen **aller** Anlagen je Anlage."""
    reihe = _reihe(filt, bestand)
    if reihe is None:
        return sum(beitraege.values()), len(beitraege), gruppen.STATUS_OK
    schluessel, zuordnung, gefragt, status_je = reihe
    summen = {k: 0.0 for k in schluessel}
    anzahl = {k: 0 for k in schluessel}
    for aid, beitrag in beitraege.items():
        k = zuordnung(bestand.anlagen[aid])
        summen[k] += beitrag
        anzahl[k] += 1
    ergebnis = gruppen.mit_uebrige([gruppen.Zeile(k, summen[k], anzahl[k]) for k in schluessel])
    zeile, status = ergebnis.zeile_fuer(gefragt)
    if status == gruppen.STATUS_OK:
        status = status_je.get(gefragt, gruppen.STATUS_OK)
    return zeile.summe, zeile.n, status


def _summe(beitraege: dict[int, float], filt: Filter, bestand: Bestand, stellen: int = 1) -> dict:
    summe, n, status = _feste_zeile(beitraege, filt, bestand)
    return antwort.wert(summe, n, status, stellen=stellen)


def _mittelwert(beitraege: dict[int, float], filt: Filter, bestand: Bestand) -> dict:
    """Mittelwert einer festen Gruppe — über dieselbe Regel wie eine Summe (Mittelwert mal n ist eine Summe)."""
    summe, n, status = _feste_zeile(beitraege, filt, bestand)
    return antwort.wert(summe / n if n else 0.0, n, status)


# ── Beiträge je Anlage ────────────────────────────────────────────────────────────────────────────


def _ertrag_je_kwp(bestand: Bestand, ids: Iterable[int], monate: tuple[Monat, ...]) -> dict[int, float]:
    """Ertrag je kWp im Zeitraum — nur Anlagen mit jedem Monat des Zeitraums, nichts hochgerechnet (§2 Regel 11)."""
    aus = {}
    for aid in ids:
        anlage = bestand.anlagen[aid]
        zeilen = bestand.je_anlage.get(aid, {})
        if not monate or not anlage.kwp or anlage.kwp <= 0:
            continue
        if all(m in zeilen and zeilen[m].ertrag_kwh is not None for m in monate):
            aus[aid] = sum(zeilen[m].ertrag_kwh for m in monate) / anlage.kwp
    return aus


def _feld_im_monat(bestand: Bestand, ids: Iterable[int], monat: Monat, feld: str) -> list[float]:
    """Werte eines Monatsfelds (``is not None``, auch 0 zählt) der Anlagen ``ids`` in einem Monat."""
    werte = []
    for aid in ids:
        zeile = bestand.je_anlage.get(aid, {}).get(monat)
        if zeile is not None and getattr(zeile, feld) is not None:
            werte.append(getattr(zeile, feld))
    return werte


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
                        monate_gezaehlt=len(z.monate), erster_monat=_monat_str(z.monate[0]))


# ── Flächen ───────────────────────────────────────────────────────────────────────────────────────


def _kopf(bestand: Bestand, opt: Optionen) -> dict:
    juengster = opt.juengster
    return {
        "stand": bestand.geladen_am.isoformat(timespec="seconds"),
        "mindestgruppe": gruppen.MINDESTGRUPPE,
        "quartile_ab": gruppen.QUARTILE_AB,
        "anlagen": len(bestand.anlagen),
        "monatswerte": len(bestand.monate),
        "regionen": len({a.region for a in bestand.anlagen.values()}),
        "juengster_monat": _monat_str(juengster) if juengster else None,
        "juengster_monat_anlagen": bestand.anzahl_je_monat.get(juengster, 0) if juengster else None,
        "vormonat_anlagen": bestand.anzahl_je_monat.get(gruppen.vormonat(juengster), 0) if juengster else None,
        "vorlaeufig": gruppen.ist_vorlaeufig(bestand.anzahl_je_monat),
    }


def _filter_ausgabe(filt: Filter, opt: Optionen, bestand: Bestand) -> dict:
    jahre = sorted({m[0] for m in bestand.anzahl_je_monat})
    return {
        "z": filt.zeitraum.wert, "r": filt.region, "g": filt.groesse.schluessel if filt.groesse else None,
        "fest": filt.fest,
        "zeitraum": filt.zeitraum.ausgabe(),
        "optionen": {
            "regionen": [*opt.regionen.gezeigt, *([gruppen.UEBRIGE] if opt.regionen.uebrige.n else [])],
            "groessen": [{"g": k.schluessel, "name": k.name, "status": k.status} for k in opt.groessen],
            "monate": [_monat_str(m) for m in bestand.alle_monate],
            "jahre": [str(j) for j in jahre],
        },
    }


def _monatszahl(bestand: Bestand, filt: Filter, gruppe_ids: list[int]) -> dict:
    """Ertrag je kWp; bei einem Monat dazu Autarkie und Eigenverbrauch (§2 Regel 11, 13).

    Jede Größe hat dieselbe Form: ``zeitraum`` und ``vorjahr`` (Median, Quartile ab fünf, Anlagenzahl),
    bei fester Gruppe dazu der Mittelwert. Größen, die der Zeitraum nicht trägt, stehen als ``null``.
    """
    zr = filt.zeitraum
    aus: dict = {"ertrag_je_kwp": None, "autarkie_prozent": None, "eigenverbrauch_prozent": None}
    if zr.art != ART_GESAMT and zr.monate:
        alle = list(bestand.anlagen)
        jetzt = _ertrag_je_kwp(bestand, gruppe_ids, zr.monate)
        vorher = _ertrag_je_kwp(bestand, gruppe_ids, zr.vorjahr or ())
        groesse = {"zeitraum": antwort.verteilung(list(jetzt.values())),
                   "vorjahr": antwort.verteilung(list(vorher.values()))}
        if filt.fest:
            groesse["mittelwert"] = _mittelwert(_ertrag_je_kwp(bestand, alle, zr.monate), filt, bestand)
            groesse["mittelwert_vorjahr"] = _mittelwert(
                _ertrag_je_kwp(bestand, alle, zr.vorjahr or ()), filt, bestand)
        aus["ertrag_je_kwp"] = groesse
    if zr.art == ART_MONAT:
        for feld in ("autarkie_prozent", "eigenverbrauch_prozent"):
            aus[feld] = {
                "zeitraum": antwort.verteilung(_feld_im_monat(bestand, gruppe_ids, zr.monate[0], feld), stellen=1),
                "vorjahr": antwort.verteilung(_feld_im_monat(bestand, gruppe_ids, zr.vorjahr[0], feld), stellen=1),
            }
    return aus


def _summen(bestand: Bestand, filt: Filter, gruppe_ids: list[int]) -> dict:
    """Summen der ganzen Community oder einer festen Gruppe, je Zahlenreihe über die Zeile «übrige».

    Summen aus Stammdaten (Anlagen, kWp, Speicher) haben keine Zeitachse (§2 Regel 5); Summen aus Monatswerten
    sind Summen gezeigter Monatszellen (§2 Regel 14) und nennen ``monate_gezaehlt`` und ``erster_monat``.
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
    jahr = filt.zeitraum.jahr
    if jahr is None:
        return None
    letzter = max(bestand.anzahl_je_monat)
    menge = set(gruppe_ids)

    def reihe(j: int) -> list[dict]:
        aus = []
        for m in range(1, 13):
            if (j, m) > letzter:
                break
            werte = [
                z.ertrag_kwh / bestand.anlagen[z.anlage_id].kwp
                for z in bestand.je_monat.get((j, m), [])
                if z.anlage_id in menge and z.ertrag_kwh is not None and bestand.anlagen[z.anlage_id].kwp > 0
            ]
            aus.append({"monat": _monat_str((j, m)), **antwort.verteilung(werte)})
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


def _anlagen_mit_daten(bestand: Bestand, gruppe_ids: list[int]) -> list[dict]:
    if not bestand.anzahl_je_monat:
        return []
    menge = set(gruppe_ids)
    erster, letzter = min(bestand.anzahl_je_monat), max(bestand.anzahl_je_monat)
    aus = []
    m = erster
    while m <= letzter:
        n = sum(1 for z in bestand.je_monat.get(m, []) if z.anlage_id in menge)
        aus.append({"monat": _monat_str(m), **antwort.anzahl(n)})
        m = (m[0] + 1, 1) if m[1] == 12 else (m[0], m[1] + 1)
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
        "kopf": _kopf(bestand, opt),
        "filter": _filter_ausgabe(filt, opt, bestand),
        "monatszahl": _monatszahl(bestand, filt, gruppe_ids),
        "summen": _summen(bestand, filt, gruppe_ids) if filt.fest else None,
        "jahresgang": _jahresgang(bestand, filt, gruppe_ids),
        "jahresertrag_nach_region": _jahresertrag_nach_region(bestand, filt),
        "anlagen_mit_daten": _anlagen_mit_daten(bestand, gruppe_ids),
        "ausstattung": _ausstattung(bestand, gruppe_ids),
    }
