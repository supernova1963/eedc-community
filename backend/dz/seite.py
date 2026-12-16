"""Was jede Route der neuen Seite gleich trägt: Kopf, Filter-Ausgabe und die Werte je Anlage, die mehrere Seiten
lesen (Ertrag je kWp im Monat und über einen Zeitraum). Die Formeln selbst stehen in ``kennzahlen.py``, die Regeln
der Gruppen in ``gruppen.py``; hier wird nur gesammelt.

Seit Schritt A5 stehen hier auch die Lagen, die «Lage» bzw. «Photovoltaik» und der Rechner «Anlage wie meine» gleich
zeigen (aus den Routen-Dateien gehoben, nicht abgeschrieben): die Monatszahl (:func:`monatszahl`), der Ertrag je kWp
je Monat eines Jahres (:func:`ertrag_je_kwp_je_monat`) und der Jahresertrag mit der Zahl der hochgerechneten Anlagen
(:func:`jahresertrag_je_anlage`, :func:`lage_mit_hochrechnung`).

Seit Schritt A6 auch «Ertrag gegen Soll» je Anlage (:func:`quote_je_anlage`) und die Monate eines Jahres bis zum Ende
(:func:`monate_bis`) — «Photovoltaik» und «Prognose und Wetter im Rückblick» rufen dieselben (aus
``api/dz_photovoltaik.py`` gehoben, nicht abgeschrieben).
"""

from __future__ import annotations

import typing
from typing import Iterable

from dz import antwort, gruppen
from dz.bestand import Bestand, Monat
from dz.filter import ART_MONAT, Filter, Optionen, Zeitraum, waehlbare_werte
from dz.kennzahlen import je_kwp, mittel_je_monat, quote_gegen_soll
from schemas import AnlageSubmitInput

#: Werteliste der Ausrichtung in der Reihenfolge aus ``schemas.py`` (Gleichstand der häufigsten: die erste).
AUSRICHTUNGEN: tuple[str, ...] = typing.get_args(AnlageSubmitInput.model_fields["ausrichtung"].annotation)

#: Unter so vielen Monaten Fenster ist der Jahresertrag einer Anlage hochgerechnet (``SpezJahresertrag.basis_monate``).
VOLLES_JAHR = 12

#: Stellen, die die Seite zeigt (Schritt A7: der Server rundet einmal auf sie, ``antwort._runden``): Ertrag je kWp in einem
#: Monat eine Stelle, über mehrere Monate (Mittel je Monat, Regel 20) keine; «Ertrag gegen Soll» in ganzen Prozent.
STELLEN_ERTRAG_JE_KWP_MONAT = 1
STELLEN_ERTRAG_JE_KWP_ZEITRAUM = 0
STELLEN_ERTRAG_GEGEN_SOLL = 0


def monat_str(m: Monat) -> str:
    return f"{m[0]:04d}-{m[1]:02d}"


def naechster(m: Monat) -> Monat:
    return (m[0] + 1, 1) if m[1] == 12 else (m[0], m[1] + 1)


def kopf(bestand: Bestand, opt: Optionen) -> dict:
    """Kopf jeder Antwort. Anlagenzahlen über die Antwortform (§2 Regel 19) — außer ``juengster_monat_anlagen``:
    der jüngste Monat der Seite ist der jüngste mit Mindestgruppe, seine Zahl ist nie unter der Mindestgruppe.

    ``regionen`` zählt die Regionen des Bestands ohne «ohne Zuordnung» (``gruppen.OHNE_ZUORDNUNG``).
    """
    juengster = opt.juengster
    return {
        "stand": bestand.geladen_am.isoformat(timespec="seconds"),
        "mindestgruppe": gruppen.MINDESTGRUPPE,
        "quartile_ab": gruppen.QUARTILE_AB,
        "anlagen": antwort.anzahl(len(bestand.anlagen)),
        "monatswerte": len(bestand.monate),
        "regionen": len({a.region for a in bestand.anlagen.values()} - {gruppen.OHNE_ZUORDNUNG}),
        "juengster_monat": monat_str(juengster) if juengster else None,
        "juengster_monat_anlagen": bestand.anzahl_je_monat[juengster] if juengster else None,
        "vormonat_anlagen": antwort.anzahl(bestand.anzahl_je_monat.get(gruppen.vormonat(juengster), 0))
        if juengster else None,
        "vorlaeufig": gruppen.ist_vorlaeufig(bestand.anzahl_je_monat),
    }


def zeit_optionen(opt: Optionen) -> dict:
    """Wählbare Monate und Jahre (§2 Regel 19; Ende von «12 Monate» und laufendem Jahr: ``filter._zeitraum``)."""
    return {"monate": [monat_str(m) for m in opt.monate], "jahre": [str(j) for j in opt.jahre]}


