"""Nachmessung der Route «Balkonkraftwerk» an der Kopie (Schritt A3) — gerufen aus ``python -m tools.dz_nachmessung dz``.

Raster: jeder Zeitraum (alle wählbaren Monate, «12 Monate», jedes Jahr, «Gesamt») × jede Klasse der Modulleistung
(ohne ``b`` und jede wählbare Klasse). Prüfungen je Antwort, je mit einem gestellten Fehler (:func:`_gegenproben`):
kein Wert unter der Mindestgruppe, kein Quartil unter ``QUARTILE_AB``, kein Schlüssel «max»/«min» · keine nackte Anlagenzahl · jede Anlagenzahl
jeder Fläche gegen die eigene Zählung · Zeitraum-Ende · die Summe über mehrere Monate gleich der Summe der
Ein-Monats-Summen derselben Klasse · Ein-Monats-Summen gegen eine eigene SQL-Summe · Median und Durchschnitt der
Erzeugung je Gerät je Monat gegen SQL (``percentile_cont``, ``avg``).
"""

from __future__ import annotations

import copy

from tools.dz_nachmessung_seiten import Daten, laden, monat_aus, saeulen, saeulen_pruefen, text, vergleich, wert_pruefen


def _monate(von: str, bis: str) -> list[tuple[int, int]]:
    a, b = monat_aus(von), monat_aus(bis)
    aus = []
    while a <= b:
        aus.append(a)
        a = (a[0] + 1, 1) if a[1] == 12 else (a[0], a[1] + 1)
    return aus


