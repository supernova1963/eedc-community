"""Nachmessung der Route «Photovoltaik» an der Kopie (Schritt A3) — gerufen aus ``python -m tools.dz_nachmessung dz``.

Raster: Zeiträume × (Regionen + Größen), Region × Größe nur für die Vorgabe und «12 Monate» (Schritt A5b ausgedünnt). Von
``z`` hängen nur der beste und der schwächste Monat ab, und zwar nur über das Jahr des Zeitraums; deshalb steht je Jahr
ein Zeitraum im Raster (der jüngste Monat, «12 Monate», jedes wählbare Jahr, «Gesamt»), nicht jeder Monat — die Monate
eines Jahres ergäben dieselben Flächen wie das Jahr.

Prüfungen je Antwort, je mit einem gestellten Fehler (:func:`_gegenproben`): kein Wert unter der Mindestgruppe, kein
Quartil unter ``QUARTILE_AB``, kein Schlüssel «max»/«min» (``_form_pruefen``) · keine nackte Anlagenzahl
(``_nackt_pruefen``) · jede Anlagenzahl jeder Fläche gegen die eigene Zählung (``dz_nachmessung_seiten``) · Zeitraum-Ende
(``_ende_pruefen``) · die eingeschränkte Auswahl Region × Größe (``auswahl_pruefen``, Schritt A5b) · Stichprobe Median und
Durchschnitt der Quote gegen Soll je Monat gegen SQL (ganze Community und je Region).
"""

from __future__ import annotations

import copy

from tools.dz_nachmessung_seiten import (
    STELLEN_QUOTE, Daten, laden, monat_aus, ohne_zusammenlegung, saeulen, saeulen_pruefen, text, vergleich, wert_pruefen,
    zwischenrundung,
)


def _ausrichtungen() -> tuple[str, ...]:
    import typing

    from schemas import AnlageSubmitInput

    return typing.get_args(AnlageSubmitInput.model_fields["ausrichtung"].annotation)


class _Pv:
    """Eigene Zählungen je Gruppe, einmal je (Regionen, Klassen) vorbereitet."""

    def __init__(self, daten: Daten, ende: tuple[int, int], erster: tuple[int, int]):
        self.d = daten
        self.ende = ende
        self.erster = erster
        self.quote_monat: dict = {}
        for (aid, m), (e, s, _) in daten.monate.items():
            if e is not None and s is not None and s > 0:
                self.quote_monat.setdefault(m, set()).add(aid)
        self.ertrag_monat: dict = {}
        for (aid, m), (e, _, _) in daten.monate.items():
            if e is not None and daten.anlagen[aid].kwp > 0:
                self.ertrag_monat.setdefault(m, set()).add(aid)
        self.quote_jahr: dict = {}
        for jahr in range(erster[0], ende[0] + 1):
            monate = [(jahr, m) for m in range(1, 13) if (jahr, m) <= ende]
            # Bau-Konzept §2 Regel 20: jede Anlage mit mindestens einem Monat mit Ertrag und Soll über null im Jahr.
            self.quote_jahr[jahr] = (monate, set().union(*[self.quote_monat.get(m, set()) for m in monate]))


def _gruppe(daten: Daten, regionen, klassen) -> list:
    from dz.gruppen import GROESSE

    return [a for a in daten.anlagen.values()
            if (regionen is None or a.region in regionen)
            and (klassen is None or klassen[0] <= GROESSE.index(a.kwp) <= klassen[1])]


