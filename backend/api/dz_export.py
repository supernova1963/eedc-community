"""Offene Daten der neuen Seite (Schritt A7) — ``GET /api/dz/export/{name}.csv`` und ``…/{name}.json`` am Router
``api/dz.py`` (seit dem Umschalten, Schritt A8, fest unter ``/api/dz/…``).

Drei Dateien: ``monate`` (die Monatsreihen der Seiten), ``jahresertrag`` (Jahresertrag je kWp als Verteilung) und
``anlagen`` (Bestand: Zahl, Leistung, Speicher, Ausstattung). **Jeder Wert kommt aus der Funktion, die die Seite ruft**
— dieselbe Auswahl über ``filter.pruefen``, dieselbe Lage über ``antwort.verteilung`` mit denselben Stellen, kein eigenes
SQL und keine zweite Rechnung; die Datei schreibt nur ab, was die Seiten-Route für dieselbe Auswahl liefert.

* **Gruppen:** die ganze Community (``alle``), je Region und je Größenklasse der Filterzeile (``opt.regionen.gezeigt``,
  ``opt.groessen``) — für die Größen, deren Route diesen Filter führt (``r`` und ``g``: «Lage», «Photovoltaik»). Keine
  Zeile «übrige», keine Zeile für Region und Größe zugleich, keine Kennung, keine Werte des Wetterdienstes.
* **Eine Zeile gibt es nur, wo die Route einen Wert zeigt** (``wert`` in der Antwortform, also ab der Mindestgruppe);
  jede Zeile trägt die Anlagenzahl der Antwort. Die «mittlere Hälfte» steht, wo die Antwort sie trägt (ab
  ``QUARTILE_AB``), sonst bleiben die zwei Felder leer.
* **Vorläufig:** der jüngste Monat, solange er «vorläufig» ist (``gruppen.ist_vorlaeufig``), steht in der Datei und
  trägt ``vorlaeufig``.
* **Puffer:** jede Datei wird je geladenem Bestand (``bestand.geladen_am``) einmal gerechnet und im Prozess gehalten.

Form (Auftrag A7 Punkt 10): CSV in UTF-8 ohne BOM, Komma, Dezimalpunkt, Zeilenende ``\\n``, Felder nach RFC 4180
geschützt, erste Zeile ein Kommentar mit Quelle, Lizenz, Stand und Hinweis; JSON mit denselben Spalten, leere Felder
``null``. Die Rundung ist die der Antwort (``antwort._runden``): ganze Zahlen ohne Stelle, sonst mit Dezimalpunkt.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable, Iterator

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from api import dz_balkonkraftwerk as bkw, dz_photovoltaik as pv, dz_speicher as speicher
from core.database import get_db
from dz import gruppen, komponenten as kp
from dz.bestand import AnlageZeile, Bestand, lade_bestand
from dz.filter import ART_JAHR, Optionen, Zeitraum, optionen, pruefen
from dz.seite import ertrag_je_kwp_je_monat, monat_str

QUELLE = "eedc Community, energy.raunet.eu"
LIZENZ = "CC BY 4.0"
LIZENZ_ADRESSE = "https://creativecommons.org/licenses/by/4.0/deed.de"
HINWEIS = "Jede Zeile nennt ihre Anlagenzahl"

ALLE, REGION, GROESSE = "alle", "region", "groesse"

_LAGE = ("median", "durchschnitt", "unteres_viertel", "oberes_viertel")
SPALTEN: dict[str, tuple[str, ...]] = {
    "monate": ("monat", "gruppenart", "gruppe", "kennzahl", "einheit", *_LAGE, "summe", "anlagen", "vorlaeufig"),
    "jahresertrag": ("gruppenart", "gruppe", "kennzahl", "einheit", *_LAGE, "anlagen", "hochgerechnet"),
    "anlagen": ("gruppenart", "gruppe", "kennzahl", "einheit", *_LAGE, "summe", "anteil", "anlagen"),
}
ENDUNGEN = {"csv": "text/csv; charset=utf-8", "json": "application/json"}


@dataclass(frozen=True)
class Gruppe:
    """Eine Gruppe der Datei: Gruppenart, Schlüssel der Filterzeile (bei ``alle`` ``None``) und die Parameter der Route."""

    art: str
    schluessel: str | None
    r: str | None = None
    g: str | None = None


def gruppen_der_filterzeile(opt: Optionen) -> list[Gruppe]:
    """Die ganze Community, jede gezeigte Region und jede Klasse der Filterzeile — ohne «übrige», ohne Verbindung."""
    return [Gruppe(ALLE, None),
            *(Gruppe(REGION, r, r=r) for r in opt.regionen.gezeigt),
            *(Gruppe(GROESSE, k.schluessel, g=k.schluessel) for k in opt.groessen)]


def _ids(bestand: Bestand, bedingung: Callable[[AnlageZeile], bool]) -> list[int]:
    return [a.id for a in bestand.anlagen.values() if bedingung(a)]


def _lage(form: dict) -> dict:
    """Median, Durchschnitt und Viertel aus einer Lage der Antwortform (``antwort.verteilung``)."""
    return {"median": form["wert"], "durchschnitt": form.get("mittelwert"),
            "unteres_viertel": form.get("q1"), "oberes_viertel": form.get("q3"), "anlagen": form["n"]}


def _summe(form: dict) -> dict:
    return {"summe": form["wert"], "anlagen": form["n"]}


def _jahr_zeitraum(jahr: int) -> Zeitraum:
    """Ein Jahr als Zeitraum für die Monatsreihen der Routen — sie lesen davon nur ``jahr``."""
    return Zeitraum(str(jahr), ART_JAHR, (), None, jahr)


def _jahre(bestand: Bestand, opt: Optionen) -> list[int]:
    """Die Jahre vom ersten Monat des Bestands bis zum jüngsten Monat der Seite."""
    if opt.juengster is None or not bestand.anzahl_je_monat:
        return []
    return list(range(min(bestand.anzahl_je_monat)[0], opt.juengster[0] + 1))


# ── Datei «monate» ───────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Monatsreihe:
    """Eine Größe der Datei ``monate``: Name, Einheit, Route, ob sie je Region und Größe steht, und ihre Zellen
    (``monat`` und Lage der Antwortform) für eine Gruppe."""

    kennzahl: str
    #: ``None`` für eine Zahl ohne Einheit (Arbeitszahl).
    einheit: str | None
    route: str
    nach_gruppe: bool
    zellen: Callable[[Bestand, Optionen, Gruppe], Iterator[dict]]


def _jahresgang_lage(bestand: Bestand, opt: Optionen, gruppe: Gruppe) -> Iterator[dict]:
    """«Lage», Jahresgang: Median des Ertrags je kWp je Monat (``seite.ertrag_je_kwp_je_monat``) für jedes Jahr."""
    filt, _ = pruefen(bestand, None, gruppe.r, gruppe.g)
    ids = _ids(bestand, filt.enthaelt)
    letzter = max(bestand.anzahl_je_monat)
    for jahr in _jahre(bestand, opt):
        yield from ertrag_je_kwp_je_monat(bestand, ids, jahr, letzter)


def _raster_pv(bestand: Bestand, opt: Optionen, gruppe: Gruppe) -> Iterator[dict]:
    """«Photovoltaik», Monatsraster «Ertrag gegen Soll» — dieselbe Funktion wie die Route."""
    filt, opt_ = pruefen(bestand, None, gruppe.r, gruppe.g)
    yield from pv._ertrag_gegen_soll(bestand, filt, opt_, _ids(bestand, filt.enthaelt))["monate"]


def _komponente(kennzahl: kp.Kennzahl, mit: Callable[[AnlageZeile], bool]) -> Callable:
    """Monatsreihe einer Kennzahl je Anlage (``komponenten.jahresgang``) über die Gruppe der Route ohne Filter."""
    def zellen(bestand: Bestand, opt: Optionen, _gruppe: Gruppe) -> Iterator[dict]:
        ids = _ids(bestand, mit)
        for jahr in _jahre(bestand, opt):
            yield from kp.jahresgang(bestand, opt, kennzahl, ids, jahr)["monate"]
    return zellen


def _balkon(teil: str | None) -> Callable:
    """«Balkonkraftwerk»: Erzeugung je Gerät (``teil`` ``None``) oder ``balkon``/``dach`` aus «Balkon gegen Dach»."""
    def zellen(bestand: Bestand, opt: Optionen, _gruppe: Gruppe) -> Iterator[dict]:
        ids = _ids(bestand, lambda a: a.hat_balkonkraftwerk)
        for jahr in _jahre(bestand, opt):
            if teil is None:
                yield from bkw._erzeugung_je_monat(bestand, _jahr_zeitraum(jahr), ids)["monate"]
            else:
                for z in bkw._balkon_gegen_dach(bestand, _jahr_zeitraum(jahr), ids)["monate"]:
                    yield {"monat": z["monat"], **z[teil]}
    return zellen


def _autarkie_nach_speicher(klasse: str) -> Callable:
    """«Speicher», «Autarkie im Jahresgang»: die Linie einer Klasse von Speicher je kWp."""
    def zellen(bestand: Bestand, opt: Optionen, _gruppe: Gruppe) -> Iterator[dict]:
        for jahr in _jahre(bestand, opt):
            for linie in speicher._autarkie_nach_speicher(bestand, opt, _jahr_zeitraum(jahr))["linien"]:
                if linie["klasse"] == klasse:
                    yield from linie["monate"]
    return zellen


def _mit(feld: str) -> Callable[[AnlageZeile], bool]:
    return lambda a: getattr(a, feld)


MONATSREIHEN: tuple[Monatsreihe, ...] = (
    Monatsreihe("ertrag_je_kwp", "kWh/kWp", "lage", True, _jahresgang_lage),
    Monatsreihe("ertrag_gegen_soll", "%", "photovoltaik", True, _raster_pv),
    Monatsreihe("balkonkraftwerk_erzeugung", "kWh", "balkonkraftwerk", False, _balkon(None)),
    Monatsreihe("balkonkraftwerk_ertrag_je_kwp", "kWh/kWp", "balkonkraftwerk", False, _balkon("balkon")),
    Monatsreihe("dach_ertrag_je_kwp", "kWh/kWp", "balkonkraftwerk", False, _balkon("dach")),
    Monatsreihe("speicher_wirkungsgrad", "%", "speicher", False, _komponente(kp.WIRKUNGSGRAD, _mit("hat_speicher"))),
    Monatsreihe("speicher_vollzyklen", "Zyklen", "speicher", False, _komponente(kp.VOLLZYKLEN, _mit("hat_speicher"))),
    *(Monatsreihe(f"autarkie_speicher_je_kwp_{gruppen.SPEICHER_JE_KWP.spanne(i, i).schluessel}", "%", "speicher",
                  False, _autarkie_nach_speicher(gruppen.SPEICHER_JE_KWP.spanne(i, i).schluessel))
      for i in range(gruppen.SPEICHER_JE_KWP.anzahl)),
    Monatsreihe("waermepumpe_arbeitszahl", None, "waermepumpe", False,
                _komponente(kp.ARBEITSZAHL, _mit("hat_waermepumpe"))),
    Monatsreihe("waermepumpe_strom", "kWh", "waermepumpe", False, _komponente(kp.WP_STROM, _mit("hat_waermepumpe"))),
    Monatsreihe("wallbox_pv_anteil", "%", "emobilitaet", False, _komponente(kp.PV_ANTEIL_WALLBOX, _mit("hat_wallbox"))),
    Monatsreihe("eauto_verbrauch_je_100km", "kWh/100 km", "emobilitaet", False,
                _komponente(kp.VERBRAUCH, _mit("hat_eauto"))),
    Monatsreihe("wallbox_ladevorgaenge", "Ladevorgänge", "emobilitaet", False,
                _komponente(kp.LADEVORGAENGE, _mit("hat_wallbox"))),
    Monatsreihe("wallbox_energie_je_ladevorgang", "kWh", "emobilitaet", False,
                _komponente(kp.ENERGIE_JE_LADEVORGANG, _mit("hat_wallbox"))),
)


def zeilen_monate(bestand: Bestand) -> list[dict]:
    opt = optionen(bestand)
    if opt.juengster is None:
        return []
    vorlaeufig = monat_str(opt.juengster) if gruppen.ist_vorlaeufig(bestand.anzahl_je_monat) else None
    aus = []
    for reihe in MONATSREIHEN:
        for gruppe in gruppen_der_filterzeile(opt) if reihe.nach_gruppe else [Gruppe(ALLE, None)]:
            for zelle in reihe.zellen(bestand, opt, gruppe):
                if "wert" in zelle:
                    aus.append({"monat": zelle["monat"], "gruppenart": gruppe.art, "gruppe": gruppe.schluessel,
                                "kennzahl": reihe.kennzahl, "einheit": reihe.einheit, **_lage(zelle),
                                "vorlaeufig": zelle["monat"] == vorlaeufig})
    return aus


# ── Dateien «jahresertrag» und «anlagen» ─────────────────────────────────────────────────────────────────


def _je_gruppe(bestand: Bestand) -> Iterator[tuple[Gruppe, object, Optionen, list[int]]]:
    """Je Gruppe der Filterzeile die Auswahl der Route (``filter.pruefen``) und ihre Anlagen."""
    opt = optionen(bestand)
    if opt.juengster is None:
        return
    for gruppe in gruppen_der_filterzeile(opt):
        filt, opt_ = pruefen(bestand, None, gruppe.r, gruppe.g)
        yield gruppe, filt, opt_, _ids(bestand, filt.enthaelt)


def _zeile(gruppe: Gruppe, kennzahl: str, einheit: str | None, werte: dict) -> dict:
    return {"gruppenart": gruppe.art, "gruppe": gruppe.schluessel, "kennzahl": kennzahl, "einheit": einheit, **werte}


def zeilen_jahresertrag(bestand: Bestand) -> list[dict]:
    """«Photovoltaik», Kennzahl Jahresertrag (``core/spez_ertrag`` über ``seite.lage_mit_hochrechnung``) je Gruppe."""
    aus = []
    for gruppe, filt, opt, ids in _je_gruppe(bestand):
        je = pv._kennzahlen(bestand, filt, opt, ids)["jahresertrag"]
        if "wert" in je["lage"]:
            aus.append(_zeile(gruppe, "jahresertrag_je_kwp", "kWh/kWp",
                              {**_lage(je["lage"]), "hochgerechnet": _hochgerechnet(je["davon_hochgerechnet"])}))
    return aus


def _hochgerechnet(w: dict) -> int | None:
    """Zahl der hochgerechneten Werte, wie «Photovoltaik» sie zeigt; ohne gezeigten Wert ``0``, solange die Mindestgruppe
    eine Anlage ist (dann heißt «kein Wert» genau «keiner hochgerechnet», Nachtrag 2 zu A7) — bei einer höheren Schwelle
    leer, weil darunter auch 1 bis Mindestgruppe − 1 Werte liegen können."""
    if "wert" in w:
        return w["wert"]
    return 0 if gruppen.MINDESTGRUPPE <= 1 else None


def zeilen_anlagen(bestand: Bestand) -> list[dict]:
    """Zahl, Leistung und Speicher aus den Summen auf «Lage», Leistung je Anlage aus «Photovoltaik», Ausstattung aus «Lage»."""
    from api import dz as lage   # api.dz hängt diese Route ein (kein Import-Kreis beim Laden)

    aus = []
    for gruppe, filt, opt, ids in _je_gruppe(bestand):
        summen = lage._summen(bestand, filt, ids)
        teile = [("anlagen", "Anlagen", _summe, summen["anlagen"]),
                 ("leistung", "kWp", _summe, summen["kwp"]),
                 ("leistung_je_anlage", "kWp", _lage, pv._kennzahlen(bestand, filt, opt, ids)["kwp"]),
                 ("speicher", "kWh", _summe, summen["speicher_kwh"]),
                 ("speicher_je_anlage", "kWh", _lage, summen["speicher_kwh_median"])]
        teile += [(f"ausstattung_{name}", "%", lambda f: {"anteil": f["wert"], "anlagen": f["n"]}, form)
                  for name, form in lage._ausstattung(bestand, ids).items()]
        aus += [_zeile(gruppe, kennzahl, einheit, form_zu(form)) for kennzahl, einheit, form_zu, form in teile
                if "wert" in form]
    return aus


DATEIEN: dict[str, Callable[[Bestand], list[dict]]] = {
    "monate": zeilen_monate, "jahresertrag": zeilen_jahresertrag, "anlagen": zeilen_anlagen,
}


# ── Form und Puffer ──────────────────────────────────────────────────────────────────────────────────────


def stand(bestand: Bestand) -> str:
    return bestand.geladen_am.date().isoformat()


def kommentar(stand_: str) -> str:
    return f"# Quelle: {QUELLE} · Lizenz: {LIZENZ} ({LIZENZ_ADRESSE}) · Stand: {stand_} · {HINWEIS}"


def _feld(wert) -> str:
    if wert is None:
        return ""
    if isinstance(wert, bool):
        return "true" if wert else "false"
    return str(wert)


def als_csv(name: str, zeilen: Iterable[dict], stand_: str) -> bytes:
    puffer = io.StringIO(newline="")
    schreiber = csv.writer(puffer, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    puffer.write(kommentar(stand_) + "\n")
    schreiber.writerow(SPALTEN[name])
    for z in zeilen:
        schreiber.writerow([_feld(z.get(s)) for s in SPALTEN[name]])
    return puffer.getvalue().encode("utf-8")


def als_json(name: str, zeilen: Iterable[dict], stand_: str) -> bytes:
    inhalt = {"quelle": QUELLE, "lizenz": LIZENZ, "lizenz_adresse": LIZENZ_ADRESSE, "stand": stand_,
              "hinweis": HINWEIS, "spalten": list(SPALTEN[name]),
              "zeilen": [{s: z.get(s) for s in SPALTEN[name]} for z in zeilen]}
    return json.dumps(inhalt, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


_puffer: dict[str, tuple[datetime, list[dict], dict[str, bytes]]] = {}


def datei(bestand: Bestand, name: str, endung: str) -> bytes:
    """Die Datei für diesen Bestand — je Bestand einmal gerechnet (Zeilen und jede Form im Puffer)."""
    eintrag = _puffer.get(name)
    if eintrag is None or eintrag[0] != bestand.geladen_am:
        eintrag = (bestand.geladen_am, DATEIEN[name](bestand), {})
        _puffer[name] = eintrag
    formen = eintrag[2]
    if endung not in formen:
        formen[endung] = (als_csv if endung == "csv" else als_json)(name, eintrag[1], stand(bestand))
    return formen[endung]


def zuruecksetzen() -> None:
    """Den Puffer leeren (Tests)."""
    _puffer.clear()


async def get_export(datei_name: str, db: AsyncSession = Depends(get_db)):
    """Offene Daten: ``monate``, ``jahresertrag`` oder ``anlagen``, je als ``.csv`` oder ``.json``."""
    name, punkt, endung = datei_name.rpartition(".")
    if not punkt or name not in DATEIEN or endung not in ENDUNGEN:
        raise HTTPException(status_code=404, detail="Unbekannte Datei.")
    bestand = await lade_bestand(db)
    return Response(datei(bestand, name, endung), media_type=ENDUNGEN[endung],
                    headers={"Content-Disposition": f'attachment; filename="eedc-community-{name}.{endung}"'})
