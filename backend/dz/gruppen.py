"""Die Gruppenlogik der neuen Seite — der EINE Ort (Bau-Konzept §2 Regel 2, §5).

Hier stehen Mindestgruppe, Quartil-Schwelle, Klassenreihen, Zusammenlegung, Zeile «übrige» mit Nachrücken,
Erweiterung im Rechner, «vorläufig» und das Ende eines Zeitraums. Keine Route prüft die Mindestgruppe selbst;
die Antwortform (``antwort.py``) liest die Konstanten von hier.

**Schwelle gekippt** (Gernot 10.12.2026 abends, Schritt A5b; ersetzt «ab drei, Quartile ab fünf» der einfachen
Regel, Bau-Konzept §2): Eine Zahl erscheint, sobald eine Anlage sie trägt («Jetzt kippen: ab einer Anlage»), auch im
Rechner («Auch im Rechner ab einer Anlage»); Quartile ab zwei Anlagen («Band ab zwei Anlagen»). Jeder Wert trägt seine
Anlagenzahl. Die Gruppenlogik unten bleibt stehen und hängt nur an den zwei Konstanten: mit Mindestgruppe eins greifen
Zusammenlegung, Zeile «übrige» und Erweiterung nur noch bei null Anlagen (Status weiter ``unter_mindestgruppe``).
Gegen das Verrechnen mehrerer Zahlen und gegen das Erkennen einer Anlage gibt es keine eigene Regel.

**Feste Reihe** (Gernot 11.12.2026, Schritt A6: «Nicht mehr zusammenlegen»): Säulen und Zeilen-Listen der Seiten zeigen
die Rohklassen mit eigenem Namen (:func:`feste_reihe`); zusammengelegt wird nur noch in den Listen der Filterzeilen und
im Rechner. Ob ein Wert im Rechner wählbar ist, zählt :func:`ist_waehlbar` mit derselben Zählung wie :func:`erweitern`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Collection, Hashable, Iterable, Mapping, Sequence

#: Mindestgruppe: so viele Anlagen trägt jeder gezeigte Wert mindestens (§2 Regel 3; Gernot 10.12.2026: «Jetzt
#: kippen: ab einer Anlage» — vorher drei).
MINDESTGRUPPE = 1

#: Quartile gibt es erst ab so vielen Anlagen; darunter nur Median und Anlagenzahl (§2 Regel 3; Gernot 10.12.2026:
#: «Band ab zwei Anlagen» — vorher fünf).
QUARTILE_AB = 2

#: «Vorläufig» endet, sobald der jüngste Monat so viel der Anlagenzahl des Vormonats erreicht (§2 Regel 7),
#: als Bruch, damit der Vergleich ganzzahlig bleibt: n · NENNER ≥ Vormonat · ZAEHLER.
VORLAEUFIG_ZAEHLER, VORLAEUFIG_NENNER = 4, 5

STATUS_OK = "ok"
STATUS_UNTER = "unter_mindestgruppe"
STATUS_ZUSAMMENGELEGT = "zusammengelegt"
STATUS_UEBRIGE = "uebrige"

#: Schlüssel der Zeile «übrige» in Filter und Antwort.
UEBRIGE = "uebrige"

#: Region «ohne Zuordnung» (``schemas.py``: PLZ oder Land nicht auflösbar). Sie ist eine Region der Reihe wie jede
#: andere, zählt aber nicht als Region im Kopf der Seite (Gernot 10.12.2026: «Regionen 17»).
OHNE_ZUORDNUNG = "XX"


def erreicht_mindestgruppe(n: int) -> bool:
    return n >= MINDESTGRUPPE


def traegt_quartile(n: int) -> bool:
    return n >= QUARTILE_AB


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
    die unterste Klasse «bis 0» stattdessen «ohne» (Speicher je kWp). Ist dazu ``bis_nach_ohne`` gesetzt, heißt die
    Klasse direkt darüber «bis x» statt «über 0 bis x» (Speicher im Rechner: «ohne» · «bis 10 kWh»). Ist
    ``erstes_jahr`` gesetzt, ist jede Rohklasse ein Jahr (:func:`jahresreihe`) und heißt nach dem Jahr («2023»,
    «bis 2020», «2021 bis 2023», «ab 2025»).
    """

    name: str
    einheit: str
    grenzen: tuple[float, ...]
    ohne_bei_null: bool = False
    erstes_jahr: int | None = None
    bis_nach_ohne: bool = False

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
        if self.erstes_jahr is not None:
            return self._jahre(von, bis)
        unten, oben = self.unten(von), self.oben(bis)
        ohne = self.ohne_bei_null and von == 0
        if ohne and bis == 0:
            name, schluessel = "ohne", "ohne"
        elif ohne:
            name = f"ohne oder bis {_zahl(oben)} {self.einheit}" if oben is not None else "alle"
            schluessel = f"ohne-{_schluessel_zahl(oben)}" if oben is not None else "alle"
        elif unten is None and oben is None:
            name, schluessel = "alle", "alle"
        elif self.bis_nach_ohne and self.ohne_bei_null and von == 1 and oben is not None:
            name, schluessel = f"bis {_zahl(oben)} {self.einheit}", f"bis-{_schluessel_zahl(oben)}"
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

    def _jahre(self, von: int, bis: int) -> "Klasse":
        """Benennung einer Jahresreihe: ein Jahr, «bis» (unten offen), «ab» (oben offen) oder die Spanne."""
        a, b = self.erstes_jahr + von, self.erstes_jahr + bis
        letzte = self.anzahl - 1
        if von == bis:
            name = schluessel = str(a)
        elif von == 0 and bis == letzte:
            name, schluessel = "alle", "alle"
        elif von == 0:
            name, schluessel = f"bis {b}", f"bis-{b}"
        elif bis == letzte:
            name, schluessel = f"ab {a}", f"ab-{a}"
        else:
            name, schluessel = f"{a} bis {b}", f"{a}-{b}"
        return Klasse(schluessel=schluessel, name=name, von=von, bis=bis,
                      status=STATUS_ZUSAMMENGELEGT if bis > von else STATUS_OK)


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
#: Jahresertrag je kWp (``core/spez_ertrag``), Seite «Photovoltaik»: Grenzen 500 bis 1 300 in Schritten von 100.
JAHRESERTRAG = Klassenreihe("jahresertrag", "kWh/kWp", tuple(range(500, 1301, 100)))
#: Kapazität des Speichers, ``anlagen.speicher_kwh`` (Seite «Speicher», Filter ``k``; Schritt A4).
SPEICHER_KAPAZITAET = Klassenreihe("speicher_kapazitaet", "kWh", (5, 8, 10, 15, 20))
#: Fahrleistung des E-Autos, km je Monat (Durchschnitt der Monate mit Kilometern; Seite «E-Mobilität», Schritt A4).
FAHRLEISTUNG = Klassenreihe("fahrleistung", "km", (500, 1000))
#: Speicher im Rechner «Anlage wie meine», ``anlagen.speicher_kwh`` (Schritt A5, Gernot 10.12.2026): ohne · bis 10 kWh ·
#: über 10 kWh — «ohne» ist die Klasse «bis 0» (kein oder kein positiver Speicher, :func:`speicher_kwh`).
SPEICHER_RECHNER = Klassenreihe("speicher", "kWh", (0, 10), ohne_bei_null=True, bis_nach_ohne=True)