def _zurueck(m: tuple[int, int], k: int) -> tuple[int, int]:
    i = m[0] * 12 + m[1] - 1 - k
    return (i // 12, i % 12 + 1)


class _Bkw:
    def __init__(self, daten: Daten):
        from dz import gruppen

        self.d = daten
        self.mit = [a for a in daten.anlagen.values() if a.hat_bkw]
        self.reihe = gruppen.BALKONKRAFTWERK
        self.klassen = {k.schluessel: k for k in gruppen.zusammengelegte_reihe(
            self.reihe, [a.bkw_wp for a in self.mit if a.bkw_wp is not None and a.bkw_wp > 0])}
        self.bkw_monat: dict = {}
        self.ertrag_monat: dict = {}
        for (aid, m), (e_, _, b) in daten.monate.items():
            if b is not None:
                self.bkw_monat.setdefault(m, {})[aid] = b
            if e_ is not None:
                self.ertrag_monat.setdefault(m, set()).add(aid)

    def gruppe(self, b) -> list:
        if b is None:
            return self.mit
        k = self.klassen[b]
        return [a for a in self.mit if a.bkw_wp is not None and a.bkw_wp > 0 and k.enthaelt(self.reihe.index(a.bkw_wp))]


def _anlagenzahlen(d: dict, b, bk: _Bkw, e, fehler: list[str]) -> int:
    from dz import gruppen

    gruppe = bk.gruppe(b)
    ids = {a.id for a in gruppe}
    mit_modul = {a.id for a in gruppe if a.bkw_wp is not None and a.bkw_wp > 0}
    n = vergleich(len(gruppe), d["filter"]["anlagen"], "filter.anlagen", fehler)
    kz = d["kennzahlen"]
    n += vergleich(len(bk.mit), kz["anteil"], "kennzahlen.anteil", fehler)
    if kz["anteil"].get("von") not in (None, len(bk.d.anlagen)):
        fehler.append("kennzahlen.anteil.von")
    zr = d["filter"]["zeitraum"]
    monate = _monate(zr["von"], zr["bis"]) if zr["von"] else []
    gezaehlt = [m for m in monate if len(set(bk.bkw_monat.get(m, {})) & ids) >= gruppen.MINDESTGRUPPE]
    verschieden = set().union(*[set(bk.bkw_monat.get(m, {})) & ids for m in gezaehlt]) if gezaehlt else set()
    n += vergleich(len(verschieden), kz["erzeugt_kwh"], "kennzahlen.erzeugt_kwh", fehler)
    if "wert" in kz["erzeugt_kwh"] and (kz["erzeugt_kwh"]["monate_gezaehlt"] != len(gezaehlt)
                                       or kz["erzeugt_kwh"]["erster_monat"] != text(gezaehlt[0])):
        fehler.append("kennzahlen.erzeugt_kwh: gezählte Monate")
    # Bau-Konzept §2 Regel 20: jedes Gerät mit Erzeugung in mindestens einem Monat, Wert = Mittel je Monat über diese
    # Monate (je kWp Modulleistung: ÷ Modulleistung in kWp); auch bei «Gesamt» (dort ohne Vorjahr). Eigene Rechnung.
    for schluessel, nur_modul in (("erzeugung_je_geraet", False), ("ertrag_je_kwp", True)):
        if not monate:
            continue
        teile = [("zeitraum", monate)]
        if zr["art"] == "gesamt":
            if kz[schluessel]["vorjahr"] is not None:
                fehler.append(f"kennzahlen.{schluessel}.vorjahr bei gesamt")
        else:
            teile.append(("vorjahr", [_zurueck(m, 12) for m in monate]))
        for teil, ms in teile:
            basis = mit_modul if nur_modul else ids
            werte = []
            for aid in basis:
                je_monat = [bk.bkw_monat[m][aid] for m in ms if aid in bk.bkw_monat.get(m, {})]
                if je_monat:
                    mittel = sum(je_monat) / len(je_monat)
                    werte.append(mittel / (bk.d.anlagen[aid].bkw_wp / 1000) if nur_modul else mittel)
            pfad = f"kennzahlen.{schluessel}.{teil}"
            n += vergleich(len(werte), kz[schluessel][teil], pfad, fehler)
            if werte:
                import statistics

                n += wert_pruefen(kz[schluessel][teil], statistics.median(werte), statistics.fmean(werte), 1, pfad,
                                  fehler)
    for eintrag in d["erzeugung_je_monat"]["monate"] + d["erzeugung_je_monat"]["vorjahr_monate"]:
        m = monat_aus(eintrag["monat"])
        n += vergleich(len(set(bk.bkw_monat.get(m, {})) & ids), eintrag, f"erzeugung_je_monat.{eintrag['monat']}", fehler)
    dach = {a.id for a in bk.d.anlagen.values() if not a.hat_bkw and a.kwp > 0}
    for eintrag in d["balkon_gegen_dach"]["monate"]:
        m = monat_aus(eintrag["monat"])
        n += vergleich(len(set(bk.bkw_monat.get(m, {})) & mit_modul), eintrag["balkon"], f"balkon.{eintrag['monat']}",
                       fehler)
        n += vergleich(len(bk.ertrag_monat.get(m, set()) & dach), eintrag["dach"], f"dach.{eintrag['monat']}", fehler)
    verb = d["verbreitung_nach_region"]
    if [z_["region"] for z_ in verb["regionen"]] != list(e.regionen.gezeigt):
        fehler.append("verbreitung_nach_region: andere Regionen")
    zeilen = [(z_, {z_["region"]}) for z_ in verb["regionen"]]
    if verb["uebrige"]:
        zeilen.append((verb["uebrige"], set(e.regionen.im_rest)))
    ohne_wert = 0
    for zeile, regionen in zeilen:
        eigene = sum(1 for a in bk.mit if a.region in regionen)
        n += vergleich(eigene, zeile, f"verbreitung.{zeile['region']}", fehler)
        if "von" in zeile and zeile["von"] != sum(1 for a in bk.d.anlagen.values() if a.region in regionen):
            fehler.append(f"verbreitung.{zeile['region']}.von")
        if eigene < gruppen.MINDESTGRUPPE:
            ohne_wert += len(regionen - {gruppen.OHNE_ZUORDNUNG})
    # Teil 1 von A4: die Zahl der Regionen ohne Wert gegen die eigene Zählung (eine Zahl der Regionen, ohne «ohne
    # Zuordnung» wie im Kopf).
    n += 1
    if verb.get("regionen_ohne_wert") != ohne_wert:
        fehler.append(f"verbreitung.regionen_ohne_wert: {verb.get('regionen_ohne_wert')} gegen eigene Zählung {ohne_wert}")
    ng = d["nach_groesse"]
    n += saeulen_pruefen(saeulen(bk.reihe, [a.bkw_wp for a in bk.mit if a.bkw_wp is not None and a.bkw_wp > 0]),
                         ng["klassen"], "nach_groesse", fehler)
    n += vergleich(sum(1 for a in bk.mit if a.bkw_wp is None or a.bkw_wp <= 0), ng["ohne_angabe"], "ohne_angabe",
                   fehler)
    markiert = [] if b is None else [bk.reihe.spanne(i, i).schluessel
                                     for i in range(bk.klassen[b].von, bk.klassen[b].bis + 1)]
    if ng["markiert"] != markiert:
        fehler.append("nach_groesse.markiert")
    nur = sum(1 for a in gruppe if a.id in mit_modul and a.kwp <= round(a.bkw_wp / 1000, 1))
    aoz = d["allein_oder_zusaetzlich"]
    n += vergleich(nur, aoz["nur_balkonkraftwerk"], "nur_balkonkraftwerk", fehler)
    n += vergleich(len(mit_modul) - nur, aoz["zusaetzlich"], "zusaetzlich", fehler)
    n += vergleich(len(ids) - len(mit_modul), aoz["ohne_angabe"], "allein.ohne_angabe", fehler)
    return n


def _summen_pruefen(antworten: dict, fehler: list[str]) -> int:
    """Summe über mehrere Monate = Summe der gezeigten Ein-Monats-Summen derselben Klasse (Regel 14)."""
    geprueft = 0
    for (z, b), d in antworten.items():
        zr = d["filter"]["zeitraum"]
        if zr["art"] == "monat" or not zr["von"]:
            continue
        w = d["kennzahlen"]["erzeugt_kwh"]
        zellen = [antworten[(text(m), b)]["kennzahlen"]["erzeugt_kwh"] for m in _monate(zr["von"], zr["bis"])
                  if (text(m), b) in antworten]
        zellen = [c for c in zellen if "wert" in c]
        geprueft += 1
        if "wert" not in w:
            if zellen:
                fehler.append(f"balkonkraftwerk z={z} b={b}: Summe verborgen, Monatszellen gezeigt")
            continue
        if abs(w["wert"] - sum(c["wert"] for c in zellen)) > 0.05 * (len(zellen) + 1) + 1e-9 \
                or w["monate_gezaehlt"] != len(zellen):
            fehler.append(f"balkonkraftwerk z={z} b={b}: Summe über mehrere Monate gegen Ein-Monats-Summen")
    return geprueft


async def _sql(engine, jetzt_index: int) -> dict:
    """Je Monat über alle Anlagen mit Balkonkraftwerk: Summe, Median und Durchschnitt der Erzeugung — direkt in SQL."""
    from sqlalchemy import func, select

    from models import Anlage, Monatswert

    mi = Monatswert.jahr * 12 + Monatswert.monat - 1
    q = (select(Monatswert.jahr, Monatswert.monat, func.sum(Monatswert.bkw_erzeugung_kwh),
                func.percentile_cont(0.5).within_group(Monatswert.bkw_erzeugung_kwh), func.avg(Monatswert.bkw_erzeugung_kwh))
         .join(Anlage, Anlage.id == Monatswert.anlage_id)
         .where(Anlage.hat_balkonkraftwerk.is_(True), Monatswert.bkw_erzeugung_kwh.isnot(None), mi < jetzt_index)
         .group_by(Monatswert.jahr, Monatswert.monat))
    async with engine.connect() as conn:
        return {(j, m): (float(s), float(med), float(mit)) for j, m, s, med, mit in (await conn.execute(q)).all()}


def _werte_sql(d: dict, sql: dict, fehler: list[str]) -> int:
    n = 0
    zr = d["filter"]["zeitraum"]
    if zr["art"] == "monat" and "wert" in d["kennzahlen"]["erzeugt_kwh"]:
        n += 1
        summe = sql.get(monat_aus(zr["von"]), (None,))[0]
        if summe is None or abs(d["kennzahlen"]["erzeugt_kwh"]["wert"] - summe) > 0.05 + 1e-6:
            fehler.append(f"erzeugt_kwh {zr['von']}: weicht von der SQL-Summe ab")   # ohne Werte in der Ausgabe
    for eintrag in d["erzeugung_je_monat"]["monate"] + d["erzeugung_je_monat"]["vorjahr_monate"]:
        _, med, mit = sql.get(monat_aus(eintrag["monat"]), (None, None, None))
        n += wert_pruefen(eintrag, med, mit, 1, f"erzeugung_je_monat.{eintrag['monat']}", fehler)
    return n


async def pruefen(client, engine, zaehlung, erwartung, routen: str) -> list[str]:
    from tools.dz_nachmessung import _ende_pruefen, _form_pruefen, _nackt_pruefen

    basis = f"{routen}/balkonkraftwerk"
    daten = await laden(engine, zaehlung._jetzt_index())
    bk = _Bkw(daten)
    sql = await _sql(engine, zaehlung._jetzt_index())
    start = (await client.get(basis)).json()
    opt = start["filter"]["optionen"]
    zs = [*opt["monate"], "12m", *opt["jahre"], "gesamt"]
    bs = [None, *(k["b"] for k in opt["klassen"])]
    fehler: list[str] = []
    antworten: dict = {}
    zahl = dict.fromkeys(("werte", "anlagenzahlen", "nackt", "ende", "sql"), 0)
    for z in zs:
        for b in bs:
            params = {k: v for k, v in (("z", z), ("b", b)) if v is not None}
            antwort = await client.get(basis, params=params)
            if antwort.status_code != 200 or "x-robots-tag" in antwort.headers:
                fehler.append(f"balkonkraftwerk {params}: Status {antwort.status_code} oder Kopfzeile")
                continue
            d = antwort.json()
            antworten[(z, b)] = d
            vorher = len(fehler)
            zahl["werte"] += _form_pruefen(d, "", fehler)
            zahl["nackt"] += _nackt_pruefen(d, fehler)
            zahl["ende"] += _ende_pruefen(d, erwartung, fehler)
            zahl["anlagenzahlen"] += _anlagenzahlen(d, b, bk, erwartung, fehler)
            if b is None:
                zahl["sql"] += _werte_sql(d, sql, fehler)
            for i in range(vorher, len(fehler)):
                fehler[i] = f"balkonkraftwerk {params} {fehler[i]}"
    unbekannt = await client.get(basis, params={"b": "1-2"})
    if unbekannt.status_code != 422:
        fehler.append("balkonkraftwerk b=1-2: kein 422")
    summen = _summen_pruefen(antworten, fehler)
    gegen = _gegenproben(antworten, bk, erwartung, sql)
    for name, an in gegen:
        if not an:
            fehler.append(f"Gegenprobe Balkonkraftwerk «{name}»: der gestellte Fehler wird nicht erkannt")
    print(f"dz balkonkraftwerk: {len(antworten)} Aufrufe ({len(zs)} Zeiträume × {len(bs)} Klassen), {zahl['werte']} "
          f"Werte in der Form, {zahl['anlagenzahlen']} Anlagenzahlen gegen die eigene Zählung, {zahl['nackt']} nackte "
          f"Anlagenzahlen, Zeitraum-Ende {zahl['ende']} Antworten, {summen} Summen über mehrere Monate gegen ihre "
          f"Monatszellen, {zahl['sql']} Werte gegen SQL; {len(fehler)} Fehler")
    print("  Gegenproben (gestellter Fehler erkannt): " + " · ".join(f"{n} {'ja' if a else 'NEIN'}" for n, a in gegen))
    flaechen = ("kennzahlen", "erzeugung_je_monat", "balkon_gegen_dach", "verbreitung_nach_region", "nach_groesse",
                "allein_oder_zusaetzlich")

    def zaehle(obj, aus):
        if isinstance(obj, dict):
            if "status" in obj:
                aus[0 if "wert" in obj else 1] += 1
            for v in obj.values():
                zaehle(v, aus)
        elif isinstance(obj, list):
            for v in obj:
                zaehle(v, aus)

    vorgabe = antworten[(opt["monate"][-1], None)]
    for name in flaechen:
        ohne, raster = [0, 0], [0, 0]
        zaehle(vorgabe[name], ohne)
        for d in antworten.values():
            zaehle(d[name], raster)
        print(f"  {name}: ohne Filter {ohne[0]} gezeigt / {ohne[1]} ohne Wert; Raster {raster[0]} / {raster[1]}")
    return fehler


def _gegenproben(antworten: dict, bk: _Bkw, e, sql: dict) -> list[tuple[str, bool]]:
    from tools.dz_nachmessung import _ende_pruefen, _form_pruefen, _nackt_pruefen

    ergebnis = []

    def probe(name, pruefung):
        f: list[str] = []
        pruefung(f)
        ergebnis.append((name, bool(f)))

    km = next(k for k, d in antworten.items() if k[1] is None and d["filter"]["zeitraum"]["art"] == "monat"
              and "q1" in (d["kennzahlen"]["erzeugung_je_geraet"] or {}).get("zeitraum", {}))
    d = antworten[km]
    from dz.gruppen import MINDESTGRUPPE, QUARTILE_AB

    a = copy.deepcopy(d)
    a["kennzahlen"]["erzeugt_kwh"]["n"] = MINDESTGRUPPE - 1
    probe("kein Wert unter der Mindestgruppe", lambda f: _form_pruefen(a, "", f))
    q = copy.deepcopy(d)
    q["kennzahlen"]["erzeugung_je_geraet"]["zeitraum"]["n"] = QUARTILE_AB - 1
    probe("kein Quartil unter QUARTILE_AB", lambda f: _form_pruefen(q, "", f))
    h = copy.deepcopy(d)
    h["kennzahlen"]["hoechster_monatswert"] = {"wert": 1.0, "n": 1, "status": "ok"}
    probe("kein höchster Monatswert", lambda f: _form_pruefen(h, "", f))
    nk = copy.deepcopy(d)
    nk["kennzahlen"]["anteil"]["von"] = MINDESTGRUPPE - 1
    probe("nackte Anlagenzahl", lambda f: _nackt_pruefen(nk, f))
    fr = copy.deepcopy(d)
    fr["nach_groesse"]["klassen"][1:3] = [{"klasse": "ueber-800", "name": "über 800 Wp", "status": "zusammengelegt",
                                           "wert": 1, "n": 1}]
    probe("feste Reihe: zusammengelegt", lambda f: _anlagenzahlen(fr, None, bk, e, f))
    mk = copy.deepcopy(d)
    mk["nach_groesse"]["markiert"] = ["bis-800"]
    probe("feste Reihe: Markierung", lambda f: _anlagenzahlen(mk, None, bk, e, f))
    ro = copy.deepcopy(d)
    ro["verbreitung_nach_region"]["regionen_ohne_wert"] += 1
    probe("Regionen ohne Wert", lambda f: _anlagenzahlen(ro, None, bk, e, f))
    for name, pfad in (("Anlagenzahl Erzeugung je Monat", ("erzeugung_je_monat", "monate", -1)),
                       ("Anlagenzahl Dach", ("balkon_gegen_dach", "monate", -1, "dach")),
                       ("Anlagenzahl nur Balkonkraftwerk", ("allein_oder_zusaetzlich", "nur_balkonkraftwerk"))):
        x = copy.deepcopy(d)
        ziel = x
        for teil in pfad:
            ziel = ziel[teil]
        ziel["n"] += 1
        probe(name, lambda f, x=x: _anlagenzahlen(x, None, bk, e, f))
    kz = next(k for k, dd in antworten.items() if dd["filter"]["zeitraum"]["art"] == "jahr"
              and "wert" in dd["kennzahlen"]["erzeugt_kwh"] and dd["kennzahlen"]["erzeugt_kwh"]["monate_gezaehlt"] > 1)
    s = copy.deepcopy(antworten[kz])
    s["kennzahlen"]["erzeugt_kwh"]["wert"] += 1.0
    probe("Summe über mehrere Monate", lambda f: _summen_pruefen({**antworten, kz: s}, f))
    w = copy.deepcopy(d)
    w["kennzahlen"]["erzeugt_kwh"]["wert"] += 1.0
    probe("Ein-Monats-Summe gegen SQL", lambda f: _werte_sql(w, sql, f))
    v = copy.deepcopy(d)
    zelle = next(z_ for z_ in v["erzeugung_je_monat"]["monate"] if "wert" in z_)
    zelle["wert"] += 1.0
    probe("Median Erzeugung gegen SQL", lambda f: _werte_sql(v, sql, f))
    zk = next(k for k in antworten if k[0] == "12m")
    zz = copy.deepcopy(antworten[zk])
    zz["filter"]["zeitraum"]["bis"] = "1999-01"
    probe("Zeitraum-Ende", lambda f: _ende_pruefen(zz, e, f))
    return ergebnis
