"""Route «Prognose und Wetter im Rückblick» der neuen Seite (Schritt A6) — am Router ``api/dz.py`` — und die
Sonnenschein-Blöcke, die «Lage» und «Photovoltaik» in ihrer eigenen Antwort tragen (aus denselben Funktionen).

Filter ``z`` wie überall und ``r``; **keine Größe** (das Wetter hängt nicht an ihr). Die Liste der Regionen nennt nur
gezeigte Regionen des Bestands **mit Reihe** (``wetterdienst.spalte_fuer``); eine Adresse mit einer Region ohne Reihe
(Österreich, Schweiz, «ohne Zuordnung») antwortet mit 200 — alles aus Anlagen steht da, die Reihe trägt ``ohne_reihe``.
Das Jahr der Seite ist ``zeitraum.jahr``.

Werte der öffentlichen Reihe stehen unter eigenen Schlüsseln (``sonnenschein``, ``temperatur``, ``quelle``) und tragen
nie ``n`` oder ``status`` der Antwortform; alles aus Anlagen läuft über ``dz/antwort.py`` (Regel 9: nie verrechnet).
``quelle`` steht in jeder der drei Antworten; ohne gespeicherte Werte (``fehlt``) antwortet jede Route weiter mit 200, die
Werte der Reihe sind ``null``. Keine Route löst einen Abruf aus (``dz/wetterdienst.py``).

Flächen: ``sonne_und_ertrag`` (je Monat des Jahres bis zum jüngsten Monat der Seite: «Ertrag gegen Soll» der Gruppe,
Sonnenschein und Temperatur der Reihe der gewählten Region, sonst «Deutschland») · ``laender`` (für einen Monat: die 13
Länder mit eigener Reihe, jede Region des Bestands mit gemeinsamer Reihe und «Deutschland», je Zeile daneben «Ertrag gegen
Soll» der Anlagen dieser Region; hängt nicht an ``r``) · ``jahr`` (Januar bis zum Ende; jede Anlage zählt in den
Monaten, deren Zeile Ertrag und Soll trägt — Gernot 16.12.2026; aufgelaufen ist die laufende Summe der Monats-Mediane; im
laufenden Jahr dazu die Hochrechnung, als ``abgeleitet`` gekennzeichnet) · ``monate``
(je Monat Ertrag je kWp, «Ertrag gegen Soll», Sonnenschein, Temperatur).
"""

from __future__ import annotations

from fastapi import Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz import antwort, gruppen, wetterdienst
from dz.bestand import Bestand, Monat, lade_bestand
from dz.filter import ART_MONAT, Filter, Optionen, Zeitraum, pruefen
from dz.gruppen import erreicht_mindestgruppe
from dz.kennzahlen import hochrechnung_je_kwp, je_kwp, lage
from dz.seite import (
    STELLEN_ERTRAG_GEGEN_SOLL, STELLEN_ERTRAG_JE_KWP_MONAT, ertrag_je_kwp_im_monat, ertrag_und_soll_im_monat, kopf,
    monat_str, monate_bis, quote_je_anlage, zeit_optionen,
)
from dz.wetterdienst import Reihen


def ende_des_jahres(jahr: int | None, opt: Optionen) -> Monat | None:
    """Ende des Jahres der Seite: im Jahr des Endes ``opt.ende`` (jüngster Monat, der nicht «vorläufig» ist), in einem
    früheren Jahr Dezember."""
    if jahr is None or opt.ende is None or jahr > opt.ende[0]:
        return None
    return opt.ende if jahr == opt.ende[0] else (jahr, 12)


def ist_laufendes_jahr(jahr: int | None, opt: Optionen) -> bool:
    """Das Jahr des Endes, solange sein Dezember noch fehlt — nur dafür gibt es die Hochrechnung."""
    return jahr is not None and opt.ende is not None and jahr == opt.ende[0] and opt.ende[1] < 12


def regionen_mit_reihe(bestand: Bestand, opt: Optionen, gewaehlt: str | None = None) -> list[str]:
    """Die Liste der Filterzeile: die gezeigten Regionen des Bestands mit einer Reihe. Der gewählte Wert steht immer in
    seiner Liste (Regel seit A5b): eine gültige Region ohne Reihe (etwa ``AT``, ``XX`` oder ``uebrige``) steht nur dann
    darin, wenn sie gewählt ist — an ihrem Platz in der Reihe der Regionen."""
    reihe = [*opt.regionen.gezeigt, *([gruppen.UEBRIGE] if opt.regionen.uebrige.n else [])]
    return [r for r in reihe if wetterdienst.spalte_fuer(r) is not None or (gewaehlt is not None and r == gewaehlt)]


