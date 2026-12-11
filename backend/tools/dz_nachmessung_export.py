"""Nachmessung der offenen Daten an der Kopie (Schritt A7, ``api/dz_export.py``) — gerufen aus
``python -m tools.dz_nachmessung dz``.

Die Prüfzeile: **keine Zeile ohne Anlage · jede Zeile trägt ihre Anlagenzahl · keine Kennung · keine Zeile aus Region
und Größe zugleich · jeder Wert gleich dem der Seiten-Route für dieselbe Auswahl.** Geprüft an allen drei Dateien in
beiden Formen:

* **Werte gegen die Seiten-Routen**, in beide Richtungen (jede Zeile hat ihre Zelle mit demselben Wert, jede Zelle mit
  Wert hat ihre Zeile): ``monate`` — «Ertrag je kWp» gegen den Jahresgang von «Lage» und «Ertrag gegen Soll» gegen das
  Monatsraster von «Photovoltaik» für **jede** Gruppe der Filterzeile und jedes Jahr (das Raster deckt jede Region und
  jede Klasse in jedem Monat mit Wert), die Monatsreihen von «Balkonkraftwerk», «Speicher», «Wärmepumpe» und
  «E-Mobilität» für jedes Jahr, dazu die Spalten aus Anlagen der Monatstabelle von «Prognose und Wetter» für jede Region
  mit Reihe in den zwei jüngsten Jahren; ``jahresertrag`` gegen «Photovoltaik», ``anlagen`` gegen «Lage» und
  «Photovoltaik», je für jede Gruppe.
* **Zeilenzahl je Gruppenart** gegen eine eigene Zählung in SQL (Monat × Gruppe mit Ertrag bzw. mit Ertrag und Soll,
  Gruppen mit Jahresertrag, Gruppen mit Anlage).
* **Kennung:** jede Kennung des Bestands im Text der sechs Dateien gesucht (gezählt, nie ausgegeben).
* **Gestalt:** Gruppenart und Gruppe nur aus der Filterzeile, keine Zeile «übrige», Anlagenzahl ab der Mindestgruppe,
  CSV und JSON mit denselben Zeilen, Kopfzeile und Spalten.

Je Prüfung ein gestellter Fehler, der erkannt wird. Sekunden der ersten Rechnung je Datei und der zweiten Antwort aus dem
Puffer stehen in der Ausgabe; über 5 Sekunden ist ein Fehler.
"""

from __future__ import annotations

import copy
import csv
import io
import json
import time

from tools.dz_nachmessung_seiten import laden, monat_aus

GRENZE_S = 5.0
_ZAHLEN = {"median", "durchschnitt", "unteres_viertel", "oberes_viertel", "summe", "anteil", "anlagen", "hochgerechnet"}


def _csv_zeilen(inhalt: bytes) -> tuple[str, list[str], list[dict]]:
    """Kommentar, Spalten und Zeilen einer CSV-Datei, Felder in den Typen der JSON-Fassung."""
    kommentar, _, rest = inhalt.decode("utf-8").partition("\n")
    leser = csv.reader(io.StringIO(rest, newline=""))
    spalten = next(leser)

    def wert(spalte: str, feld: str):
        if feld == "":
            return None
        if spalte in _ZAHLEN:
            return json.loads(feld)
        if spalte == "vorlaeufig":
            return {"true": True, "false": False}[feld]
        return feld

    return kommentar, spalten, [{s: wert(s, f) for s, f in zip(spalten, z)} for z in leser]


