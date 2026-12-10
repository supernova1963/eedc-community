"""Die Gruppenlogik der neuen Seite — der EINE Ort (Bau-Konzept §2 Regel 2, §5).

Hier stehen Mindestgruppe, Quartil-Schwelle, Abstandsregel (§2 Regel 16), Summe neben Lagewerten
(§2 Regel 17), Klassenreihen, Zusammenlegung, Zeile «übrige» mit Nachrücken, Erweiterung im Rechner und
«vorläufig». Keine Route prüft die Mindestgruppe selbst;
die Antwortform (``antwort.py``) liest die Konstanten von hier.

**Mindestgruppe drei** (Gernot 10.12.2026: «Drei»): Was unter drei Anlagen liegt, steht nicht in
der Antwort. **Quartile erst ab fünf** — bei drei Anlagen wären Median und Quartile die drei
Einzelwerte (§2 Regel 3).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Hashable, Iterable, Sequence

#: Mindestgruppe: so viele Anlagen trägt jeder gezeigte Wert mindestens (§2 Regel 3).
MINDESTGRUPPE = 3

#: Quartile gibt es erst ab so vielen Anlagen; darunter nur Median und Anlagenzahl (§2 Regel 3).
QUARTILE_AB = 5

#: «Vorläufig» endet, sobald der jüngste Monat so viel der Anlagenzahl des Vormonats erreicht (§2 Regel 7),
#: als Bruch, damit der Vergleich ganzzahlig bleibt: n · NENNER ≥ Vormonat · ZAEHLER.
VORLAEUFIG_ZAEHLER, VORLAEUFIG_NENNER = 4, 5

STATUS_OK = "ok"
STATUS_UNTER = "unter_mindestgruppe"
STATUS_ZUSAMMENGELEGT = "zusammengelegt"
STATUS_UEBRIGE = "uebrige"

#: Schlüssel der Zeile «übrige» in Filter und Antwort.
UEBRIGE = "uebrige"


#: Summe und Lagewerte derselben Größe stehen für dieselbe Gruppe erst ab so vielen Anlagen nebeneinander
#: (§2 Regel 17; heute: Speicher-kWh). Eine Gruppe darunter steht in der Reihe dieser Summe im Rest: die Reihe
#: entsteht über :func:`mit_uebrige` mit dieser Zahl als Schwelle; die Lagewerte der Gruppe bleiben ihre eigenen.
SUMME_NEBEN_LAGE_AB = 8


def erreicht_mindestgruppe(n: int) -> bool:
    return n >= MINDESTGRUPPE


def traegt_quartile(n: int) -> bool:
    return n >= QUARTILE_AB


@dataclass(frozen=True)
class Obergruppe:
    """Eine Obergruppe in einer Zahlenreihe: ihre Anlagenzahl und ihre eigenen Obergruppen (bis zur ganzen Community)."""

    n: int
    obergruppen: tuple["Obergruppe", ...] = ()


def _obergruppe(o: "Obergruppe | int") -> Obergruppe:
    return o if isinstance(o, Obergruppe) else Obergruppe(o)


def lagewerte_erlaubt(n: int, obergruppen: Iterable["Obergruppe | int"] = ()) -> bool:
    """Abstandsregel (§2 Regel 16): Lagewerte nur, wenn keine Obergruppe genau eine oder zwei Anlagen mehr hat.

    ``n``: Anlagen der Gruppe in dieser Zahlenreihe (Anlagen mit Wert in genau dieser Größe und diesem
    Zeitraum); ``obergruppen``: jede abrufbare Obergruppe in **derselben** Zahlenreihe mit ihrer Anlagenzahl und
    ihren eigenen Obergruppen (:class:`Obergruppe`; eine bloße Zahl ist eine Obergruppe ohne eigene) — die
    Aufrufer bestimmen die Obergruppen (``filter.Filter.obergruppen``) und zählen sie. Ein Abstand von einer
    oder zwei Anlagen ist ein Abstand unter der Mindestgruppe: aus Median und Quartilen beider Gruppen ließe
    sich der Wert dieser Anlagen bestimmen. Abstand null (dieselben Anlagen) und ab drei zeigen.

    **Mehrere Stufen:** Ist eine Obergruppe selbst nach dieser Regel verborgen, zählen ihre Obergruppen mit (bis
    zur ganzen Community) — sonst zeigte eine Gruppe mit denselben Anlagen die verborgenen Werte, und die nächste
    Stufe läge eine oder zwei Anlagen darüber. Die Mindestgruppe selbst prüft :func:`erreicht_mindestgruppe`.
    """
    for o in map(_obergruppe, obergruppen):
        if 0 < o.n - n < MINDESTGRUPPE:
            return False
        if not lagewerte_erlaubt(o.n, o.obergruppen) and not lagewerte_erlaubt(n, o.obergruppen):
            return False
    return True


# ══ Klassenreihen (§5) ════════════════════════════════════════════════════════════════════════════


def _zahl(x: float) -> str:
    """Grenze für Namen: «0,7», «2 000»."""
    if float(x).is_integer():
        return f"{int(x):,}".replace(",", " ")
    return f"{x:g}".replace(".", ",")


def _schluessel_zahl(x: float) -> str:
    return f"{int(x)}" if float(x).is_integer() else f"{x:g}"


@dataclass(frozen=True)
class Klassenreihe:
    """Eine Reihe von Klassen über Grenzen. Jede obere Grenze gehört zur unteren Klasse («bis einschließlich»).

    ``grenzen = (2, 7)`` ergibt «bis 2» · «über 2 bis 7» · «über 7». Ist ``ohne_bei_null`` gesetzt, heißt
    die unterste Klasse «bis 0» stattdessen «ohne» (Speicher je kWp).
    """

    name: str
    einheit: str
    grenzen: tuple[float, ...]
    ohne_bei_null: bool = False

    @property
    def anzahl(self) -> int:
        return len(self.grenzen) + 1

    def index(self, wert: float) -> int:
        """Index der Rohklasse für ``wert``."""
        for i, grenze in enumerate(self.grenzen):
            if wert <= grenze:
                return i
        return len(self.grenzen)

    def unten(self, i: int) -> float | None:
        """Untere Grenze der Rohklasse ``i`` (ausschließlich), ``None`` für die unterste."""
        return None if i == 0 else self.grenzen[i - 1]

    def oben(self, i: int) -> float | None:
        """Obere Grenze der Rohklasse ``i`` (einschließlich), ``None`` für die oberste."""
        return None if i == len(self.grenzen) else self.grenzen[i]

    def spanne(self, von: int, bis: int) -> "Klasse":
        """Die Klasse über die Rohklassen ``von`` … ``bis`` (einschließlich)."""
        unten, oben = self.unten(von), self.oben(bis)
        ohne = self.ohne_bei_null and von == 0
        if ohne and bis == 0:
            name, schluessel = "ohne", "ohne"
        elif ohne:
            name = f"ohne oder bis {_zahl(oben)} {self.einheit}" if oben is not None else "alle"
            schluessel = f"ohne-{_schluessel_zahl(oben)}" if oben is not None else "alle"
        elif unten is None and oben is None:
            name, schluessel = "alle", "alle"
        elif unten is None:
            name, schluessel = f"bis {_zahl(oben)} {self.einheit}", f"bis-{_schluessel_zahl(oben)}"
        elif oben is None:
            name, schluessel = f"über {_zahl(unten)} {self.einheit}", f"ueber-{_schluessel_zahl(unten)}"
        else:
            name = f"über {_zahl(unten)} bis {_zahl(oben)} {self.einheit}"
            schluessel = f"{_schluessel_zahl(unten)}-{_schluessel_zahl(oben)}"
        return Klasse(
            schluessel=schluessel, name=name, von=von, bis=bis,
            status=STATUS_ZUSAMMENGELEGT if bis > von else STATUS_OK,
        )


@dataclass(frozen=True)
class Klasse:
    """Eine (gegebenenfalls zusammengelegte) Klasse: Rohklassen ``von`` … ``bis``."""

    schluessel: str
    name: str
    von: int
    bis: int
    status: str

    def enthaelt(self, index: int) -> bool:
        return self.von <= index <= self.bis


#: Größe der Anlage, ``anlagen.kwp`` — Grenzen am Gesetzestext belegt (Bau-Konzept §11).
GROESSE = Klassenreihe("groesse", "kWp", (2, 7, 10, 15, 25, 30, 40))
#: Balkonkraftwerk, ``anlagen.bkw_wp`` (Summe der Module).
BALKONKRAFTWERK = Klassenreihe("balkonkraftwerk", "Wp", (800, 2000))
#: Speicher je kWp, ``speicher_kwh / kwp`` (keine Rechtsgrenze). Klassen: ohne · bis 0,7 · über 0,7 bis 1,3 ·
#: über 1,3 — «ohne» ist die Klasse «bis 0» (kein oder kein positiver Speicher).
SPEICHER_JE_KWP = Klassenreihe("speicher_je_kwp", "kWh je kWp", (0, 0.7, 1.3), ohne_bei_null=True)


def speicher_je_kwp(speicher_kwh: float | None, kwp: float) -> float:
    """Merkmal der Reihe ``SPEICHER_JE_KWP``; ohne Speicher 0 (Klasse «ohne»)."""
    if speicher_kwh is None or speicher_kwh <= 0 or not kwp or kwp <= 0:
        return 0.0
    return speicher_kwh / kwp


# ══ Zusammenlegung (§5 Regeln 1 bis 5) ═════════════════════════════════════════════════════════════


def zusammenlegen(reihe: Klassenreihe, anzahlen: Sequence[int]) -> list[Klasse]:
    """Die Klassen der Reihe nach §5, aus der Anlagenzahl je Rohklasse.

    1. Solange die oberste Klasse unter der Mindestgruppe liegt: mit der nächstkleineren vereinigen.
    2. Vom unteren Ende ebenso nach oben.
    3. Eine innere Klasse unter der Mindestgruppe mit dem Nachbarn vereinigen, der weniger Anlagen hat
       (Gleichstand: der untere). Liegen mehrere darunter, kommt die kleinste zuerst dran, bei Gleichstand
       die untere; danach wird neu gezählt.
    4. Eine vereinigte Klasse trägt die ganze Spanne im Namen und den Status ``zusammengelegt``.
    5. Wo die Regel gilt (ganzer Bestand oder gezeigte Reihe einer Fläche), entscheidet der Aufrufer über
       die ``anzahlen``.
    """
    if len(anzahlen) != reihe.anzahl:
        raise ValueError("eine Anzahl je Rohklasse")
    # Segmente: [von, bis, n]
    seg = [[i, i, n] for i, n in enumerate(anzahlen)]

    def vereinigen(a: int) -> None:  # Segment a mit a + 1
        seg[a] = [seg[a][0], seg[a + 1][1], seg[a][2] + seg[a + 1][2]]
        del seg[a + 1]

    while len(seg) > 1 and not erreicht_mindestgruppe(seg[-1][2]):
        vereinigen(len(seg) - 2)
    while len(seg) > 1 and not erreicht_mindestgruppe(seg[0][2]):
        vereinigen(0)
    while True:
        innen = [i for i in range(1, len(seg) - 1) if not erreicht_mindestgruppe(seg[i][2])]
        if not innen:
            break
        i = min(innen, key=lambda k: (seg[k][2], k))
        if seg[i - 1][2] <= seg[i + 1][2]:
            vereinigen(i - 1)
        else:
            vereinigen(i)
    return [reihe.spanne(von, bis) for von, bis, _ in seg]


def zusammengelegte_reihe(reihe: Klassenreihe, werte: Iterable[float]) -> list[Klasse]:
    """Zusammenlegung über die Merkmalswerte einer Menge von Anlagen."""
    anzahlen = [0] * reihe.anzahl
    for wert in werte:
        anzahlen[reihe.index(wert)] += 1
    return zusammenlegen(reihe, anzahlen)


def klasse_fuer(klassen: Sequence[Klasse], reihe: Klassenreihe, wert: float) -> Klasse:
    index = reihe.index(wert)
    for klasse in klassen:
        if klasse.enthaelt(index):
            return klasse
    raise ValueError("Klassen decken die Reihe nicht")


# ══ Zeile «übrige» mit Nachrücken (§2 Regel 5) ════════════════════════════════════════════════════


@dataclass
class Zeile:
    """Eine Gruppe einer Reihe von Summen: ``summe`` über ``n`` Anlagen."""

    schluessel: Hashable
    summe: float
    n: int


@dataclass
class ReiheMitUebrige:
    """Ergebnis von :func:`mit_uebrige`: die gezeigten Zeilen und der Rest."""

    gezeigt: dict[Hashable, Zeile]
    #: Summe und Anlagenzahl des Rests; ``n == 0`` heißt: kein Rest.
    uebrige: Zeile
    #: Schlüssel der Gruppen im Rest (in der Reihenfolge der Reihe).
    im_rest: list[Hashable] = field(default_factory=list)

    def zeile_fuer(self, schluessel: Hashable) -> tuple[Zeile, str]:
        """Die Zeile, die eine abgefragte Gruppe trägt: die eigene (``ok``) oder «übrige» (``uebrige``)."""
        if schluessel in self.gezeigt:
            return self.gezeigt[schluessel], STATUS_OK
        return self.uebrige, STATUS_UEBRIGE


def mit_uebrige(zeilen: Sequence[Zeile], schwelle: int = MINDESTGRUPPE) -> ReiheMitUebrige:
    """Die EINE Regel für jede Reihe von Summen (§2 Regel 5), je Zahlenreihe einzeln aufzurufen.

    ``zeilen`` in der Reihenfolge der Reihe (Klassen von unten; Regionen nach dem Kürzel). Gruppen unter der
    ``schwelle`` gehen in den Rest. Liegt der Rest über null und unter der Schwelle, rückt die kleinste gezeigte
    Gruppe nach (kleinste Anlagenzahl dieser Zahlenreihe; bei Gleichstand die erste der Reihe), bis der Rest
    leer ist oder die Schwelle erreicht. So ergibt Gesamt minus Gezeigtes nie die Summe von weniger Anlagen
    als der Schwelle. Gilt auch, wenn nur eine Gruppe abgefragt wird — der Aufrufer reicht immer die ganze Reihe.

    ``schwelle``: die Mindestgruppe; für die Reihe einer Summe, die neben Lagewerten derselben Größe steht,
    ``SUMME_NEBEN_LAGE_AB`` (§2 Regel 17). Bleibt der Rest unter der Schwelle, weil keine Gruppe mehr nachrücken
    kann, verbirgt der Aufrufer ihn.
    """
    position = {z.schluessel: i for i, z in enumerate(zeilen)}
    gezeigt = [z for z in zeilen if z.n >= schwelle]
    rest = [z for z in zeilen if z.n < schwelle]

    def rest_n() -> int:
        return sum(z.n for z in rest)

    while 0 < rest_n() < schwelle and gezeigt:
        kleinste = min(gezeigt, key=lambda z: (z.n, position[z.schluessel]))
        gezeigt.remove(kleinste)
        rest.append(kleinste)
    rest.sort(key=lambda z: position[z.schluessel])
    return ReiheMitUebrige(
        gezeigt={z.schluessel: z for z in gezeigt},
        uebrige=Zeile(UEBRIGE, sum(z.summe for z in rest), rest_n()),
        im_rest=[z.schluessel for z in rest],
    )


@dataclass
class ZeitSumme:
    """Summe einer Gruppe über mehrere Monate (§2 Regel 14)."""

    summe: float
    #: Verschiedene Anlagen in den gezählten Monaten.
    anlagen: set
    #: Gezählte Monate, aufsteigend.
    monate: list
    status: str


def reihe_ueber_monate(
    je_monat: dict[tuple[int, int], dict[int, float]],
    gruppe_von: Callable[[int], Hashable] | None = None,
    schluessel: Sequence[Hashable] = (),
    gefragt: Hashable | None = None,
) -> ZeitSumme:
    """Die EINE Regel für Summen aus Monatswerten über mehrere Monate (§2 Regel 14).

    ``je_monat``: je Monat ``{anlage_id: Wert}`` (nur Anlagen mit Wert). Die Regel «übrige» (:func:`mit_uebrige`)
    gilt **je Monat**: in jedem Monat steht die abgefragte Gruppe mit eigener Zelle da oder im Rest dieses
    Monats. Ihre Summe ist die Summe ihrer eigenen Monatszellen; hat sie keine, gilt die Zeile «übrige» — die
    Summe der Monats-Reste mit Mindestgruppe (ebenso bei ``gefragt == UEBRIGE``). Ohne Gruppe (ganze
    Community, ``gruppe_von is None``) zählen die Monate mit Mindestgruppe. So ist jede Summe eine Summe
    einzeln gezeigter Monatszellen; Abziehen über die Zeit ergibt nichts Neues. Bei einem Monat ist das
    dieselbe Regel wie :func:`mit_uebrige`.
    """
    eigen = ZeitSumme(0.0, set(), [], STATUS_OK)
    rest = ZeitSumme(0.0, set(), [], STATUS_UEBRIGE)
    for monat in sorted(je_monat):
        werte = je_monat[monat]
        if gruppe_von is None:
            if erreicht_mindestgruppe(len(werte)):
                eigen.summe += sum(werte.values())
                eigen.anlagen |= set(werte)
                eigen.monate.append(monat)
            continue
        ids: dict[Hashable, list[int]] = {k: [] for k in schluessel}
        for aid in werte:
            ids[gruppe_von(aid)].append(aid)
        e = mit_uebrige([Zeile(k, sum(werte[a] for a in ids[k]), len(ids[k])) for k in schluessel])
        if gefragt in e.gezeigt:
            eigen.summe += e.gezeigt[gefragt].summe
            eigen.anlagen |= set(ids[gefragt])
            eigen.monate.append(monat)
        elif erreicht_mindestgruppe(e.uebrige.n):
            rest.summe += e.uebrige.summe
            rest.anlagen |= {a for k in e.im_rest for a in ids[k]}
            rest.monate.append(monat)
    return eigen if eigen.monate or gruppe_von is None else rest


# ══ Erweiterung im Rechner (§5) ═══════════════════════════════════════════════════════════════════

#: Reihenfolge, in der Merkmale wegfallen; die Größenklasse fällt nie weg (zuletzt verbreitert).
ERWEITERUNG_REIHENFOLGE = ("region", "ausrichtung", "eauto", "waermepumpe", "speicherklasse")


@dataclass(frozen=True)
class RechnerAnlage:
    """Die Merkmale einer Anlage, nach denen der Rechner gruppiert."""

    id: int
    region: str
    ausrichtung: str
    eauto: bool
    waermepumpe: bool
    speicherklasse: str
    kwp: float


@dataclass
class Erweiterung:
    anlage_ids: list[int]
    #: Weggelassene Merkmale in der Reihenfolge des Weglassens.
    weggelassen: list[str]
    #: Die Größenklasse, über die gezählt wurde (gegebenenfalls verbreitert).
    groessenklasse: Klasse
    verbreitert: bool


def erweitern(
    anlagen: Sequence[RechnerAnlage],
    wahl: dict[str, object],
    groessenklasse: Klasse,
    groessen: Sequence[Klasse] | None = None,
) -> Erweiterung:
    """Gruppe zu den gewählten Merkmalen, erweitert bis zur Mindestgruppe (§5, «Region zuerst weglassen»).

    ``wahl``: Merkmale aus :data:`ERWEITERUNG_REIHENFOLGE` (``None`` oder fehlend = nicht gewählt).
    ``groessenklasse``: die gewählte Klasse der zusammengelegten Größenreihe; ``groessen`` die ganze Reihe
    (Voreinstellung: die Reihe am übergebenen Bestand). Weggelassen wird in fester Reihenfolge, je Schritt
    ein gewähltes Merkmal mehr; reicht das nicht, wird die Größenklasse verbreitert — mit der Nachbarklasse,
    die weniger Anlagen hat, bei Gleichstand der unteren (Regel 3). Die Größenklasse fällt nie weg.
    """
    aktiv = {k: v for k, v in wahl.items() if k in ERWEITERUNG_REIHENFOLGE and v is not None}
    if groessen is None:
        groessen = zusammengelegte_reihe(GROESSE, (a.kwp for a in anlagen))
    von, bis = groessenklasse.von, groessenklasse.bis

    def treffer(merkmale: dict[str, object], v: int, b: int) -> list[int]:
        return [
            a.id for a in anlagen
            if v <= GROESSE.index(a.kwp) <= b
            and all(getattr(a, k) == wert for k, wert in merkmale.items())
        ]

    weggelassen: list[str] = []
    ids = treffer(aktiv, von, bis)
    for merkmal in ERWEITERUNG_REIHENFOLGE:
        if erreicht_mindestgruppe(len(ids)):
            break
        if merkmal in aktiv:
            del aktiv[merkmal]
            weggelassen.append(merkmal)
            ids = treffer(aktiv, von, bis)

    verbreitert = False
    while not erreicht_mindestgruppe(len(ids)):
        unten = [k for k in groessen if k.bis == von - 1]
        oben = [k for k in groessen if k.von == bis + 1]
        if not unten and not oben:
            break
        n_unten = len(treffer(aktiv, unten[0].von, unten[0].bis)) if unten else None
        n_oben = len(treffer(aktiv, oben[0].von, oben[0].bis)) if oben else None
        if n_oben is None or (n_unten is not None and n_unten <= n_oben):
            von = unten[0].von
        else:
            bis = oben[0].bis
        verbreitert = True
        ids = treffer(aktiv, von, bis)

    return Erweiterung(
        anlage_ids=ids, weggelassen=weggelassen,
        groessenklasse=GROESSE.spanne(von, bis) if verbreitert else groessenklasse,
        verbreitert=verbreitert,
    )


# ══ «Vorläufig» (§2 Regel 7) ═══════════════════════════════════════════════════════════════════════

Monat = tuple[int, int]


def vormonat(monat: Monat) -> Monat:
    jahr, m = monat
    return (jahr - 1, 12) if m == 1 else (jahr, m - 1)


def juengster_monat(anzahl_je_monat: dict[Monat, int]) -> Monat | None:
    """Der jüngste Monat der Seite: der jüngste mit Mindestgruppe."""
    kandidaten = [m for m, n in anzahl_je_monat.items() if erreicht_mindestgruppe(n)]
    return max(kandidaten) if kandidaten else None


def ist_vorlaeufig(anzahl_je_monat: dict[Monat, int]) -> bool:
    """Nur der jüngste Monat kann «vorläufig» sein — solange er unter 80 % der Anlagenzahl des Vormonats liegt.

    «Der Folgemonat erscheint» heißt: er hat selbst die Mindestgruppe erreicht und ist damit der jüngste
    Monat; ein Folgemonat mit einer oder zwei Anlagen ändert nichts. Ein älterer Monat wird nie vorläufig.
    """
    juengster = juengster_monat(anzahl_je_monat)
    if juengster is None:
        return False
    n = anzahl_je_monat[juengster]
    vor = anzahl_je_monat.get(vormonat(juengster), 0)
    return n * VORLAEUFIG_NENNER < vor * VORLAEUFIG_ZAEHLER

