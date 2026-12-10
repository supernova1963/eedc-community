"""Filter der neuen Seite aus der Adresse: Zeitraum ``z``, Region ``r``, Größenklasse ``g`` (Bau-Konzept §3).

* ``z``: ein Monat ``JJJJ-MM`` oder ein Jahr ``JJJJ``, das im Bestand vorkommt · ``12m`` (die zwölf Monate
  bis zum jüngsten Monat der Seite) · ``gesamt``. Ohne Angabe der jüngste Monat der Seite (der jüngste mit
  Mindestgruppe). Ein Jahr reicht höchstens bis zum jüngsten Monat der Seite.
* ``r``: eine gezeigte Region (Reihe der Regionen am ganzen Bestand, über ``gruppen.mit_uebrige``) oder
  ``uebrige``.
* ``g``: eine Klasse der zusammengelegten Größenreihe am ganzen Bestand (§5 Regel 5).

Unbekannter Wert: 422 mit deutschem Satz. **Fest** ist die Gruppe, wenn höchstens eines von ``r`` und ``g``
gesetzt ist (§2 Regel 4); sonst ist die Fläche frei gefiltert.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from fastapi import HTTPException

from dz import gruppen
from dz.bestand import AnlageZeile, Bestand, Monat

_MONAT = re.compile(r"^(\d{4})-(\d{2})$")
_JAHR = re.compile(r"^\d{4}$")

ART_MONAT, ART_12M, ART_JAHR, ART_GESAMT = "monat", "12m", "jahr", "gesamt"


def _monat_str(m: Monat) -> str:
    return f"{m[0]:04d}-{m[1]:02d}"


def _zurueck(m: Monat, k: int) -> Monat:
    index = m[0] * 12 + (m[1] - 1) - k
    return (index // 12, index % 12 + 1)


def _spanne(von: Monat, bis: Monat) -> tuple[Monat, ...]:
    aus = []
    m = von
    while m <= bis:
        aus.append(m)
        m = _zurueck(m, -1)
    return tuple(aus)


@dataclass(frozen=True)
class Zeitraum:
    wert: str
    art: str
    monate: tuple[Monat, ...]
    #: Derselbe Zeitraum ein Jahr früher; ``None`` bei ``gesamt``.
    vorjahr: tuple[Monat, ...] | None
    #: Jahr am Ende des Zeitraums (Jahresgang).
    jahr: int | None

    def ausgabe(self) -> dict:
        return {
            "wert": self.wert, "art": self.art,
            "von": _monat_str(self.monate[0]) if self.monate else None,
            "bis": _monat_str(self.monate[-1]) if self.monate else None,
            "monate": len(self.monate),
        }


@dataclass(frozen=True)
class Filter:
    zeitraum: Zeitraum
    region: str | None
    #: Regionen, die ``r`` meint (eine, oder die Regionen im Rest bei ``uebrige``).
    regionen: frozenset[str] | None
    groesse: gruppen.Klasse | None
    groessen: tuple[gruppen.Klasse, ...]

    @property
    def fest(self) -> bool:
        return self.region is None or self.groesse is None

    def enthaelt(self, a: AnlageZeile) -> bool:
        if self.regionen is not None and a.region not in self.regionen:
            return False
        if self.groesse is not None and not self.groesse.enthaelt(gruppen.GROESSE.index(a.kwp)):
            return False
        return True


@dataclass(frozen=True)
class Optionen:
    """Die wählbaren Werte am ganzen Bestand."""

    regionen: gruppen.ReiheMitUebrige
    groessen: tuple[gruppen.Klasse, ...]
    juengster: Monat | None


def optionen(bestand: Bestand) -> Optionen:
    je_region: dict[str, int] = {}
    for a in bestand.anlagen.values():
        je_region[a.region] = je_region.get(a.region, 0) + 1
    reihe = gruppen.mit_uebrige([gruppen.Zeile(r, n, n) for r, n in sorted(je_region.items())])
    groessen = tuple(gruppen.zusammengelegte_reihe(gruppen.GROESSE, (a.kwp for a in bestand.anlagen.values())))
    return Optionen(regionen=reihe, groessen=groessen,
                    juengster=gruppen.juengster_monat(bestand.anzahl_je_monat))


def _unbekannt(satz: str) -> HTTPException:
    return HTTPException(status_code=422, detail=satz)


def _zeitraum(bestand: Bestand, juengster: Monat | None, z: str | None) -> Zeitraum:
    vorhanden = set(bestand.anzahl_je_monat)
    if z is None:
        if juengster is None:
            return Zeitraum("gesamt", ART_GESAMT, (), None, None)
        z = _monat_str(juengster)
    if z == "gesamt":
        if juengster is None:
            return Zeitraum(z, ART_GESAMT, (), None, None)
        return Zeitraum(z, ART_GESAMT, _spanne(min(vorhanden), juengster), None, juengster[0])
    if z == "12m":
        if juengster is None:
            raise _unbekannt("Für «12 Monate» gibt es noch keinen Monat mit genug Anlagen.")
        monate = _spanne(_zurueck(juengster, 11), juengster)
        return Zeitraum(z, ART_12M, monate, tuple(_zurueck(m, 12) for m in monate), juengster[0])
    treffer = _MONAT.match(z)
    if treffer:
        monat = (int(treffer.group(1)), int(treffer.group(2)))
        if monat not in vorhanden:
            raise _unbekannt(f"Für den Monat {z} liegen keine Daten vor.")
        return Zeitraum(z, ART_MONAT, (monat,), (_zurueck(monat, 12),), monat[0])
    if _JAHR.match(z):
        jahr = int(z)
        if not any(m[0] == jahr for m in vorhanden):
            raise _unbekannt(f"Für das Jahr {z} liegen keine Daten vor.")
        if juengster is not None and juengster[0] == jahr:
            ende = juengster  # das laufende Jahr reicht bis zum jüngsten Monat der Seite
        elif juengster is not None and juengster[0] > jahr:
            ende = (jahr, 12)
        else:  # nach dem jüngsten Monat der Seite: nur Monate unter der Mindestgruppe
            ende = (jahr, max(m[1] for m in vorhanden if m[0] == jahr))
        monate = _spanne((jahr, 1), ende)
        return Zeitraum(z, ART_JAHR, monate, tuple((m[0] - 1, m[1]) for m in monate), jahr)
    raise _unbekannt("Unbekannter Zeitraum — erlaubt sind ein Monat (JJJJ-MM), ein Jahr (JJJJ), «12m» und «gesamt».")


def pruefen(bestand: Bestand, z: str | None, r: str | None, g: str | None) -> tuple[Filter, Optionen]:
    opt = optionen(bestand)
    zeitraum = _zeitraum(bestand, opt.juengster, z)
    regionen = None
    if r is not None:
        if r == gruppen.UEBRIGE and opt.regionen.uebrige.n > 0:
            regionen = frozenset(opt.regionen.im_rest)
        elif r in opt.regionen.gezeigt:
            regionen = frozenset({r})
        else:
            raise _unbekannt(f"Unbekannte Region «{r}» — erlaubt sind die gezeigten Regionen und «uebrige».")
    groesse = None
    if g is not None:
        groesse = next((k for k in opt.groessen if k.schluessel == g), None)
        if groesse is None:
            raise _unbekannt(f"Unbekannte Größenklasse «{g}».")
    return Filter(zeitraum=zeitraum, region=r, regionen=regionen, groesse=groesse, groessen=opt.groessen), opt