def _gleich(z: dict, form: dict | None, art: str) -> bool:
    """Eine Zeile gegen die Antwortform ihrer Zelle (``lage``: Median, Durchschnitt, Viertel, Anlagen)."""
    if form is None:
        return False
    if art == "jahresertrag":
        # Nachtrag 2 zu A7: kein hochgerechneter Wert → 0, solange die Mindestgruppe eine Anlage ist.
        from dz import gruppen
        hoch = form["davon_hochgerechnet"].get("wert", 0 if gruppen.MINDESTGRUPPE <= 1 else None)
        return _gleich(z, form["lage"], "lage") and z["hochgerechnet"] == hoch
    if "wert" not in form:
        return False
    if art == "summe":
        return (z["summe"], z["anlagen"]) == (form["wert"], form["n"])
    if art == "anteil":
        return (z["anteil"], z["anlagen"]) == (form["wert"], form["n"])
    return (z["median"], z["durchschnitt"], z["unteres_viertel"], z["oberes_viertel"], z["anlagen"]) == (
        form["wert"], form["mittelwert"], form.get("q1"), form.get("q3"), form["n"])


class _Routen:
    """Antworten der Seiten-Routen je Abfrage (jede Abfrage einmal)."""

    def __init__(self, client, pfad: str):
        self.client, self.basis, self.antworten = client, f"/{pfad}/api/dz", {}

    async def __call__(self, route: str, **param) -> dict:
        params = tuple(sorted((k, v) for k, v in param.items() if v is not None))
        if (route, params) not in self.antworten:
            antwort = await self.client.get(f"{self.basis}/{route}", params=dict(params))
            antwort.raise_for_status()
            self.antworten[(route, params)] = antwort.json()
        return self.antworten[(route, params)]


async def _erwartet(routen: _Routen, opt: dict) -> dict[str, dict[tuple, tuple[dict, str]]]:
    """Je Datei: Schlüssel der Zeile (``kennzahl``, ``gruppenart``, ``gruppe``[, ``monat``]) → (Zelle der Route, Art)."""
    monat_je_jahr: dict[int, str] = {}
    for m in opt["monate"]:
        monat_je_jahr[monat_aus(m)[0]] = m   # der jüngste wählbare Monat des Jahres
    jahre = sorted(monat_je_jahr)
    gruppen_ = [("alle", None, None, None), *(("region", r, r, None) for r in opt["regionen"] if r != "uebrige"),
                *(("groesse", k["g"], None, k["g"]) for k in opt["groessen"])]
    monate: dict = {}
    jahresertrag: dict = {}
    anlagen: dict = {}

    def setze(kennzahl, art, gruppe, zellen, teil=None):
        for zelle in zellen:
            monate[(kennzahl, art, gruppe, zelle["monat"])] = (zelle if teil is None else zelle[teil], "lage")

    for art, gruppe, r, g in gruppen_:
        for jahr in jahre:
            setze("ertrag_je_kwp", art, gruppe,
                  (await routen("lage", z=monat_je_jahr[jahr], r=r, g=g))["jahresgang"]["monate"])
        pv = await routen("photovoltaik", r=r, g=g)
        setze("ertrag_gegen_soll", art, gruppe, pv["ertrag_gegen_soll"]["monate"])
        jahresertrag[("jahresertrag_je_kwp", art, gruppe)] = (pv["kennzahlen"]["jahresertrag"], "jahresertrag")
        lage = await routen("lage", r=r, g=g)
        s = lage["summen"]
        for kennzahl, form, form_art in (("anlagen", s["anlagen"], "summe"), ("leistung", s["kwp"], "summe"),
                                         ("leistung_je_anlage", pv["kennzahlen"]["kwp"], "lage"),
                                         ("speicher", s["speicher_kwh"], "summe"),
                                         ("speicher_je_anlage", s["speicher_kwh_median"], "lage"),
                                         *((f"ausstattung_{n}", f, "anteil") for n, f in lage["ausstattung"].items())):
            anlagen[(kennzahl, art, gruppe)] = (form, form_art)
    for jahr in jahre:
        z = monat_je_jahr[jahr]
        b = await routen("balkonkraftwerk", z=z)
        setze("balkonkraftwerk_erzeugung", "alle", None, (b["erzeugung_je_monat"] or {}).get("monate", []))
        for teil, kennzahl in (("balkon", "balkonkraftwerk_ertrag_je_kwp"), ("dach", "dach_ertrag_je_kwp")):
            setze(kennzahl, "alle", None, [{"monat": x["monat"], **x[teil]}
                                          for x in (b["balkon_gegen_dach"] or {}).get("monate", [])])
        sp = await routen("speicher", z=z)
        setze("speicher_wirkungsgrad", "alle", None, sp["je_monat"]["wirkungsgrad"]["monate"])
        setze("speicher_vollzyklen", "alle", None, sp["je_monat"]["zyklen"]["monate"])
        for linie in sp["autarkie_nach_speicher"]["linien"]:
            setze(f"autarkie_speicher_je_kwp_{linie['klasse']}", "alle", None, linie["monate"])
        wp = await routen("waermepumpe", z=z)
        setze("waermepumpe_arbeitszahl", "alle", None, wp["arbeitszahl_je_monat"]["monate"])
        setze("waermepumpe_strom", "alle", None, wp["strom_je_monat"]["monate"])
        em = await routen("emobilitaet", z=z)
        setze("wallbox_pv_anteil", "alle", None, em["pv_anteil_wallbox_je_monat"]["monate"])
        setze("eauto_verbrauch_je_100km", "alle", None, em["verbrauch_je_monat"]["monate"])
        setze("wallbox_ladevorgaenge", "alle", None, em["ladevorgaenge_je_monat"]["ladevorgaenge"]["monate"])
        setze("wallbox_energie_je_ladevorgang", "alle", None,
              em["ladevorgaenge_je_monat"]["energie_je_ladevorgang"]["monate"])
    return {"monate": monate, "jahresertrag": jahresertrag, "anlagen": anlagen}