def _anlagenzahlen(d: dict, r, g, pv: _Pv, e, fehler: list[str]) -> int:
    from dz import gruppen

    regionen, klassen = e.filter_zellen(r, g)
    gruppe = _gruppe(pv.d, regionen, klassen)
    ids = {a.id for a in gruppe}
    n = vergleich(len(gruppe), d["filter"]["anlagen"], "filter.anlagen", fehler)
    kz = d["kennzahlen"]
    je = {a.id: pv.d.jahresertrag[a.id] for a in gruppe if a.id in pv.d.jahresertrag}
    n += vergleich(len(je), kz["jahresertrag"]["lage"], "kennzahlen.jahresertrag", fehler)
    n += vergleich(sum(1 for _, h in je.values() if h), kz["jahresertrag"]["davon_hochgerechnet"],
                   "kennzahlen.davon_hochgerechnet", fehler)
    n += vergleich(sum(1 for a in gruppe if a.kwp > 0), kz["kwp"], "kennzahlen.kwp", fehler)
    n += vergleich(sum(1 for a in gruppe if a.neigung_grad is not None), kz["neigung_grad"], "kennzahlen.neigung", fehler)
    ausrichtungen = _ausrichtungen()
    zaehl = {x: sum(1 for a in gruppe if a.ausrichtung == x) for x in ausrichtungen}
    haeufigste = max(ausrichtungen, key=lambda x: (zaehl[x], -ausrichtungen.index(x)))
    n += vergleich(zaehl[haeufigste], kz["haeufigste_ausrichtung"], "kennzahlen.haeufigste_ausrichtung", fehler)
    if "wert" in kz["haeufigste_ausrichtung"] and kz["haeufigste_ausrichtung"].get("ausrichtung") != haeufigste:
        fehler.append("kennzahlen.haeufigste_ausrichtung: andere Ausrichtung als die eigene Zählung")
    jahr = d["ertrag_gegen_soll"]["jahr"]
    for name in ("bester_monat", "schwaechster_monat"):
        for flaeche, menge in ((kz, pv.ertrag_monat), (d["ertrag_gegen_soll"], pv.quote_monat)):
            zelle = flaeche[name]
            if zelle is None:
                continue
            m = monat_aus(zelle["monat"])
            if m[0] != jahr or m > pv.ende:
                fehler.append(f"{name} {zelle['monat']}: nicht im Jahr {jahr} bis zum Ende")
            n += vergleich(len(menge.get(m, set()) & ids), zelle, name, fehler)
    n += saeulen_pruefen(saeulen(gruppen.JAHRESERTRAG, [w for w, _ in je.values()]),
                         d["verteilung_jahresertrag"]["klassen"], "verteilung_jahresertrag", fehler)
    for zeile in d["nach_ausrichtung"]:
        n += vergleich(sum(1 for aid in je if pv.d.anlagen[aid].ausrichtung == zeile["ausrichtung"]), zeile,
                       f"nach_ausrichtung.{zeile['ausrichtung']}", fehler)
    if [z_["ausrichtung"] for z_ in d["nach_ausrichtung"]] != list(ausrichtungen):
        fehler.append("nach_ausrichtung: andere Zeilen als die Werteliste")
    erwartet_monate, m = [], pv.erster
    while m <= monat_aus(d["kopf"]["juengster_monat"]):
        erwartet_monate.append(text(m))
        m = (m[0] + 1, 1) if m[1] == 12 else (m[0], m[1] + 1)
    if [z_["monat"] for z_ in d["ertrag_gegen_soll"]["monate"]] != erwartet_monate:
        fehler.append("ertrag_gegen_soll.monate: andere Monate")
    for zelle in d["ertrag_gegen_soll"]["monate"]:
        n += vergleich(len(pv.quote_monat.get(monat_aus(zelle["monat"]), set()) & ids), zelle,
                       f"soll.{zelle['monat']}", fehler)
    for zeile in d["ertrag_gegen_soll"]["jahre"]:
        monate, mit_quote = pv.quote_jahr.get(zeile["jahr"], ([], set()))
        if not monate or zeile.get("bis") != text(monate[-1]):
            fehler.append(f"soll.jahr {zeile['jahr']}: bis {zeile.get('bis')}")
        n += vergleich(len(mit_quote & ids), zeile, f"soll.jahr {zeile['jahr']}", fehler)
    nur_region = [a.kwp for a in _gruppe(pv.d, regionen, None) if a.kwp > 0]
    erwartet = saeulen(gruppen.GROESSE, nur_region)
    n += saeulen_pruefen(erwartet, d["anlagengroesse"]["klassen"], "anlagengroesse", fehler)
    markiert = [] if klassen is None else [k for i, (k, _) in enumerate(erwartet) if klassen[0] <= i <= klassen[1]]
    if d["anlagengroesse"]["markiert"] != markiert:
        fehler.append(f"anlagengroesse.markiert {d['anlagengroesse']['markiert']} gegen {markiert}")
    jahre = [a.installation_jahr for a in pv.d.anlagen.values() if a.installation_jahr is not None]
    reihe_j = gruppen.jahresreihe(min(jahre), max(jahre))
    mit_jahr = {aid: w for aid, w in je.items() if pv.d.anlagen[aid].installation_jahr is not None}
    erwartet_j = saeulen(reihe_j, [pv.d.anlagen[aid].installation_jahr for aid in mit_jahr], nur_mit_anlage=True)
    zeilen = d["nach_inbetriebnahme"]
    ohne_zusammenlegung(zeilen, "nach_inbetriebnahme", fehler)
    if [k for k, _ in erwartet_j] != [z_["klasse"] for z_ in zeilen] or any(
            z_["name"] != z_["klasse"] for z_ in zeilen):
        fehler.append("nach_inbetriebnahme: andere Zeilen als die eigene Liste je Jahr mit Anlage")
    else:
        for (k, anzahl), zeile in zip(erwartet_j, zeilen):
            drin = [h for aid, (_, h) in mit_jahr.items() if str(pv.d.anlagen[aid].installation_jahr) == k]
            n += vergleich(anzahl, zeile["lage"], f"nach_inbetriebnahme.{k}", fehler)
            n += vergleich(sum(drin), zeile["davon_hochgerechnet"], f"nach_inbetriebnahme.{k}.hochgerechnet", fehler)
    return n


