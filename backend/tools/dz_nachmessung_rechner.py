"""Nachmessung der Route «Anlage wie meine» (``/api/dz/rechner``) an der Kopie (Schritt A5) — gerufen aus
``python -m tools.dz_nachmessung dz``.

**Eigener Weg:** geladen wird direkt in SQL (nicht über ``dz/bestand.py``): je Anlage die Merkmale des Rechners, je Anlage
und abgeschlossenem Monat, ob ein Ertrag gesendet ist. Gezählt wird in Python auf diesen Zeilen; die Merkmale der Anlage
(Region im Rest, Speicherklasse, Größenklasse), die zählenden Anlagen eines Zeitraums und die **Erweiterung samt
Verbreiterung** sind hier unabhängig von ``dz/rechner.py`` und ``gruppen.erweitern`` nachgebildet. Welche Klassen
zusammengelegt werden, folgt aus ``dz/gruppen`` — angewandt auf die eigenen Zählungen (wie in den anderen Modulen). Der
Jahresertrag je Anlage hat keine SQL-Form; er kommt als zweiter Weg direkt aus ``core/spez_ertrag``. Median und
Durchschnitt des Ertrags je kWp rechnet PostgreSQL (``percentile_cont``, ``avg``).

**Raster:** je Größenklasse jede Auswahl mit einem gewählten Merkmal neben der Größe und die volle Beschreibung jeder
Anlage (alle fünf Merkmale mit ihren Werten; eine nicht wählbare Ausrichtung bleibt «egal»), über die Zeiträume Vorgabe ·
letzter nicht vorläufiger Monat · «12 Monate» · ein Jahr · «Gesamt»; Paare von Merkmalen nur für die Vorgabe und «12
Monate» (Schritt A5b ausgedünnt: mit Mindestgruppe eins wachsen die Werte der Merkmale, das Gate bleibt unter vier
Minuten). **Prüfungen**, je mit einem
gestellten Fehler (:func:`_gegenproben`): kein Wert unter der Mindestgruppe, kein Quartil unter ``QUARTILE_AB``, kein
Schlüssel «max»/«min»,
keine nackte Anlagenzahl · wählbare Werte gegen die eigene Zählung · ``gruppe.anlagen`` und ``gruppe.mit_daten`` gegen
die eigene Zählung · die Erweiterung gegen die eigene Nachbildung (jede frühere Stufe unter der Mindestgruppe zählender
Anlagen, die genannte mit Mindestgruppe oder die weiteste) · verbreitert nur ohne gewähltes Merkmal · Block ``null`` genau bei
ausgeschlossenem Bauteil · die Blöcke der Bauteile gleich ``kurzkarten`` von «Lage», wenn die Gruppe eine Auswahl von
«Lage» ist · Stichprobe Jahresertrag und Ertrag je kWp gegen den eigenen Weg (Toleranz die Rundung) · Zeitraum-Ende.
"""

from __future__ import annotations

import copy
import itertools
import statistics
import time
import typing
from dataclasses import dataclass, field

#: Merkmale des Rechners in der Reihenfolge des Weglassens (Parameter der Adresse).
REIHENFOLGE = ("r", "a", "ea", "wp", "sp")
#: Jede wievielte Antwort geht in die Stichprobe der Werte.
STICHPROBE_JEDE = 15


@dataclass(frozen=True)
class A:
    id: int
    region: str
    kwp: float
    ausrichtung: str
    speicher_kwh: float | None
    wp: bool
    ea: bool


@dataclass
class Daten:
    anlagen: dict[int, A]
    #: je Anlage die Monate mit gesendetem Ertrag (abgeschlossene Monate)
    ertrag_monate: dict[int, set]
    #: je Anlage mit Jahresertrag: (Wert, hochgerechnet) aus ``core/spez_ertrag``
    jahresertrag: dict[int, tuple[float, bool]]
    #: eigene Merkmale je Anlage (Parameter → Wert), Größe als Rohklasse
    merkmal: dict[int, dict] = field(default_factory=dict)
    roh: dict[int, int] = field(default_factory=dict)


async def laden(engine, jetzt_index: int) -> Daten:
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession

    from core.spez_ertrag import lade_spez_jahresertraege
    from models import Anlage, Monatswert

    mi = Monatswert.jahr * 12 + Monatswert.monat - 1
    async with engine.connect() as conn:
        anlagen = {r[0]: A(r[0], r[1], r[2], r[3], r[4], bool(r[5]), bool(r[6])) for r in (await conn.execute(select(
            Anlage.id, Anlage.region, Anlage.kwp, Anlage.ausrichtung, Anlage.speicher_kwh, Anlage.hat_waermepumpe,
            Anlage.hat_eauto))).all()}
        ertrag: dict[int, set] = {}
        for aid, j, m in (await conn.execute(select(Monatswert.anlage_id, Monatswert.jahr, Monatswert.monat).where(
                mi < jetzt_index, Monatswert.ertrag_kwh.isnot(None)))).all():
            ertrag.setdefault(aid, set()).add((j, m))
    async with AsyncSession(engine) as db:
        je = await lade_spez_jahresertraege(db)
    jahresertrag = {aid: (x.wert, x.basis_monate < 12) for aid, x in je.items() if x.wert is not None}
    return Daten(anlagen=anlagen, ertrag_monate=ertrag, jahresertrag=jahresertrag)