def _schluessel(datei: str, z: dict) -> tuple:
    return (z["kennzahl"], z["gruppenart"], z["gruppe"], *((z["monat"],) if datei == "monate" else ()))


def werte_pruefen(datei: str, zeilen: list[dict], erwartet: dict, fehler: list[str]) -> int:
    """Jede Zeile gegen ihre Zelle, jede Zelle mit Wert gegen ihre Zeile (beide Richtungen)."""
    gesehen = set()
    for z in zeilen:
        k = _schluessel(datei, z)
        gesehen.add(k)
        form, art = erwartet.get(k, (None, "lage"))
        if not _gleich(z, form, art):
            fehler.append(f"export {datei} {k}: Zeile {z} ≠ Route {form}")
    for k, (form, art) in erwartet.items():
        traegt = "wert" in (form["lage"] if art == "jahresertrag" else form)
        if traegt and k not in gesehen:
            fehler.append(f"export {datei} {k}: die Route zeigt einen Wert, die Datei hat keine Zeile")
    return len(zeilen)


def gestalt_pruefen(datei: str, zeilen: list[dict], gruppen_: set, mindestgruppe: int, fehler: list[str]) -> int:
    """Gruppen nur aus der Filterzeile (keine «übrige», keine Verbindung), Anlagenzahl ab der Mindestgruppe."""
    for z in zeilen:
        if (z["gruppenart"], z["gruppe"]) not in gruppen_:
            fehler.append(f"export {datei}: Gruppe außerhalb der Filterzeile ({z['gruppenart']}, {z['gruppe']})")
        if not isinstance(z["anlagen"], int) or z["anlagen"] < mindestgruppe:
            fehler.append(f"export {datei}: Zeile ohne Anlagenzahl ab der Mindestgruppe {_schluessel(datei, z)}")
    return len(zeilen)


def kennungen_zaehlen(texte: list[str], kennungen: list[str]) -> int:
    return sum(t.count(k) for t in texte for k in kennungen)