# ── Blöcke auf «Lage» und «Photovoltaik» ─────────────────────────────────────────────────────────────────


def sonnenschein_lage(reihen: Reihen, zeitraum: Zeitraum) -> dict:
    """«Lage»: je Region mit Reihe (die 13 Länder mit eigener und die drei mit gemeinsamer Reihe, ob mit Anlage oder ohne
    — die Kachelkarte zeigt jedes Land; fehlt ein Kürzel, hat es keine Reihe) Stunden und Prozent über die Monate des
    Zeitraums, für die die Reihe Werte führt (eine Regel für Monat, zwölf Monate, Jahr und «Gesamt»), dazu «Deutschland»;
    jeder Wert nennt die gezählten Monate."""
    return {
        "regionen": [{"region": r, **_reihe(r), "sonnenschein": reihen.sonnenschein_ueber(
            wetterdienst.spalte_fuer(r), zeitraum.monate)} for r in sorted(wetterdienst.SPALTE_JE_REGION)],
        "deutschland": reihen.sonnenschein_ueber(wetterdienst.DEUTSCHLAND, zeitraum.monate),
    }


def sonnenschein_pv(reihen: Reihen, opt: Optionen, filt: Filter) -> dict:
    """«Photovoltaik»: das Sonnenjahr — Prozent des Mittels von Januar bis zum Ende des Jahres für die Reihe der gewählten
    Region, sonst «Deutschland»; bei einer Region ohne Reihe ``ohne_reihe``."""
    jahr = filt.zeitraum.jahr
    region = filt.region
    return {**wetterdienst.reihe_ausgabe(region), "jahr": jahr,
            "sonnenjahr": reihen.sonnenschein_ueber(wetterdienst.spalte_fuer(region),
                                                    monate_bis(jahr, ende_des_jahres(jahr, opt)))}


def _reihe(region: str | None) -> dict:
    aus = wetterdienst.reihe_ausgabe(region)
    del aus["ohne_reihe"]
    return aus


# ── Flächen der Seite ────────────────────────────────────────────────────────────────────────────────────


def _egs(bestand: Bestand, ids, monate: list[Monat]) -> dict:
    """«Ertrag gegen Soll» der Anlagen ``ids`` über die Monate (Lage über die Antwortform)."""
    return antwort.verteilung([q for aid in ids if (q := quote_je_anlage(bestand, aid, monate)) is not None],
                              stellen=STELLEN_ERTRAG_GEGEN_SOLL)


def _je_monat(bestand: Bestand, reihen: Reihen, spalte: str | None, gruppe_ids: list[int], monate: list[Monat]) -> list[dict]:
    """Je Monat Ertrag je kWp, «Ertrag gegen Soll» der Gruppe, Sonnenschein und Temperatur der Reihe."""
    return [{"monat": monat_str(m),
             "ertrag_je_kwp": antwort.verteilung(ertrag_je_kwp_im_monat(bestand, gruppe_ids, m),
                                                 stellen=STELLEN_ERTRAG_JE_KWP_MONAT),
             "ertrag_gegen_soll": _egs(bestand, gruppe_ids, [m]),
             "sonnenschein": reihen.sonnenschein_im_monat(spalte, m),
             "temperatur": reihen.temperatur_im_monat(spalte, m)} for m in monate]


def _monat_der_laender(reihen: Reihen, zeitraum: Zeitraum) -> Monat | None:
    """Der Monat des Zeitraums bzw. sein jüngster Monat mit Wert der Reihe (ohne einen solchen: sein letzter Monat)."""
    if not zeitraum.monate:
        return None
    if zeitraum.art == ART_MONAT:
        return zeitraum.monate[0]
    mit_wert = [m for m in zeitraum.monate if reihen.hat_monat(m)]
    return mit_wert[-1] if mit_wert else zeitraum.monate[-1]


