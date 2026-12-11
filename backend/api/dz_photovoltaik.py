"""Route «Photovoltaik» der neuen Seite (Bau-Konzept §3; Schritt A3) — am Router ``api/dz.py``.

Filter ``z``, ``r``, ``g`` wie «Lage»; die Gruppe ist die Auswahl aus ``r`` und ``g``. Jeder Wert läuft über die
Antwortform (``dz/antwort.py``): eine Zahl ab der Mindestgruppe, Quartile ab ``QUARTILE_AB`` (seit Schritt A5b ab einer
bzw. zwei Anlagen, Bau-Konzept §2). Die Listen der Filterzeile sind auf Region × Größe mit Anlage eingeschränkt
(``filter.waehlbare_werte``).
**Jahresertrag** ist überall der Wert aus ``core/spez_ertrag`` (``bestand.jahresertrag``), nichts neu hochgerechnet;
Wert je Anlage und Lage mit Hochrechnung stehen seit Schritt A5 in ``dz/seite.py`` (der Rechner ruft dieselben).
Kein Höchst- und kein Kleinstwert, keine größte oder kleinste Anlage (§2 Regel 6).

Von ``z`` hängen nur der beste und der schwächste Monat ab (im Jahr des Zeitraums, bis zum Ende nach §2 Regel 11);
alle übrigen Flächen hängen an der Gruppe. Seit Schritt A6 trägt die Antwort ``quelle`` und den Block ``sonnenschein``
(«Sonnenjahr», aus ``api/dz_wetter.py``; eine öffentliche Reihe, nie mit Werten aus Anlagen verrechnet).
"""

from __future__ import annotations

from fastapi import Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from api.dz_wetter import sonnenschein_pv
from dz import antwort, gruppen, wetterdienst
from dz.bestand import Bestand, lade_bestand
from dz.filter import Filter, Optionen, pruefen
from dz.seite import (
    AUSRICHTUNGEN, STELLEN_ERTRAG_GEGEN_SOLL, STELLEN_ERTRAG_JE_KWP_MONAT, ertrag_je_kwp_im_monat, filter_ausgabe, jahresertrag_je_anlage, kopf, lage_mit_hochrechnung,
    monat_str, monate_bis, naechster, quote_je_anlage,
)


def _bester_und_schwaechster(zellen: list[dict]) -> tuple[dict | None, dict | None]:
    """Der Monat mit dem höchsten und dem niedrigsten Median unter den gezeigten Zellen; Gleichstand: der frühere."""
    gezeigt = [z for z in zellen if "wert" in z]
    if not gezeigt:
        return None, None
    bester = min(gezeigt, key=lambda z: (-z["wert"], z["monat"]))
    schwaechster = min(gezeigt, key=lambda z: (z["wert"], z["monat"]))
    return bester, schwaechster


def _kennzahlen(bestand: Bestand, filt: Filter, opt: Optionen, gruppe_ids: list[int]) -> dict:
    anlagen = [bestand.anlagen[i] for i in gruppe_ids]
    je_ausrichtung = {a: sum(1 for x in anlagen if x.ausrichtung == a) for a in AUSRICHTUNGEN}
    haeufigste = max(AUSRICHTUNGEN, key=lambda a: (je_ausrichtung[a], -AUSRICHTUNGEN.index(a)))
    zellen = [{"monat": monat_str(m), **antwort.verteilung(ertrag_je_kwp_im_monat(bestand, gruppe_ids, m),
                                                           stellen=STELLEN_ERTRAG_JE_KWP_MONAT)}
              for m in monate_bis(filt.zeitraum.jahr, opt.ende)]
    bester, schwaechster = _bester_und_schwaechster(zellen)
    return {
        "jahresertrag": lage_mit_hochrechnung(list(jahresertrag_je_anlage(bestand, gruppe_ids).values())),
        "kwp": antwort.verteilung([a.kwp for a in anlagen if a.kwp and a.kwp > 0], stellen=1),
        "neigung_grad": antwort.verteilung([a.neigung_grad for a in anlagen if a.neigung_grad is not None], stellen=0),
        "haeufigste_ausrichtung": antwort.anzahl(je_ausrichtung[haeufigste], ausrichtung=haeufigste),
        "bester_monat": bester,
        "schwaechster_monat": schwaechster,
    }


def _klassen_saeulen(reihe: gruppen.Klassenreihe, werte: list[float]) -> list[dict]:
    """Säulen der festen Reihe (``gruppen.feste_reihe``): je Rohklasse die Anlagenzahl, eine Klasse ohne Anlage ist ein
    leerer Platz."""
    return [{"klasse": k.schluessel, "name": k.name, **antwort.anzahl(len(ids), k.status)}
            for k, ids in gruppen.feste_reihe(reihe, dict(enumerate(werte)))]


def _nach_ausrichtung(bestand: Bestand, gruppe_ids: list[int]) -> list[dict]:
    ertrag = jahresertrag_je_anlage(bestand, gruppe_ids)
    return [{"ausrichtung": a,
             **antwort.verteilung([w for aid, (w, _) in ertrag.items() if bestand.anlagen[aid].ausrichtung == a],
                                  stellen=0)}
            for a in AUSRICHTUNGEN]


