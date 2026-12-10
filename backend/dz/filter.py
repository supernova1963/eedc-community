"""Filter der neuen Seite aus der Adresse: Zeitraum ``z``, Region ``r``, Größenklasse ``g`` (Bau-Konzept §3).

* ``z``: ein Monat ``JJJJ-MM`` mit Mindestgruppe oder ein Jahr ``JJJJ`` mit mindestens einem solchen Monat
  (§2 Regel 19: ein Monat unter der Mindestgruppe ist nicht wählbar und antwortet wie ein unbekannter
  Wert) · ``12m`` (die zwölf Monate bis zum jüngsten Monat der Seite) · ``gesamt`` (ab dem ersten wählbaren
  Monat). Ohne Angabe der jüngste Monat der Seite (der jüngste mit Mindestgruppe). Ein Jahr reicht höchstens bis
  zum jüngsten Monat der Seite.
* ``r``: eine gezeigte Region (Reihe der Regionen am ganzen Bestand, über ``gruppen.mit_uebrige``) oder
  ``uebrige``.
* ``g``: eine Klasse der zusammengelegten Größenreihe am ganzen Bestand (§5 Regel 5).

Unbekannter Wert: 422 mit deutschem Satz. **Summen** gibt es nur ohne ``g`` — für die ganze Community und je
Region (§2 Regel 4, ``Filter.mit_summen``). **Obergruppen** (§2 Regel 16) sind dieselbe Auswahl mit einem
Merkmal weniger (``Filter.obergruppen``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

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
    def mit_summen(self) -> bool:
        """Summen gibt es ohne Filter und bei gewählter Region (auch ``uebrige``), nie mit ``g`` (§2 Regel 4)."""
        return self.groesse is None

    def obergruppen(self) -> list["Filter"]:
        """Die abrufbaren Obergruppen der Auswahl (§2 Regel 16): dieselbe Auswahl mit einem Merkmal weniger.

        Region und Größe → die Region allein und die Größe allein; Region oder Größe allein → die ganze
        Community; ohne Filter keine. ``uebrige`` ist eine Region wie jede andere (ohne ``r``: dieselbe Auswahl
        ohne Region). Der Zeitraum bleibt; gezählt wird beim Aufrufer je Zahlenreihe.
        """
        aus = []
        if self.region is not None:
            aus.append(replace(self, region=None, regionen=None))
        if self.groesse is not None:
            aus.append(replace(self, groesse=None))
        return aus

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
    #: Wählbare Monate: die mit Mindestgruppe (§2 Regel 19), aufsteigend.
    monate: tuple[Monat, ...] = ()

    @property
    def jahre(self) -> list[int]:
        """Wählbare Jahre: die mit mindestens einem wählbaren Monat."""
        return sorted({m[0] for m in self.monate})


def optionen(bestand: Bestand) -> Optionen:
    je_region: dict[str, int] = {}
    for a in bestand.anlagen.values():
        je_region[a.region] = je_region.get(a.region, 0) + 1
    reihe = gruppen.mit_uebrige([gruppen.Zeile(r, n, n) for r, n in sorted(je_region.items())])
    groessen = tuple(gruppen.zusammengelegte_reihe(gruppen.GROESSE, (a.kwp for a in bestand.anlagen.values())))
    monate = tuple(sorted(m for m, n in bestand.anzahl_je_monat.items() if gruppen.erreicht_mindestgruppe(n)))
    return Optionen(regionen=reihe, groessen=groessen,
                    juengster=gruppen.juengster_monat(bestand.anzahl_je_monat), monate=monate)


def _unbekannt(satz: str) -> HTTPException:
    return HTTPException(status_code=422, detail=satz)


def _zeitraum(bestand: Bestand, opt: Optionen, z: str | None) -> Zeitraum:
    juengster = opt.juengster
    waehlbar = set(opt.monate)   # §2 Regel 19: leer und klein gleich
    if z is None:
        if juengster is None:
            return Zeitraum("gesamt", ART_GESAMT, (), None, None)
        z = _monat_str(juengster)
    if z == "gesamt":
        if juengster is None:
            return Zeitraum(z, ART_GESAMT, (), None, None)
        # ab dem ersten wählbaren Monat (§2 Regel 19): ein früherer Monat unter der Mindestgruppe erscheint nicht
        return Zeitraum(z, ART_GESAMT, _spanne(opt.monate[0], juengster), None, juengster[0])
    if z == "12m":
        if juengster is None:
            raise _unbekannt("Für «12 Monate» gibt es noch keinen Monat mit genug Anlagen.")
        monate = _spanne(_zurueck(juengster, 11), juengster)
        return Zeitraum(z, ART_12M, monate, tuple(_zurueck(m, 12) for m in monate), juengster[0])
    treffer = _MONAT.match(z)
    if treffer:
        monat = (int(treffer.group(1)), int(treffer.group(2)))
        if monat not in waehlbar:
            raise _unbekannt(f"Für den Monat {z} liegen keine Daten vor.")
        return Zeitraum(z, ART_MONAT, (monat,), (_zurueck(monat, 12),), monat[0])
    if _JAHR.match(z):
        jahr = int(z)
        if jahr not in opt.jahre:
            raise _unbekannt(f"Für das Jahr {z} liegen keine Daten vor.")
        # Ein wählbares Jahr liegt nie nach dem jüngsten Monat der Seite (dem jüngsten wählbaren Monat).
        ende = juengster if juengster[0] == jahr else (jahr, 12)
        monate = _spanne((jahr, 1), ende)
        return Zeitraum(z, ART_JAHR, monate, tuple((m[0] - 1, m[1]) for m in monate), jahr)
    raise _unbekannt("Unbekannter Zeitraum — erlaubt sind ein Monat (JJJJ-MM), ein Jahr (JJJJ), «12m» und «gesamt».")


def pruefen(bestand: Bestand, z: str | None, r: str | None, g: str | None) -> tuple[Filter, Optionen]:
    opt = optionen(bestand)
    zeitraum = _zeitraum(bestand, opt, z)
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
