"""Werte je Anlage der Seiten «Speicher», «Wärmepumpe» und «E-Mobilität» (Schritt A4) — die Routen
(``api/dz_speicher.py``, ``api/dz_waermepumpe.py``, ``api/dz_emobilitaet.py``) und die Kurzkarten auf «Lage»
(:func:`kurzkarten`) rufen dieselben Funktionen; es gibt keine zweite Rechnung.

**Wann ein Monat eine Kennzahl trägt** steht je Kennzahl einmal (``traegt`` an :class:`Kennzahl`). **Wert je Anlage im
Zeitraum** (Bau-Konzept §2 Regel 20, Gernot 16.12.2026 «Empfehlung: B»): jede Anlage zählt mit den
Monaten des Zeitraums, die die Kennzahl tragen, mindestens einem — auch bei ``gesamt``. Die Art des Werts steht an der
Kennzahl (``art``): eine **Quote** ist Summe des Zählers ÷ Summe des Nenners dieser Monate (kein Mittel der
Monatsquoten), eine **Menge** das Mittel je Monat über diese Monate (``kennzahlen.mittel_je_monat``; Vollzyklen:
Entladung ÷ Kapazität je Monat, gemittelt). Nichts wird hochgerechnet. Bei einem Monat ist das der Wert der Monatszeile.
Das Band des Speicher-Wirkungsgrads (``api/components.py``) gilt dem Wert je Anlage im Zeitraum: ein Wert außerhalb
zählt nicht (ausgelassen, nicht begrenzt).

Die Formeln stehen in ``kennzahlen.py``, die Arbeitszahl nur in ``core/wp_jaz.py``, die Regeln W und V nur in
``core/mengen_plausibel.py`` (angewandt beim Laden, ``bestand.py``). Jede Lage läuft über ``antwort.verteilung``,
jede Anlagenzahl über ``antwort.anzahl`` oder ``antwort.wert``; hier prüft nichts die Mindestgruppe selbst.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Sequence

from api.components import WIRKUNGSGRAD_MAX_PROZENT, WIRKUNGSGRAD_MIN_PROZENT
from core.wp_jaz import anlage_zaehlt_zeile, jaz_aus_zeilen
from dz import antwort, gruppen
from dz.bestand import AnlageZeile, Bestand, Monat, MonatsZeile
from dz.filter import Optionen, Zeitraum
from dz.kennzahlen import (
    autarkie, eigenverbrauchsquote, energie_je_ladevorgang, mittel_je_monat, prozent_von, verbrauch_je_100km, vollzyklen,
)
from dz.seite import monat_str


#: Art des Werts je Anlage über mehrere Monate (Bau-Konzept §2 Regel 20): Quote = Σ Zähler ÷ Σ Nenner der tragenden
#: Monate, Menge = Mittel je Monat über die tragenden Monate.
QUOTE, MENGE = "quote", "menge"


@dataclass(frozen=True)
class Kennzahl:
    """Eine Kennzahl je Anlage: wann ein Monat sie trägt, ihr Wert aus den tragenden Monaten, ihre Art (``QUOTE`` oder
    ``MENGE``), Stellen der Antwort."""

    name: str
    traegt: Callable[[MonatsZeile, AnlageZeile], bool]
    #: Wert aus Monaten, die alle die Kennzahl tragen (``None``: nicht bildbar) — bei einer Quote Σ ÷ Σ, bei einer Menge
    #: die Menge eines Monats (das Mittel bildet :func:`wert_je_anlage`).
    wert: Callable[[Sequence[MonatsZeile], AnlageZeile], float | None]
    art: str
    stellen: int
    #: Band (einschließlich) für den Wert je Anlage im Zeitraum; außerhalb zählt er nicht.
    band: tuple[float, float] | None = None


def _summe(feld: str) -> Callable[[Sequence[MonatsZeile], AnlageZeile], float]:
    return lambda zeilen, _a: sum(getattr(z, feld) for z in zeilen)


def _ueber_null(wert) -> bool:
    return wert is not None and wert > 0


# ── Speicher ─────────────────────────────────────────────────────────────────────────────────────


def _wirkungsgrad_traegt(z: MonatsZeile, _a: AnlageZeile) -> bool:
    """Ladung über null und Entladung vorhanden (auch 0)."""
    return _ueber_null(z.speicher_ladung_kwh) and z.speicher_entladung_kwh is not None


def _zyklen_traegt(z: MonatsZeile, a: AnlageZeile) -> bool:
    """Entladung vorhanden (auch 0), Kapazität der Anlage über null."""
    return z.speicher_entladung_kwh is not None and _ueber_null(a.speicher_kwh)


WIRKUNGSGRAD = Kennzahl(
    "wirkungsgrad", _wirkungsgrad_traegt,
    lambda zs, _a: prozent_von(sum(z.speicher_entladung_kwh for z in zs), sum(z.speicher_ladung_kwh for z in zs)),
    art=QUOTE, stellen=1, band=(WIRKUNGSGRAD_MIN_PROZENT, WIRKUNGSGRAD_MAX_PROZENT))
VOLLZYKLEN = Kennzahl(
    "zyklen", _zyklen_traegt,
    lambda zs, a: vollzyklen(sum(z.speicher_entladung_kwh for z in zs), a.speicher_kwh), art=MENGE, stellen=1)


# ── Wärmepumpe ───────────────────────────────────────────────────────────────────────────────────


def _arbeitszahl_traegt(z: MonatsZeile, a: AnlageZeile) -> bool:
    """Das Zeilen-Prädikat aus ``core/wp_jaz`` gilt (``bestand.py`` setzt ``wp_jaz`` nur dann), die Anlage zählt
    (Wärmepumpe, nicht passiv gekühlt, ``core/wp_jaz.anlage_zaehlt_zeile``) und der Monat ergibt eine Arbeitszahl."""
    return z.wp_jaz is not None and anlage_zaehlt_zeile(a) and jaz_aus_zeilen([z.wp_jaz]) is not None


ARBEITSZAHL = Kennzahl("arbeitszahl", _arbeitszahl_traegt, lambda zs, _a: jaz_aus_zeilen([z.wp_jaz for z in zs]),
                       art=QUOTE, stellen=2)
WP_STROM = Kennzahl("strom_kwh", lambda z, _a: z.wp_strom_kwh is not None, _summe("wp_strom_kwh"), art=MENGE,
                    stellen=0)
WP_WAERME = Kennzahl("waerme_kwh", lambda z, _a: z.wp_waerme_kwh is not None, _summe("wp_waerme_kwh"), art=MENGE,
                     stellen=0)


# ── E-Mobilität ──────────────────────────────────────────────────────────────────────────────────


def _km_traegt(z: MonatsZeile, _a: AnlageZeile) -> bool:
    return _ueber_null(z.eauto_km)


def _ladung_eauto_traegt(z: MonatsZeile, _a: AnlageZeile) -> bool:
    """Ladung über null und zählt (Regel V: sonst steht sie im Bestand als ``None``)."""
    return _ueber_null(z.eauto_ladung_kwh)


def _ladung_wallbox_traegt(z: MonatsZeile, _a: AnlageZeile) -> bool:
    return _ueber_null(z.wallbox_ladung_kwh)


def _ladevorgaenge_traegt(z: MonatsZeile, _a: AnlageZeile) -> bool:
    return _ueber_null(z.wallbox_ladevorgaenge)


def _pv_anteil_eauto_traegt(z: MonatsZeile, a: AnlageZeile) -> bool:
    """Ladung trägt, PV-Teil vorhanden und nicht über der Ladung (N-836; genau 100 % zählt, 0 zählt)."""
    return _ladung_eauto_traegt(z, a) and z.eauto_ladung_pv_kwh is not None \
        and z.eauto_ladung_pv_kwh <= z.eauto_ladung_kwh


def _pv_anteil_wallbox_traegt(z: MonatsZeile, a: AnlageZeile) -> bool:
    return _ladung_wallbox_traegt(z, a) and z.wallbox_ladung_pv_kwh is not None \
        and z.wallbox_ladung_pv_kwh <= z.wallbox_ladung_kwh


KM = Kennzahl("km", _km_traegt, _summe("eauto_km"), art=MENGE, stellen=0)
LADUNG_EAUTO = Kennzahl("ladung_eauto_kwh", _ladung_eauto_traegt, _summe("eauto_ladung_kwh"), art=MENGE, stellen=0)
LADUNG_WALLBOX = Kennzahl("ladung_wallbox_kwh", _ladung_wallbox_traegt, _summe("wallbox_ladung_kwh"), art=MENGE,
                          stellen=0)
PV_ANTEIL_EAUTO = Kennzahl(
    "pv_anteil_eauto", _pv_anteil_eauto_traegt,
    lambda zs, _a: prozent_von(sum(z.eauto_ladung_pv_kwh for z in zs), sum(z.eauto_ladung_kwh for z in zs)),
    art=QUOTE, stellen=1)
PV_ANTEIL_WALLBOX = Kennzahl(
    "pv_anteil_wallbox", _pv_anteil_wallbox_traegt,
    lambda zs, _a: prozent_von(sum(z.wallbox_ladung_pv_kwh for z in zs), sum(z.wallbox_ladung_kwh for z in zs)),
    art=QUOTE, stellen=1)
def _verbrauch_traegt(z: MonatsZeile, _a: AnlageZeile) -> bool:
    """Zähler und Kilometer über null — beide ``None``, wo die Zeile für den Verbrauch nicht zählt (Regel V, Regel 2;
    gebildet nur in ``core/mengen_plausibel.eauto_verbrauch_*_zeile``)."""
    return _ueber_null(z.eauto_verbrauch_kwh) and _ueber_null(z.eauto_verbrauch_km)


VERBRAUCH = Kennzahl(
    "verbrauch_je_100km", _verbrauch_traegt,
    lambda zs, _a: verbrauch_je_100km(sum(z.eauto_verbrauch_kwh for z in zs), sum(z.eauto_verbrauch_km for z in zs)),
    art=QUOTE, stellen=1)
LADEVORGAENGE = Kennzahl("ladevorgaenge", _ladevorgaenge_traegt, _summe("wallbox_ladevorgaenge"), art=MENGE, stellen=0)
ENERGIE_JE_LADEVORGANG = Kennzahl(
    "energie_je_ladevorgang_kwh", lambda z, a: _ladung_wallbox_traegt(z, a) and _ladevorgaenge_traegt(z, a),
    lambda zs, _a: energie_je_ladevorgang(sum(z.wallbox_ladung_kwh for z in zs),
                                          sum(z.wallbox_ladevorgaenge for z in zs)),
    art=QUOTE, stellen=1)


# ── Autarkie und Eigenverbrauch über mehrere Monate (Bau-Konzept §2 Regel 21) ──────────────────────────────────
# Aus den gesendeten kWh, je Anlage als Quote über die tragenden Monate (Regel 20). Der gesendete Prozentwert spielt
# dafür keine Rolle (Entscheid Gernot 16.12.2026: keine Prüfung gegen ihn); der einzelne Monat zeigt ihn weiter
# (``seite.monatszahl``, Regel 13).


def _autarkie_traegt(z: MonatsZeile, _a: AnlageZeile) -> bool:
    """Eigenverbrauch und Netzbezug vorhanden, ihre Summe über null."""
    return z.eigenverbrauch_kwh is not None and z.netzbezug_kwh is not None \
        and z.eigenverbrauch_kwh + z.netzbezug_kwh > 0


def _eigenverbrauch_traegt(z: MonatsZeile, _a: AnlageZeile) -> bool:
    """Eigenverbrauch vorhanden, Ertrag über null."""
    return z.eigenverbrauch_kwh is not None and _ueber_null(z.ertrag_kwh)


AUTARKIE = Kennzahl(
    "autarkie_prozent", _autarkie_traegt,
    lambda zs, _a: autarkie(sum(z.eigenverbrauch_kwh for z in zs), sum(z.netzbezug_kwh for z in zs)),
    art=QUOTE, stellen=1)
EIGENVERBRAUCH = Kennzahl(
    "eigenverbrauch_prozent", _eigenverbrauch_traegt,
    lambda zs, _a: eigenverbrauchsquote(sum(z.eigenverbrauch_kwh for z in zs), sum(z.ertrag_kwh for z in zs)),
    art=QUOTE, stellen=1)


# ── Netzladung des Speichers (Bau-Konzept §2 Regel 22) ──────────────────────────────────────────────────────────
# Der Client sendet das Feld nur über null; ein fehlendes Feld heißt «keine Netzladung oder kein Zähler» — deshalb nur
# die Monate mit Netzladung. Kein Ausschluss, kein Band, kein Deckel (Entscheid Gernot 16.12.2026): eine Netzladung
# über der Ladung zählt mit, die Quote darf über 100 % liegen.


def _netzladung_traegt(z: MonatsZeile, _a: AnlageZeile) -> bool:
    """Netzladung über null."""
    return _ueber_null(z.speicher_ladung_netz_kwh)


def _netzladung_anteil(zs: Sequence[MonatsZeile], _a: AnlageZeile) -> float | None:
    """Σ Netzladung ÷ Σ Ladung der Monate mit Netzladung; fehlt die Ladung dieser Monate oder ist ihre Summe 0,
    ``None`` (durch 0 wird nicht geteilt). Eine fehlende Ladung eines Monats zählt wie in SQL ``sum`` nicht mit."""
    ladung = [z.speicher_ladung_kwh for z in zs if z.speicher_ladung_kwh is not None]
    if not ladung or sum(ladung) <= 0:
        return None
    return prozent_von(sum(z.speicher_ladung_netz_kwh for z in zs), sum(ladung))


NETZLADUNG_ANTEIL = Kennzahl("netzladung_anteil_an_ladung", _netzladung_traegt, _netzladung_anteil, art=QUOTE,
                             stellen=1)


def anlagen_mit_netzladung(bestand: Bestand, ids: Iterable[int], monate: Sequence[Monat]) -> int:
    """Anlagen mit mindestens einem Monat Netzladung über null in ``monate`` (Zeile «Anlagen mit Netzladung»)."""
    return sum(1 for aid in ids
               if any(m in bestand.je_anlage.get(aid, {}) and _netzladung_traegt(bestand.je_anlage[aid][m], None)
                      for m in monate))


# ── Wert je Anlage, Lage, Jahresgang, Summe ──────────────────────────────────────────────────────


def wert_je_anlage(bestand: Bestand, k: Kennzahl, aid: int, monate: Sequence[Monat]) -> float | None:
    """Der Wert einer Anlage über ``monate`` (ohne Band) nach Bau-Konzept §2 Regel 20: aus den Monaten, die die Kennzahl
    tragen (mindestens einem) — eine Quote als Σ ÷ Σ über sie, eine Menge als Mittel je Monat über sie."""
    if not monate:
        return None
    anlage = bestand.anlagen[aid]
    zeilen = bestand.je_anlage.get(aid, {})
    tragend = [zeilen[m] for m in monate if m in zeilen and k.traegt(zeilen[m], anlage)]
    if not tragend:
        return None
    if k.art == MENGE:
        return mittel_je_monat([k.wert([z], anlage) for z in tragend])
    return k.wert(tragend, anlage)


def im_band(k: Kennzahl, wert: float) -> bool:
    return k.band is None or k.band[0] <= wert <= k.band[1]


def werte_roh(bestand: Bestand, k: Kennzahl, ids: Iterable[int], monate: Sequence[Monat]) -> dict[int, float]:
    """Wert je Anlage mit Wert, vor dem Band."""
    aus = {}
    for aid in ids:
        w = wert_je_anlage(bestand, k, aid, monate)
        if w is not None:
            aus[aid] = w
    return aus


def werte(bestand: Bestand, k: Kennzahl, ids: Iterable[int], monate: Sequence[Monat]) -> dict[int, float]:
    """Wert je Anlage, die zählt (im Band)."""
    return {aid: w for aid, w in werte_roh(bestand, k, ids, monate).items() if im_band(k, w)}


def verteilung(bestand: Bestand, k: Kennzahl, ids: Iterable[int], monate: Sequence[Monat]) -> dict:
    return antwort.verteilung(list(werte(bestand, k, ids, monate).values()), stellen=k.stellen)


def lage_im_zeitraum(bestand: Bestand, k: Kennzahl, ids: Sequence[int], zr: Zeitraum) -> dict | None:
    """``zeitraum`` und ``vorjahr`` (Median, Durchschnitt, Quartile ab ``QUARTILE_AB``, Anlagenzahl) für jeden Zeitraum
    (Regel 20, auch ``gesamt``); ``vorjahr`` ist bei ``gesamt`` ``None`` (es gibt keines). ``None`` ohne Monate."""
    if not zr.monate:
        return None
    return {"zeitraum": verteilung(bestand, k, ids, zr.monate),
            "vorjahr": None if zr.vorjahr is None else verteilung(bestand, k, ids, zr.vorjahr)}


def ausserhalb_des_bandes(bestand: Bestand, k: Kennzahl, ids: Sequence[int], zr: Zeitraum) -> dict | None:
    """Anlagen, deren Wert im Zeitraum außerhalb des Bandes liegt (Anlagenzahl über die Antwortform)."""
    if not zr.monate:
        return None
    return antwort.anzahl(sum(1 for w in werte_roh(bestand, k, ids, zr.monate).values() if not im_band(k, w)))


def jahresgang(bestand: Bestand, opt: Optionen, k: Kennzahl, ids: Sequence[int], jahr: int | None) -> dict | None:
    """Je Monat im Jahr und im Vorjahr die Lage der Monatswerte, bis zum jüngsten Monat der Seite (Form wie
    ``jahresgang`` auf «Lage»)."""
    if jahr is None or opt.juengster is None:
        return None

    def reihe(j: int) -> list[dict]:
        return [{"monat": monat_str((j, m)), **verteilung(bestand, k, ids, ((j, m),))}
                for m in range(1, 13) if (j, m) <= opt.juengster]

    return {"jahr": jahr, "monate": reihe(jahr), "vorjahr": jahr - 1, "vorjahr_monate": reihe(jahr - 1)}


def summe_im_zeitraum(bestand: Bestand, feld: str, ids: Iterable[int], monate: Sequence[Monat],
                      stellen: int = 1) -> dict:
    """Summe eines Monatsfelds der Gruppe: Summe der Monatszellen ab der Mindestgruppe, über mehrere Monate die Summe der
    gezeigten Monatszellen mit ``monate_gezaehlt`` und ``erster_monat`` (§2 Regel 14, ``gruppen.reihe_ueber_monate``)."""
    menge = set(ids)
    je_monat = {}
    for m in monate:
        w = {z.anlage_id: getattr(z, feld) for z in bestand.je_monat.get(m, ())
             if z.anlage_id in menge and getattr(z, feld) is not None}
        if w:
            je_monat[m] = w
    s = gruppen.reihe_ueber_monate(je_monat)
    if not s.monate:
        return dict(antwort.UNTER)
    return antwort.wert(s.summe, len(s.anlagen), stellen=stellen, monate_gezaehlt=len(s.monate),
                        erster_monat=monat_str(s.monate[0]))


def anteil(mit: int, von: int) -> dict:
    """Anteil der Anlagen mit einem Merkmal (Form der Ausstattung, §2 Regel 12): verborgen unter der Mindestgruppe mit Merkmal."""
    return antwort.wert(prozent_von(mit, von) if von else 0.0, mit, stellen=1, von=von)


def fahrleistung_je_monat(bestand: Bestand, aid: int) -> float | None:
    """Klassen-Merkmal der Fahrleistung: Durchschnitt der Kilometer über die Monate der Anlage mit Kilometern über
    null (alle Monate des Bestands); ``None`` ohne einen solchen Monat."""
    anlage = bestand.anlagen[aid]
    km = [z.eauto_km for z in bestand.je_anlage.get(aid, {}).values() if KM.traegt(z, anlage)]
    return mittel_je_monat(km) if km else None


def nach_region(bestand: Bestand, ids: Sequence[int], werte_je_anlage: dict[int, float], stellen: int) -> dict:
    """Lage je Region mit Zeile «übrige» an den Anlagen mit Wert (wie ``jahresertrag_nach_region`` auf «Lage»)."""
    je: dict[str, list[float]] = {}
    for aid in ids:
        je.setdefault(bestand.anlagen[aid].region, [])
        if aid in werte_je_anlage:
            je[bestand.anlagen[aid].region].append(werte_je_anlage[aid])
    reihe = gruppen.mit_uebrige([gruppen.Zeile(r, 0.0, len(w)) for r, w in sorted(je.items())])
    zeilen = [{"region": r, **antwort.verteilung(je[r], stellen=stellen)} for r in reihe.gezeigt]
    uebrige = None
    if reihe.uebrige.n:
        rest = [w for r in reihe.im_rest for w in je[r]]
        uebrige = {"region": gruppen.UEBRIGE, "regionen": sum(1 for r in reihe.im_rest if je[r]),
                   **antwort.verteilung(rest, gruppen.STATUS_UEBRIGE, stellen=stellen)}
    return {"regionen": zeilen, "uebrige": uebrige}


# ── Kurzkarten auf «Lage» (Teil 3) ───────────────────────────────────────────────────────────────


def _im_zeitraum(bestand: Bestand, k: Kennzahl, ids: Sequence[int], zr: Zeitraum) -> dict | None:
    lage = lage_im_zeitraum(bestand, k, ids, zr)
    return None if lage is None else lage["zeitraum"]


def kurzkarten(bestand: Bestand, zr: Zeitraum, gruppe_ids: Sequence[int]) -> dict:
    """Die drei Kurzkarten der Seite «Lage» für ihre Auswahl (``r``, ``g``) und ihren Zeitraum — dieselben Funktionen
    wie die Routen «Speicher», «Wärmepumpe» und «E-Mobilität» (Regel 20: Werte je Anlage auch bei ``gesamt``)."""
    anlagen = [bestand.anlagen[i] for i in gruppe_ids]
    speicher = [a.id for a in anlagen if a.hat_speicher]
    wp = [a.id for a in anlagen if a.hat_waermepumpe]
    eauto = [a.id for a in anlagen if a.hat_eauto]
    wallbox = [a.id for a in anlagen if a.hat_wallbox]
    von = len(gruppe_ids)
    return {
        "speicher": {
            "anteil": anteil(len(speicher), von),
            "kapazitaet_kwh": kapazitaet_lage(bestand, speicher),
            "wirkungsgrad": _im_zeitraum(bestand, WIRKUNGSGRAD, speicher, zr),
        },
        "waermepumpe": {
            "anteil": anteil(len(wp), von),
            "arbeitszahl": _im_zeitraum(bestand, ARBEITSZAHL, wp, zr),
            "strom_kwh": _im_zeitraum(bestand, WP_STROM, wp, zr),
        },
        "emobilitaet": {
            "anteil_eauto": anteil(len(eauto), von),
            "anteil_wallbox": anteil(len(wallbox), von),
            "ladung_wallbox_kwh": _im_zeitraum(bestand, LADUNG_WALLBOX, wallbox, zr),
            "pv_anteil_wallbox": _im_zeitraum(bestand, PV_ANTEIL_WALLBOX, wallbox, zr),
            "verbrauch_je_100km": _im_zeitraum(bestand, VERBRAUCH, eauto, zr),
        },
    }


def autarkie_im_monat(bestand: Bestand, ids: Iterable[int], monat: Monat) -> dict:
    """Lage der gesendeten Autarkie (``autarkie_prozent``) der Anlagen ``ids`` in einem Monat — «Autarkie im Jahresgang»
    auf «Speicher» (je Klasse) und im Rechner (Schritt A5 aus ``api/dz_speicher.py`` gehoben)."""
    menge = set(ids)
    return antwort.verteilung([z.autarkie_prozent for z in bestand.je_monat.get(monat, ())
                               if z.anlage_id in menge and z.autarkie_prozent is not None], stellen=1)


def kapazitaet_lage(bestand: Bestand, ids: Iterable[int]) -> dict:
    """Lage der Kapazität (Stammdaten) der Anlagen mit Speicher unter ``ids``."""
    return antwort.verteilung([bestand.anlagen[i].speicher_kwh for i in ids if bestand.anlagen[i].hat_speicher],
                              stellen=1)