def _laender(bestand: Bestand, reihen: Reihen, filt: Filter) -> dict:
    """Für den Monat: die 13 Länder mit eigener Reihe, jede Region des Bestands mit gemeinsamer Reihe, «Deutschland» — je
    Zeile Sonnenschein, Temperatur und «Ertrag gegen Soll» der Anlagen dieser Region im Monat (nicht an ``r``)."""
    monat = _monat_der_laender(reihen, filt.zeitraum)
    im_bestand = {a.region for a in bestand.anlagen.values()}
    regionen = sorted({*wetterdienst.EIGENE, *(wetterdienst.GEMEINSAM & im_bestand)})
    gewaehlt = filt.region
    zeilen = []
    for region in [*regionen, None]:
        spalte = wetterdienst.spalte_fuer(region)
        if region is None:
            ids = [a.id for a in bestand.anlagen.values() if a.region in wetterdienst.SPALTE_JE_REGION]
        else:
            ids = [a.id for a in bestand.anlagen.values() if a.region == region]
        zeilen.append({
            "region": region, **_reihe(region), "gewaehlt": region == gewaehlt,
            "sonnenschein": reihen.sonnenschein_im_monat(spalte, monat) if monat else None,
            "temperatur": reihen.temperatur_im_monat(spalte, monat) if monat else None,
            "ertrag_gegen_soll": _egs(bestand, ids, [monat]) if monat else dict(antwort.UNTER),
        })
    return {"monat": monat_str(monat) if monat else None, "zeilen": zeilen}


def _aufgelaufen(bestand: Bestand, ids: list[int], monate: list[Monat]) -> tuple[list[dict], float | None, float | None]:
    """Kurven «aufgelaufen» der Fläche «Jahr» (Gernot 16.12.2026): je Monat der Median über die Anlagen, die den Monat
    tragen (``seite.ertrag_und_soll_im_monat``), je kWp, für Ertrag und Soll; der Punkt eines Monats ist die laufende Summe
    der ungerundeten Monats-Mediane von Januar an, einmal gerundet, mit der Anlagenzahl dieses Monats. Eine Summe von
    Medianen hat keinen Durchschnitt und keine Quartile. Liegt ein Monat unter der Mindestgruppe (auch ohne Anlage), ist sein
    Punkt ``unter_mindestgruppe`` und jeder spätere auch — die Summe hätte eine Lücke.

    Gibt die Punkte und die ungerundeten Summen des letzten Monats zurück (``None``, wenn er unter der Mindestgruppe liegt).
    """
    punkte = []
    e = s = 0.0
    luecke = False
    for m in monate:
        anlagen = [aid for aid in ids if ertrag_und_soll_im_monat(bestand, aid, m)]
        luecke = luecke or not erreicht_mindestgruppe(len(anlagen))
        if luecke:
            punkte.append({"monat": monat_str(m), "ertrag_je_kwp": dict(antwort.UNTER), "soll_je_kwp": dict(antwort.UNTER)})
            continue
        zeilen = [(bestand.je_anlage[aid][m], bestand.anlagen[aid].kwp) for aid in anlagen]
        e += lage([je_kwp(z.ertrag_kwh, kwp) for z, kwp in zeilen]).median
        s += lage([je_kwp(z.soll_ertrag_kwh, kwp) for z, kwp in zeilen]).median
        punkte.append({"monat": monat_str(m), "ertrag_je_kwp": antwort.wert(e, len(anlagen), stellen=0),
                       "soll_je_kwp": antwort.wert(s, len(anlagen), stellen=0)})
    return punkte, (None if luecke else e), (None if luecke else s)