def _ertrag_gegen_soll(bestand: Bestand, filt: Filter, opt: Optionen, gruppe_ids: list[int]) -> dict:
    """Quote je Anlage und Monat (``kennzahlen.quote_gegen_soll``), je Monat und je Jahr die Lage der Gruppe."""
    monate = []
    if opt.monate:
        m = opt.monate[0]
        while m <= opt.juengster:
            monate.append(m)
            m = naechster(m)
    zellen = []
    for m in monate:
        quoten = [q for aid in gruppe_ids if (q := quote_je_anlage(bestand, aid, [m])) is not None]
        zellen.append({"monat": monat_str(m), **antwort.verteilung(quoten, stellen=STELLEN_ERTRAG_GEGEN_SOLL)})
    jahre = []
    if opt.monate and opt.ende is not None:
        for jahr in range(opt.monate[0][0], opt.ende[0] + 1):
            im_jahr = monate_bis(jahr, opt.ende)
            quoten = [q for aid in gruppe_ids if (q := quote_je_anlage(bestand, aid, im_jahr)) is not None]
            jahre.append({"jahr": jahr, "bis": monat_str(im_jahr[-1]), **antwort.verteilung(quoten, stellen=STELLEN_ERTRAG_GEGEN_SOLL)})
    im_zeitraum = {monat_str(m) for m in monate_bis(filt.zeitraum.jahr, opt.ende)}
    bester, schwaechster = _bester_und_schwaechster([z for z in zellen if z["monat"] in im_zeitraum])
    return {"monate": zellen, "jahre": jahre, "jahr": filt.zeitraum.jahr,
            "bester_monat": bester, "schwaechster_monat": schwaechster}


def _anlagengroesse(bestand: Bestand, filt: Filter) -> dict:
    """Anlagen je Größenklasse für die Auswahl ohne ``g``; mit ``g`` nennt ``markiert`` die Säulen der gewählten Klasse."""
    kwp = [a.kwp for a in bestand.anlagen.values()
           if (filt.regionen is None or a.region in filt.regionen) and a.kwp and a.kwp > 0]
    markiert = [] if filt.groesse is None else gruppen.rohschluessel(gruppen.GROESSE, filt.groesse)
    return {"klassen": _klassen_saeulen(gruppen.GROESSE, kwp), "markiert": markiert}


def _nach_inbetriebnahme(bestand: Bestand, gruppe_ids: list[int]) -> list[dict]:
    """Jahresertrag nach Jahr der Inbetriebnahme: je Jahr des Bestands eine Zeile, nur Jahre mit einer Anlage der Gruppe
    mit Jahresertrag (Zeilen-Liste der festen Reihe, ``gruppen.feste_reihe``)."""
    jahre = [a.installation_jahr for a in bestand.anlagen.values() if a.installation_jahr is not None]
    if not jahre:
        return []
    reihe = gruppen.jahresreihe(min(jahre), max(jahre))
    ertrag = {aid: w for aid, w in jahresertrag_je_anlage(bestand, gruppe_ids).items()
              if bestand.anlagen[aid].installation_jahr is not None}
    zeilen = gruppen.feste_reihe(reihe, {aid: bestand.anlagen[aid].installation_jahr for aid in ertrag},
                                 nur_mit_anlage=True)
    return [{"klasse": k.schluessel, "name": k.name, **lage_mit_hochrechnung([ertrag[aid] for aid in ids], k.status)}
            for k, ids in zeilen]


async def get_photovoltaik(
    z: str | None = Query(None, description="Zeitraum: JJJJ-MM · 12m · JJJJ · gesamt (ohne: jüngster Monat)"),
    r: str | None = Query(None, description="Region (gezeigte Region oder «uebrige»)"),
    g: str | None = Query(None, description="Größenklasse der zusammengelegten Reihe"),
    db: AsyncSession = Depends(get_db),
):
    """Seite «Photovoltaik»: alle Flächen in einer Antwort."""
    bestand = await lade_bestand(db)
    reihen = await wetterdienst.lade_reihen(db)
    filt, opt = pruefen(bestand, z, r, g)
    gruppe_ids = [a.id for a in bestand.anlagen.values() if filt.enthaelt(a)]
    return {
        "kopf": kopf(bestand, opt),
        "filter": filter_ausgabe(bestand, filt, opt, gruppe_ids),
        "quelle": reihen.quelle(),
        "kennzahlen": _kennzahlen(bestand, filt, opt, gruppe_ids),
        "verteilung_jahresertrag": {"klassen": _klassen_saeulen(
            gruppen.JAHRESERTRAG, [w for w, _ in jahresertrag_je_anlage(bestand, gruppe_ids).values()])},
        "nach_ausrichtung": _nach_ausrichtung(bestand, gruppe_ids),
        "ertrag_gegen_soll": _ertrag_gegen_soll(bestand, filt, opt, gruppe_ids),
        "anlagengroesse": _anlagengroesse(bestand, filt),
        "nach_inbetriebnahme": _nach_inbetriebnahme(bestand, gruppe_ids),
        "sonnenschein": sonnenschein_pv(reihen, opt, filt),
    }