def filter_ausgabe(bestand: Bestand, filt: Filter, opt: Optionen, gruppe_ids: list[int]) -> dict:
    """Gewählte Filter ``z``, ``r``, ``g``, Anlagenzahl der Gruppe (Antwortform) und die wählbaren Werte — Regionen und
    Größen eingeschränkt auf die Kombinationen mit Mindestgruppe (``filter.waehlbare_werte``, Schritt A5b). Eine
    Kombination ohne Anlage trägt ``anlagen`` als ``unter_mindestgruppe``."""
    regionen, groessen = waehlbare_werte(bestand, filt, opt)
    return {
        "z": filt.zeitraum.wert, "r": filt.region, "g": filt.groesse.schluessel if filt.groesse else None,
        "anlagen": antwort.anzahl(len(gruppe_ids)),
        "zeitraum": filt.zeitraum.ausgabe(),
        "optionen": {
            "regionen": regionen,
            "groessen": [{"g": k.schluessel, "name": k.name, "status": k.status} for k in groessen],
            **zeit_optionen(opt),
        },
    }


def ertrag_je_kwp_im_zeitraum(bestand: Bestand, ids: Iterable[int], monate: tuple[Monat, ...]) -> dict[int, float]:
    """Ertrag je kWp im Zeitraum als Mittel je Monat (Bau-Konzept §2 Regel 20): jede Anlage mit kWp über null und Ertrag in
    mindestens einem Monat des Zeitraums, über ihre Monate mit Ertrag (``kennzahlen.mittel_je_monat``); nichts
    hochgerechnet. Bei einem Monat der Ertrag je kWp dieses Monats."""
    aus = {}
    for aid in ids:
        anlage = bestand.anlagen[aid]
        if not monate or not anlage.kwp or anlage.kwp <= 0:
            continue
        zeilen = bestand.je_anlage.get(aid, {})
        ertraege = [zeilen[m].ertrag_kwh for m in monate if m in zeilen and zeilen[m].ertrag_kwh is not None]
        if ertraege:
            aus[aid] = je_kwp(mittel_je_monat(ertraege), anlage.kwp)
    return aus


def ertrag_je_kwp_im_monat(bestand: Bestand, ids: Iterable[int], monat: Monat) -> list[float]:
    """Ertrag je kWp der Anlagen ``ids`` in einem Monat (Anlagen mit Ertrag und kWp über null)."""
    menge = set(ids)
    return [
        je_kwp(z.ertrag_kwh, bestand.anlagen[z.anlage_id].kwp)
        for z in bestand.je_monat.get(monat, [])
        if z.anlage_id in menge and z.ertrag_kwh is not None and bestand.anlagen[z.anlage_id].kwp > 0
    ]


# ── Gehoben in Schritt A5 (vorher in ``api/dz.py`` und ``api/dz_photovoltaik.py``) ────────────────────────────


def _feld_im_monat(bestand: Bestand, ids: Iterable[int], monat: Monat, feld: str) -> list[float]:
    """Werte eines Monatsfelds (``is not None``, auch 0 zählt) der Anlagen ``ids`` in einem Monat."""
    werte = []
    for aid in ids:
        zeile = bestand.je_anlage.get(aid, {}).get(monat)
        if zeile is not None and getattr(zeile, feld) is not None:
            werte.append(getattr(zeile, feld))
    return werte


def monatszahl(bestand: Bestand, zr: Zeitraum, gruppe_ids: list[int]) -> dict:
    """Ertrag je kWp, Autarkie und Eigenverbrauch — «Lage» und Rechner (Bau-Konzept §2 Regel 13, 20, 21).

    Jede Größe hat dieselbe Form: ``zeitraum`` und ``vorjahr`` (Median, Durchschnitt, Quartile ab ``QUARTILE_AB``,
    Anlagenzahl); ``vorjahr`` ist bei ``gesamt`` ``None``. Ertrag je kWp über mehrere Monate als Mittel je Monat (Regel
    20). Autarkie und Eigenverbrauch: bei einem Monat die gesendeten Prozentwerte (Regel 13), über mehrere Monate (auch
    ``gesamt``) die Werte je Anlage aus den gesendeten kWh als Quote über die Monate, die sie tragen (Regel 21 und 20,
    ``komponenten.AUTARKIE`` und ``komponenten.EIGENVERBRAUCH``); der gesendete Prozentwert spielt dafür keine Rolle.
    Ohne Monate stehen alle drei als ``null``.
    """
    aus: dict = {"ertrag_je_kwp": None, "autarkie_prozent": None, "eigenverbrauch_prozent": None}
    if not zr.monate:
        return aus
    stellen = STELLEN_ERTRAG_JE_KWP_MONAT if zr.art == ART_MONAT else STELLEN_ERTRAG_JE_KWP_ZEITRAUM
    aus["ertrag_je_kwp"] = {
        schluessel: None if monate is None else antwort.verteilung(
            list(ertrag_je_kwp_im_zeitraum(bestand, gruppe_ids, monate).values()), stellen=stellen)
        for schluessel, monate in (("zeitraum", zr.monate), ("vorjahr", zr.vorjahr))
    }
    if zr.art == ART_MONAT:
        for feld in ("autarkie_prozent", "eigenverbrauch_prozent"):
            aus[feld] = {
                schluessel: antwort.verteilung(_feld_im_monat(bestand, gruppe_ids, monat, feld), stellen=1)
                for schluessel, monat in (("zeitraum", zr.monate[0]), ("vorjahr", zr.vorjahr[0]))
            }
    else:
        # Lokal importiert: ``komponenten`` liest ``monat_str`` aus diesem Modul.
        from dz import komponenten

        aus["autarkie_prozent"] = komponenten.lage_im_zeitraum(bestand, komponenten.AUTARKIE, gruppe_ids, zr)
        aus["eigenverbrauch_prozent"] = komponenten.lage_im_zeitraum(bestand, komponenten.EIGENVERBRAUCH, gruppe_ids, zr)
    return aus