def jahresreihe(erstes: int, letztes: int) -> Klassenreihe:
    """Klassenreihe der Jahre ``erstes`` … ``letztes``, eine Rohklasse je Jahr (Jahr der Inbetriebnahme)."""
    return Klassenreihe("inbetriebnahme", "", tuple(range(erstes, letztes)), erstes_jahr=erstes)


def nur_balkonkraftwerk(kwp: float, bkw_wp: float) -> bool:
    """«Nur Balkonkraftwerk»: die Anlage ist nicht größer als ihr Balkonkraftwerk — ``kwp`` liegt nicht über der auf eine
    Nachkommastelle gerundeten Modulleistung in kWp (eedc sendet ``kwp`` auf eine Stelle gerundet, ``round``).
    Nur für ein Balkonkraftwerk mit Modulleistung über null (sonst «ohne Angabe»)."""
    return kwp <= round(bkw_wp / 1000, 1)


def speicher_je_kwp(speicher_kwh: float | None, kwp: float) -> float:
    """Merkmal der Reihe ``SPEICHER_JE_KWP``; ohne Speicher 0 (Klasse «ohne»)."""
    if speicher_kwh is None or speicher_kwh <= 0 or not kwp or kwp <= 0:
        return 0.0
    return speicher_kwh / kwp


