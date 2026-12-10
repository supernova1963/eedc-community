"""Filter der neuen Seite aus der Adresse: Zeitraum ``z``, Region ``r``, Größenklasse ``g`` (Bau-Konzept §3).

* ``z``: ein Monat ``JJJJ-MM`` mit Mindestgruppe oder ein Jahr ``JJJJ`` mit mindestens einem solchen Monat
  (§2 Regel 19: ein Monat unter der Mindestgruppe ist nicht wählbar und antwortet wie ein unbekannter
  Wert) · ``12m`` (die zwölf Monate bis zum Ende, ``gruppen.ende_ohne_vorlaeufigen``) · ``gesamt`` (ab dem
  ersten wählbaren Monat bis zum jüngsten Monat der Seite). Ohne Angabe der jüngste Monat der Seite (der jüngste
  mit Mindestgruppe); er bleibt als einzelner Monat wählbar, auch wenn er «vorläufig» ist. Das Jahr des jüngsten
  Monats reicht bis zum Ende (§2 Regel 11); liegt das Ende im Vorjahr (vorläufiger Januar), ist das Jahr nicht
  wählbar. Die Antwort nennt den ausgelassenen vorläufigen Monat (``ohne_vorlaeufigen_monat``).
* ``r``: eine gezeigte Region (Reihe der Regionen am ganzen Bestand, über ``gruppen.mit_uebrige``) oder
  ``uebrige``.
* ``g``: eine Klasse der zusammengelegten Größenreihe am ganzen Bestand (§5 Regel 5).

Unbekannter Wert: 422 mit deutschem Satz. **Summen** gibt es immer, auch bei Region und Größe zugleich (Schritt A5b:
die Beschränkung H4 war eine Schutzregel und fällt mit der Schwelle, Gernot 10.12.2026).

**Eingeschränkte Auswahl** (Gernot 10.12.2026: «Auswahl einschränken, wenn kein Ergebnis zu erwarten ist»;
:func:`waehlbare_werte`): Ist ``r`` gewählt, nennt die Liste der Größen nur die Klassen, in denen diese Region die
Mindestgruppe hat; ist ``g`` gewählt, die Liste der Regionen nur die Regionen mit der Mindestgruppe in dieser Klasse.
Gezählt an den Stammdaten (unabhängig vom Zeitraum); der gewählte Wert steht immer in seiner Liste. Eine Adresse mit
einer Kombination ohne Anlage bleibt gültig (beide Werte sind für sich gültig) und antwortet ohne Wert.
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
    #: Jahr am Ende des Zeitraums (Jahresgang, bester und schwächster Monat).
    jahr: int | None
    #: Der vorläufige jüngste Monat, den «12 Monate» oder das laufende Jahr auslassen (§2 Regel 11); sonst ``None``.
    ohne_vorlaeufigen: Monat | None = None

    def ausgabe(self) -> dict:
        return {
            "wert": self.wert, "art": self.art,
            "von": _monat_str(self.monate[0]) if self.monate else None,
            "bis": _monat_str(self.monate[-1]) if self.monate else None,
            "monate": len(self.monate),
            "ohne_vorlaeufigen_monat": _monat_str(self.ohne_vorlaeufigen) if self.ohne_vorlaeufigen else None,
        }


@dataclass(frozen=True)
class Filter:
    zeitraum: Zeitraum
    region: str | None
    #: Regionen, die ``r`` meint (eine, oder die Regionen im Rest bei ``uebrige``).
    regionen: frozenset[str] | None
    groesse: gruppen.Klasse | None
    groessen: tuple[gruppen.Klasse, ...]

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
    #: Ende von «12 Monate» und laufendem Jahr (``gruppen.ende_ohne_vorlaeufigen``).
    ende: Monat | None = None

    @property
    def jahre(self) -> list[int]:
        """Wählbare Jahre: die mit mindestens einem wählbaren Monat bis zum Ende (ein Jahr, dessen einziger
        Monat der vorläufige Januar ist, ist nicht wählbar)."""
        return sorted({m[0] for m in self.monate if self.ende is not None and m[0] <= self.ende[0]})


def optionen(bestand: Bestand) -> Optionen:
    je_region: dict[str, int] = {}
    for a in bestand.anlagen.values():
        je_region[a.region] = je_region.get(a.region, 0) + 1
    reihe = gruppen.mit_uebrige([gruppen.Zeile(r, n, n) for r, n in sorted(je_region.items())])
    groessen = tuple(gruppen.zusammengelegte_reihe(gruppen.GROESSE, (a.kwp for a in bestand.anlagen.values())))
    monate = tuple(sorted(m for m, n in bestand.anzahl_je_monat.items() if gruppen.erreicht_mindestgruppe(n)))
    return Optionen(regionen=reihe, groessen=groessen,
                    juengster=gruppen.juengster_monat(bestand.anzahl_je_monat), monate=monate,
                    ende=gruppen.ende_ohne_vorlaeufigen(bestand.anzahl_je_monat))


def _regionen_von(opt: Optionen, r: str) -> frozenset[str]:
    """Die Regionen, die ein Wert der Regionen-Liste meint (eine, oder die Regionen im Rest bei ``uebrige``)."""
    return frozenset(opt.regionen.im_rest) if r == gruppen.UEBRIGE else frozenset({r})


def waehlbare_werte(bestand: Bestand, filt: Filter, opt: Optionen) -> tuple[list[str], list[gruppen.Klasse]]:
    """Die Listen der Filterzeile für «Lage» und «Photovoltaik»: Regionen (mit ``uebrige``, wenn es einen Rest gibt) und
    Größenklassen — eingeschränkt auf die Kombinationen Region × Größe mit Mindestgruppe (Schritt A5b).

    Ohne ``g`` nennt die Liste jede Region der Reihe, ohne ``r`` jede Klasse. Gezählt an den Stammdaten
    (``bestand.anlagen``), nicht je Zeitraum. Der gewählte Wert steht immer in seiner Liste.
    """
    regionen = [*opt.regionen.gezeigt, *([gruppen.UEBRIGE] if opt.regionen.uebrige.n else [])]
    groessen = list(opt.groessen)
    if filt.groesse is None and filt.regionen is None:
        return regionen, groessen
    anzahl: dict[tuple[str, str], int] = {}
    for a in bestand.anlagen.values():
        k = gruppen.klasse_fuer(opt.groessen, gruppen.GROESSE, a.kwp).schluessel
        anzahl[(a.region, k)] = anzahl.get((a.region, k), 0) + 1

    def n(regionen_: frozenset[str], klasse: gruppen.Klasse) -> int:
        return sum(anzahl.get((r, klasse.schluessel), 0) for r in regionen_)

    if filt.groesse is not None:
        regionen = [r for r in regionen if r == filt.region
                    or gruppen.erreicht_mindestgruppe(n(_regionen_von(opt, r), filt.groesse))]
    if filt.regionen is not None:
        groessen = [k for k in groessen if k == filt.groesse
                    or gruppen.erreicht_mindestgruppe(n(filt.regionen, k))]
    return regionen, groessen


def _unbekannt(satz: str) -> HTTPException:
    return HTTPException(status_code=422, detail=satz)


def _zeitraum(opt: Optionen, z: str | None) -> Zeitraum:
    juengster, ende = opt.juengster, opt.ende
    ausgelassen = juengster if ende != juengster else None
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
        monate = _spanne(_zurueck(ende, 11), ende)
        return Zeitraum(z, ART_12M, monate, tuple(_zurueck(m, 12) for m in monate), ende[0], ausgelassen)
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
        # Ein wählbares Jahr liegt nie nach dem Ende; das Jahr des Endes reicht bis zum Ende (§2 Regel 11).
        bis = ende if ende[0] == jahr else (jahr, 12)
        monate = _spanne((jahr, 1), bis)
        return Zeitraum(z, ART_JAHR, monate, tuple((m[0] - 1, m[1]) for m in monate), jahr,
                        ausgelassen if ausgelassen is not None and ausgelassen[0] == jahr else None)
    raise _unbekannt("Unbekannter Zeitraum — erlaubt sind ein Monat (JJJJ-MM), ein Jahr (JJJJ), «12m» und «gesamt».")


def pruefe_zeitraum(bestand: Bestand, z: str | None) -> tuple[Zeitraum, Optionen]:
    """Nur der Zeitraum (Seiten ohne ``r`` und ``g``, etwa «Balkonkraftwerk»)."""
    opt = optionen(bestand)
    return _zeitraum(opt, z), opt


def pruefen(bestand: Bestand, z: str | None, r: str | None, g: str | None) -> tuple[Filter, Optionen]:
    zeitraum, opt = pruefe_zeitraum(bestand, z)
    regionen = None
    if r is not None:
        if r == gruppen.UEBRIGE and opt.regionen.uebrige.n > 0:
            regionen = _regionen_von(opt, r)
        elif r in opt.regionen.gezeigt:
            regionen = frozenset({r})
        else:
            rest = " und «uebrige»" if opt.regionen.uebrige.n else ""   # «uebrige» nur, wenn die Reihe einen Rest hat
            raise _unbekannt(f"Unbekannte Region «{r}» — erlaubt sind die gezeigten Regionen{rest}.")
    groesse = None
    if g is not None:
        groesse = next((k for k in opt.groessen if k.schluessel == g), None)
        if groesse is None:
            raise _unbekannt(f"Unbekannte Größenklasse «{g}».")
    return Filter(zeitraum=zeitraum, region=r, regionen=regionen, groesse=groesse, groessen=opt.groessen), opt