def _rohklasse(grenzen, wert: float) -> int:
    for i, g in enumerate(grenzen):
        if wert <= g:
            return i
    return len(grenzen)


def _speicher_roh(kwh: float | None) -> int:
    """Eigene Zuordnung: 0 ohne (kein oder kein positiver Speicher) · 1 bis 10 kWh · 2 über 10 kWh."""
    if kwh is None or kwh <= 0:
        return 0
    return 1 if kwh <= 10 else 2


@dataclass
class Eigen:
    """Eigene Optionen und Merkmale am ganzen Bestand."""

    groessen: list            # gruppen.Klasse aus der eigenen Zählung
    vorgabe: str
    regionen: list[str]
    ausrichtungen: list[str]
    speicher: list            # gruppen.Klasse aus der eigenen Zählung


def eigen_bilden(d: Daten, erwartung) -> Eigen:
    from dz import gruppen
    from schemas import AnlageSubmitInput

    grenzen = gruppen.GROESSE.grenzen
    im_rest = set(erwartung.regionen.im_rest)
    sp_roh = [0, 0, 0]
    for a in d.anlagen.values():
        sp_roh[_speicher_roh(a.speicher_kwh)] += 1
    speicher = gruppen.zusammenlegen(gruppen.SPEICHER_RECHNER, sp_roh)
    for a in d.anlagen.values():
        d.roh[a.id] = _rohklasse(grenzen, a.kwp)
        s = _speicher_roh(a.speicher_kwh)
        d.merkmal[a.id] = {
            "r": "uebrige" if a.region in im_rest else a.region, "a": a.ausrichtung,
            "sp": next(k.schluessel for k in speicher if k.von <= s <= k.bis),
            "wp": "ja" if a.wp else "nein", "ea": "ja" if a.ea else "nein",
        }
    groessen = list(erwartung.klassen)
    n = {k.schluessel: sum(1 for i in d.roh.values() if k.von <= i <= k.bis) for k in groessen}
    vorgabe = max(groessen, key=lambda k: (n[k.schluessel], -k.von)).schluessel
    werte = typing.get_args(AnlageSubmitInput.model_fields["ausrichtung"].annotation)
    ausrichtungen = [x for x in werte
                     if sum(1 for a in d.anlagen.values() if a.ausrichtung == x) >= gruppen.MINDESTGRUPPE]
    regionen = [*erwartung.regionen.gezeigt, *(["uebrige"] if erwartung.regionen.uebrige.n else [])]
    return Eigen(groessen=groessen, vorgabe=vorgabe, regionen=regionen, ausrichtungen=ausrichtungen, speicher=speicher)