def speicher_kwh(speicher_kwh: float | None) -> float:
    """Merkmal der Reihe ``SPEICHER_RECHNER``; ohne Speicher 0 (Klasse «ohne»)."""
    return 0.0 if speicher_kwh is None or speicher_kwh <= 0 else float(speicher_kwh)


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


def feste_reihe(reihe: Klassenreihe, merkmal: Mapping[Hashable, float], *,
                nur_mit_anlage: bool = False) -> list[tuple[Klasse, list[Hashable]]]:
    """Die feste Reihe einer Fläche (Gernot 11.12.2026: «Nicht mehr zusammenlegen»): jede Rohklasse mit eigenem Namen
    und die Schlüssel der Anlagen, deren Merkmal in ihr liegt.

    ``merkmal``: je Anlage (oder je Wert) das Merkmal der Reihe. **Säulen** rufen ohne ``nur_mit_anlage`` — eine Klasse
    ohne Anlage bleibt ein leerer Platz (die Antwortform macht daraus ``unter_mindestgruppe``). **Zeilen-Listen** rufen
    mit ``nur_mit_anlage`` — nur Klassen mit mindestens einer Anlage, keine leere Zeile. Nichts heißt «alle», nichts ist
    zusammengelegt; die Listen der Filterzeilen und der Rechner bleiben bei :func:`zusammengelegte_reihe`.
    """
    je: list[list[Hashable]] = [[] for _ in range(reihe.anzahl)]
    for schluessel, wert in merkmal.items():
        je[reihe.index(wert)].append(schluessel)
    return [(reihe.spanne(i, i), ids) for i, ids in enumerate(je) if ids or not nur_mit_anlage]


def rohschluessel(reihe: Klassenreihe, klasse: Klasse) -> list[str]:
    """Die Schlüssel der Rohklassen, die eine (gegebenenfalls zusammengelegte) Klasse der Filterzeile deckt — die
    markierten Plätze der festen Reihe."""
    return [reihe.spanne(i, i).schluessel for i in range(klasse.von, klasse.bis + 1)]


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


