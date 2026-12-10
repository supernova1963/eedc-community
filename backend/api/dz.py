"""Router ``dz`` der neuen Seite — eine Route je Seite (Bau-Konzept §3). Schritt A1: «Lage».

Bis zum Umschalten (Schritt A8) hängt der Router **nur** unter dem Vorschau-Pfad (``dz/vorschau.py``);
ohne ihn ist keine dieser Routen erreichbar.

Jede Route liefert alle Flächen ihrer Seite in einer Antwort; die Filter ``z``, ``r``, ``g`` wirken auf alle
Flächen zugleich (E6). Jeder Wert hat die Form aus ``dz/antwort.py``; Mindestgruppe, Quartil-Schwelle,
Abstandsregel, Summe neben Lagewerten, Zusammenlegung und Zeile «übrige» kommen aus ``dz/gruppen.py`` — hier
prüft nichts die Mindestgruppe selbst. Die Route bestimmt nur die Obergruppen einer Lage (§2 Regel 16) und
reicht deren Anlagenzahl je Zahlenreihe an ``antwort.verteilung``.

Summen nur ohne Filter und je Region (§2 Regel 4); kein Mittelwert, nirgends.
"""

from __future__ import annotations

from typing import Callable, Iterable, Sized

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz import antwort, gruppen
from dz.bestand import AnlageZeile, Bestand, Monat, lade_bestand
from dz.filter import ART_GESAMT, ART_MONAT, Filter, Optionen, pruefen

router = APIRouter(prefix="/dz", tags=["Community-Site: Neu"])


def _monat_str(m: Monat) -> str:
    return f"{m[0]:04d}-{m[1]:02d}"


# ── Summen: die ganze Reihe der Regionen, darin die abgefragte Zeile (§2 Regel 4, 5) ───────────────────


def _reihe(filt: Filter, bestand: Bestand) -> tuple[list[str], Callable[[AnlageZeile], str], str] | None:
    """Die Reihe der Summen: Regionen nach dem Kürzel, Zuordnung, abgefragte Zeile — ``None`` für die ganze Community.

    Summen gibt es nur in dieser einen Aufteilung (§2 Regel 4); mit ``g`` ruft niemand die Summen.
    """
    if filt.region is not None:
        schluessel = sorted({a.region for a in bestand.anlagen.values()})
        return schluessel, (lambda a: a.region), filt.region
    return None


def _feste_zeile(beitraege: dict[int, float], filt: Filter, bestand: Bestand,
                 schwelle: int = gruppen.MINDESTGRUPPE) -> tuple[float, int, str]:
    """Summe, Anlagenzahl und Status der Gruppe aus Beiträgen **aller** Anlagen je Anlage (Reihe mit ``schwelle``)."""
    reihe = _reihe(filt, bestand)
    if reihe is None:
        return sum(beitraege.values()), len(beitraege), gruppen.STATUS_OK
    schluessel, zuordnung, gefragt = reihe
    summen = {k: 0.0 for k in schluessel}
    anzahl = {k: 0 for k in schluessel}
    for aid, beitrag in beitraege.items():
        k = zuordnung(bestand.anlagen[aid])
        summen[k] += beitrag
        anzahl[k] += 1
    ergebnis = gruppen.mit_uebrige([gruppen.Zeile(k, summen[k], anzahl[k]) for k in schluessel], schwelle)
    zeile, status = ergebnis.zeile_fuer(gefragt)
    return zeile.summe, zeile.n, status


def _summe(beitraege: dict[int, float], filt: Filter, bestand: Bestand, stellen: int = 1,
           schwelle: int = gruppen.MINDESTGRUPPE) -> dict:
    """Eine Summe über die Reihe mit Zeile «übrige». ``schwelle``: Mindestgruppe, oder ``SUMME_NEBEN_LAGE_AB`` für eine
    Summe neben Lagewerten derselben Größe (§2 Regel 17) — eine Zeile darunter (auch ein Rest, für den keine Region
    mehr nachrücken kann) steht nicht in der Antwort."""
    summe, n, status = _feste_zeile(beitraege, filt, bestand, schwelle)
    if n < schwelle:
        return dict(antwort.UNTER)
    return antwort.wert(summe, n, status, stellen=stellen)