async def _quote_sql(engine, regionen, jetzt_index: int) -> dict:
    """Median (``percentile_cont``) und Durchschnitt (``avg``) der Quote gegen Soll je Monat, direkt in SQL."""
    from sqlalchemy import func, select

    from models import Anlage, Monatswert

    quote = 100.0 * Monatswert.ertrag_kwh / Monatswert.soll_ertrag_kwh
    mi = Monatswert.jahr * 12 + Monatswert.monat - 1
    q = (select(Monatswert.jahr, Monatswert.monat, func.percentile_cont(0.5).within_group(quote), func.avg(quote))
         .join(Anlage, Anlage.id == Monatswert.anlage_id)
         .where(Monatswert.soll_ertrag_kwh > 0, Monatswert.ertrag_kwh.isnot(None), mi < jetzt_index)
         .group_by(Monatswert.jahr, Monatswert.monat))
    if regionen is not None:
        q = q.where(Anlage.region.in_(sorted(regionen)))
    async with engine.connect() as conn:
        return {(j, m): (float(med), float(mit)) for j, m, med, mit in (await conn.execute(q)).all()}


async def pruefen(client, engine, zaehlung, erwartung, routen: str) -> list[str]:
    from tools.dz_nachmessung import _ende_pruefen, _form_pruefen, _nackt_pruefen, auswahl_pruefen, raster

    basis = f"{routen}/photovoltaik"
    daten = await laden(engine, zaehlung._jetzt_index())
    start = (await client.get(basis)).json()
    opt = start["filter"]["optionen"]
    pv = _Pv(daten, erwartung.ende[2], monat_aus(opt["monate"][0]))
    zs = [None, "12m", *opt["jahre"], "gesamt"]
    rs = [None, *opt["regionen"]]
    gs = [None, *(k["g"] for k in opt["groessen"])]
    fehler: list[str] = []
    antworten: dict = {}
    zahl = dict.fromkeys(("werte", "anlagenzahlen", "nackt", "ende", "sql", "auswahl", "rg"), 0)
    rg_zs = [None, "12m"]
    for z, r, g in raster(zs, rs, gs, rg_zs):
        if True:
            if True:
                params = {k: v for k, v in (("z", z), ("r", r), ("g", g)) if v is not None}
                antwort = await client.get(basis, params=params)
                if antwort.status_code != 200 or "x-robots-tag" in antwort.headers:
                    fehler.append(f"photovoltaik {params}: Status {antwort.status_code} oder Kopfzeile")
                    continue
                d = antwort.json()
                antworten[(z, r, g)] = d
                vorher = len(fehler)
                zahl["werte"] += _form_pruefen(d, "", fehler)
                zahl["nackt"] += _nackt_pruefen(d, fehler)
                zahl["ende"] += _ende_pruefen(d, erwartung, fehler)
                zahl["anlagenzahlen"] += _anlagenzahlen(d, r, g, pv, erwartung, fehler)
                zahl["auswahl"] += auswahl_pruefen(d, r, g, erwartung, fehler)
                zahl["rg"] += r is not None and g is not None
                for i in range(vorher, len(fehler)):
                    fehler[i] = f"photovoltaik {params} {fehler[i]}"
    # Stichprobe gegen SQL: Quote gegen Soll je Monat, ohne Filter und je Region (Vorgabe-Zeitraum).
    for r in rs:
        regionen, _ = erwartung.filter_zellen(r, None)
        sql = await _quote_sql(engine, regionen, zaehlung._jetzt_index())
        for zelle in antworten[(None, r, None)]["ertrag_gegen_soll"]["monate"]:
            median, mittel = sql.get(monat_aus(zelle["monat"]), (None, None))
            zahl["sql"] += wert_pruefen(zelle, median, mittel, STELLEN_QUOTE, f"photovoltaik r={r} soll.{zelle['monat']}",
                                        fehler, genau=True)
    gegen = await _gegenproben(antworten, pv, erwartung, engine, zaehlung)
    for name, an in gegen:
        if not an:
            fehler.append(f"Gegenprobe Photovoltaik «{name}»: der gestellte Fehler wird nicht erkannt")
    print(f"dz photovoltaik: {len(antworten)} Aufrufe ({len(zs)} Zeiträume × ({len(rs)} Regionen + {len(gs) - 1} Größen); "
          f"Region × Größe {zahl['rg']} Aufrufe über {[z or 'Vorgabe' for z in rg_zs]}), "
          f"{zahl['werte']} Werte in der Form, {zahl['anlagenzahlen']} Anlagenzahlen gegen die eigene Zählung, "
          f"Auswahl Region × Größe {zahl['auswahl']} Kombinationen gegen SQL, "
          f"{zahl['nackt']} nackte Anlagenzahlen, Zeitraum-Ende {zahl['ende']} Antworten, Quote gegen Soll "
          f"{zahl['sql']} Monatszellen (Median und Durchschnitt) gegen SQL; {len(fehler)} Fehler")
    print("  Gegenproben (gestellter Fehler erkannt): " + " · ".join(f"{n} {'ja' if a else 'NEIN'}" for n, a in gegen))
    _zaehlen(antworten)
    return fehler