def mit_uebrige(zeilen: Sequence[Zeile]) -> ReiheMitUebrige:
    """Die EINE Regel für jede Reihe von Summen (§2 Regel 5), je Zahlenreihe einzeln aufzurufen.

    ``zeilen`` in der Reihenfolge der Reihe (Klassen von unten; Regionen nach dem Kürzel). Gruppen unter der
    Mindestgruppe gehen in den Rest. Liegt der Rest über null und unter der Mindestgruppe, rückt die kleinste
    gezeigte Gruppe nach (kleinste Anlagenzahl dieser Zahlenreihe; bei Gleichstand die erste der Reihe), bis der
    Rest leer ist oder die Mindestgruppe erreicht. So ergibt Gesamt minus Gezeigtes nie die Summe von weniger Anlagen
    als der Mindestgruppe (mit Mindestgruppe eins: der Rest ist leer oder trägt nur Gruppen ohne Anlage). Gilt auch, wenn nur eine Gruppe abgefragt wird — der Aufrufer reicht immer die ganze Reihe.
    Bleibt der Rest darunter, weil keine Gruppe mehr nachrücken kann, verbirgt ihn die Antwortform.
    """
    position = {z.schluessel: i for i, z in enumerate(zeilen)}
    gezeigt = [z for z in zeilen if erreicht_mindestgruppe(z.n)]
    rest = [z for z in zeilen if not erreicht_mindestgruppe(z.n)]

    def rest_n() -> int:
        return sum(z.n for z in rest)

    while 0 < rest_n() < MINDESTGRUPPE and gezeigt:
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
    #: Die Gruppe: alle Anlagen mit den verbliebenen Merkmalen in der (gegebenenfalls verbreiterten) Größenklasse.
    anlage_ids: list[int]
    #: Weggelassene Merkmale in der Reihenfolge des Weglassens.
    weggelassen: list[str]
    #: Die Größenklasse, über die gezählt wurde (gegebenenfalls verbreitert).
    groessenklasse: Klasse
    verbreitert: bool
    #: Die Anlagen der Gruppe, an denen gezählt wurde (ohne ``zaehlt``: alle Anlagen der Gruppe).
    zaehlende_ids: list[int] = field(default_factory=list)


def treffer(anlagen: Sequence[RechnerAnlage], merkmale: dict[str, object], von: int, bis: int) -> list[int]:
    """Die Anlagen mit allen ``merkmale`` und einer Größe in den Rohklassen ``von`` … ``bis`` der Reihe ``GROESSE``."""
    return [a.id for a in anlagen
            if von <= GROESSE.index(a.kwp) <= bis and all(getattr(a, k) == wert for k, wert in merkmale.items())]


def zaehlend(ids: Sequence[int], zaehlt: Collection[int] | None) -> list[int]:
    """Die Anlagen unter ``ids``, an denen gezählt wird (ohne ``zaehlt``: alle)."""
    return list(ids) if zaehlt is None else [i for i in ids if i in zaehlt]


def zaehlende_anlagen(anlagen: Sequence[RechnerAnlage], merkmale: dict[str, object], klasse: Klasse,
                      zaehlt: Collection[int] | None) -> list[int]:
    """Die EINE Zählung der Erweiterung: zählende Anlagen mit ``merkmale`` in der Größenklasse ``klasse``.

    :func:`erweitern` zählt damit jede Stufe; der Rechner fragt damit je Wert eines Merkmals, ob er wählbar ist
    (:func:`ist_waehlbar`, Gernot 11.12.2026: «Ausgrauen, und im Restfall klar „0"»).
    """
    return zaehlend(treffer(anlagen, merkmale, klasse.von, klasse.bis), zaehlt)


def ist_waehlbar(anlagen: Sequence[RechnerAnlage], merkmale: dict[str, object], klasse: Klasse,
                 zaehlt: Collection[int] | None) -> bool:
    """Ein Wert ist wählbar, wenn es mit ihm und den übrigen gewählten Merkmalen (``merkmale``, schon mit dem Wert) in
    der Größenklasse mindestens die Mindestgruppe zählender Anlagen gibt — die Gruppe ohne Erweiterung."""
    return erreicht_mindestgruppe(len(zaehlende_anlagen(anlagen, merkmale, klasse, zaehlt)))