# ── Lagewerte einer gefilterten Gruppe mit ihren Obergruppen (§2 Regel 16) ─────────────────────────────


#: Obergruppen als Baum: je Obergruppe ihre Anlagen und ihre eigenen Obergruppen (bis zur ganzen Community).
OberBaum = list[tuple[list[int], "OberBaum"]]


def _ober_ids(bestand: Bestand, filt: Filter) -> OberBaum:
    """Die Anlagen jeder Obergruppe der Auswahl (``Filter.obergruppen``), mit deren Obergruppen; ohne Filter keine."""
    return [([a.id for a in bestand.anlagen.values() if o.enthaelt(a)], _ober_ids(bestand, o))
            for o in filt.obergruppen()]


def _zaehlen(zahlenreihe: Callable[[list[int]], Sized], baum: OberBaum) -> list[gruppen.Obergruppe]:
    """Die Obergruppen gezählt in einer Zahlenreihe (Anlagen mit Wert), mit ihren eigenen Obergruppen."""
    return [gruppen.Obergruppe(len(zahlenreihe(ids)), tuple(_zaehlen(zahlenreihe, kinder))) for ids, kinder in baum]


def _lage(zahlenreihe: Callable[[list[int]], Sized], gruppe_ids: list[int], ober: OberBaum, **kw) -> dict:
    """Median und Quartile einer Zahlenreihe der Gruppe; die Obergruppen zählen in **derselben** Zahlenreihe.

    ``zahlenreihe(ids)``: die Werte der Anlagen ``ids`` mit Wert in genau dieser Größe und diesem Zeitraum.
    """
    werte = zahlenreihe(gruppe_ids)
    return antwort.verteilung(list(werte.values()) if isinstance(werte, dict) else list(werte),
                              obergruppen=_zaehlen(zahlenreihe, ober), **kw)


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
        schluessel, zuordnung, gefragt = reihe
        z = gruppen.reihe_ueber_monate(je_monat, lambda aid: zuordnung(bestand.anlagen[aid]), schluessel, gefragt)
    if not z.monate:
        return dict(antwort.UNTER)
    return antwort.wert(z.summe, len(z.anlagen), z.status, stellen=1,
                        monate_gezaehlt=len(z.monate), erster_monat=_monat_str(z.monate[0]))


# ── Flächen ───────────────────────────────────────────────────────────────────────────────────────


def _kopf(bestand: Bestand, opt: Optionen) -> dict:
    """Kopf jeder Antwort. Anlagenzahlen über die Antwortform (§2 Regel 19) — außer ``juengster_monat_anlagen``:
    der jüngste Monat der Seite ist der jüngste mit Mindestgruppe, seine Zahl ist nie unter drei."""
    juengster = opt.juengster
    return {
        "stand": bestand.geladen_am.isoformat(timespec="seconds"),
        "mindestgruppe": gruppen.MINDESTGRUPPE,
        "quartile_ab": gruppen.QUARTILE_AB,
        "anlagen": antwort.anzahl(len(bestand.anlagen)),
        "monatswerte": len(bestand.monate),
        "regionen": len({a.region for a in bestand.anlagen.values()}),
        "juengster_monat": _monat_str(juengster) if juengster else None,
        "juengster_monat_anlagen": bestand.anzahl_je_monat[juengster] if juengster else None,
        "vormonat_anlagen": antwort.anzahl(bestand.anzahl_je_monat.get(gruppen.vormonat(juengster), 0))
        if juengster else None,
        "vorlaeufig": gruppen.ist_vorlaeufig(bestand.anzahl_je_monat),
    }


def _filter_ausgabe(filt: Filter, opt: Optionen, gruppe_ids: list[int]) -> dict:
    """Gewählte Filter, Anlagenzahl der gewählten Gruppe (Antwortform) und die wählbaren Werte (§2 Regel 19)."""
    return {
        "z": filt.zeitraum.wert, "r": filt.region, "g": filt.groesse.schluessel if filt.groesse else None,
        "mit_summen": filt.mit_summen,
        "anlagen": antwort.anzahl(len(gruppe_ids)),
        "zeitraum": filt.zeitraum.ausgabe(),
        "optionen": {
            "regionen": [*opt.regionen.gezeigt, *([gruppen.UEBRIGE] if opt.regionen.uebrige.n else [])],
            "groessen": [{"g": k.schluessel, "name": k.name, "status": k.status} for k in opt.groessen],
            "monate": [_monat_str(m) for m in opt.monate],
            "jahre": [str(j) for j in opt.jahre],
        },
    }


