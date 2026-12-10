"""Route «Photovoltaik» der neuen Seite (Bau-Konzept §3; Schritt A3) — am Router ``api/dz.py``.

Filter ``z``, ``r``, ``g`` wie «Lage»; die Gruppe ist die Auswahl aus ``r`` und ``g``. Jeder Wert läuft über die
Antwortform (``dz/antwort.py``): eine Zahl ab drei Anlagen, Quartile ab fünf (einfache Regel, Bau-Konzept §2).
**Jahresertrag** ist überall der Wert aus ``core/spez_ertrag`` (``bestand.jahresertrag``), nichts neu hochgerechnet.
Kein Höchst- und kein Kleinstwert, keine größte oder kleinste Anlage (§2 Regel 6).

Von ``z`` hängen nur der beste und der schwächste Monat ab (im Jahr des Zeitraums, bis zum Ende nach §2 Regel 11);
alle übrigen Flächen hängen an der Gruppe.
"""

from __future__ import annotations

import typing

from fastapi import Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from dz import antwort, gruppen
from dz.bestand import Bestand, Monat, lade_bestand
from dz.filter import Filter, Optionen, pruefen
from dz.kennzahlen import quote_gegen_soll
from dz.seite import ertrag_je_kwp_im_monat, filter_ausgabe, kopf, monat_str, naechster
from schemas import AnlageSubmitInput

#: Werteliste der Ausrichtung in der Reihenfolge aus ``schemas.py`` (Gleichstand der häufigsten: die erste).
AUSRICHTUNGEN: tuple[str, ...] = typing.get_args(AnlageSubmitInput.model_fields["ausrichtung"].annotation)

#: Unter so vielen Monaten Fenster ist der Jahresertrag einer Anlage hochgerechnet (``SpezJahresertrag.basis_monate``).
VOLLES_JAHR = 12


def _jahresertrag(bestand: Bestand, ids: list[int]) -> dict[int, tuple[float, bool]]:
    """Jahresertrag je Anlage mit Wert: (kWh/kWp, hochgerechnet)."""
    aus = {}
    for aid in ids:
        je = bestand.jahresertrag.get(aid)
        if je is not None and je.wert is not None:
            aus[aid] = (je.wert, je.basis_monate < VOLLES_JAHR)
    return aus


def _lage_mit_hochrechnung(werte: list[tuple[float, bool]], status: str = gruppen.STATUS_OK) -> dict:
    """Lage des Jahresertrags und die Zahl der hochgerechneten Anlagen darunter."""
    return {"lage": antwort.verteilung([w for w, _ in werte], status, stellen=0),
            "davon_hochgerechnet": antwort.anzahl(sum(1 for _, h in werte if h))}


def _bester_und_schwaechster(zellen: list[dict]) -> tuple[dict | None, dict | None]:
    """Der Monat mit dem höchsten und dem niedrigsten Median unter den gezeigten Zellen; Gleichstand: der frühere."""
    gezeigt = [z for z in zellen if "wert" in z]
    if not gezeigt:
        return None, None
    bester = min(gezeigt, key=lambda z: (-z["wert"], z["monat"]))
    schwaechster = min(gezeigt, key=lambda z: (z["wert"], z["monat"]))
    return bester, schwaechster


def _monate_bis(jahr: int | None, ende: Monat | None) -> list[Monat]:
    """Die Monate des Jahres bis zum Ende (§2 Regel 11)."""
    if jahr is None or ende is None:
        return []
    return [(jahr, m) for m in range(1, 13) if (jahr, m) <= ende]


def _kennzahlen(bestand: Bestand, filt: Filter, opt: Optionen, gruppe_ids: list[int]) -> dict:
    anlagen = [bestand.anlagen[i] for i in gruppe_ids]
    je_ausrichtung = {a: sum(1 for x in anlagen if x.ausrichtung == a) for a in AUSRICHTUNGEN}
    haeufigste = max(AUSRICHTUNGEN, key=lambda a: (je_ausrichtung[a], -AUSRICHTUNGEN.index(a)))
    zellen = [{"monat": monat_str(m), **antwort.verteilung(ertrag_je_kwp_im_monat(bestand, gruppe_ids, m))}
              for m in _monate_bis(filt.zeitraum.jahr, opt.ende)]
    bester, schwaechster = _bester_und_schwaechster(zellen)
    return {
        "jahresertrag": _lage_mit_hochrechnung(list(_jahresertrag(bestand, gruppe_ids).values())),
        "kwp": antwort.verteilung([a.kwp for a in anlagen if a.kwp and a.kwp > 0], stellen=1),
        "neigung_grad": antwort.verteilung([a.neigung_grad for a in anlagen if a.neigung_grad is not None], stellen=0),
        "haeufigste_ausrichtung": antwort.anzahl(je_ausrichtung[haeufigste], ausrichtung=haeufigste),
        "bester_monat": bester,
        "schwaechster_monat": schwaechster,
    }


def _klassen_saeulen(reihe: gruppen.Klassenreihe, werte: list[float]) -> list[dict]:
    """Säulen einer Klassenreihe, zusammengelegt an der gezeigten Menge (§5 Regel 5): je Klasse die Anlagenzahl."""
    klassen = gruppen.zusammengelegte_reihe(reihe, werte)
    n = {k.schluessel: 0 for k in klassen}
    for w in werte:
        n[gruppen.klasse_fuer(klassen, reihe, w).schluessel] += 1
    return [{"klasse": k.schluessel, "name": k.name, **antwort.anzahl(n[k.schluessel], k.status)} for k in klassen]


