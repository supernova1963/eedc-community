"""Rechner «Anlage wie meine» (Bau-Konzept §3, §5; Schritt A5) — Merkmale, Gruppe und Zeilen der Route
``api/dz_rechner.py``.

**Merkmale** (Parameter · Name · Werte): ``g`` Größe (Klassen der Filterzeile; ohne Angabe die Klasse mit den meisten
Anlagen, Gleichstand die untere) · ``r`` Region (gezeigte Regionen und ``uebrige``, wie ``filter.pruefen``) · ``a``
Ausrichtung (Werte aus ``schemas.py`` mit Mindestgruppe am ganzen Bestand) · ``sp`` Speicher (``gruppen.SPEICHER_RECHNER``,
zusammengelegt am ganzen Bestand) · ``wp`` Wärmepumpe und ``ea`` E-Auto (``ja`` · ``nein``). Ein fehlender Parameter
(außer ``g``) heißt «egal»; ein unbekannter oder nicht wählbarer Wert ergibt 422. Werte, Namen und die Namen der
Merkmale stehen nur hier und kommen mit der Antwort (``filter.optionen``) — außer den Namen der Regionen, die die
Oberfläche wie auf «Lage» aus den Kürzeln bildet.

**Die Gruppe** (Gernot 10.12.2026): alle Anlagen mit den gewählten Merkmalen; gezählt wird an den Anlagen mit Ertrag in
mindestens einem Monat des Zeitraums (Bau-Konzept §2 Regel 20; ``seite.ertrag_je_kwp_im_zeitraum`` über alle Anlagen,
auch bei «Gesamt»). Die Erweiterung — Merkmale
weglassen, Größenklasse verbreitern — macht allein ``gruppen.erweitern``; eine Gruppe je Aufruf für alle Zeilen.

**Die Zeilen** kommen aus den Funktionen, die die Seiten schon rufen (keine zweite Rechnung): Jahresertrag wie auf
«Photovoltaik» (``seite.jahresertrag_je_anlage``, ``seite.lage_mit_hochrechnung``), Ertrag je kWp, Autarkie und
Eigenverbrauch wie die Monatszahl auf «Lage» (``seite.monatszahl``, nur der Teil ``zeitraum``), die Blöcke der Bauteile
genau ``komponenten.kurzkarten``, der Jahresgang wie auf «Lage» (``seite.ertrag_je_kwp_je_monat``) und wie «Autarkie im
Jahresgang» auf «Speicher» (``komponenten.autarkie_im_monat``). Kein Höchst- oder Kleinstwert, keine Summe, keine
Differenz, keine Hochrechnung auf eine gedachte Anlagengröße.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from fastapi import HTTPException

from dz import antwort, gruppen, komponenten, seite
from dz.bestand import Bestand
from dz.filter import Filter, Optionen, Zeitraum

#: Merkmale in der Reihenfolge der Antwort: (Parameter, Name, Merkmal in ``gruppen.ERWEITERUNG_REIHENFOLGE``).
MERKMALE: tuple[tuple[str, str, str], ...] = (
    ("g", "Größe", "groesse"),
    ("r", "Region", "region"),
    ("a", "Ausrichtung", "ausrichtung"),
    ("sp", "Speicher", "speicherklasse"),
    ("wp", "Wärmepumpe", "waermepumpe"),
    ("ea", "E-Auto", "eauto"),
)
_NAME = {param: name for param, name, _ in MERKMALE}
_PARAM = {merkmal: param for param, _, merkmal in MERKMALE}

#: Namen der Ausrichtungen (Werte aus ``schemas.py``).
AUSRICHTUNG_NAMEN: dict[str, str] = {
    "süd": "Süd", "süd-ost": "Süd-Ost", "süd-west": "Süd-West", "ost": "Ost", "west": "West", "nord": "Nord",
    "nord-ost": "Nord-Ost", "nord-west": "Nord-West", "ost-west": "Ost-West", "gemischt": "Gemischt",
    "unbekannt": "unbekannt",
}
#: Wärmepumpe und E-Auto: Parameter-Wert → Merkmal der Anlage.
JA_NEIN: dict[str, bool] = {"ja": True, "nein": False}


@dataclass(frozen=True)
class Wert:
    """Ein wählbarer Wert eines Merkmals: Schlüssel der Adresse, Name auf dem Knopf, Teil des Satzes der Gruppe."""

    schluessel: str
    name: str | None
    satz: str | None
    status: str = gruppen.STATUS_OK

    def ausgabe(self, waehlbar: bool = True) -> dict:
        return {"schluessel": self.schluessel, "name": self.name, "satz": self.satz, "status": self.status,
                "waehlbar": waehlbar}

    def gewaehlt(self) -> dict:
        return {"schluessel": self.schluessel, "name": self.name, "satz": self.satz}


@dataclass(frozen=True)
class Merkmalswerte:
    """Die wählbaren Werte aller Merkmale am ganzen Bestand."""

    groessen: tuple[gruppen.Klasse, ...]
    groessen_vorgabe: gruppen.Klasse
    regionen: tuple[str, ...]
    ausrichtungen: tuple[str, ...]
    speicher: tuple[gruppen.Klasse, ...]

    def werte(self, param: str) -> list[Wert]:
        if param == "g":
            return [Wert(k.schluessel, k.name, k.name, k.status) for k in self.groessen]
        if param == "r":
            return [Wert(r, None, None) for r in self.regionen]
        if param == "a":
            return [Wert(a, AUSRICHTUNG_NAMEN.get(a, a), f"Ausrichtung {AUSRICHTUNG_NAMEN.get(a, a)}")
                    for a in self.ausrichtungen]
        if param == "sp":
            return [Wert(k.schluessel, k.name, "ohne Speicher" if k.schluessel == "ohne" else f"Speicher {k.name}",
                         k.status) for k in self.speicher]
        geraet = _NAME[param]
        return [Wert("ja", "mit", f"mit {geraet}"), Wert("nein", "ohne", f"ohne {geraet}")]


def merkmalswerte(bestand: Bestand, opt: Optionen) -> Merkmalswerte:
    anlagen = list(bestand.anlagen.values())
    roh = Counter(gruppen.GROESSE.index(a.kwp) for a in anlagen)
    je_klasse = {k.schluessel: sum(roh[i] for i in range(k.von, k.bis + 1)) for k in opt.groessen}
    vorgabe = max(opt.groessen, key=lambda k: (je_klasse[k.schluessel], -k.von))
    je_ausrichtung = Counter(a.ausrichtung for a in anlagen)
    return Merkmalswerte(
        groessen=opt.groessen, groessen_vorgabe=vorgabe,
        regionen=(*opt.regionen.gezeigt, *([gruppen.UEBRIGE] if opt.regionen.uebrige.n else [])),
        ausrichtungen=tuple(x for x in seite.AUSRICHTUNGEN if gruppen.erreicht_mindestgruppe(je_ausrichtung[x])),
        speicher=tuple(gruppen.zusammengelegte_reihe(
            gruppen.SPEICHER_RECHNER, (gruppen.speicher_kwh(a.speicher_kwh) for a in anlagen))),
    )


def _unbekannt(param: str, wert: str) -> HTTPException:
    return HTTPException(status_code=422, detail=f"Unbekannter oder nicht wählbarer Wert «{wert}» für "
                                                 f"«{_NAME[param]}».")


def pruefe_merkmale(mw: Merkmalswerte, gewaehlt: dict[str, str | None]) -> dict[str, Wert | None]:
    """``a``, ``sp``, ``wp``, ``ea`` gegen die wählbaren Werte (``g`` und ``r`` prüft ``filter.pruefen``)."""
    aus: dict[str, Wert | None] = {}
    for param in ("a", "sp", "wp", "ea"):
        wert = gewaehlt.get(param)
        if wert is None:
            aus[param] = None
            continue
        treffer = next((w for w in mw.werte(param) if w.schluessel == wert), None)
        if treffer is None:
            raise _unbekannt(param, wert)
        aus[param] = treffer
    return aus


def rechner_anlagen(bestand: Bestand, opt: Optionen, mw: Merkmalswerte) -> list[gruppen.RechnerAnlage]:
    """Die Merkmale jeder Anlage; eine Region im Rest heißt ``uebrige`` (wie ``r=uebrige`` auf «Lage»)."""
    im_rest = set(opt.regionen.im_rest)
    return [
        gruppen.RechnerAnlage(
            id=a.id, region=gruppen.UEBRIGE if a.region in im_rest else a.region, ausrichtung=a.ausrichtung,
            eauto=a.hat_eauto, waermepumpe=a.hat_waermepumpe, kwp=a.kwp,
            speicherklasse=gruppen.klasse_fuer(mw.speicher, gruppen.SPEICHER_RECHNER,
                                               gruppen.speicher_kwh(a.speicher_kwh)).schluessel,
        )
        for a in bestand.anlagen.values()
    ]


def _merkmal_wert(param: str, wert: Wert | None):
    """Wert eines Merkmals für ``gruppen.erweitern`` (``None``: egal)."""
    if wert is None:
        return None
    return JA_NEIN[wert.schluessel] if param in ("wp", "ea") else wert.schluessel


def antwort_rechner(bestand: Bestand, filt: Filter, opt: Optionen, gewaehlt: dict[str, str | None]) -> dict:
    """Die ganze Antwort der Route nach ``kopf``: ``filter``, ``gruppe``, ``leistung``, ``jahresgang``."""
    mw = merkmalswerte(bestand, opt)
    werte = pruefe_merkmale(mw, gewaehlt)
    zr = filt.zeitraum
    klasse = filt.groesse or mw.groessen_vorgabe
    wahl_param = {"r": Wert(filt.region, None, None) if filt.region else None, **werte}
    wahl = {merkmal: _merkmal_wert(param, wahl_param[param]) for param, _, merkmal in MERKMALE[1:]}
    zaehlt = None
    if zr.monate:
        zaehlt = set(seite.ertrag_je_kwp_im_zeitraum(bestand, list(bestand.anlagen), zr.monate))
    anlagen = rechner_anlagen(bestand, opt, mw)
    e = gruppen.erweitern(anlagen, wahl, klasse, opt.groessen, zaehlt)
    ids = e.anlage_ids

    merkmale = [{"merkmal": "g", "name": _NAME["g"], "weggelassen": False, "vorgabe": filt.groesse is None,
                 "gewaehlt": {"schluessel": klasse.schluessel, "name": klasse.name, "satz": klasse.name}}]
    for param, name, merkmal in MERKMALE[1:]:
        w = wahl_param[param]
        merkmale.append({"merkmal": param, "name": name, "weggelassen": merkmal in e.weggelassen,
                         "gewaehlt": w.gewaehlt() if w else None})
    wirksam = {param: wahl_param[param] for param, _, merkmal in MERKMALE[1:] if merkmal not in e.weggelassen}

    mz = seite.monatszahl(bestand, zr, ids)
    karten = _ohne_gewaehlte_anteile(komponenten.kurzkarten(bestand, zr, ids), wirksam)
    sp = wirksam.get("sp")
    leistung = {
        "jahresertrag": seite.lage_mit_hochrechnung(list(seite.jahresertrag_je_anlage(bestand, ids).values())),
        **{feld: None if mz[feld] is None else mz[feld]["zeitraum"]
           for feld in ("ertrag_je_kwp", "autarkie_prozent", "eigenverbrauch_prozent")},
        # Schließt die wirksame Auswahl ein Bauteil aus (Speicher «ohne», Wärmepumpe «nein»), hat es keinen Block. E-Auto
        # «nein» schließt die Wallbox nicht aus: der Block «emobilitaet» bleibt (seine Zeilen zum E-Auto ohne Wert).
        "speicher": None if sp is not None and sp.schluessel == "ohne" else karten["speicher"],
        "waermepumpe": None if _merkmal_wert("wp", wirksam.get("wp")) is False else karten["waermepumpe"],
        "emobilitaet": karten["emobilitaet"],
    }
    return {
        "filter": {
            "z": zr.wert, "g": filt.groesse.schluessel if filt.groesse else None, "r": filt.region,
            **{p: gewaehlt.get(p) for p in ("a", "sp", "wp", "ea")},
            "zeitraum": zr.ausgabe(),
            "optionen": {
                "merkmale": _optionen(mw, anlagen, wahl, klasse, zaehlt, wahl_param),
                "groesse_vorgabe": mw.groessen_vorgabe.schluessel,
                **seite.zeit_optionen(opt),
            },
        },
        "gruppe": {
            "merkmale": merkmale,
            "weggelassen": [{"merkmal": _PARAM[m], "name": _NAME[_PARAM[m]]} for m in e.weggelassen],
            "groessenklasse": {"g": e.groessenklasse.schluessel, "name": e.groessenklasse.name,
                               "status": e.groessenklasse.status, "verbreitert": e.verbreitert},
            "anlagen": antwort.anzahl(len(ids)),
            "mit_daten": None if zaehlt is None else antwort.anzahl(len(e.zaehlende_ids)),
        },
        "leistung": leistung,
        "jahresgang": jahresgang(bestand, opt, zr, ids),
    }


def _ohne_gewaehlte_anteile(karten: dict, wirksam: dict[str, Wert | None]) -> dict:
    """Ist ein Merkmal gewählt und wirksam, entfällt seine Anteil-Zeile (Gernot 11.12.2026: «Zeile weglassen») — der Anteil
    stünde bei 100 % bzw. 0 %: Speicher gewählt → ohne ``speicher.anteil``; Wärmepumpe «mit» → ohne
    ``waermepumpe.anteil``; E-Auto «mit» oder «ohne» → ohne ``emobilitaet.anteil_eauto``. Die Wallbox bleibt."""
    weg = {"speicher": "anteil"} if wirksam.get("sp") is not None else {}
    if _merkmal_wert("wp", wirksam.get("wp")) is True:
        weg["waermepumpe"] = "anteil"
    if wirksam.get("ea") is not None:
        weg["emobilitaet"] = "anteil_eauto"
    return {block: {k: v for k, v in felder.items() if k != weg.get(block)} for block, felder in karten.items()}


def _optionen(mw: Merkmalswerte, anlagen: list[gruppen.RechnerAnlage], wahl: dict[str, object],
              klasse: gruppen.Klasse, zaehlt: set | None, wahl_param: dict[str, Wert | None]) -> list[dict]:
    """``filter.optionen.merkmale``: je Wert, ob er wählbar ist (Gernot 11.12.2026: «Ausgrauen, und im Restfall klar
    „0"») — mit den übrigen gewählten Merkmalen (wie gewählt, auch ein weggelassenes) und der gewählten Größenklasse
    (nicht der verbreiterten) gibt es mindestens die Mindestgruppe zählender Anlagen (``gruppen.ist_waehlbar``, die
    Zählung der Erweiterung). Der gewählte Wert ist immer wählbar; «egal» steht nicht in der Liste."""
    klassen = {k.schluessel: k for k in mw.groessen}
    aus = []
    for param, name, merkmal in MERKMALE:
        werte = []
        for w in mw.werte(param):
            if param == "g":
                gewaehlt = w.schluessel == klasse.schluessel
                merkmale, k = dict(wahl), klassen[w.schluessel]
            else:
                gewaehlt = wahl_param[param] is not None and wahl_param[param].schluessel == w.schluessel
                merkmale, k = {**wahl, merkmal: _merkmal_wert(param, w)}, klasse
            merkmale = {m: v for m, v in merkmale.items() if v is not None}
            werte.append(w.ausgabe(gewaehlt or gruppen.ist_waehlbar(anlagen, merkmale, k, zaehlt)))
        aus.append({"merkmal": param, "name": name, "werte": werte})
    return aus


def jahresgang(bestand: Bestand, opt: Optionen, zr: Zeitraum, ids: list[int]) -> dict | None:
    """Je Monat des Jahres des Zeitraums bis zum jüngsten Monat der Seite: Ertrag je kWp und gesendete Autarkie."""
    if zr.jahr is None or opt.juengster is None:
        return None
    monate = [(zr.jahr, m) for m in range(1, 13) if (zr.jahr, m) <= opt.juengster]
    return {
        "jahr": zr.jahr,
        "ertrag_je_kwp": seite.ertrag_je_kwp_je_monat(bestand, ids, zr.jahr, opt.juengster),
        "autarkie_prozent": [{"monat": seite.monat_str(m), **komponenten.autarkie_im_monat(bestand, ids, m)}
                             for m in monate],
    }