def _monatszahl(bestand: Bestand, filt: Filter, gruppe_ids: list[int], ober: OberBaum) -> dict:
    """Ertrag je kWp; bei einem Monat dazu Autarkie und Eigenverbrauch (§2 Regel 11, 13).

    Jede Größe hat dieselbe Form: ``zeitraum`` und ``vorjahr`` (Median, Quartile ab fünf, Anlagenzahl) — kein
    Mittelwert (§2 Regel 4). Jede ist eine eigene Zahlenreihe für die Abstandsregel (§2 Regel 16). Größen,
    die der Zeitraum nicht trägt, stehen als ``null``.
    """
    zr = filt.zeitraum
    aus: dict = {"ertrag_je_kwp": None, "autarkie_prozent": None, "eigenverbrauch_prozent": None}
    if zr.art != ART_GESAMT and zr.monate:
        aus["ertrag_je_kwp"] = {
            schluessel: _lage(lambda ids, m=monate: _ertrag_je_kwp(bestand, ids, m), gruppe_ids, ober)
            for schluessel, monate in (("zeitraum", zr.monate), ("vorjahr", zr.vorjahr or ()))
        }
    if zr.art == ART_MONAT:
        for feld in ("autarkie_prozent", "eigenverbrauch_prozent"):
            aus[feld] = {
                schluessel: _lage(lambda ids, m=monat, f=feld: _feld_im_monat(bestand, ids, m, f),
                                  gruppe_ids, ober, stellen=1)
                for schluessel, monat in (("zeitraum", zr.monate[0]), ("vorjahr", zr.vorjahr[0]))
            }
    return aus


def _summen(bestand: Bestand, filt: Filter, gruppe_ids: list[int], ober: OberBaum) -> dict:
    """Summen der ganzen Community oder einer Region, je Zahlenreihe über die Zeile «übrige» (§2 Regel 4, 5).

    Summen aus Stammdaten (Anlagen, kWp, Speicher) haben keine Zeitachse (§2 Regel 5); Summen aus Monatswerten
    sind Summen gezeigter Monatszellen (§2 Regel 14) und nennen ``monate_gezaehlt`` und ``erster_monat``.
    Neben dem Median der Speicherkapazität steht ihre Summe erst ab acht Anlagen (§2 Regel 17): die Reihe der
    Speicher-Summe entsteht mit der Schwelle acht — eine Region darunter steht dort im Rest, die Zeile «übrige»
    trägt die Summe des Rests; der Median der gewählten Region bleibt ihr eigener.
    """
    alle = bestand.anlagen.values()
    monate = filt.zeitraum.monate
    median = _lage(lambda ids: [bestand.anlagen[i].speicher_kwh for i in ids if bestand.anlagen[i].hat_speicher],
                   gruppe_ids, ober, stellen=1)
    summe = _summe({a.id: a.speicher_kwh for a in alle if a.hat_speicher}, filt, bestand,
                   schwelle=gruppen.SUMME_NEBEN_LAGE_AB)
    return {
        "anlagen": _summe({a.id: 1.0 for a in alle}, filt, bestand, stellen=0),
        "kwp": _summe({a.id: a.kwp for a in alle}, filt, bestand),
        "speicher_kwh": summe,
        "speicher_kwh_median": median,
        "erzeugt_kwh": _zeitsumme(_je_monat(bestand, monate, "ertrag_kwh"), filt, bestand),
        "selbst_verbraucht_kwh": _zeitsumme(_je_monat(bestand, monate, "eigenverbrauch_kwh"), filt, bestand),
        "wp_waerme_kwh": _zeitsumme(_je_monat(bestand, monate, "wp_waerme_kwh"), filt, bestand),
        "wp_strom_kwh": _zeitsumme(_je_monat(bestand, monate, "wp_strom_kwh"), filt, bestand),
        "eauto_km": _zeitsumme(_je_monat(bestand, monate, "eauto_km"), filt, bestand),
    }