def _zaehlen(antworten: dict) -> None:
    """Je Fläche: gezeigte Werte und Werte unter der Mindestgruppe (nur Anzahlen) — ohne Filter und über das Raster."""
    flaechen = ("kennzahlen", "verteilung_jahresertrag", "nach_ausrichtung", "ertrag_gegen_soll", "anlagengroesse",
                "nach_inbetriebnahme")

    def zaehle(obj, aus):
        if isinstance(obj, dict):
            if "status" in obj:
                aus[0 if "wert" in obj else 1] += 1
            for v in obj.values():
                zaehle(v, aus)
        elif isinstance(obj, list):
            for v in obj:
                zaehle(v, aus)

    for name in flaechen:
        ohne, raster = [0, 0], [0, 0]
        zaehle(antworten[(None, None, None)][name], ohne)
        for d in antworten.values():
            zaehle(d[name], raster)
        print(f"  {name}: ohne Filter {ohne[0]} gezeigt / {ohne[1]} ohne Wert; Raster {raster[0]} / {raster[1]}")


async def _gegenproben(antworten: dict, pv: _Pv, e, engine, zaehlung) -> list[tuple[str, bool]]:
    from tools.dz_nachmessung import _ende_pruefen, _form_pruefen, _nackt_pruefen

    ergebnis = []
    k = (None, None, None)
    d = antworten[k]

    def probe(name, pruefung):
        f: list[str] = []
        pruefung(f)
        ergebnis.append((name, bool(f)))

    from dz.gruppen import MINDESTGRUPPE, QUARTILE_AB

    a = copy.deepcopy(d)
    a["kennzahlen"]["neigung_grad"]["n"] = MINDESTGRUPPE - 1
    probe("kein Wert unter der Mindestgruppe", lambda f: _form_pruefen(a, "", f))
    b = copy.deepcopy(d)
    b["kennzahlen"]["kwp"]["n"] = QUARTILE_AB - 1
    probe("kein Quartil unter QUARTILE_AB", lambda f: _form_pruefen(b, "", f))
    c = copy.deepcopy(d)
    c["kennzahlen"]["max_kwp"] = 43.2
    probe("kein Höchstwert", lambda f: _form_pruefen(c, "", f))
    nk = copy.deepcopy(d)
    nk["filter"]["anlagen"] = 2
    probe("nackte Anlagenzahl", lambda f: _nackt_pruefen(nk, f))
    gezeigt = next(i for i, s_ in enumerate(d["verteilung_jahresertrag"]["klassen"]) if "n" in s_)
    for name, pfad in (("Anlagenzahl Verteilung", ("verteilung_jahresertrag", "klassen", gezeigt)),
                       ("Anlagenzahl Ausrichtung", ("nach_ausrichtung", 0)),
                       ("Anlagenzahl Soll je Jahr", ("ertrag_gegen_soll", "jahre", -1)),
                       ("Anlagenzahl Inbetriebnahme", ("nach_inbetriebnahme", -1, "lage"))):
        x = copy.deepcopy(d)
        ziel = x
        for teil in pfad:
            ziel = ziel[teil]
        ziel["n"] += 1
        probe(name, lambda f, x=x: _anlagenzahlen(x, None, None, pv, e, f))
    # Feste Reihe (Schritt A6): ein leerer Platz fehlt bzw. zwei Plätze sind zur Spanne zusammengelegt; eine leere Zeile
    # in der Liste je Jahr.
    kl, dl = next((k_, v) for k_, v in antworten.items()
                  if any("n" not in s_ for s_ in v["verteilung_jahresertrag"]["klassen"]))
    fl = copy.deepcopy(dl)
    fl["verteilung_jahresertrag"]["klassen"] = [s_ for s_ in fl["verteilung_jahresertrag"]["klassen"] if "n" in s_]
    probe("feste Reihe: leerer Platz fehlt", lambda f: _anlagenzahlen(fl, kl[1], kl[2], pv, e, f))
    zl = copy.deepcopy(d)
    zl["anlagengroesse"]["klassen"][0:2] = [{"klasse": "bis-7", "name": "bis 7 kWp", "status": "zusammengelegt",
                                             "wert": 1, "n": 1}]
    probe("feste Reihe: zusammengelegt", lambda f: _anlagenzahlen(zl, None, None, pv, e, f))
    lz = copy.deepcopy(d)
    lz["nach_inbetriebnahme"].insert(0, {"klasse": "1990", "name": "1990", "lage": {"status": "unter_mindestgruppe"},
                                         "davon_hochgerechnet": {"status": "unter_mindestgruppe"}})
    probe("Zeilen-Liste: leere Zeile", lambda f: _anlagenzahlen(lz, None, None, pv, e, f))
    w = copy.deepcopy(d)
    zelle = next(z_ for z_ in w["ertrag_gegen_soll"]["monate"] if "wert" in z_)
    zelle["mittelwert"] += 1.0
    sql = await _quote_sql(engine, None, zaehlung._jetzt_index())
    probe("Quote gegen SQL", lambda f: wert_pruefen(zelle, *sql[monat_aus(zelle["monat"])], STELLEN_QUOTE, "probe", f,
                                                    genau=True))
    # Schritt A7: eine Zwischenrundung (erst eine Stelle, dann ganze Prozent) an einer Zelle, bei der sie etwas ändert.
    zr = copy.deepcopy(d)
    gestellt = None
    for z_ in zr["ertrag_gegen_soll"]["monate"]:
        roh = sql.get(monat_aus(z_["monat"]), (None, None))[0]
        if "wert" in z_ and roh is not None and zwischenrundung(roh, STELLEN_QUOTE) is not None:
            z_["wert"] = zwischenrundung(roh, STELLEN_QUOTE)
            gestellt = z_
            break
    if gestellt is not None:
        probe("Zwischenrundung Quote", lambda f: wert_pruefen(gestellt, *sql[monat_aus(gestellt["monat"])], STELLEN_QUOTE,
                                                              "probe", f, genau=True))
    else:
        ergebnis.append(("Zwischenrundung Quote: keine Zelle, an der sie etwas ändert", False))
    zk = next(kk for kk in antworten if kk[0] == "12m")
    zz = copy.deepcopy(antworten[zk])
    zz["filter"]["zeitraum"]["ohne_vorlaeufigen_monat"] = None if e.ende[1] else "2000-01"
    probe("Zeitraum-Ende", lambda f: _ende_pruefen(zz, e, f))
    return ergebnis
