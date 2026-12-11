"""Router ``dz`` der neuen Seite — eine Route je Seite (Bau-Konzept §3): «Lage» hier, «Photovoltaik»,
«Balkonkraftwerk», «Speicher», «Wärmepumpe», «E-Mobilität», «Anlage wie meine» und «Prognose und Wetter im Rückblick»
in eigenen Dateien (``api/dz_photovoltaik.py``, ``api/dz_balkonkraftwerk.py``, ``api/dz_speicher.py``,
``api/dz_waermepumpe.py``, ``api/dz_emobilitaet.py``, ``api/dz_rechner.py``, ``api/dz_wetter.py``), alle an diesem
einen Router; dazu seit Schritt A7 die offenen Daten (``api/dz_export.py``) und die Route «Methode»
(``api/dz_methode.py``). Der Sonnenschein-Block auf «Lage» (Schritt A6) kommt aus ``api/dz_wetter.py``. Die drei
Kurzkarten auf «Lage» (Schritt A4) kommen aus denselben Funktionen wie die drei Seiten (``dz/komponenten.kurzkarten``);
Monatszahl und Jahresgang aus ``dz/seite.py`` (Schritt A5 gehoben, der Rechner ruft dieselben).

Seit dem Umschalten (Schritt A8) hängt der Router fest unter ``/api/dz/…`` (``dz/wurzel.py``, gerufen von ``main.py``);
die Routen stehen im Schema unter ``/docs``.

Jede Route liefert alle Flächen ihrer Seite in einer Antwort; die Filter wirken auf alle Flächen zugleich (E6).
Jeder Wert hat die Form aus ``dz/antwort.py``; Mindestgruppe, Quartil-Schwelle, Zusammenlegung und Zeile «übrige»
kommen aus ``dz/gruppen.py`` — hier prüft nichts die Mindestgruppe selbst (Bau-Konzept §2; seit Schritt A5b eine Zahl ab
einer Anlage, Quartile ab zwei).

Summen ohne Filter, je Region, je Größenklasse und seit Schritt A5b auch bei Region und Größe zugleich (die Beschränkung
H4 war eine Schutzregel, Gernot 10.12.2026) — jede als Teil ihrer ganzen Reihe mit Zeile «übrige» (§2 Regel 5, 14).
"""

from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from api.dz_balkonkraftwerk import get_balkonkraftwerk
from api.dz_emobilitaet import get_emobilitaet
from api.dz_export import get_export
from api.dz_methode import get_methode
from api.dz_photovoltaik import get_photovoltaik
from api.dz_rechner import get_rechner
from api.dz_speicher import get_speicher
from api.dz_waermepumpe import get_waermepumpe
from api.dz_wetter import get_wetter, sonnenschein_lage
from core.database import get_db
from dz import antwort, gruppen, komponenten, wetterdienst
from dz.bestand import AnlageZeile, Bestand, Monat, lade_bestand
from dz.filter import Filter, Optionen, pruefen
from dz.seite import ertrag_je_kwp_je_monat, filter_ausgabe, kopf, monat_str, monatszahl, naechster

router = APIRouter(prefix="/dz", tags=["Community-Site: Neu"])


# ── Summen: die ganze Reihe (Regionen oder Größenklassen), darin die abgefragte Zeile (§2 Regel 5) ─────────────


def _reihe(filt: Filter, bestand: Bestand) -> tuple[list[str], Callable[[AnlageZeile], str], str, dict[str, str],
                                                     Callable[[AnlageZeile], bool]] | None:
    """Die Reihe der Summen: Schlüssel in Reihenfolge, Zuordnung, abgefragte Zeile, Status je Zeile und welche Anlagen
    zur Reihe beitragen.

    ``None`` für die ganze Community. Regionen stehen nach dem Kürzel, Größenklassen von unten; eine zusammengelegte
    Klasse trägt ihren Status. Mit Region und Größe zugleich (Schritt A5b) ist die Reihe die der Regionen innerhalb der
    gewählten Klasse: beitragen nur die Anlagen dieser Klasse.
    """
    if filt.region is not None:
        schluessel = sorted({a.region for a in bestand.anlagen.values()})
        klasse = filt.groesse

        def traegt(a: AnlageZeile) -> bool:
            return klasse is None or klasse.enthaelt(gruppen.GROESSE.index(a.kwp))

        return schluessel, (lambda a: a.region), filt.region, {}, traegt
    if filt.groesse is not None:
        klassen = filt.groessen
        return (
            [k.schluessel for k in klassen],
            lambda a: gruppen.klasse_fuer(klassen, gruppen.GROESSE, a.kwp).schluessel,
            filt.groesse.schluessel,
            {k.schluessel: k.status for k in klassen},
            lambda a: True,
        )
    return None