def _monate(zr: dict) -> list[tuple[int, int]]:
    if not zr["von"]:
        return []
    a = tuple(int(x) for x in zr["von"].split("-"))
    b = tuple(int(x) for x in zr["bis"].split("-"))
    i, j = a[0] * 12 + a[1] - 1, b[0] * 12 + b[1] - 1
    return [(x // 12, x % 12 + 1) for x in range(i, j + 1)]


def zaehlende(d: Daten, zr: dict) -> set | None:
    """Eigene Menge der zählenden Anlagen: kWp über null und Ertrag in jedem Monat; bei «Gesamt» ``None``."""
    if zr["art"] == "gesamt" or not zr["von"]:
        return None
    monate = set(_monate(zr))
    return {aid for aid, a in d.anlagen.items() if a.kwp and a.kwp > 0 and monate <= d.ertrag_monate.get(aid, set())}


# ── Eigene Nachbildung der Gruppe ─────────────────────────────────────────────────────────────────────────────


def _ids(d: Daten, merkmale: dict, von: int, bis: int) -> set:
    return {aid for aid in d.anlagen if von <= d.roh[aid] <= bis
            and all(d.merkmal[aid][p] == w for p, w in merkmale.items())}


def _n(ids: set, zaehlt: set | None) -> int:
    return len(ids) if zaehlt is None else len(ids & zaehlt)


@dataclass
class Zaehler:
    antworten: int = 0
    anlagenzahlen: int = 0
    stufen: int = 0
    verbreitert: int = 0
    bloecke: int = 0
    stichprobe_jahresertrag: int = 0
    stichprobe_ertrag: int = 0
    optionen: int = 0
    waehlbar: int = 0
    waehlbar_aufrufe: int = 0
    #: Auswahlen je Zeitraum: Zahl der weggelassenen Merkmale bzw. «verbreitert» → Anzahl
    verteilung: dict = field(default_factory=dict)


def gruppe_pruefen(antwort: dict, auswahl: dict, d: Daten, e: Eigen, zaehlt: set | None, fehler: list[str],
                   c: Zaehler) -> set:
    """Erweiterung und Anlagenzahlen gegen die eigene Nachbildung; gibt die eigene Gruppe zurück."""
    from dz import gruppen
    from tools.dz_nachmessung_seiten import vergleich

    g = antwort["gruppe"]
    klasse = next(k for k in e.groessen if k.schluessel == (auswahl.get("g") or e.vorgabe))
    gewaehlt = [p for p in REIHENFOLGE if auswahl.get(p) is not None]
    weg = [w["merkmal"] for w in g["weggelassen"]]
    verbreitert = g["groessenklasse"]["verbreitert"]
    if weg != gewaehlt[:len(weg)]:
        fehler.append(f"weggelassen {weg}: nicht die Reihenfolge der gewählten Merkmale {gewaehlt}")
        return set()
    for stufe in range(len(weg) + 1):
        aktiv = {p: auswahl[p] for p in gewaehlt[stufe:]}
        n = _n(_ids(d, aktiv, klasse.von, klasse.bis), zaehlt)
        c.stufen += 1
        if stufe < len(weg) and n >= gruppen.MINDESTGRUPPE:
            fehler.append(f"Stufe {stufe} hat {n} zählende Anlagen, trotzdem weiter weggelassen")
        if stufe == len(weg) and n < gruppen.MINDESTGRUPPE and not verbreitert and (len(weg) < len(gewaehlt) or not (
                klasse.von == 0 and klasse.bis == gruppen.GROESSE.anzahl - 1)):
            fehler.append(f"genannte Stufe {stufe} unter der Mindestgruppe zählender Anlagen, nicht die weiteste")
        if stufe == len(weg) and n >= gruppen.MINDESTGRUPPE and verbreitert:
            fehler.append("verbreitert, obwohl die Klasse die Mindestgruppe zählender Anlagen hat")
    aktiv = {p: auswahl[p] for p in gewaehlt[len(weg):]}
    von, bis = klasse.von, klasse.bis
    if verbreitert:
        c.verbreitert += 1
        if aktiv:
            fehler.append(f"verbreitert, obwohl noch Merkmale gewählt sind {list(aktiv)}")
        # eigene Verbreiterung: Nachbar mit mehr zählenden Anlagen, Gleichstand der untere
        while _n(_ids(d, aktiv, von, bis), zaehlt) < gruppen.MINDESTGRUPPE:
            unten = next((k for k in e.groessen if k.bis == von - 1), None)
            oben = next((k for k in e.groessen if k.von == bis + 1), None)
            if unten is None and oben is None:
                break
            nu = _n(_ids(d, aktiv, unten.von, unten.bis), zaehlt) if unten else -1
            no = _n(_ids(d, aktiv, oben.von, oben.bis), zaehlt) if oben else -1
            if nu >= no:
                von = unten.von
            else:
                bis = oben.bis
        if g["groessenklasse"]["g"] != gruppen.GROESSE.spanne(von, bis).schluessel:
            fehler.append(f"verbreiterte Klasse {g['groessenklasse']['g']} gegen eigene Nachbildung")
    elif g["groessenklasse"]["g"] != klasse.schluessel:
        fehler.append("Größenklasse ohne Verbreiterung nicht die gewählte")
    ids = _ids(d, aktiv, von, bis)
    c.anlagenzahlen += vergleich(len(ids), g["anlagen"], "gruppe.anlagen", fehler)
    if zaehlt is None:
        if g["mit_daten"] is not None:
            fehler.append("gruppe.mit_daten bei «Gesamt»")
    else:
        c.anlagenzahlen += vergleich(len(ids & zaehlt), g["mit_daten"], "gruppe.mit_daten", fehler)
    return ids


def bloecke_pruefen(antwort: dict, auswahl: dict, lage: dict | None, fehler: list[str], c: Zaehler) -> None:
    """Block ``null`` genau bei ausgeschlossenem Bauteil; die Anteil-Zeile eines gewählten und wirksamen Merkmals fehlt
    (Schritt A6: Speicher gewählt, Wärmepumpe «ja», E-Auto gewählt), jede andere steht da; der Block gleich ``kurzkarten``
    von «Lage» ohne die entfallene Zeile, wenn es eine Lage-Auswahl ist."""
    weg = {w["merkmal"] for w in antwort["gruppe"]["weggelassen"]}
    ls = antwort["leistung"]
    wirksam = {p: auswahl.get(p) for p in REIHENFOLGE if auswahl.get(p) is not None and p not in weg}
    soll_null = {"speicher": wirksam.get("sp") == "ohne", "waermepumpe": wirksam.get("wp") == "nein",
                 "emobilitaet": False}
    entfaellt = {"speicher": ("anteil", "sp" in wirksam), "waermepumpe": ("anteil", wirksam.get("wp") == "ja"),
                 "emobilitaet": ("anteil_eauto", "ea" in wirksam)}
    for block, null in soll_null.items():
        c.bloecke += 1
        if (ls[block] is None) != null:
            fehler.append(f"leistung.{block}: null={ls[block] is None}, erwartet null={null}")
            continue
        if ls[block] is None:
            continue
        feld, soll_weg = entfaellt[block]
        if (feld not in ls[block]) != soll_weg:
            fehler.append(f"leistung.{block}.{feld}: entfallen={feld not in ls[block]}, erwartet {soll_weg}")
        elif lage is not None and ls[block] != {k: v for k, v in lage["kurzkarten"][block].items()
                                                if not (soll_weg and k == feld)}:
            fehler.append(f"leistung.{block}: nicht gleich kurzkarten von «Lage»")


def _waehlbar_soll(param: str, wert: str, auswahl: dict, d: Daten, e: Eigen, zaehlt: set | None) -> bool:
    """Eigene Zählung: mit den übrigen gewählten Merkmalen (wie gewählt) und diesem Wert in der gewählten Größenklasse
    mindestens die Mindestgruppe zählender Anlagen — oder der gewählte Wert selbst."""
    from dz import gruppen

    g = auswahl.get("g") or e.vorgabe
    if (param == "g" and wert == g) or (param != "g" and auswahl.get(param) == wert):
        return True
    merkmale = {p: auswahl[p] for p in REIHENFOLGE if auswahl.get(p) is not None}
    klasse = next(k for k in e.groessen if k.schluessel == (wert if param == "g" else g))
    if param != "g":
        merkmale[param] = wert
    return _n(_ids(d, merkmale, klasse.von, klasse.bis), zaehlt) >= gruppen.MINDESTGRUPPE


def waehlbar_pruefen(antwort: dict, auswahl: dict, d: Daten, e: Eigen, zaehlt: set | None, fehler: list[str],
                     c: Zaehler) -> None:
    """Jeder Wert der Optionen: ``waehlbar`` gegen die eigene Zählung."""
    for m in antwort["filter"]["optionen"]["merkmale"]:
        for w in m["werte"]:
            c.waehlbar += 1
            if w.get("waehlbar") is not _waehlbar_soll(m["merkmal"], w["schluessel"], auswahl, d, e, zaehlt):
                fehler.append(f"{m['merkmal']}={w['schluessel']}: waehlbar={w.get('waehlbar')} gegen eigene Zählung")


async def waehlbar_aufrufen(client, basis: str, z: str | None, antwort: dict, auswahl: dict, param: str,
                            fehler: list[str], c: Zaehler) -> None:
    """Am Aufruf: ein als wählbar gemeldeter Wert ergibt eine Gruppe ohne Erweiterung, ein nicht wählbarer eine mit
    Erweiterung (weggelassen oder verbreitert) — je ein Wert jeder Art des Merkmals ``param``, der nicht gewählt ist."""
    m = next(x for x in antwort["filter"]["optionen"]["merkmale"] if x["merkmal"] == param)
    gewaehlt = auswahl.get(param) or (antwort["filter"]["optionen"]["groesse_vorgabe"] if param == "g" else None)
    for art in (True, False):
        w = next((x for x in m["werte"] if x["waehlbar"] is art and x["schluessel"] != gewaehlt), None)
        if w is None:
            continue
        params = {**({"z": z} if z else {}), **{k: v for k, v in auswahl.items() if v is not None},
                  param: w["schluessel"]}
        g = (await client.get(f"{basis}/rechner", params=params)).json()["gruppe"]
        erweitert = bool(g["weggelassen"]) or g["groessenklasse"]["verbreitert"]
        c.waehlbar_aufrufe += 1
        if erweitert is art:
            fehler.append(f"{param}={w['schluessel']}: waehlbar={art}, Aufruf erweitert={erweitert}")


async def ertrag_sql(engine, ids: set, zr: dict) -> tuple[float | None, float | None, int]:
    """Median, Durchschnitt und Zahl des Ertrags je kWp im Zeitraum in SQL — nur Anlagen mit jedem Monat."""
    from sqlalchemy import func, select

    from models import Anlage, Monatswert

    monate = _monate(zr)
    if not ids or not monate:
        return None, None, 0
    mi = Monatswert.jahr * 12 + Monatswert.monat - 1
    von, bis = monate[0][0] * 12 + monate[0][1] - 1, monate[-1][0] * 12 + monate[-1][1] - 1
    je = (select((func.sum(Monatswert.ertrag_kwh) / Anlage.kwp).label("w")).select_from(Monatswert)
          .join(Anlage, Anlage.id == Monatswert.anlage_id)
          .where(Anlage.id.in_(sorted(ids)), Anlage.kwp > 0, Monatswert.ertrag_kwh.isnot(None), mi.between(von, bis))
          .group_by(Monatswert.anlage_id, Anlage.kwp).having(func.count() == len(monate)).subquery())
    q = select(func.percentile_cont(0.5).within_group(je.c.w), func.avg(je.c.w), func.count())
    async with engine.connect() as conn:
        median, mittel, n = (await conn.execute(q)).one()
    return (float(median) if median is not None else None), (float(mittel) if mittel is not None else None), int(n)


async def stichprobe(antwort: dict, ids: set, d: Daten, engine, fehler: list[str], c: Zaehler) -> None:
    from dz.gruppen import MINDESTGRUPPE
    from tools.dz_nachmessung_seiten import vergleich, wert_pruefen

    werte = [d.jahresertrag[i] for i in ids if i in d.jahresertrag]
    je = antwort["leistung"]["jahresertrag"]
    vergleich(len(werte), je["lage"], "jahresertrag.lage", fehler)
    vergleich(sum(1 for _, h in werte if h), je["davon_hochgerechnet"], "jahresertrag.davon_hochgerechnet", fehler)
    if len(werte) >= MINDESTGRUPPE:
        c.stichprobe_jahresertrag += wert_pruefen(je["lage"], statistics.median([w for w, _ in werte]),
                                                  statistics.fmean([w for w, _ in werte]), 0, "jahresertrag", fehler)
    ist = antwort["leistung"]["ertrag_je_kwp"]
    zr = antwort["filter"]["zeitraum"]
    if zr["art"] == "gesamt":
        if ist is not None:
            fehler.append("ertrag_je_kwp bei «Gesamt»")
        return
    median, mittel, n = await ertrag_sql(engine, ids, zr)
    vergleich(n, ist, "ertrag_je_kwp", fehler)
    if n >= MINDESTGRUPPE:
        c.stichprobe_ertrag += wert_pruefen(ist, median, mittel, stellen_ertrag(zr), "ertrag_je_kwp", fehler, genau=True)


def stellen_ertrag(zr: dict) -> int:
    """Schritt A7: Ertrag je kWp mit einer Stelle in einem Monat, ohne Stelle über mehrere Monate."""
    from tools.dz_nachmessung_seiten import STELLEN_ERTRAG_MONAT, STELLEN_ERTRAG_ZEITRAUM

    return STELLEN_ERTRAG_MONAT if zr["art"] == "monat" else STELLEN_ERTRAG_ZEITRAUM


def optionen_pruefen(antwort: dict, e: Eigen, fehler: list[str], c: Zaehler) -> None:
    opt = {x["merkmal"]: [w["schluessel"] for w in x["werte"]] for x in antwort["filter"]["optionen"]["merkmale"]}
    soll = {"g": [k.schluessel for k in e.groessen], "r": e.regionen, "a": e.ausrichtungen,
            "sp": [k.schluessel for k in e.speicher], "wp": ["ja", "nein"], "ea": ["ja", "nein"]}
    c.optionen += 1
    if opt != soll or antwort["filter"]["optionen"]["groesse_vorgabe"] != e.vorgabe:
        fehler.append("filter.optionen gegen die eigene Zählung")


# ── Raster ─────────────────────────────────────────────────────────────────────────────────────────────────────


def auswahlen(d: Daten, e: Eigen, paare: bool = True) -> list[dict]:
    """Je Größenklasse jede Auswahl mit einem Merkmal (mit ``paare`` auch mit zweien) und die volle Beschreibung jeder
    Anlage."""
    werte = {"r": e.regionen, "a": e.ausrichtungen, "sp": [k.schluessel for k in e.speicher], "wp": ["ja", "nein"],
             "ea": ["ja", "nein"]}
    aus: dict[tuple, dict] = {}

    def dazu(w: dict) -> None:
        aus.setdefault(tuple(sorted((k, v) for k, v in w.items() if v is not None)), w)

    for k in e.groessen:
        dazu({"g": k.schluessel})
        for anzahl in ((1, 2) if paare else (1,)):
            for merkmale in itertools.combinations(REIHENFOLGE, anzahl):
                for kombi in itertools.product(*(werte[m] for m in merkmale)):
                    dazu({"g": k.schluessel, **dict(zip(merkmale, kombi))})
    for aid in d.anlagen:
        m = dict(d.merkmal[aid])
        if m["a"] not in e.ausrichtungen:
            m["a"] = None
        dazu({"g": next(k.schluessel for k in e.groessen if k.von <= d.roh[aid] <= k.bis), **m})
    return list(aus.values())


async def pruefen(client, engine, zaehlung, erwartung, pfad: str) -> list[str]:
    from schemas import AnlageSubmitInput
    from tools.dz_nachmessung import _ende_pruefen, _form_pruefen, _nackt_pruefen

    beginn = time.monotonic()
    d = await laden(engine, zaehlung._jetzt_index())
    e = eigen_bilden(d, erwartung)
    basis = f"/{pfad}/api/dz"
    vorgabe = (await client.get(f"{basis}/rechner")).json()
    opt = vorgabe["filter"]["optionen"]
    juengster, _, ende = erwartung.ende
    ende_text = "%04d-%02d" % ende
    jahre = [int(j) for j in opt["jahre"]]
    jahr = max((j for j in jahre if j < ende[0]), default=ende[0])
    zeitraeume = [None, *([ende_text] if ende != juengster else []), "12m", str(jahr), "gesamt"]
    voll, einzeln = auswahlen(d, e), auswahlen(d, e, paare=False)
    mit_paaren = (None, "12m")
    fehler: list[str] = []
    c = Zaehler()
    form = 0
    lage_cache: dict = {}
    zaehlt_cache: dict = {}
    proben: list = []   # (Antwort, Auswahl, zählende Menge, «Lage», Art) für die Gegenproben, je Art höchstens 100
    for z in zeitraeume:
        verteilung = c.verteilung.setdefault(z or "Vorgabe", {})
        liste = voll if z in mit_paaren else einzeln
        for i, auswahl in enumerate(liste):
            params = {**({"z": z} if z else {}), **{k: v for k, v in auswahl.items() if v is not None}}
            a = await client.get(f"{basis}/rechner", params=params)
            if a.status_code != 200 or a.headers.get("x-robots-tag") != "noindex, nofollow":
                fehler.append(f"rechner {params}: Status {a.status_code} oder Kopfzeile")
                continue
            antwort = a.json()
            c.antworten += 1
            vorher = len(fehler)
            form += _form_pruefen(antwort, "", fehler)
            _nackt_pruefen(antwort, fehler)
            _ende_pruefen(antwort, erwartung, fehler)
            zr = antwort["filter"]["zeitraum"]
            if zr["wert"] not in zaehlt_cache:
                zaehlt_cache[zr["wert"]] = zaehlende(d, zr)
            zaehlt = zaehlt_cache[zr["wert"]]
            ids = gruppe_pruefen(antwort, auswahl, d, e, zaehlt, fehler, c)
            weg = {w["merkmal"] for w in antwort["gruppe"]["weggelassen"]}
            wirksam = {p for p in REIHENFOLGE if auswahl.get(p) is not None and p not in weg}
            lage = None
            if wirksam <= {"r"} and not antwort["gruppe"]["groessenklasse"]["verbreitert"]:
                lp = {**({"z": z} if z else {}), "g": auswahl["g"], **({"r": auswahl["r"]} if "r" in wirksam else {})}
                schluessel = tuple(sorted(lp.items()))
                if schluessel not in lage_cache:
                    lage_cache[schluessel] = (await client.get(f"{basis}/lage", params=lp)).json()
                lage = lage_cache[schluessel]
            bloecke_pruefen(antwort, auswahl, lage, fehler, c)
            waehlbar_pruefen(antwort, auswahl, d, e, zaehlt, fehler, c)
            if i == 0:
                optionen_pruefen(antwort, e, fehler, c)
            if i % STICHPROBE_JEDE == 0:
                await stichprobe(antwort, ids, d, engine, fehler, c)
                param = ("g", *REIHENFOLGE)[(i // STICHPROBE_JEDE) % 6]
                await waehlbar_aufrufen(client, basis, z, antwort, auswahl, param, fehler, c)
            schluessel = "verbreitert" if antwort["gruppe"]["groessenklasse"]["verbreitert"] else len(weg)
            verteilung[schluessel] = verteilung.get(schluessel, 0) + 1
            art = "verbreitert" if antwort["gruppe"]["groessenklasse"]["verbreitert"] else ("weg" if weg else "")
            if auswahl.get("sp") == "ohne" and "sp" not in weg:
                art = "speicher-ohne"
            if sum(1 for p in proben if p[4] == art) < 100:
                proben.append((antwort, auswahl, zaehlt, lage, art))
            for k in range(vorher, len(fehler)):
                fehler[k] = f"rechner {params} {fehler[k]}"
    for query, satz in (({"a": "gibt-es-nicht"}, "Ausrichtung"), ({"sp": "x"}, "Speicher"), ({"wp": "x"}, "Wärmepumpe"),
                        ({"ea": "x"}, "E-Auto"), ({"r": "ZZ"}, "Region"), ({"g": "x"}, "Größe")):
        if (await client.get(f"{basis}/rechner", params=query)).status_code != 422:
            fehler.append(f"rechner {query}: kein 422")
    nicht = [x for x in typing.get_args(AnlageSubmitInput.model_fields["ausrichtung"].annotation)
             if x not in e.ausrichtungen]
    for x in nicht:
        if (await client.get(f"{basis}/rechner", params={"a": x})).status_code != 422:
            fehler.append(f"rechner a={x}: nicht wählbar, aber kein 422")
    gegen = await _gegenproben(proben, d, e, engine, client, basis)
    gesamt_fehler = [f"Gegenprobe Rechner «{n}»: der gestellte Fehler wird nicht erkannt" for n, an in gegen if not an]
    print(f"dz rechner: {c.antworten} Aufrufe ({len(voll)} Auswahlen mit Paaren für "
          f"{[z or 'Vorgabe' for z in zeitraeume if z in mit_paaren]}, {len(einzeln)} ohne Paare für "
          f"{[z or 'Vorgabe' for z in zeitraeume if z not in mit_paaren]}), {form} Werte in der Form, {c.optionen} Optionen gegen die eigene "
          f"Zählung, {c.anlagenzahlen} Anlagenzahlen der Gruppe, {c.stufen} Stufen der Erweiterung, {c.verbreitert} "
          f"Verbreiterungen gegen die eigene Nachbildung, {c.bloecke} Blöcke ({len(lage_cache)} Aufrufe «Lage»), "
          f"Stichprobe {c.stichprobe_jahresertrag} Jahresertrag und {c.stichprobe_ertrag} Ertrag je kWp gegen den "
          f"eigenen Weg, {c.waehlbar} Werte «wählbar» gegen die eigene Zählung, {c.waehlbar_aufrufe} davon am Aufruf "
          f"(Stichprobe jede {STICHPROBE_JEDE}. Auswahl, je ein wählbarer und ein nicht wählbarer Wert eines Merkmals im "
          f"Wechsel), {len(nicht)} nicht wählbare Ausrichtungen 422; {time.monotonic() - beginn:.1f} s")
    for z, v in c.verteilung.items():
        teile = " · ".join(f"{k} weggelassen {v[k]}" for k in range(6) if k in v)
        print(f"  Auswahlen {z}: {teile} · verbreitert {v.get('verbreitert', 0)}")
    print(f"dz rechner: {len(fehler) + len(gesamt_fehler)} Fehler")
    print("  Gegenproben (gestellter Fehler erkannt): " + " · ".join(f"{n} {'ja' if a else 'NEIN'}" for n, a in gegen))
    return fehler + gesamt_fehler


async def _gegenproben(proben: list, d: Daten, e: Eigen, engine, client, basis: str) -> list[tuple[str, bool]]:
    from dz import gruppen
    from tools.dz_nachmessung import _form_pruefen, _nackt_pruefen

    ergebnis = []

    async def probe(name, pruefung):
        f: list[str] = []
        await pruefung(f)
        ergebnis.append((name, bool(f)))

    def erste(bedingung):
        return next((p[:4] for p in proben if bedingung(*p[:4])), (None, None, None, None))

    async def nur(f, aufruf):
        aufruf(f)

    ant, aw, zt, lg = erste(lambda a, w, z, l: a["leistung"]["ertrag_je_kwp"] and "q1" in a["leistung"]["ertrag_je_kwp"])
    x = copy.deepcopy(ant)
    x["leistung"]["ertrag_je_kwp"]["n"] = gruppen.MINDESTGRUPPE - 1
    await probe("kein Wert unter der Mindestgruppe", lambda f: nur(f, lambda f_: _form_pruefen(x, "", f_)))
    y = copy.deepcopy(ant)
    y["leistung"]["ertrag_je_kwp"]["n"] = gruppen.QUARTILE_AB - 1
    await probe("kein Quartil unter QUARTILE_AB", lambda f: nur(f, lambda f_: _form_pruefen(y, "", f_)))
    h = copy.deepcopy(ant)
    h["leistung"]["hoechster_ertrag"] = {"wert": 1.0, "n": 1, "status": "ok"}
    await probe("kein Höchstwert", lambda f: nur(f, lambda f_: _form_pruefen(h, "", f_)))
    n_ = copy.deepcopy(ant)
    n_["gruppe"]["anlagen"] = 2
    await probe("nackte Anlagenzahl", lambda f: nur(f, lambda f_: _nackt_pruefen(n_, f_)))
    a1 = copy.deepcopy(ant)
    a1["gruppe"]["anlagen"]["n"] += 1
    a1["gruppe"]["anlagen"]["wert"] += 1
    await probe("gruppe.anlagen gegen eigene Zählung",
                lambda f: nur(f, lambda f_: gruppe_pruefen(a1, aw, d, e, zt, f_, Zaehler())))
    a2 = copy.deepcopy(ant)
    a2["gruppe"]["mit_daten"]["n"] += 1
    await probe("gruppe.mit_daten gegen eigene Zählung",
                lambda f: nur(f, lambda f_: gruppe_pruefen(a2, aw, d, e, zt, f_, Zaehler())))
    # Erweiterung: eine Stufe zu wenig weggelassen (die frühere Stufe liegt unter der Mindestgruppe) …
    ant2, aw2, zt2, _ = erste(lambda a, w, z, l: a["gruppe"]["weggelassen"] and not a["gruppe"]["groessenklasse"]["verbreitert"])
    w1 = copy.deepcopy(ant2)
    w1["gruppe"]["weggelassen"].pop()
    await probe("frühere Stufe unter der Mindestgruppe", lambda f: nur(f, lambda f_: gruppe_pruefen(w1, aw2, d, e, zt2, f_, Zaehler())))
    # … und eine zu viel (die genannte Stufe hatte schon die Mindestgruppe).
    ant3, aw3, zt3, _ = erste(lambda a, w, z, l: not a["gruppe"]["weggelassen"] and any(
        w.get(p) is not None for p in REIHENFOLGE) and not a["gruppe"]["groessenklasse"]["verbreitert"])
    erstes = next(p for p in REIHENFOLGE if aw3.get(p) is not None)
    w2 = copy.deepcopy(ant3)
    w2["gruppe"]["weggelassen"] = [{"merkmal": erstes, "name": "x"}]
    await probe("genannte Stufe hat die Mindestgruppe", lambda f: nur(f, lambda f_: gruppe_pruefen(w2, aw3, d, e, zt3, f_, Zaehler())))
    v = copy.deepcopy(ant3)
    v["gruppe"]["groessenklasse"]["verbreitert"] = True
    await probe("verbreitert nur ohne Merkmal", lambda f: nur(f, lambda f_: gruppe_pruefen(v, aw3, d, e, zt3, f_, Zaehler())))
    ant4, aw4, zt4, _ = erste(lambda a, w, z, l: a["gruppe"]["groessenklasse"]["verbreitert"])
    k = copy.deepcopy(ant4)
    k["gruppe"]["groessenklasse"]["g"] = aw4.get("g") or e.vorgabe
    await probe("verbreiterte Klasse gegen eigene Nachbildung",
                lambda f: nur(f, lambda f_: gruppe_pruefen(k, aw4, d, e, zt4, f_, Zaehler())))
    ant5, aw5, _, lg5 = erste(lambda a, w, z, l: l is not None and a["leistung"]["speicher"]
                              and "wert" in a["leistung"]["speicher"]["anteil"])
    b = copy.deepcopy(ant5)
    b["leistung"]["speicher"]["anteil"]["wert"] += 1.0
    await probe("Block gleich kurzkarten von «Lage»", lambda f: nur(f, lambda f_: bloecke_pruefen(b, aw5, lg5, f_, Zaehler())))
    ant6, aw6, _, _ = erste(lambda a, w, z, l: w.get("sp") == "ohne" and a["leistung"]["speicher"] is None)
    b2 = copy.deepcopy(ant6)
    b2["leistung"]["speicher"] = {"anteil": {"status": "unter_mindestgruppe"}}
    await probe("Block null bei Speicher «ohne»", lambda f: nur(f, lambda f_: bloecke_pruefen(b2, aw6, None, f_, Zaehler())))
    ant7, aw7, zt7, _ = erste(lambda a, w, z, l: "wert" in a["leistung"]["jahresertrag"]["lage"]
                              and a["leistung"]["ertrag_je_kwp"] and "wert" in a["leistung"]["ertrag_je_kwp"])
    ids7 = gruppe_pruefen(ant7, aw7, d, e, zt7, [], Zaehler())
    s1 = copy.deepcopy(ant7)
    s1["leistung"]["jahresertrag"]["lage"]["wert"] += 2
    await probe("Stichprobe Jahresertrag", lambda f: stichprobe(s1, ids7, d, engine, f, Zaehler()))
    s2 = copy.deepcopy(ant7)
    s2["leistung"]["ertrag_je_kwp"]["mittelwert"] += 0.1
    await probe("Stichprobe Ertrag je kWp", lambda f: stichprobe(s2, ids7, d, engine, f, Zaehler()))
    # Schritt A7: eine Zwischenrundung (erst eine Stelle mehr, dann die gezeigten) an einer Auswahl, bei der sie etwas ändert.
    from tools.dz_nachmessung_seiten import zwischenrundung

    gestellt = None
    for a_, w_, z_, _ in [p[:4] for p in proben if p[0]["leistung"]["ertrag_je_kwp"]
                         and "wert" in p[0]["leistung"]["ertrag_je_kwp"]][:400]:
        ids_ = gruppe_pruefen(a_, w_, d, e, z_, [], Zaehler())
        median_, _, _ = await ertrag_sql(engine, ids_, a_["filter"]["zeitraum"])
        zw = None if median_ is None else zwischenrundung(median_, stellen_ertrag(a_["filter"]["zeitraum"]))
        if zw is not None:
            gestellt = (copy.deepcopy(a_), ids_)
            gestellt[0]["leistung"]["ertrag_je_kwp"]["wert"] = zw
            break
    if gestellt is not None:
        await probe("Zwischenrundung Ertrag je kWp", lambda f: stichprobe(gestellt[0], gestellt[1], d, engine, f, Zaehler()))
    else:
        ergebnis.append(("Zwischenrundung Ertrag je kWp: keine Auswahl, an der sie etwas ändert", False))
    # Schritt A6: Anteil-Zeile eines gewählten Merkmals, «wählbar» gegen die eigene Zählung und am Aufruf.
    ant8, aw8, _, lg8 = erste(lambda a, w, z, l: w.get("sp") not in (None, "ohne") and a["leistung"]["speicher"]
                              and "sp" not in {x["merkmal"] for x in a["gruppe"]["weggelassen"]})
    b3 = copy.deepcopy(ant8)
    b3["leistung"]["speicher"]["anteil"] = {"wert": 100.0, "n": 1, "status": "ok", "von": 1}
    await probe("Anteil-Zeile entfällt bei gewähltem Speicher",
                lambda f: nur(f, lambda f_: bloecke_pruefen(b3, aw8, None, f_, Zaehler())))
    ant9, aw9, zt9, _ = erste(lambda a, w, z, l: any(not x["waehlbar"] for m in a["filter"]["optionen"]["merkmale"]
                                                      for x in m["werte"]))
    w9 = copy.deepcopy(ant9)
    m9, x9 = next((m, x) for m in w9["filter"]["optionen"]["merkmale"] for x in m["werte"] if not x["waehlbar"])
    x9["waehlbar"] = True
    await probe("«wählbar» gegen die eigene Zählung",
                lambda f: nur(f, lambda f_: waehlbar_pruefen(w9, aw9, d, e, zt9, f_, Zaehler())))
    a9 = copy.deepcopy(ant9)
    m9a = next(m for m in a9["filter"]["optionen"]["merkmale"] if m["merkmal"] == m9["merkmal"])
    gewaehlt9 = aw9.get(m9["merkmal"]) or (a9["filter"]["optionen"]["groesse_vorgabe"] if m9["merkmal"] == "g" else None)
    for x in m9a["werte"]:
        if x["schluessel"] != gewaehlt9:
            x["waehlbar"] = x["schluessel"] == x9["schluessel"]   # der nicht wählbare als wählbar, die übrigen als nicht
    z9 = a9["filter"]["z"]
    w9 = a9
    await probe("«wählbar» am Aufruf", lambda f: waehlbar_aufrufen(client, basis, z9, w9, aw9, m9["merkmal"], f,
                                                                   Zaehler()))
    o = copy.deepcopy(ant)
    o["filter"]["optionen"]["merkmale"][2]["werte"].pop()
    await probe("Optionen gegen eigene Zählung", lambda f: nur(f, lambda f_: optionen_pruefen(o, e, f_, Zaehler())))
    return ergebnis