def ertrag_je_kwp_je_monat(bestand: Bestand, ids: list[int], jahr: int, bis: Monat) -> list[dict]:
    """Je Monat des Jahres bis ``bis`` die Lage des Ertrags je kWp der Anlagen ``ids`` (Jahresgang auf «Lage»)."""
    aus = []
    for m in range(1, 13):
        if (jahr, m) > bis:
            break
        aus.append({"monat": monat_str((jahr, m)),
                    **antwort.verteilung(ertrag_je_kwp_im_monat(bestand, ids, (jahr, m)), stellen=STELLEN_ERTRAG_JE_KWP_MONAT)})
    return aus


def jahresertrag_je_anlage(bestand: Bestand, ids: Iterable[int]) -> dict[int, tuple[float, bool]]:
    """Jahresertrag je Anlage mit Wert (``core/spez_ertrag``): (kWh/kWp, hochgerechnet)."""
    aus = {}
    for aid in ids:
        je = bestand.jahresertrag.get(aid)
        if je is not None and je.wert is not None:
            aus[aid] = (je.wert, je.basis_monate < VOLLES_JAHR)
    return aus


def lage_mit_hochrechnung(werte: list[tuple[float, bool]], status: str = gruppen.STATUS_OK) -> dict:
    """Lage des Jahresertrags und die Zahl der hochgerechneten Anlagen darunter."""
    return {"lage": antwort.verteilung([w for w, _ in werte], status, stellen=0),
            "davon_hochgerechnet": antwort.anzahl(sum(1 for _, h in werte if h))}


# ── Gehoben in Schritt A6 (vorher in ``api/dz_photovoltaik.py``) ──────────────────────────────────────────────


def monate_bis(jahr: int | None, ende: Monat | None) -> list[Monat]:
    """Die Monate des Jahres bis zum Ende (``ende``: «12 Monate» und das laufende Jahr enden am jüngsten Monat, der
    nicht «vorläufig» ist)."""
    if jahr is None or ende is None:
        return []
    return [(jahr, m) for m in range(1, 13) if (jahr, m) <= ende]


def _traegt_quote(z) -> bool:
    """Ein Monat trägt «Ertrag gegen Soll»: Ertrag vorhanden (auch 0) und Soll über null."""
    return z is not None and z.ertrag_kwh is not None and z.soll_ertrag_kwh is not None and z.soll_ertrag_kwh > 0


def quote_je_anlage(bestand: Bestand, aid: int, monate: list[Monat]) -> float | None:
    """«Ertrag gegen Soll» über die Monate (Bau-Konzept §2 Regel 20): Σ Ertrag ÷ Σ Soll über die Monate der Anlage, die
    die Quote tragen (``_traegt_quote``), mindestens einen; ``None`` ohne einen solchen Monat."""
    zeilen = bestand.je_anlage.get(aid, {})
    teile = [z for m in monate if _traegt_quote(z := zeilen.get(m))]
    if not teile:
        return None
    return quote_gegen_soll(sum(z.ertrag_kwh for z in teile), sum(z.soll_ertrag_kwh for z in teile))


def ertrag_und_soll_im_monat(bestand: Bestand, aid: int, monat: Monat) -> bool:
    """Die Anlage zählt im Monat für «Prognose & Wetter», Teil «Jahr» (``api/dz_wetter.py::_jahr``): ihre Zeile trägt Ertrag
    und Soll — dasselbe Prädikat wie «Ertrag gegen Soll» (``_traegt_quote``), je Monat (Gernot 16.12.2026)."""
    return _traegt_quote(bestand.je_anlage.get(aid, {}).get(monat))