def _eigene_zaehlung(daten, opt: dict, markiert: dict[str, list[str]]) -> dict[str, dict[str, int]]:
    """Zeilen je Gruppenart aus SQL: Monat × Gruppe mit einer Anlage mit Ertrag (und kWp über null) bzw. mit Ertrag und
    Soll über null (ab dem ersten wählbaren Monat bis zum jüngsten), Gruppen mit Jahresertrag, Gruppen mit Anlage."""
    from dz.gruppen import GROESSE

    klasse_je_roh = {roh: g for g, rohe in markiert.items() for roh in rohe}
    regionen = {r for r in opt["regionen"] if r != "uebrige"}
    erster, juengster = monat_aus(opt["monate"][0]), monat_aus(opt["monate"][-1])

    def gruppen_von(a) -> list[tuple[str, str | None]]:
        aus = [("alle", None)]
        if a.region in regionen:
            aus.append(("region", a.region))
        aus.append(("groesse", klasse_je_roh[GROESSE.spanne(GROESSE.index(a.kwp), GROESSE.index(a.kwp)).schluessel]))
        return aus

    ertrag, soll = set(), set()
    for (aid, m), (e, s, _) in daten.monate.items():
        a = daten.anlagen[aid]
        if e is None:
            continue
        for gr in gruppen_von(a):
            if a.kwp > 0:
                ertrag.add((m, gr))
            if s is not None and s > 0 and erster <= m <= juengster:
                soll.add((m, gr))
    je = {gr for aid in daten.jahresertrag for gr in gruppen_von(daten.anlagen[aid])}
    mit_anlage = {gr for a in daten.anlagen.values() for gr in gruppen_von(a)}

    def je_art(menge, gruppe=lambda x: x) -> dict[str, int]:
        aus = {"alle": 0, "region": 0, "groesse": 0}
        for x in menge:
            aus[gruppe(x)[0]] += 1
        return aus

    return {"ertrag_je_kwp": je_art(ertrag, lambda x: x[1]), "ertrag_gegen_soll": je_art(soll, lambda x: x[1]),
            "jahresertrag_je_kwp": je_art(je), "anlagen": je_art(mit_anlage)}


def zahlen_pruefen(dateien: dict[str, list[dict]], eigen: dict, fehler: list[str]) -> dict[str, dict[str, int]]:
    ist = {}
    for datei, kennzahl in (("monate", "ertrag_je_kwp"), ("monate", "ertrag_gegen_soll"),
                            ("jahresertrag", "jahresertrag_je_kwp"), ("anlagen", "anlagen")):
        zahl = {"alle": 0, "region": 0, "groesse": 0}
        for z in dateien[datei]:
            if z["kennzahl"] == kennzahl:
                zahl[z["gruppenart"]] += 1
        ist[kennzahl] = zahl
        if zahl != eigen[kennzahl]:
            fehler.append(f"export {datei} {kennzahl}: Zeilen je Gruppenart {zahl}, eigene Zählung {eigen[kennzahl]}")
    return ist


async def _kennungen(engine) -> list[str]:
    from sqlalchemy import select

    from models import Anlage

    async with engine.connect() as conn:
        return [k for (k,) in (await conn.execute(select(Anlage.anlage_hash))).all() if k]