def _jahr(bestand: Bestand, reihen: Reihen, spalte: str | None, opt: Optionen, filt: Filter,
          gruppe_ids: list[int]) -> dict | None:
    """Teil «Jahr», Januar bis zum Ende (Gernot 16.12.2026: jede Anlage zählt in den Monaten, die sie gesendet hat).

    ``anlagen``: Anlagen der Gruppe mit kWp über null und mindestens einem Monat mit Ertrag und Soll · ``aufgelaufen``:
    laufende Summe der Monats-Mediane (``_aufgelaufen``) · ``ertrag_gegen_soll``: je Anlage Σ Ertrag ÷ Σ Soll über ihre
    Monate (Bau-Konzept §2 Regel 20), Median · ``soll_jahr_je_kwp``: Jahres-Soll dieser Anlagen, soweit über null ·
    ``hochrechnung`` (nur laufendes Jahr): letzter Punkt Ertrag + (Median Jahres-Soll − letzter Punkt Soll), alles
    ungerundet (``kennzahlen.hochrechnung_je_kwp``), mit der Zahl der Anlagen mit Jahres-Soll; ``unter_mindestgruppe``, wenn
    der letzte Punkt oder das Jahres-Soll keinen Wert hat oder der Rest negativ ist — kein Wert, nichts auf null gesetzt.
    """
    jahr = filt.zeitraum.jahr
    ende = ende_des_jahres(jahr, opt)
    monate = monate_bis(jahr, ende)
    if not monate:
        return None
    ids = [aid for aid in gruppe_ids if bestand.anlagen[aid].kwp and bestand.anlagen[aid].kwp > 0
           and any(ertrag_und_soll_im_monat(bestand, aid, m) for m in monate)]
    aufgelaufen, ertrag_auf, soll_auf = _aufgelaufen(bestand, ids, monate)
    soll_jahr = [je_kwp(s, bestand.anlagen[aid].kwp) for aid in ids
                 if (s := bestand.anlagen[aid].soll_jahr_kwh) is not None and s > 0]
    hochrechnung = None
    if ist_laufendes_jahr(jahr, opt):
        h = None
        if ertrag_auf is not None and soll_auf is not None and erreicht_mindestgruppe(len(soll_jahr)):
            h = hochrechnung_je_kwp(ertrag_auf, soll_auf, lage(soll_jahr).median)
        hochrechnung = {"abgeleitet": True,
                        "lage": dict(antwort.UNTER) if h is None else antwort.wert(h, len(soll_jahr), stellen=0)}
    return {
        "jahr": jahr, "von": monat_str(monate[0]), "bis": monat_str(monate[-1]),
        "anlagen": antwort.anzahl(len(ids)),
        "aufgelaufen": aufgelaufen,
        "ertrag_gegen_soll": _egs(bestand, ids, monate),
        "soll_jahr_je_kwp": antwort.verteilung(soll_jahr, stellen=0),
        "hochrechnung": hochrechnung,
        "sonnenschein": reihen.sonnenschein_ueber(spalte, monate),
    }


def _filter(bestand: Bestand, filt: Filter, opt: Optionen, gruppe_ids: list[int]) -> dict:
    return {"z": filt.zeitraum.wert, "r": filt.region, "anlagen": antwort.anzahl(len(gruppe_ids)),
            "zeitraum": filt.zeitraum.ausgabe(),
            "optionen": {"regionen": regionen_mit_reihe(bestand, opt, filt.region), **zeit_optionen(opt)}}


async def get_wetter(
    z: str | None = Query(None, description="Zeitraum: JJJJ-MM · 12m · JJJJ · gesamt (ohne: jüngster Monat)"),
    r: str | None = Query(None, description="Region des Bestands (die Liste nennt nur Regionen mit Reihe)"),
    db: AsyncSession = Depends(get_db),
):
    """Seite «Prognose und Wetter im Rückblick»: alle Flächen in einer Antwort."""
    bestand = await lade_bestand(db)
    reihen = await wetterdienst.lade_reihen(db)
    filt, opt = pruefen(bestand, z, r, None)
    gruppe_ids = [a.id for a in bestand.anlagen.values() if filt.enthaelt(a)]
    spalte = wetterdienst.spalte_fuer(filt.region)
    jahr = filt.zeitraum.jahr
    monate = monate_bis(jahr, opt.juengster) if jahr is not None and opt.juengster else []
    je_monat = _je_monat(bestand, reihen, spalte, gruppe_ids, monate)
    return {
        "kopf": kopf(bestand, opt),
        "filter": _filter(bestand, filt, opt, gruppe_ids),
        "quelle": reihen.quelle(),
        "sonne_und_ertrag": {**wetterdienst.reihe_ausgabe(filt.region), "jahr": jahr,
                             "monate": [{k: v for k, v in z_.items() if k != "ertrag_je_kwp"} for z_ in je_monat]},
        "laender": _laender(bestand, reihen, filt),
        "jahr": _jahr(bestand, reihen, spalte, opt, filt, gruppe_ids),
        "monate": je_monat,
    }