def _summe(beitraege: dict[int, float], filt: Filter, bestand: Bestand, stellen: int = 1) -> dict:
    """Summe der Gruppe aus Beiträgen **aller** Anlagen je Anlage, als Zeile ihrer Reihe mit «übrige» (§2 Regel 5)."""
    reihe = _reihe(filt, bestand)
    if reihe is None:
        return antwort.wert(sum(beitraege.values()), len(beitraege), stellen=stellen)
    schluessel, zuordnung, gefragt, status_je, traegt = reihe
    summen = {k: 0.0 for k in schluessel}
    anzahl = {k: 0 for k in schluessel}
    for aid, beitrag in beitraege.items():
        if not traegt(bestand.anlagen[aid]):
            continue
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


def _zeitsumme(je_monat: dict[Monat, dict[int, float]], filt: Filter, bestand: Bestand, stellen: int = 1) -> dict:
    """Summe aus Monatswerten: Summe der gezeigten Monatszellen der Gruppe (§2 Regel 14, ``gruppen``)."""
    reihe = _reihe(filt, bestand)
    if reihe is None:
        z = gruppen.reihe_ueber_monate(je_monat)
    else:
        schluessel, zuordnung, gefragt, status_je, traegt = reihe
        je_monat = {m: {aid: w for aid, w in werte.items() if traegt(bestand.anlagen[aid])}
                    for m, werte in je_monat.items()}
        z = gruppen.reihe_ueber_monate(je_monat, lambda aid: zuordnung(bestand.anlagen[aid]), schluessel, gefragt)
        if z.status == gruppen.STATUS_OK:
            z.status = status_je.get(gefragt, gruppen.STATUS_OK)
    if not z.monate:
        return dict(antwort.UNTER)
    return antwort.wert(z.summe, len(z.anlagen), z.status, stellen=stellen,
                        monate_gezaehlt=len(z.monate), erster_monat=monat_str(z.monate[0]))


# ── Flächen ───────────────────────────────────────────────────────────────────────────────────────


def _summen(bestand: Bestand, filt: Filter, gruppe_ids: list[int]) -> dict:
    """Summen der ganzen Community, einer Region, einer Größenklasse oder beider zugleich, je Zahlenreihe über die
    Zeile «übrige».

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
        "eauto_km": _zeitsumme(_je_monat(bestand, monate, "eauto_km"), filt, bestand, stellen=0),   # Seite: ohne Stelle
    }


def _jahresgang(bestand: Bestand, filt: Filter, gruppe_ids: list[int]) -> dict | None:
    """Median des Ertrags je kWp je Monat, bis zum jüngsten Monat mit Daten (``seite.ertrag_je_kwp_je_monat``)."""
    jahr = filt.zeitraum.jahr
    if jahr is None:
        return None
    letzter = max(bestand.anzahl_je_monat)
    return {"jahr": jahr, "monate": ertrag_je_kwp_je_monat(bestand, gruppe_ids, jahr, letzter), "vorjahr": jahr - 1,
            "vorjahr_monate": ertrag_je_kwp_je_monat(bestand, gruppe_ids, jahr - 1, letzter)}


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
    """Anteil der Anlagen mit einem Merkmal; verborgen unter der Mindestgruppe mit Merkmal (§2 Regel 12)."""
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
    reihen = await wetterdienst.lade_reihen(db)
    filt, opt = pruefen(bestand, z, r, g)
    gruppe_ids = [a.id for a in bestand.anlagen.values() if filt.enthaelt(a)]
    return {
        "kopf": kopf(bestand, opt),
        "filter": filter_ausgabe(bestand, filt, opt, gruppe_ids),
        "quelle": reihen.quelle(),
        "monatszahl": monatszahl(bestand, filt.zeitraum, gruppe_ids),
        "summen": _summen(bestand, filt, gruppe_ids),
        "jahresgang": _jahresgang(bestand, filt, gruppe_ids),
        "jahresertrag_nach_region": _jahresertrag_nach_region(bestand, filt),
        "anlagen_mit_daten": _anlagen_mit_daten(bestand, opt, gruppe_ids),
        "ausstattung": _ausstattung(bestand, gruppe_ids),
        "kurzkarten": komponenten.kurzkarten(bestand, filt.zeitraum, gruppe_ids),
        "sonnenschein": sonnenschein_lage(reihen, filt.zeitraum),
    }


router.add_api_route("/photovoltaik", get_photovoltaik, methods=["GET"])
router.add_api_route("/balkonkraftwerk", get_balkonkraftwerk, methods=["GET"])
router.add_api_route("/speicher", get_speicher, methods=["GET"])
router.add_api_route("/waermepumpe", get_waermepumpe, methods=["GET"])
router.add_api_route("/emobilitaet", get_emobilitaet, methods=["GET"])
router.add_api_route("/rechner", get_rechner, methods=["GET"])
router.add_api_route("/wetter", get_wetter, methods=["GET"])
router.add_api_route("/export/{datei_name}", get_export, methods=["GET"])
router.add_api_route("/methode", get_methode, methods=["GET"])