async def pruefen(client, engine, zaehlung, erwartung, pfad: str) -> list[str]:
    from api import dz_export

    fehler: list[str] = []
    basis = f"/{pfad}/api/dz/export"
    routen = _Routen(client, pfad)
    start = await routen("lage")   # der Bestand ist geladen, bevor die erste Datei gerechnet wird
    opt, mindestgruppe = start["filter"]["optionen"], start["kopf"]["mindestgruppe"]

    dateien: dict[str, list[dict]] = {}
    texte: list[str] = []
    sekunden: dict[str, tuple[float, float]] = {}
    for name in dz_export.DATEIEN:
        ab = time.monotonic()
        roh_csv = await client.get(f"{basis}/{name}.csv")
        erste = time.monotonic() - ab
        ab = time.monotonic()
        roh_json = await client.get(f"{basis}/{name}.json")
        sekunden[name] = (erste, time.monotonic() - ab)
        if roh_csv.status_code != 200 or roh_json.status_code != 200:
            fehler.append(f"export {name}: Status {roh_csv.status_code}/{roh_json.status_code}")
            continue
        if erste > GRENZE_S:
            fehler.append(f"export {name}: erste Rechnung {erste:.1f} s, über {GRENZE_S:.0f} s")
        if roh_csv.headers.get("x-robots-tag") != "noindex, nofollow":
            fehler.append(f"export {name}: Kopfzeile der Vorschau fehlt")
        kommentar, spalten, zeilen = _csv_zeilen(roh_csv.content)
        js = roh_json.json()
        if not kommentar.startswith("# Quelle: eedc Community, energy.raunet.eu · Lizenz: CC BY 4.0") \
                or f"Stand: {js['stand']}" not in kommentar or spalten != js["spalten"]:
            fehler.append(f"export {name}: Kopfzeile oder Spalten")
        if js["zeilen"] != zeilen:
            fehler.append(f"export {name}: CSV und JSON tragen verschiedene Zeilen")
        dateien[name] = zeilen
        texte += [roh_csv.content.decode("utf-8"), roh_json.text]
    if len(dateien) != len(dz_export.DATEIEN):
        return fehler

    erwartet = await _erwartet(routen, opt)
    gruppen_ = {("alle", None), *(("region", r) for r in opt["regionen"] if r != "uebrige"),
                *(("groesse", k["g"]) for k in opt["groessen"])}
    zahl = {"werte": 0, "gestalt": 0}
    for name, zeilen in dateien.items():
        zahl["werte"] += werte_pruefen(name, zeilen, erwartet[name], fehler)
        zahl["gestalt"] += gestalt_pruefen(name, zeilen, gruppen_, mindestgruppe, fehler)
    zellen = sum(len(e) for e in erwartet.values())

    # Spalten aus Anlagen der Monatstabelle von «Prognose und Wetter»: Regionen mit Reihe, die zwei jüngsten Jahre.
    wetter_zellen = 0
    wetter = await routen("wetter")
    monat_je_jahr = {monat_aus(m)[0]: m for m in opt["monate"]}
    for r in wetter["filter"]["optionen"]["regionen"]:
        for jahr in sorted(monat_je_jahr)[-2:]:
            for zelle in (await routen("wetter", z=monat_je_jahr[jahr], r=r))["monate"]:
                for spalte in ("ertrag_je_kwp", "ertrag_gegen_soll"):
                    wetter_zellen += 1
                    k = (spalte, "region", r, zelle["monat"])
                    zeile = next((z for z in dateien["monate"] if _schluessel("monate", z) == k), None)
                    if (zeile is None) != ("wert" not in zelle[spalte]) or (
                            zeile is not None and not _gleich(zeile, zelle[spalte], "lage")):
                        fehler.append(f"export monate {k}: Monatstabelle «Prognose und Wetter» {zelle[spalte]}")

    daten = await laden(engine, zaehlung._jetzt_index())
    markiert = {k["g"]: (await routen("photovoltaik", g=k["g"]))["anlagengroesse"]["markiert"] for k in opt["groessen"]}
    eigen = _eigene_zaehlung(daten, opt, markiert)
    ist = zahlen_pruefen(dateien, eigen, fehler)
    kennungen = await _kennungen(engine)
    treffer = kennungen_zaehlen(texte, kennungen)
    if treffer:
        fehler.append(f"export: {treffer} Treffer einer Kennung im Text der Dateien")

    gegen = _gegenproben(dateien, erwartet, gruppen_, mindestgruppe, eigen, texte, kennungen)
    for name, erkannt in gegen:
        if not erkannt:
            fehler.append(f"Gegenprobe offene Daten «{name}»: der gestellte Fehler wird nicht erkannt")

    print(f"dz offene daten: {len(routen.antworten)} Aufrufe der Seiten-Routen, {zellen} Zellen der Routen, "
          f"{zahl['werte']} Zeilen gegen die Route (beide Richtungen), {zahl['gestalt']} Zeilen in der Gestalt, "
          f"{wetter_zellen} Zellen der Monatstabelle «Prognose und Wetter», {len(kennungen)} Kennungen in "
          f"{len(texte)} Dateien gesucht ({treffer} Treffer); {len(fehler)} Fehler")
    for name in dateien:
        arten = {a: sum(1 for z in dateien[name] if z["gruppenart"] == a) for a in ("alle", "region", "groesse")}
        print(f"  {name}: {len(dateien[name])} Zeilen ({' · '.join(f'{a} {n}' for a, n in arten.items())}); "
              f"erste Rechnung {sekunden[name][0]:.2f} s, aus dem Puffer {sekunden[name][1]:.3f} s")
    print("  Zeilen je Gruppenart gegen die eigene Zählung: " + " · ".join(
        f"{k} {ist[k]['alle']}/{ist[k]['region']}/{ist[k]['groesse']}" for k in ist))
    print("  Gegenproben (gestellter Fehler erkannt): " + " · ".join(f"{n} {'ja' if a else 'NEIN'}" for n, a in gegen))
    return fehler