def _jahresgang(bestand: Bestand, filt: Filter, gruppe_ids: list[int], ober: OberBaum) -> dict | None:
    """Median des Ertrags je kWp je Monat; jeder Monat ist eine eigene Zahlenreihe (§2 Regel 16)."""
    jahr = filt.zeitraum.jahr
    if jahr is None:
        return None
    letzter = max(bestand.anzahl_je_monat)

    def werte(monat: Monat, ids: list[int]) -> list[float]:
        menge = set(ids)
        return [
            z.ertrag_kwh / bestand.anlagen[z.anlage_id].kwp
            for z in bestand.je_monat.get(monat, [])
            if z.anlage_id in menge and z.ertrag_kwh is not None and bestand.anlagen[z.anlage_id].kwp > 0
        ]

    def reihe(j: int) -> list[dict]:
        aus = []
        for m in range(1, 13):
            if (j, m) > letzter:
                break
            aus.append({"monat": _monat_str((j, m)),
                        **_lage(lambda ids, monat=(j, m): werte(monat, ids), gruppe_ids, ober)})
        return aus

    return {"jahr": jahr, "monate": reihe(jahr), "vorjahr": jahr - 1, "vorjahr_monate": reihe(jahr - 1)}


def _jahresertrag_nach_region(bestand: Bestand, filt: Filter) -> dict:
    """Median des Jahresertrags je Region (``core/spez_ertrag``), Reihe mit «übrige». ``g`` wirkt, ``r`` nicht.

    Obergruppen einer Zeile (§2 Regel 16), gezählt in derselben Zahlenreihe (Anlagen mit Jahresertrag): ohne
    ``g`` die ganze Community; mit ``g`` die Region (bzw. die Regionen der Zeile «übrige») ohne ``g`` und die
    Größenklasse über alle Regionen, beide mit der ganzen Community als ihrer Obergruppe.
    """
    werte: dict[str, list[float]] = {}
    ohne_g: dict[str, int] = {}
    for a in bestand.anlagen.values():
        je = bestand.jahresertrag.get(a.id)
        hat = je is not None and je.wert is not None
        ohne_g[a.region] = ohne_g.get(a.region, 0) + hat
        if filt.groesse is not None and not filt.groesse.enthaelt(gruppen.GROESSE.index(a.kwp)):
            continue
        werte.setdefault(a.region, [])
        if hat:
            werte[a.region].append(je.wert)
    alle_n = sum(ohne_g.values())

    def ober(regionen: list[str]) -> list[gruppen.Obergruppe]:
        alle = gruppen.Obergruppe(alle_n)
        if filt.groesse is None:
            return [alle]
        return [gruppen.Obergruppe(sum(ohne_g[r] for r in regionen), (alle,)),
                gruppen.Obergruppe(sum(len(w) for w in werte.values()), (alle,))]

    reihe = gruppen.mit_uebrige([gruppen.Zeile(r, 0.0, len(w)) for r, w in sorted(werte.items())])
    zeilen = [{"region": r, **antwort.verteilung(werte[r], stellen=0, obergruppen=ober([r]))} for r in reihe.gezeigt]
    uebrige = None
    if reihe.uebrige.n:
        rest = [w for r in reihe.im_rest for w in werte[r]]
        uebrige = {"region": gruppen.UEBRIGE, "regionen": sum(1 for r in reihe.im_rest if werte[r]),
                   **antwort.verteilung(rest, gruppen.STATUS_UEBRIGE, stellen=0, obergruppen=ober(reihe.im_rest))}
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
    ober = _ober_ids(bestand, filt)
    return {
        "kopf": _kopf(bestand, opt),
        "filter": _filter_ausgabe(filt, opt, gruppe_ids),
        "monatszahl": _monatszahl(bestand, filt, gruppe_ids, ober),
        "summen": _summen(bestand, filt, gruppe_ids, ober) if filt.mit_summen else None,
        "jahresgang": _jahresgang(bestand, filt, gruppe_ids, ober),
        "jahresertrag_nach_region": _jahresertrag_nach_region(bestand, filt),
        "anlagen_mit_daten": _anlagen_mit_daten(bestand, opt, gruppe_ids),
        "ausstattung": _ausstattung(bestand, gruppe_ids),
    }