def erweitern(
    anlagen: Sequence[RechnerAnlage],
    wahl: dict[str, object],
    groessenklasse: Klasse,
    groessen: Sequence[Klasse] | None = None,
    zaehlt: Collection[int] | None = None,
) -> Erweiterung:
    """Gruppe zu den gewählten Merkmalen, erweitert bis zur Mindestgruppe (§5, «Region zuerst weglassen»).

    ``wahl``: Merkmale aus :data:`ERWEITERUNG_REIHENFOLGE` (``None`` oder fehlend = nicht gewählt).
    ``groessenklasse``: die gewählte Klasse der zusammengelegten Größenreihe; ``groessen`` die ganze Reihe
    (Voreinstellung: die Reihe am übergebenen Bestand). ``zaehlt``: die Anlagen, an denen gezählt wird (Rechner:
    Anlagen mit Ertrag im Zeitraum, Gernot 10.12.2026); ohne Angabe zählt jede Anlage. Die Gruppe bleibt die Menge
    aller Anlagen mit den verbliebenen Merkmalen — auch die, die nicht zählen.

    Enthält die Gruppe weniger zählende Anlagen als die Mindestgruppe, fällt in fester Reihenfolge je Schritt ein
    gewähltes Merkmal weg. Reicht auch das nicht (kein Merkmal mehr gewählt), wird die Größenklasse verbreitert —
    Schritt für Schritt mit der Nachbarklasse, die **mehr** zählende Anlagen hat, bei Gleichstand der unteren
    (Gernot 10.12.2026, «Nachbar mit mehr Anlagen»; nicht Regel 3 der Zusammenlegung). Die Größenklasse fällt nie
    weg. Erreicht auch die ganze Reihe keine Mindestgruppe, bleibt es bei dieser weitesten Gruppe.
    """
    aktiv = {k: v for k, v in wahl.items() if k in ERWEITERUNG_REIHENFOLGE and v is not None}
    if groessen is None:
        groessen = zusammengelegte_reihe(GROESSE, (a.kwp for a in anlagen))
    von, bis = groessenklasse.von, groessenklasse.bis

    weggelassen: list[str] = []
    ids = treffer(anlagen, aktiv, von, bis)
    for merkmal in ERWEITERUNG_REIHENFOLGE:
        if erreicht_mindestgruppe(len(zaehlend(ids, zaehlt))):
            break
        if merkmal in aktiv:
            del aktiv[merkmal]
            weggelassen.append(merkmal)
            ids = treffer(anlagen, aktiv, von, bis)

    verbreitert = False
    while not erreicht_mindestgruppe(len(zaehlend(ids, zaehlt))):
        unten = [k for k in groessen if k.bis == von - 1]
        oben = [k for k in groessen if k.von == bis + 1]
        if not unten and not oben:
            break
        n_unten = len(zaehlende_anlagen(anlagen, aktiv, unten[0], zaehlt)) if unten else None
        n_oben = len(zaehlende_anlagen(anlagen, aktiv, oben[0], zaehlt)) if oben else None
        if n_oben is None or (n_unten is not None and n_unten >= n_oben):
            von = unten[0].von
        else:
            bis = oben[0].bis
        verbreitert = True
        ids = treffer(anlagen, aktiv, von, bis)

    return Erweiterung(
        anlage_ids=ids, weggelassen=weggelassen,
        groessenklasse=GROESSE.spanne(von, bis) if verbreitert else groessenklasse,
        verbreitert=verbreitert, zaehlende_ids=zaehlend(ids, zaehlt),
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
    Monat; ein Folgemonat unter der Mindestgruppe ändert nichts. Ein älterer Monat wird nie vorläufig.
    """
    juengster = juengster_monat(anzahl_je_monat)
    if juengster is None:
        return False
    n = anzahl_je_monat[juengster]
    vor = anzahl_je_monat.get(vormonat(juengster), 0)
    return n * VORLAEUFIG_NENNER < vor * VORLAEUFIG_ZAEHLER


def ende_ohne_vorlaeufigen(anzahl_je_monat: dict[Monat, int]) -> Monat | None:
    """Ende von «12 Monate» und laufendem Jahr (§2 Regel 11, Gernot 10.12.2026: «Ende am letzten nicht vorläufigen
    Monat»): der jüngste Monat der Seite, wenn er nicht «vorläufig» ist, sonst sein Vormonat.

    Der Vormonat eines vorläufigen Monats hat selbst die Mindestgruppe (er hat mehr Anlagen als der jüngste).
    ``None`` ohne einen Monat mit Mindestgruppe.
    """
    juengster = juengster_monat(anzahl_je_monat)
    if juengster is None:
        return None
    return vormonat(juengster) if ist_vorlaeufig(anzahl_je_monat) else juengster