def _gegenproben(dateien, erwartet, gruppen_, mindestgruppe, eigen, texte, kennungen) -> list[tuple[str, bool]]:
    """Je Prüfung ein gestellter Fehler an einer Kopie der Zeilen."""
    ergebnis = []

    def erkannt(pruefung) -> bool:
        f: list[str] = []
        pruefung(f)
        return bool(f)

    monate = dateien["monate"]
    verschoben = copy.deepcopy(monate)
    verschoben[0]["median"] = verschoben[0]["median"] + 0.1
    ergebnis.append(("Wert verschoben", erkannt(lambda f: werte_pruefen("monate", verschoben, erwartet["monate"], f))))
    ohne = copy.deepcopy(dateien["jahresertrag"])[1:]
    ergebnis.append(("Zeile fehlt gegen die Route",
                     erkannt(lambda f: werte_pruefen("jahresertrag", ohne, erwartet["jahresertrag"], f))))
    viertel = copy.deepcopy(dateien["anlagen"])
    zeile = next(z for z in viertel if z["kennzahl"] == "leistung_je_anlage" and z["unteres_viertel"] is not None)
    zeile["unteres_viertel"] = None
    ergebnis.append(("Viertel fehlt", erkannt(lambda f: werte_pruefen("anlagen", viertel, erwartet["anlagen"], f))))
    leer = copy.deepcopy(dateien["jahresertrag"])
    null = next((z for z in leer if z["hochgerechnet"] == 0), leer[0])
    null["hochgerechnet"] = None
    ergebnis.append(("hochgerechnet leer statt 0",
                     erkannt(lambda f: werte_pruefen("jahresertrag", leer, erwartet["jahresertrag"], f))))
    weniger = {**dateien, "monate": [z for z in monate if not (z["kennzahl"] == "ertrag_je_kwp"
                                                                and z["gruppenart"] == "groesse")][1:]}
    ergebnis.append(("Zeilenzahl", erkannt(lambda f: zahlen_pruefen(weniger, eigen, f))))
    region = next(z["gruppe"] for z in monate if z["gruppenart"] == "region")
    klasse = next(z["gruppe"] for z in monate if z["gruppenart"] == "groesse")
    gestellt = [dict(monate[0], gruppenart="region", gruppe=f"{region} {klasse}"),
                dict(monate[0], gruppenart="region", gruppe="uebrige"), dict(monate[0], anlagen=0)]
    for name, z in zip(("Region und Größe zugleich", "Zeile «übrige»", "Zeile ohne Anlage"), gestellt):
        ergebnis.append((name, erkannt(lambda f, z=z: gestalt_pruefen("monate", [z], gruppen_, mindestgruppe, f))))
    ergebnis.append(("Kennung im Text", kennungen_zaehlen([texte[0] + kennungen[0]], kennungen) == 1))
    return ergebnis