def _nach_ausrichtung(bestand: Bestand, gruppe_ids: list[int]) -> list[dict]:
    ertrag = _jahresertrag(bestand, gruppe_ids)
    return [{"ausrichtung": a,
             **antwort.verteilung([w for aid, (w, _) in ertrag.items() if bestand.anlagen[aid].ausrichtung == a],
                                  stellen=0)}
            for a in AUSRICHTUNGEN]


def _quote_je_anlage(bestand: Bestand, aid: int, monate: list[Monat]) -> float | None:
    """Quote über die Monate: Σ Ertrag ÷ Σ Soll — nur mit Ertrag und Soll über null in jedem Monat (§2 Regel 11)."""
    zeilen = bestand.je_anlage.get(aid, {})
    teile = [zeilen.get(m) for m in monate]
    if not monate or any(z is None or z.ertrag_kwh is None or not z.soll_ertrag_kwh or z.soll_ertrag_kwh <= 0
                         for z in teile):
        return None
    return quote_gegen_soll(sum(z.ertrag_kwh for z in teile), sum(z.soll_ertrag_kwh for z in teile))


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
        quoten = [q for aid in gruppe_ids if (q := _quote_je_anlage(bestand, aid, [m])) is not None]
        zellen.append({"monat": monat_str(m), **antwort.verteilung(quoten, stellen=1)})
    jahre = []
    if opt.monate and opt.ende is not None:
        for jahr in range(opt.monate[0][0], opt.ende[0] + 1):
            im_jahr = _monate_bis(jahr, opt.ende)
            quoten = [q for aid in gruppe_ids if (q := _quote_je_anlage(bestand, aid, im_jahr)) is not None]
            jahre.append({"jahr": jahr, "bis": monat_str(im_jahr[-1]), **antwort.verteilung(quoten, stellen=1)})
    im_zeitraum = {monat_str(m) for m in _monate_bis(filt.zeitraum.jahr, opt.ende)}
    bester, schwaechster = _bester_und_schwaechster([z for z in zellen if z["monat"] in im_zeitraum])
    return {"monate": zellen, "jahre": jahre, "jahr": filt.zeitraum.jahr,
            "bester_monat": bester, "schwaechster_monat": schwaechster}


def _anlagengroesse(bestand: Bestand, filt: Filter) -> dict:
    """Anlagen je Größenklasse für die Auswahl ohne ``g``; mit ``g`` nennt ``markiert`` die Säulen der gewählten Klasse."""
    kwp = [a.kwp for a in bestand.anlagen.values()
           if (filt.regionen is None or a.region in filt.regionen) and a.kwp and a.kwp > 0]
    saeulen = _klassen_saeulen(gruppen.GROESSE, kwp)
    markiert = []
    if filt.groesse is not None:
        klassen = {k.schluessel: k for k in gruppen.zusammengelegte_reihe(gruppen.GROESSE, kwp)}
        markiert = [s["klasse"] for s in saeulen
                    if klassen[s["klasse"]].von <= filt.groesse.bis and filt.groesse.von <= klassen[s["klasse"]].bis]
    return {"klassen": saeulen, "markiert": markiert}


def _nach_inbetriebnahme(bestand: Bestand, gruppe_ids: list[int]) -> list[dict]:
    """Jahresertrag nach Jahr der Inbetriebnahme: Jahre vom frühesten bis zum spätesten des Bestands, zusammengelegt an
    den Anlagen der Gruppe mit Jahresertrag (§5)."""
    jahre = [a.installation_jahr for a in bestand.anlagen.values() if a.installation_jahr is not None]
    if not jahre:
        return []
    reihe = gruppen.jahresreihe(min(jahre), max(jahre))
    ertrag = {aid: w for aid, w in _jahresertrag(bestand, gruppe_ids).items()
              if bestand.anlagen[aid].installation_jahr is not None}
    klassen = gruppen.zusammengelegte_reihe(reihe, (bestand.anlagen[aid].installation_jahr for aid in ertrag))
    je_klasse: dict[str, list[tuple[float, bool]]] = {k.schluessel: [] for k in klassen}
    for aid, w in ertrag.items():
        je_klasse[gruppen.klasse_fuer(klassen, reihe, bestand.anlagen[aid].installation_jahr).schluessel].append(w)
    return [{"klasse": k.schluessel, "name": k.name, **_lage_mit_hochrechnung(je_klasse[k.schluessel], k.status)}
            for k in klassen]


async def get_photovoltaik(
    z: str | None = Query(None, description="Zeitraum: JJJJ-MM · 12m · JJJJ · gesamt (ohne: jüngster Monat)"),
    r: str | None = Query(None, description="Region (gezeigte Region oder «uebrige»)"),
    g: str | None = Query(None, description="Größenklasse der zusammengelegten Reihe"),
    db: AsyncSession = Depends(get_db),
):
    """Seite «Photovoltaik»: alle Flächen in einer Antwort."""
    bestand = await lade_bestand(db)
    filt, opt = pruefen(bestand, z, r, g)
    gruppe_ids = [a.id for a in bestand.anlagen.values() if filt.enthaelt(a)]
    return {
        "kopf": kopf(bestand, opt),
        "filter": filter_ausgabe(filt, opt, gruppe_ids),
        "kennzahlen": _kennzahlen(bestand, filt, opt, gruppe_ids),
        "verteilung_jahresertrag": {"klassen": _klassen_saeulen(
            gruppen.JAHRESERTRAG, [w for w, _ in _jahresertrag(bestand, gruppe_ids).values()])},
        "nach_ausrichtung": _nach_ausrichtung(bestand, gruppe_ids),
        "ertrag_gegen_soll": _ertrag_gegen_soll(bestand, filt, opt, gruppe_ids),
        "anlagengroesse": _anlagengroesse(bestand, filt),
        "nach_inbetriebnahme": _nach_inbetriebnahme(bestand, gruppe_ids),
    }
