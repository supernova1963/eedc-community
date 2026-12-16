"""Nachmessung der Routen «Speicher», «Wärmepumpe», «E-Mobilität» und der Kurzkarten auf «Lage» an der Kopie (Schritt A4)
— gerufen aus ``python -m tools.dz_nachmessung dz``.

**Eigener Weg:** geladen wird direkt in SQL, nicht über ``dz/bestand.py``; Regel W und V über die **SQL-Form** aus
``core/mengen_plausibel`` (die Route nutzt die Zeilen-Form), die Arbeitszahl je Anlage über ``core/wp_jaz.anlagen_jaz``
(die Route nutzt die Zeilen-Form, Punkt 5). Wann ein Monat eine Kennzahl trägt und der Wert je Anlage im Zeitraum
(Bau-Konzept §2 Regel 20: über die Monate, die tragen, mindestens einen; ein Anteil als Summe ÷ Summe, eine Menge als
Mittel je Monat; auch bei «Gesamt») sind hier unabhängig von ``dz/komponenten.py`` geschrieben; welche Klassen zusammengelegt
werden, folgt aus ``dz/gruppen`` — angewandt auf die eigenen Zählungen. Median und Durchschnitt rechnet ``statistics``.

**Raster** (Schritt A5b ausgedünnt, damit das Gate unter vier Minuten bleibt): Speicher alle Zeiträume ohne ``k``, jede
Klasse nur über die Zeiträume aus :func:`_auswahl_zeitraeume` (jüngster Monat, Ende von «12 Monate», «12 Monate», das
jüngste Jahr, «Gesamt») · Wärmepumpe ebenso mit ``w`` · E-Mobilität alle Zeiträume · Kurzkarten: «Lage» über alle
Zeiträume ohne Region und über dieselben fünf Zeiträume × jede Region (ohne Größenklasse). **Prüfungen**, je mit einem gestellten Fehler (:func:`_gegenproben`): kein Wert unter der Mindestgruppe,
kein Quartil unter ``QUARTILE_AB``, kein Schlüssel «max»/«min» · keine nackte Anlagenzahl · jede Anlagenzahl jeder neuen Fläche gegen die eigene
Zählung · Median und Durchschnitt jeder Lage gegen die eigene Rechnung (Toleranz die Rundung) · Summen gegen die eigene
Summe der Monatszellen · Summen über mehrere Monate gleich der Summe der Ein-Monats-Summen · kein Wirkungsgrad außerhalb
des Bandes in einer Lage · Zeitraum-Ende.
"""

from __future__ import annotations

import copy
import statistics
from dataclasses import dataclass, field

from tools.dz_nachmessung_seiten import ohne_zusammenlegung, rohklasse

#: Stellen der Antwort je Kennzahl (Toleranz der Rundung).
STELLEN = {"wg": 1, "zyklen": 1, "kap": 1, "sjk": 2, "az": 2, "strom": 0, "waerme": 0, "km": 0, "le": 0, "lw": 0,
           "pve": 1, "pvw": 1, "vb": 1, "lv": 0, "ej": 1, "autarkie": 1, "nl": 1}


@dataclass(frozen=True)
class A:
    id: int
    region: str
    kwp: float
    speicher_kwh: float | None
    wp: bool
    eauto: bool
    wallbox: bool
    wp_art: str | None
    kuehlung_art: str | None

    @property
    def speicher(self) -> bool:
        return self.speicher_kwh is not None and self.speicher_kwh > 0


@dataclass
class Daten:
    anlagen: dict[int, A]
    #: (anlage, monat) → Felder (Regel W/V über die SQL-Form angewandt)
    z: dict[tuple[int, tuple[int, int]], dict]
    #: Arbeitszahl je Anlage und Monat aus ``anlagen_jaz`` (Nachmessung Punkt 5)
    jaz_monat: dict
    #: Arbeitszahl je Anlage über ein Fenster aus ``anlagen_jaz`` — für Anlagen mit mindestens einem tragenden Monat
    jaz_fenster: dict = field(default_factory=dict)
    je_monat: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        for (aid, m) in self.z:
            self.je_monat.setdefault(m, []).append(aid)


async def laden(engine, jetzt_index: int, jaz_monat: dict) -> Daten:
    from sqlalchemy import and_, func, or_, select

    from core.mengen_plausibel import (
        eauto_ladung_pv_sql, eauto_ladung_sql, eauto_ladung_zaehlt_sql, eauto_verbrauch_km_sql, eauto_verbrauch_kwh_sql,
        nur_wenn, wallbox_zaehlt_sql, wp_strom_zaehlt_sql, wp_waerme_zaehlt_sql,
    )
    from models import Anlage, Monatswert as M

    mi = M.jahr * 12 + M.monat - 1
    waerme = nur_wenn(and_(wp_waerme_zaehlt_sql(), or_(M.wp_heizwaerme_kwh.isnot(None), M.wp_warmwasser_kwh.isnot(None))),
                      func.coalesce(M.wp_heizwaerme_kwh, 0) + func.coalesce(M.wp_warmwasser_kwh, 0))
    q = select(M.anlage_id, M.jahr, M.monat, M.speicher_ladung_kwh, M.speicher_entladung_kwh,
               nur_wenn(wp_strom_zaehlt_sql(), M.wp_stromverbrauch_kwh), waerme, M.eauto_km,
               # Heimladung aus der Wallbox (13.12.2026): Ladung, PV-Teil, Zähler und Kilometer des Verbrauchs über die
               # SQL-Form aus `core/mengen_plausibel` (die Route nutzt die Zeilen-Form).
               nur_wenn(eauto_ladung_zaehlt_sql(), eauto_ladung_sql()),
               nur_wenn(eauto_ladung_zaehlt_sql(), eauto_ladung_pv_sql()),
               nur_wenn(wallbox_zaehlt_sql(), M.wallbox_ladung_kwh), nur_wenn(wallbox_zaehlt_sql(), M.wallbox_ladung_pv_kwh),
               M.wallbox_ladevorgaenge, M.autarkie_prozent,
               eauto_verbrauch_kwh_sql(), eauto_verbrauch_km_sql(),
               M.speicher_ladung_netz_kwh).where(mi < jetzt_index)   # Regel 22: Netzladung wie gesendet
    namen = ("ladung", "entladung", "strom", "waerme", "km", "le", "pve", "lw", "pvw", "lv", "autarkie", "vbl", "vbk",
             "netz")
    async with engine.connect() as conn:
        anlagen = {r[0]: A(r[0], r[1], r[2], r[3], bool(r[4]), bool(r[5]), bool(r[6]), r[7], r[8]) for r in (await conn.execute(
            select(Anlage.id, Anlage.region, Anlage.kwp, Anlage.speicher_kwh, Anlage.hat_waermepumpe, Anlage.hat_eauto,
                   Anlage.hat_wallbox, Anlage.wp_art, Anlage.kuehlung_art))).all()}
        z = {(r[0], (r[1], r[2])): dict(zip(namen, r[3:])) for r in (await conn.execute(q)).all()}
    return Daten(anlagen=anlagen, z=z, jaz_monat=jaz_monat)


# ── Eigene Regeln: wann ein Monat trägt, Wert je Anlage im Zeitraum (Bau-Konzept §2 Regel 20) ─────────────────


def _pos(x) -> bool:
    return x is not None and x > 0


def _traegt(k: str, f: dict, a: A, d: Daten, aid: int, m) -> bool:
    if k == "wg":
        return _pos(f["ladung"]) and f["entladung"] is not None
    if k == "zyklen":
        return f["entladung"] is not None and a.speicher
    if k == "az":
        return a.wp and a.kuehlung_art != "passiv" and d.jaz_monat.get((aid, m)) is not None
    if k in ("strom", "waerme"):
        return f[k] is not None
    if k in ("km", "le", "lw", "lv"):
        return _pos(f[k])
    if k == "pve":
        return _pos(f["le"]) and f["pve"] is not None and f["pve"] <= f["le"]
    if k == "pvw":
        return _pos(f["lw"]) and f["pvw"] is not None and f["pvw"] <= f["lw"]
    if k == "vb":
        return _pos(f["vbl"]) and _pos(f["vbk"])
    if k == "ej":
        return _pos(f["lw"]) and _pos(f["lv"])
    if k == "nl":   # Regel 22: Monate mit Netzladung über null, ohne Ausschluss
        return _pos(f["netz"])
    raise KeyError(k)


#: Mengen (Regel 20: Mittel je Monat über die tragenden Monate); alle übrigen Kennzahlen sind Anteile (Summe ÷ Summe).
MENGEN = ("zyklen", "strom", "waerme", "km", "le", "lw", "lv")


def _wert(k: str, fs: list[dict], a: A, d: Daten, aid: int, monate) -> float | None:
    """Wert je Anlage über die tragenden Monate ``monate`` (Zeilen ``fs``): ein Anteil als Summe ÷ Summe, eine Menge
    als Mittel je Monat (eigene Rechnung, Bau-Konzept §2 Regel 20)."""
    s = lambda feld: sum(f[feld] for f in fs)  # noqa: E731
    if k in MENGEN:
        einzeln = [(f["entladung"] / a.speicher_kwh) if k == "zyklen" else f[k] for f in fs]
        return sum(einzeln) / len(einzeln)
    if k == "wg":
        return 100.0 * s("entladung") / s("ladung")
    if k == "az":
        if len(monate) == 1:
            return d.jaz_monat[(aid, monate[0])]
        return d.jaz_fenster.get((aid, monate[0], monate[-1]))
    if k == "pve":
        return 100.0 * s("pve") / s("le")
    if k == "pvw":
        return 100.0 * s("pvw") / s("lw")
    if k == "vb":
        return 100.0 * s("vbl") / s("vbk")
    if k == "ej":
        return s("lw") / s("lv")
    if k == "nl":   # Σ Netzladung ÷ Σ Ladung; ohne Ladung oder mit Summe 0 kein Wert
        ladung = [f["ladung"] for f in fs if f["ladung"] is not None]
        return 100.0 * s("netz") / sum(ladung) if ladung and sum(ladung) > 0 else None
    raise KeyError(k)


def _band(k: str, w: float) -> bool:
    from api.components import WIRKUNGSGRAD_MAX_PROZENT, WIRKUNGSGRAD_MIN_PROZENT

    return k != "wg" or WIRKUNGSGRAD_MIN_PROZENT <= w <= WIRKUNGSGRAD_MAX_PROZENT


def werte(d: Daten, k: str, ids, monate, roh: bool = False) -> dict[int, float]:
    """Wert je Anlage über die Monate ``monate``, die tragen (mindestens einer, Regel 20); für die Arbeitszahl über
    mehrere Monate das Fenster ``monate[0]``–``monate[-1]`` aus ``anlagen_jaz`` (nur die tragenden Zeilen zählen dort)."""
    aus = {}
    for aid in ids:
        if not monate:
            continue
        a = d.anlagen[aid]
        tragend = [m for m in monate if (aid, m) in d.z and _traegt(k, d.z[(aid, m)], a, d, aid, m)]
        if not tragend:
            continue
        if k == "az" and len(monate) > 1:
            w = d.jaz_fenster.get((aid, monate[0], monate[-1]))
        else:
            w = _wert(k, [d.z[(aid, m)] for m in tragend], a, d, aid, tragend)
        if w is not None and (roh or _band(k, w)):
            aus[aid] = w
    return aus


def _monate(zr: dict) -> list[tuple[int, int]]:
    if not zr["von"]:
        return []
    a = tuple(int(x) for x in zr["von"].split("-"))
    b = tuple(int(x) for x in zr["bis"].split("-"))
    i, j = a[0] * 12 + a[1] - 1, b[0] * 12 + b[1] - 1
    return [((x // 12), x % 12 + 1) for x in range(i, j + 1)]


def _vorjahr(monate):
    return [(m[0] - 1, m[1]) for m in monate]


def _text(m) -> str:
    return "%04d-%02d" % m


def _m(text: str) -> tuple[int, int]:
    j, mm = text.split("-")
    return int(j), int(mm)


# ── Vergleich einer Lage, einer Anlagenzahl, einer Summe ─────────────────────────────────────────────────────


@dataclass
class Zaehler:
    anlagenzahlen: int = 0
    werte: int = 0
    summen: int = 0
    band: int = 0


def lage(ist: dict | None, eigene: list[float], stellen: int, pfad: str, fehler: list[str], c: Zaehler) -> None:
    from dz.gruppen import MINDESTGRUPPE, STATUS_UNTER

    if ist is None:
        fehler.append(f"{pfad}: fehlt")
        return
    c.anlagenzahlen += 1
    if len(eigene) < MINDESTGRUPPE:
        if ist.get("status") != STATUS_UNTER:
            fehler.append(f"{pfad}: erwartet unter_mindestgruppe (eigene Zählung {len(eigene)}), steht n={ist.get('n')}")
        return
    if ist.get("n") != len(eigene):
        fehler.append(f"{pfad}: n={ist.get('n')} gegen eigene Zählung {len(eigene)}")
        return
    c.werte += 1
    tol = 0.5 * 10 ** -stellen + 1e-6
    if abs(ist["wert"] - statistics.median(eigene)) > tol or abs(ist["mittelwert"] - statistics.fmean(eigene)) > tol:
        fehler.append(f"{pfad}: Median oder Durchschnitt weicht von der eigenen Rechnung ab")   # ohne Werte


def anzahl(ist: dict | None, eigen: int, pfad: str, fehler: list[str], c: Zaehler, von: int | None = None) -> None:
    from tools.dz_nachmessung_seiten import vergleich

    c.anlagenzahlen += vergleich(eigen, ist, pfad, fehler)
    if von is not None and ist and "von" in ist and ist["von"] != von:
        fehler.append(f"{pfad}.von: {ist['von']} gegen eigene Zählung {von}")


def summe(ist: dict, d: Daten, feld: str, ids, monate, pfad: str, fehler: list[str], c: Zaehler) -> None:
    """Summe der Monatszellen ab der Mindestgruppe (§2 Regel 14): Wert, Anlagen, gezählte Monate, erster Monat."""
    from dz.gruppen import MINDESTGRUPPE

    menge = set(ids)
    gezaehlt, anlagen_, s = [], set(), 0.0
    for m in monate:
        zelle = {aid: d.z[(aid, m)][feld] for aid in d.je_monat.get(m, []) if aid in menge and d.z[(aid, m)][feld] is not None}
        if len(zelle) >= MINDESTGRUPPE:
            gezaehlt.append(m)
            anlagen_ |= set(zelle)
            s += sum(zelle.values())
    c.summen += 1
    if not gezaehlt:
        if "wert" in ist:
            fehler.append(f"{pfad}: Summe gezeigt, eigene Zählung ohne Monatszelle")
        return
    if feld in SUMMEN_OHNE_STELLE:   # Schritt A7: genau die einmal kaufmännisch gerundete eigene Summe
        from tools.dz_nachmessung_seiten import STELLEN_KM, gleich_gerundet

        abweichung = not gleich_gerundet(ist["wert"], s, STELLEN_KM)
    else:
        abweichung = abs(ist["wert"] - s) > 0.05 + 1e-6
    if ist.get("n") != len(anlagen_) or ist.get("monate_gezaehlt") != len(gezaehlt) \
            or ist.get("erster_monat") != _text(gezaehlt[0]) or abweichung:
        fehler.append(f"{pfad}: Summe gegen die eigene Summe der Monatszellen")


def band_pruefen(lage_: dict | None, pfad: str, fehler: list[str], c: Zaehler) -> None:
    """Kein Wirkungsgrad außerhalb des Bandes in einer Lage (Median, Durchschnitt, Quartile)."""
    from api.components import WIRKUNGSGRAD_MAX_PROZENT, WIRKUNGSGRAD_MIN_PROZENT

    if not lage_ or "wert" not in lage_:
        return
    c.band += 1
    for k in ("wert", "mittelwert", "q1", "q3"):
        if k in lage_ and not (WIRKUNGSGRAD_MIN_PROZENT <= lage_[k] <= WIRKUNGSGRAD_MAX_PROZENT):
            fehler.append(f"{pfad}.{k}: Wirkungsgrad außerhalb des Bandes")


def zeitlage(ist: dict | None, d: Daten, k: str, ids, zr: dict, pfad: str, fehler: list[str], c: Zaehler) -> None:
    """``{"zeitraum", "vorjahr"}`` — bei ``gesamt`` mit Wert (Regel 20) und ohne Vorjahr (``None``)."""
    if ist is None:
        fehler.append(f"{pfad}: fehlt")
        return
    monate = _monate(zr)
    teile = [("zeitraum", monate)]
    if zr["art"] == "gesamt":
        if ist.get("vorjahr") is not None:
            fehler.append(f"{pfad}.vorjahr: bei gesamt ein Vorjahr")
    else:
        teile.append(("vorjahr", _vorjahr(monate)))
    for teil, ms in teile:
        lage(ist[teil], list(werte(d, k, ids, ms).values()), STELLEN[k], f"{pfad}.{teil}", fehler, c)
        if k == "wg":
            band_pruefen(ist[teil], f"{pfad}.{teil}", fehler, c)


def jahresgang(ist: dict | None, d: Daten, k: str, ids, pfad: str, fehler: list[str], c: Zaehler) -> None:
    if ist is None:
        return
    for e in ist["monate"] + ist["vorjahr_monate"]:
        lage(e, list(werte(d, k, ids, [_m(e["monat"])]).values()), STELLEN[k], f"{pfad}.{e['monat']}", fehler, c)
        if k == "wg":
            band_pruefen(e, f"{pfad}.{e['monat']}", fehler, c)


# ── Je Route ────────────────────────────────────────────────────────────────────────────────────────────────


def _anteil(d: Daten, ids, merkmal: str):
    return sum(1 for i in ids if getattr(d.anlagen[i], merkmal)), len(ids)


def speicher(antwort: dict, d: Daten, k_param, fehler: list[str], c: Zaehler) -> None:
    from dz import gruppen
    from tools.dz_nachmessung_seiten import STELLEN_KAPAZITAET, gleich_gerundet

    reihe = gruppen.SPEICHER_KAPAZITAET
    mit = [a for a in d.anlagen.values() if a.speicher]
    klassen = gruppen.zusammengelegte_reihe(reihe, [a.speicher_kwh for a in mit])
    in_k = lambda a, kl: kl.enthaelt(reihe.index(a.speicher_kwh))  # noqa: E731
    gewaehlt = next((x for x in klassen if x.schluessel == k_param), None) if k_param else None
    ids = [a.id for a in mit if gewaehlt is None or in_k(a, gewaehlt)]
    zr = antwort["filter"]["zeitraum"]
    monate = _monate(zr)
    if [x["k"] for x in antwort["filter"]["optionen"]["klassen"]] != [x.schluessel for x in klassen]:
        fehler.append("filter.optionen.klassen gegen eigene Zusammenlegung")
    anzahl(antwort["filter"]["anlagen"], len(ids), "filter.anlagen", fehler, c)
    kz = antwort["kennzahlen"]
    anzahl(kz["anteil"], len(mit), "anteil", fehler, c, von=len(d.anlagen))
    lage(kz["kapazitaet_kwh"]["lage"], [d.anlagen[i].speicher_kwh for i in ids], 1, "kapazitaet.lage", fehler, c)
    anzahl(kz["kapazitaet_kwh"]["summe"], len(ids), "kapazitaet.summe", fehler, c)
    if "wert" in kz["kapazitaet_kwh"]["summe"] and not gleich_gerundet(   # Schritt A7: ohne Stelle, genau
            kz["kapazitaet_kwh"]["summe"]["wert"], sum(d.anlagen[i].speicher_kwh for i in ids), STELLEN_KAPAZITAET):
        fehler.append("kapazitaet.summe: Wert gegen eigene Summe")
    lage(kz["speicher_je_kwp"], [d.anlagen[i].speicher_kwh / d.anlagen[i].kwp for i in ids if d.anlagen[i].kwp and d.anlagen[i].kwp > 0],
         2, "speicher_je_kwp", fehler, c)
    zeitlage(kz["wirkungsgrad"] and {t: kz["wirkungsgrad"][t] for t in ("zeitraum", "vorjahr")}, d, "wg", ids, zr,
             "wirkungsgrad", fehler, c)
    if kz["wirkungsgrad"] is not None:
        raus = sum(1 for w in werte(d, "wg", ids, monate, roh=True).values() if not _band("wg", w))
        anzahl(kz["wirkungsgrad"]["ausserhalb"], raus, "wirkungsgrad.ausserhalb", fehler, c)
    zeitlage(kz["zyklen"], d, "zyklen", ids, zr, "zyklen", fehler, c)
    summe(kz["geladen_kwh"], d, "ladung", ids, monate, "geladen_kwh", fehler, c)
    # Regel 22: «Anlagen mit Netzladung» und «Anteil der Netzladung an der Ladung» gegen die eigene Zählung.
    if not monate:
        if kz["netzladung"] is not None:
            fehler.append("netzladung ohne Monate")
    else:
        mit_netz = sum(1 for i in ids if any((i, m) in d.z and _pos(d.z[(i, m)]["netz"]) for m in monate))
        anzahl(kz["netzladung"]["anteil"], mit_netz, "netzladung.anteil", fehler, c, von=len(ids))
        zeitlage(kz["netzladung"]["anteil_an_ladung"], d, "nl", ids, zr, "netzladung.anteil_an_ladung", fehler, c)
    summe(kz["entladen_kwh"], d, "entladung", ids, monate, "entladen_kwh", fehler, c)
    # Feste Reihe (Schritt A6): Säulen je Rohklasse, die Zeilen-Liste nur Rohklassen mit Anlage; eigene Einordnung.
    roh = [reihe.spanne(i, i) for i in range(reihe.anzahl)]
    je_roh = {i: [a.id for a in mit if rohklasse(reihe, a.speicher_kwh) == i] for i in range(reihe.anzahl)}
    mit_anlage = [k for k in roh if je_roh[k.von]]
    markiert = [] if gewaehlt is None else [roh[i].schluessel for i in range(gewaehlt.von, gewaehlt.bis + 1)]
    nk = antwort["nach_kapazitaet"]
    ohne_zusammenlegung(nk["klassen"], "nach_kapazitaet", fehler)
    ohne_zusammenlegung(antwort["kapazitaet_verteilung"]["klassen"], "kapazitaet_verteilung", fehler)
    if [x["klasse"] for x in nk["klassen"]] != [x.schluessel for x in mit_anlage] or nk["markiert"] != markiert \
            or antwort["kapazitaet_verteilung"]["markiert"] != markiert:
        fehler.append("nach_kapazitaet: Klassen oder Markierung")
    else:
        for zeile, kl in zip(nk["klassen"], mit_anlage):
            kids = je_roh[kl.von]
            anzahl(zeile["anlagen"], len(kids), f"nach_kapazitaet.{kl.schluessel}", fehler, c)
            lage(zeile["wirkungsgrad"], list(werte(d, "wg", kids, monate).values()), 1, f"nach_kapazitaet.{kl.schluessel}.wg", fehler, c)
            band_pruefen(zeile["wirkungsgrad"], f"nach_kapazitaet.{kl.schluessel}.wg", fehler, c)
            lage(zeile["zyklen"], list(werte(d, "zyklen", kids, monate).values()), 1, f"nach_kapazitaet.{kl.schluessel}.zyklen", fehler, c)
    if [x["klasse"] for x in antwort["kapazitaet_verteilung"]["klassen"]] != [k.schluessel for k in roh]:
        fehler.append("kapazitaet_verteilung: Plätze gegen die eigene feste Reihe")
    for zeile, kl in zip(antwort["kapazitaet_verteilung"]["klassen"], roh):
        anzahl(zeile, len(je_roh[kl.von]), f"kapazitaet_verteilung.{kl.schluessel}", fehler, c)
    an = antwort["autarkie_nach_speicher"]
    if an is not None:
        sjk = gruppen.SPEICHER_JE_KWP
        merkmal = {a.id: (a.speicher_kwh / a.kwp if a.speicher and a.kwp and a.kwp > 0 else 0.0) for a in d.anlagen.values()}
        lk = [sjk.spanne(i, i) for i in range(sjk.anzahl) if any(rohklasse(sjk, w) == i for w in merkmal.values())]
        ohne_zusammenlegung(an["linien"], "autarkie_nach_speicher", fehler)
        if [x["klasse"] for x in an["linien"]] != [x.schluessel for x in lk]:
            fehler.append("autarkie_nach_speicher: Linien gegen die eigene feste Reihe")
        else:
            for linie, kl in zip(an["linien"], lk):
                kids = {aid for aid, w in merkmal.items() if rohklasse(sjk, w) == kl.von}
                for e in linie["monate"]:
                    m = _m(e["monat"])
                    eigene = [d.z[(aid, m)]["autarkie"] for aid in d.je_monat.get(m, [])
                              if aid in kids and d.z[(aid, m)]["autarkie"] is not None]
                    lage(e, eigene, 1, f"autarkie.{kl.schluessel}.{e['monat']}", fehler, c)
    jahresgang(antwort["je_monat"]["wirkungsgrad"], d, "wg", ids, "je_monat.wirkungsgrad", fehler, c)
    jahresgang(antwort["je_monat"]["zyklen"], d, "zyklen", ids, "je_monat.zyklen", fehler, c)


def _bauart(a: A) -> str:
    return a.wp_art if a.wp_art else "ohne"


def waermepumpe(antwort: dict, d: Daten, w_param, fehler: list[str], c: Zaehler) -> None:
    from dz import gruppen

    mit = [a for a in d.anlagen.values() if a.wp]
    ids = [a.id for a in mit if w_param is None or _bauart(a) == w_param]
    zr = antwort["filter"]["zeitraum"]
    monate = _monate(zr)
    anzahl(antwort["filter"]["anlagen"], len(ids), "filter.anlagen", fehler, c)
    waehlbar = sorted(b for b in {_bauart(a) for a in mit}
                      if sum(1 for a in mit if _bauart(a) == b) >= gruppen.MINDESTGRUPPE)
    if sorted(x["w"] for x in antwort["filter"]["optionen"]["bauarten"]) != waehlbar:
        fehler.append("filter.optionen.bauarten gegen eigene Zählung")
    kz = antwort["kennzahlen"]
    anzahl(kz["anteil"], len(mit), "anteil", fehler, c, von=len(d.anlagen))
    zeitlage(kz["arbeitszahl"], d, "az", ids, zr, "arbeitszahl", fehler, c)
    for feld, k in (("strom_kwh", "strom"), ("waerme_kwh", "waerme")):
        zeitlage(kz[feld]["lage"], d, k, ids, zr, f"{feld}.lage", fehler, c)
        summe(kz[feld]["summe"], d, k, ids, monate, f"{feld}.summe", fehler, c)
    nb = antwort["nach_bauart"]
    if nb["markiert"] != w_param:
        fehler.append("nach_bauart.markiert")
    for zeile in nb["bauarten"]:
        bids = [a.id for a in mit if _bauart(a) == zeile["w"]]
        anzahl(zeile["anlagen"], len(bids), f"nach_bauart.{zeile['w']}", fehler, c)
        lage(zeile["arbeitszahl"], list(werte(d, "az", bids, monate).values()), 2, f"nach_bauart.{zeile['w']}.az", fehler, c)
    # Zeilen genau die Bauarten mit Mindestgruppe (eigene Zählung); keine Bauart darunter, auch nicht null.
    if sorted(z_["w"] for z_ in nb["bauarten"]) != waehlbar:
        fehler.append("nach_bauart: Zeilen gegen die Bauarten mit Mindestgruppe")
    nr = antwort["nach_region"]
    if nr is None:
        fehler.append("nach_region: fehlt")
    else:
        mitwert = werte(d, "az", ids, monate)
        je: dict[str, list[float]] = {}
        for aid in ids:
            je.setdefault(d.anlagen[aid].region, [])
            if aid in mitwert:
                je[d.anlagen[aid].region].append(mitwert[aid])
        reihe = gruppen.mit_uebrige([gruppen.Zeile(r, 0.0, len(v)) for r, v in sorted(je.items())])
        if [z_["region"] for z_ in nr["regionen"]] != list(reihe.gezeigt):
            fehler.append("nach_region: andere Regionen als die eigene Reihe")
        else:
            for zeile in nr["regionen"]:
                lage(zeile, je[zeile["region"]], 2, f"nach_region.{zeile['region']}", fehler, c)
        if reihe.uebrige.n:
            rest = [v for r in reihe.im_rest for v in je[r]]
            lage(nr["uebrige"], rest, 2, "nach_region.uebrige", fehler, c)
            if nr["uebrige"] and nr["uebrige"].get("regionen") != sum(1 for r in reihe.im_rest if je[r]):
                fehler.append("nach_region.uebrige.regionen")
        elif nr["uebrige"] is not None:
            fehler.append("nach_region.uebrige ohne eigenen Rest")
    jahresgang(antwort["arbeitszahl_je_monat"], d, "az", ids, "arbeitszahl_je_monat", fehler, c)
    jahresgang(antwort["strom_je_monat"], d, "strom", ids, "strom_je_monat", fehler, c)


def emobilitaet(antwort: dict, d: Daten, fehler: list[str], c: Zaehler, alle_monate) -> None:
    from dz import gruppen

    eauto = [a.id for a in d.anlagen.values() if a.eauto]
    wallbox = [a.id for a in d.anlagen.values() if a.wallbox]
    zr = antwort["filter"]["zeitraum"]
    monate = _monate(zr)
    kz = antwort["kennzahlen"]
    anzahl(kz["anteil_eauto"], len(eauto), "anteil_eauto", fehler, c, von=len(d.anlagen))
    anzahl(kz["anteil_wallbox"], len(wallbox), "anteil_wallbox", fehler, c, von=len(d.anlagen))
    summe(kz["km"], d, "km", eauto, monate, "km", fehler, c)
    summe(kz["ladung_wallbox_kwh"], d, "lw", wallbox, monate, "ladung_wallbox_kwh", fehler, c)
    summe(kz["ladung_eauto_kwh"], d, "le", eauto, monate, "ladung_eauto_kwh", fehler, c)
    for feld, k, ids in (("km_je_anlage", "km", eauto), ("ladung_eauto_kwh_je_anlage", "le", eauto),
                         ("pv_anteil_eauto", "pve", eauto), ("ladung_wallbox_kwh_je_anlage", "lw", wallbox),
                         ("pv_anteil_wallbox", "pvw", wallbox), ("verbrauch_je_100km", "vb", eauto),
                         ("ladevorgaenge", "lv", wallbox), ("energie_je_ladevorgang_kwh", "ej", wallbox)):
        zeitlage(kz[feld], d, k, ids, zr, feld, fehler, c)
    reihe = gruppen.FAHRLEISTUNG
    merkmal = {}
    for aid in eauto:
        km = [d.z[(aid, m)]["km"] for m in alle_monate if (aid, m) in d.z and _pos(d.z[(aid, m)]["km"])]
        if km:
            merkmal[aid] = statistics.fmean(km)
    klassen = [reihe.spanne(i, i) for i in range(reihe.anzahl)
               if any(rohklasse(reihe, w) == i for w in merkmal.values())]   # Zeilen-Liste der festen Reihe (A6)
    nf = antwort["nach_fahrleistung"]["klassen"]
    ohne_zusammenlegung(nf, "nach_fahrleistung", fehler)
    if [x["klasse"] for x in nf] != [x.schluessel for x in klassen]:
        fehler.append("nach_fahrleistung: Klassen gegen die eigene feste Reihe")
    else:
        for zeile, kl in zip(nf, klassen):
            kids = [aid for aid, w in merkmal.items() if rohklasse(reihe, w) == kl.von]
            anzahl(zeile["anlagen"], len(kids), f"nach_fahrleistung.{kl.schluessel}", fehler, c)
            lage(zeile["pv_anteil_eauto"], list(werte(d, "pve", kids, monate).values()), 1, f"fahrleistung.{kl.schluessel}.pv", fehler, c)
            lage(zeile["verbrauch_je_100km"], list(werte(d, "vb", kids, monate).values()), 1, f"fahrleistung.{kl.schluessel}.vb", fehler, c)
    jahresgang(antwort["pv_anteil_wallbox_je_monat"], d, "pvw", wallbox, "pv_anteil_wallbox_je_monat", fehler, c)
    jahresgang(antwort["verbrauch_je_monat"], d, "vb", eauto, "verbrauch_je_monat", fehler, c)
    jahresgang(antwort["ladevorgaenge_je_monat"]["ladevorgaenge"], d, "lv", wallbox, "ladevorgaenge_je_monat", fehler, c)
    jahresgang(antwort["ladevorgaenge_je_monat"]["energie_je_ladevorgang"], d, "ej", wallbox, "energie_je_ladevorgang", fehler, c)


def kurzkarten(antwort: dict, d: Daten, r, regionen_reihe, fehler: list[str], c: Zaehler) -> None:
    """Kurzkarten auf «Lage» für die Auswahl ``r`` (ohne Größe) gegen die eigene Zählung."""
    if r is None:
        gruppe = list(d.anlagen)
    else:
        regionen = set(regionen_reihe.im_rest) if r == "uebrige" else {r}
        gruppe = [a.id for a in d.anlagen.values() if a.region in regionen]
    k = antwort["kurzkarten"]
    zr = antwort["filter"]["zeitraum"]
    monate = _monate(zr)
    sp = [i for i in gruppe if d.anlagen[i].speicher]
    wp = [i for i in gruppe if d.anlagen[i].wp]
    ea = [i for i in gruppe if d.anlagen[i].eauto]
    wb = [i for i in gruppe if d.anlagen[i].wallbox]
    anzahl(k["speicher"]["anteil"], len(sp), "kurz.speicher.anteil", fehler, c, von=len(gruppe))
    lage(k["speicher"]["kapazitaet_kwh"], [d.anlagen[i].speicher_kwh for i in sp], 1, "kurz.speicher.kapazitaet", fehler, c)
    anzahl(k["waermepumpe"]["anteil"], len(wp), "kurz.waermepumpe.anteil", fehler, c, von=len(gruppe))
    anzahl(k["emobilitaet"]["anteil_eauto"], len(ea), "kurz.anteil_eauto", fehler, c, von=len(gruppe))
    anzahl(k["emobilitaet"]["anteil_wallbox"], len(wb), "kurz.anteil_wallbox", fehler, c, von=len(gruppe))
    for ist, kk, ids, pfad in ((k["speicher"]["wirkungsgrad"], "wg", sp, "kurz.wirkungsgrad"),
                               (k["waermepumpe"]["arbeitszahl"], "az", wp, "kurz.arbeitszahl"),
                               (k["waermepumpe"]["strom_kwh"], "strom", wp, "kurz.strom"),
                               (k["emobilitaet"]["ladung_wallbox_kwh"], "lw", wb, "kurz.ladung_wallbox"),
                               (k["emobilitaet"]["pv_anteil_wallbox"], "pvw", wb, "kurz.pv_anteil_wallbox"),
                               (k["emobilitaet"]["verbrauch_je_100km"], "vb", ea, "kurz.verbrauch")):
        lage(ist, list(werte(d, kk, ids, monate).values()), STELLEN[kk], pfad, fehler, c)
        if kk == "wg":
            band_pruefen(ist, pfad, fehler, c)


SUMMEN = {"speicher": ("geladen_kwh", "entladen_kwh"), "waermepumpe": ("strom_kwh.summe", "waerme_kwh.summe"),
          "emobilitaet": ("km", "ladung_wallbox_kwh", "ladung_eauto_kwh")}
#: Schritt A7: Summen ohne Stelle (Feld der eigenen Zählung bzw. Pfad der Antwort); alle übrigen mit einer.
SUMMEN_OHNE_STELLE = ("km",)


def _feld(antwort: dict, pfad: str) -> dict:
    x = antwort["kennzahlen"]
    for teil in pfad.split("."):
        x = x[teil]
    return x


def summen_ueber_monate(route: str, antworten: dict, fehler: list[str]) -> int:
    """Summe über mehrere Monate = Summe der gezeigten Ein-Monats-Summen derselben Gruppe (Regel 14) — nur, wo das Raster
    jeden Monat des Zeitraums für dieselbe Gruppe trägt."""
    geprueft = 0
    im_raster = {z for z, _ in antworten}
    for (z, f), d in antworten.items():
        zr = d["filter"]["zeitraum"]
        if zr["art"] == "monat" or not zr["von"]:
            continue
        for pfad in SUMMEN[route]:
            w = _feld(d, pfad)
            if not all((_text(m), f) in antworten for m in _monate(zr) if _text(m) in im_raster):
                break   # das Raster trägt nicht jeden Monat dieser Gruppe (ausgedünnt, Schritt A5b)
            zellen = [_feld(antworten[(_text(m), f)], pfad) for m in _monate(zr) if (_text(m), f) in antworten]
            zellen = [x for x in zellen if "wert" in x]
            geprueft += 1
            if "wert" not in w:
                if zellen:
                    fehler.append(f"{route} z={z} {f}: {pfad} verborgen, Monatszellen gezeigt")
                continue
            halbe = 0.5 if pfad in SUMMEN_OHNE_STELLE else 0.05
            if abs(w["wert"] - sum(x["wert"] for x in zellen)) > halbe * (len(zellen) + 1) + 1e-9 \
                    or w.get("monate_gezaehlt") != len(zellen):
                fehler.append(f"{route} z={z} {f}: {pfad} über mehrere Monate gegen Ein-Monats-Summen")
    return geprueft


# ── Raster ─────────────────────────────────────────────────────────────────────────────────────────────────


async def _jaz_fenster(engine, d: Daten, fenster: set) -> None:
    """Arbeitszahl über mehrere Monate aus ``anlagen_jaz`` — für Anlagen, bei denen mindestens ein Monat eine trägt
    (Regel 20; ``anlagen_jaz`` zählt im Fenster nur die tragenden Zeilen)."""
    from sqlalchemy.ext.asyncio import AsyncSession

    from core.wp_jaz import anlagen_jaz

    async with AsyncSession(engine) as db:
        for von, bis in fenster:
            monate = _monate({"von": _text(von), "bis": _text(bis)})
            for a in d.anlagen.values():
                if a.wp and a.kuehlung_art != "passiv" and any(d.jaz_monat.get((a.id, m)) is not None for m in monate):
                    d.jaz_fenster[(a.id, von, bis)] = await anlagen_jaz(
                        db, a.id, von_jahr=von[0], von_monat=von[1], bis_jahr=bis[0], bis_monat=bis[1])


def _flaechen_zaehlen(name: str, vorgabe: dict, alle: list[dict], flaechen) -> None:
    def zaehle(obj, aus):
        if isinstance(obj, dict):
            if "status" in obj and ("wert" in obj or obj["status"] == "unter_mindestgruppe"):
                aus[0 if "wert" in obj else 1] += 1
            for v in obj.values():
                zaehle(v, aus)
        elif isinstance(obj, list):
            for v in obj:
                zaehle(v, aus)

    for fl in flaechen:
        ohne, raster = [0, 0], [0, 0]
        zaehle(vorgabe[fl], ohne)
        for d in alle:
            zaehle(d[fl], raster)
        print(f"  {name}.{fl}: ohne Filter {ohne[0]} gezeigt / {ohne[1]} ohne Wert; Raster {raster[0]} / {raster[1]}")


def _auswahl_zeitraeume(opt: dict, erwartung) -> list[str]:
    """Die Zeiträume, über die jeder Filterwert und jede Region läuft (Schritt A5b): jüngster Monat, Ende von «12 Monate»,
    «12 Monate», das jüngste wählbare Jahr, «Gesamt»."""
    _, _, ende = erwartung.ende
    return list(dict.fromkeys([opt["monate"][-1], _text(ende), "12m", opt["jahre"][-1], "gesamt"]))


async def pruefen(client, engine, zaehlung, erwartung, routen: str, jaz_monat: dict) -> list[str]:
    from dz import gruppen
    from tools.dz_nachmessung import _ende_pruefen, _form_pruefen, _nackt_pruefen

    d = await laden(engine, zaehlung._jetzt_index(), jaz_monat)
    alle_monate = sorted(d.je_monat)
    fehler: list[str] = []
    gesamt_fehler: list[str] = []
    basis = routen
    antworten: dict[str, dict] = {"speicher": {}, "waermepumpe": {}, "emobilitaet": {}}
    start = {r: (await client.get(f"{basis}/{r}")).json() for r in antworten}
    opt = start["speicher"]["filter"]["optionen"]
    zs = [*opt["monate"], "12m", *opt["jahre"], "gesamt"]
    filter_werte = {"speicher": ("k", [None, *(x["k"] for x in opt["klassen"])]),
                    "waermepumpe": ("w", [None, *(x["w"] for x in start["waermepumpe"]["filter"]["optionen"]["bauarten"])]),
                    "emobilitaet": (None, [None])}
    auswahl_zs = _auswahl_zeitraeume(opt, erwartung)
    for route, (schluessel, liste) in filter_werte.items():
        for z in zs:
            for f in (liste if z in auswahl_zs else [None]):
                params = {"z": z, **({schluessel: f} if f is not None else {})}
                a = await client.get(f"{basis}/{route}", params=params)
                if a.status_code != 200 or "x-robots-tag" in a.headers:
                    fehler.append(f"{route} {params}: Status {a.status_code} oder Kopfzeile")
                    continue
                antworten[route][(z, f)] = a.json()
    # Arbeitszahl über mehrere Monate: Fenster aus den Antworten (Zeitraum, Vorjahr außer bei «Gesamt»), Regel 20
    fenster = set()
    for dd in antworten["waermepumpe"].values():
        zr = dd["filter"]["zeitraum"]
        if zr["art"] in ("12m", "jahr", "gesamt") and zr["von"]:
            ms = _monate(zr)
            fenster.add((ms[0], ms[-1]))
            if zr["art"] != "gesamt":
                fenster.add((_vorjahr(ms)[0], _vorjahr(ms)[-1]))
    for dd in antworten["speicher"].values():   # Kurzkarten (gleiche Zeiträume wie «Lage»)
        zr = dd["filter"]["zeitraum"]
        if zr["art"] in ("12m", "jahr", "gesamt") and zr["von"]:
            ms = _monate(zr)
            fenster.add((ms[0], ms[-1]))
    await _jaz_fenster(engine, d, fenster)

    zahl = {r: Zaehler() for r in (*antworten, "kurzkarten")}
    form = dict.fromkeys((*antworten, "kurzkarten"), 0)
    for route, je in antworten.items():
        for (z, f), dd in je.items():
            vorher = len(fehler)
            form[route] += _form_pruefen(dd, "", fehler)
            _nackt_pruefen(dd, fehler)
            _ende_pruefen(dd, erwartung, fehler)
            if route == "speicher":
                speicher(dd, d, f, fehler, zahl[route])
            elif route == "waermepumpe":
                waermepumpe(dd, d, f, fehler, zahl[route])
            else:
                emobilitaet(dd, d, fehler, zahl[route], alle_monate)
            for i in range(vorher, len(fehler)):
                fehler[i] = f"{route} z={z} {f or ''} {fehler[i]}"
    for (route, schluessel) in (("speicher", "k"), ("waermepumpe", "w")):
        unbekannt = await client.get(f"{basis}/{route}", params={schluessel: "gibt-es-nicht"})
        if unbekannt.status_code != 422:
            fehler.append(f"{route} {schluessel}=gibt-es-nicht: kein 422")
    nicht_waehlbar = [b for b in ("grundwasser", "luft_luft", "brauchwasser", "sole_wasser", "ohne")
                      if b not in filter_werte["waermepumpe"][1]]
    for b in nicht_waehlbar:
        if (await client.get(f"{basis}/waermepumpe", params={"w": b})).status_code != 422:
            fehler.append(f"waermepumpe w={b}: nicht wählbar, aber kein 422")
    summen = {r: summen_ueber_monate(r, je, fehler) for r, je in antworten.items()}

    # Kurzkarten über das dünnere Raster von «Lage»
    lage_opt = (await client.get(f"{basis}/lage")).json()["filter"]["optionen"]
    regionen_reihe = erwartung.regionen if hasattr(erwartung, "regionen") else None
    if regionen_reihe is None:
        je_region: dict[str, int] = {}
        for a in d.anlagen.values():
            je_region[a.region] = je_region.get(a.region, 0) + 1
        regionen_reihe = gruppen.mit_uebrige([gruppen.Zeile(r, n, n) for r, n in sorted(je_region.items())])
    lage_antworten = []
    lage_vorgabe = None
    for z in [*lage_opt["monate"], "12m", *lage_opt["jahre"], "gesamt"]:
        for r in [None, *(lage_opt["regionen"] if z in auswahl_zs else [])]:
            params = {"z": z, **({"r": r} if r else {})}
            dd = (await client.get(f"{basis}/lage", params=params)).json()
            lage_antworten.append(dd)
            if z == lage_opt["monate"][-1] and r is None:
                lage_vorgabe = dd
            vorher = len(fehler)
            form["kurzkarten"] += _form_pruefen(dd["kurzkarten"], "", fehler)
            kurzkarten(dd, d, r, regionen_reihe, fehler, zahl["kurzkarten"])
            for i in range(vorher, len(fehler)):
                fehler[i] = f"lage.kurzkarten {params} {fehler[i]}"
    gegen = _gegenproben(antworten, d, erwartung, lage_antworten[0], regionen_reihe)
    for name, an in gegen:
        if not an:
            gesamt_fehler.append(f"Gegenprobe Komponenten «{name}»: der gestellte Fehler wird nicht erkannt")

    for route, je in antworten.items():
        c = zahl[route]
        print(f"dz {route}: {len(je)} Aufrufe ({len(zs)} Zeiträume ohne Filter, {len(filter_werte[route][1]) - 1} "
              f"Filterwerte über {auswahl_zs}), "
              f"{form[route]} Werte in der Form, {c.anlagenzahlen} Anlagenzahlen gegen die eigene Zählung, {c.werte} "
              f"Lagen (Median und Durchschnitt) gegen die eigene Rechnung, {c.summen} Summen gegen die eigene Summe, "
              f"{summen[route]} Summen über mehrere Monate gegen ihre Monatszellen"
              + (f", {c.band} Lagen im Band" if route == "speicher" else ""))
    c = zahl["kurzkarten"]
    print(f"dz kurzkarten: {len(lage_antworten)} Aufrufe «Lage» (alle Zeiträume ohne Region, {auswahl_zs} je Region), "
          f"{form['kurzkarten']} Werte in der Form, {c.anlagenzahlen} "
          f"Anlagenzahlen, {c.werte} Lagen gegen die eigene Rechnung, {c.band} Lagen im Band")
    print(f"dz komponenten: {len(fehler) + len(gesamt_fehler)} Fehler; Arbeitszahl über mehrere Monate "
          f"{len(d.jaz_fenster)} Fenster-Werte aus anlagen_jaz")
    print("  Gegenproben (gestellter Fehler erkannt): " + " · ".join(f"{n} {'ja' if a else 'NEIN'}" for n, a in gegen))
    vorgabe_z = opt["monate"][-1]
    _flaechen_zaehlen("speicher", antworten["speicher"][(vorgabe_z, None)], list(antworten["speicher"].values()),
                      ("kennzahlen", "nach_kapazitaet", "kapazitaet_verteilung", "autarkie_nach_speicher", "je_monat"))
    _flaechen_zaehlen("waermepumpe", antworten["waermepumpe"][(vorgabe_z, None)], list(antworten["waermepumpe"].values()),
                      ("kennzahlen", "nach_bauart", "nach_region", "arbeitszahl_je_monat", "strom_je_monat"))
    _flaechen_zaehlen("emobilitaet", antworten["emobilitaet"][(vorgabe_z, None)], list(antworten["emobilitaet"].values()),
                      ("kennzahlen", "nach_fahrleistung", "pv_anteil_wallbox_je_monat", "verbrauch_je_monat",
                       "ladevorgaenge_je_monat"))
    _flaechen_zaehlen("lage", lage_vorgabe, lage_antworten, ("kurzkarten",))
    return fehler + gesamt_fehler


def _gegenproben(antworten: dict, d: Daten, e, lage0: dict, regionen_reihe) -> list[tuple[str, bool]]:
    from tools.dz_nachmessung import _ende_pruefen, _form_pruefen, _nackt_pruefen

    ergebnis = []

    def probe(name, pruefung):
        f: list[str] = []
        pruefung(f)
        ergebnis.append((name, bool(f)))

    def erste(route, bedingung):
        return next(((k, v) for k, v in antworten[route].items() if bedingung(k, v)), (None, None))

    ks, sp = erste("speicher", lambda k, v: k[1] is None and v["kennzahlen"]["wirkungsgrad"] is not None
                   and "q1" in v["kennzahlen"]["wirkungsgrad"]["zeitraum"])
    from dz.gruppen import MINDESTGRUPPE, QUARTILE_AB

    x = copy.deepcopy(sp)
    x["kennzahlen"]["wirkungsgrad"]["zeitraum"]["n"] = MINDESTGRUPPE - 1
    probe("kein Wert unter der Mindestgruppe", lambda f: _form_pruefen(x, "", f))
    x = copy.deepcopy(sp)
    x["kennzahlen"]["wirkungsgrad"]["zeitraum"]["n"] = QUARTILE_AB - 1
    probe("kein Quartil unter QUARTILE_AB", lambda f: _form_pruefen(x, "", f))
    x = copy.deepcopy(sp)
    x["kennzahlen"]["hoechster_wirkungsgrad"] = {"wert": 99.9, "n": 1, "status": "ok"}
    probe("kein Höchstwert", lambda f: _form_pruefen(x, "", f))
    x = copy.deepcopy(sp)
    x["kennzahlen"]["anteil"]["von"] = MINDESTGRUPPE - 1
    probe("nackte Anlagenzahl", lambda f: _nackt_pruefen(x, f))
    x = copy.deepcopy(sp)
    x["nach_kapazitaet"]["klassen"][0]["anlagen"]["n"] += 1
    probe("Anlagenzahl Speicher", lambda f: speicher(x, d, None, f, Zaehler()))
    x = copy.deepcopy(sp)
    leer = [i for i, z_ in enumerate(x["kapazitaet_verteilung"]["klassen"]) if "n" not in z_]
    del x["kapazitaet_verteilung"]["klassen"][leer[0] if leer else -1]
    probe("feste Reihe Kapazität: Platz fehlt", lambda f: speicher(x, d, None, f, Zaehler()))
    x = copy.deepcopy(sp)
    x["nach_kapazitaet"]["klassen"].append({"klasse": "alle", "name": "alle", "anlagen": {"status": "unter_mindestgruppe"},
                                            "wirkungsgrad": None, "zyklen": None})
    probe("Zeilen-Liste Kapazität: Zeile «alle»", lambda f: speicher(x, d, None, f, Zaehler()))
    x = copy.deepcopy(sp)
    x["nach_kapazitaet"]["markiert"] = ["bis-5"]
    probe("Markierung Kapazität", lambda f: speicher(x, d, None, f, Zaehler()))
    x = copy.deepcopy(sp)
    x["kennzahlen"]["wirkungsgrad"]["zeitraum"]["wert"] += 1.0
    probe("Median Wirkungsgrad gegen eigene Rechnung", lambda f: speicher(x, d, None, f, Zaehler()))
    x = copy.deepcopy(sp)
    x["kennzahlen"]["wirkungsgrad"]["zeitraum"]["q3"] = 101.0
    probe("Wirkungsgrad außerhalb des Bandes", lambda f: band_pruefen(x["kennzahlen"]["wirkungsgrad"]["zeitraum"], "", f, Zaehler()))
    x = copy.deepcopy(sp)
    x["kennzahlen"]["geladen_kwh"]["wert"] += 1.0
    probe("Summe gegen eigene Summe", lambda f: speicher(x, d, None, f, Zaehler()))
    kj, sj = erste("speicher", lambda k, v: v["filter"]["zeitraum"]["art"] == "jahr" and "wert" in v["kennzahlen"]["geladen_kwh"]
                   and v["kennzahlen"]["geladen_kwh"]["monate_gezaehlt"] > 1)
    x = copy.deepcopy(sj)
    x["kennzahlen"]["geladen_kwh"]["wert"] += 1.0
    probe("Summe über mehrere Monate", lambda f: summen_ueber_monate("speicher", {**antworten["speicher"], kj: x}, f))
    kg, sg = erste("speicher", lambda k, v: k[1] is None and v["filter"]["zeitraum"]["art"] == "gesamt"
                   and "wert" in v["kennzahlen"]["zyklen"]["zeitraum"])
    x = copy.deepcopy(sg)
    x["kennzahlen"]["zyklen"]["zeitraum"]["wert"] += 1.0
    probe("Regel 20: Vollzyklen bei Gesamt als Mittel je Monat", lambda f: speicher(x, d, None, f, Zaehler()))
    x = copy.deepcopy(sg)
    x["kennzahlen"]["zyklen"]["vorjahr"] = {"status": "unter_mindestgruppe"}
    probe("Regel 20: kein Vorjahr bei Gesamt", lambda f: speicher(x, d, None, f, Zaehler()))
    kn, sn = erste("speicher", lambda k, v: k[1] is None and v["kennzahlen"]["netzladung"] is not None
                   and "wert" in v["kennzahlen"]["netzladung"]["anteil_an_ladung"]["zeitraum"])
    x = copy.deepcopy(sn)
    x["kennzahlen"]["netzladung"]["anteil_an_ladung"]["zeitraum"]["wert"] += 1.0
    probe("Regel 22: Anteil der Netzladung gegen eigene Rechnung", lambda f: speicher(x, d, None, f, Zaehler()))
    x = copy.deepcopy(sn)
    x["kennzahlen"]["netzladung"]["anteil"]["n"] += 1
    probe("Regel 22: Anlagen mit Netzladung", lambda f: speicher(x, d, None, f, Zaehler()))
    kw, wp = erste("waermepumpe", lambda k, v: k[1] is None and v["kennzahlen"]["arbeitszahl"] is not None
                   and "wert" in v["kennzahlen"]["arbeitszahl"]["zeitraum"])
    x = copy.deepcopy(wp)
    x["kennzahlen"]["arbeitszahl"]["zeitraum"]["wert"] += 0.1
    probe("Arbeitszahl gegen anlagen_jaz", lambda f: waermepumpe(x, d, None, f, Zaehler()))
    x = copy.deepcopy(wp)
    x["nach_bauart"]["bauarten"][0]["anlagen"]["n"] += 1
    probe("Anlagenzahl Bauart", lambda f: waermepumpe(x, d, None, f, Zaehler()))
    x = copy.deepcopy(wp)
    fehlt = next(b for b in ("grundwasser", "luft_luft", "brauchwasser", "sole_wasser", "luft_wasser", "ohne", "erfunden")
                 if b not in {z_["w"] for z_ in x["nach_bauart"]["bauarten"]})
    x["nach_bauart"]["bauarten"].append({"w": fehlt, "name": fehlt, "anlagen": {"status": "unter_mindestgruppe"},
                                         "arbeitszahl": {"status": "unter_mindestgruppe"}})
    probe("Bauart unter der Mindestgruppe als Zeile", lambda f: waermepumpe(x, d, None, f, Zaehler()))
    ke, em = erste("emobilitaet", lambda k, v: v["kennzahlen"]["verbrauch_je_100km"] is not None
                   and "wert" in v["kennzahlen"]["verbrauch_je_100km"]["zeitraum"])
    x = copy.deepcopy(em)
    x["kennzahlen"]["verbrauch_je_100km"]["zeitraum"]["wert"] += 1.0
    probe("Verbrauch gegen eigene Rechnung", lambda f: emobilitaet(x, d, f, Zaehler(), sorted(d.je_monat)))
    x = copy.deepcopy(em)
    x["nach_fahrleistung"]["klassen"][-1]["anlagen"]["n"] += 1
    probe("Anlagenzahl Fahrleistung", lambda f: emobilitaet(x, d, f, Zaehler(), sorted(d.je_monat)))
    x = copy.deepcopy(em)
    vorhanden = {z_["klasse"] for z_ in x["nach_fahrleistung"]["klassen"]}
    leer = next((k for k in ("bis-500", "500-1000", "ueber-1000") if k not in vorhanden), "alle")
    x["nach_fahrleistung"]["klassen"].append({"klasse": leer, "name": leer, "anlagen": {"status": "unter_mindestgruppe"},
                                              "pv_anteil_eauto": None, "verbrauch_je_100km": None})
    probe("Zeilen-Liste Fahrleistung: leere Zeile", lambda f: emobilitaet(x, d, f, Zaehler(), sorted(d.je_monat)))
    x = copy.deepcopy(lage0)
    x["kurzkarten"]["speicher"]["anteil"]["n"] += 1
    probe("Anlagenzahl Kurzkarte", lambda f: kurzkarten(x, d, None, regionen_reihe, f, Zaehler()))
    x = copy.deepcopy(em)
    x["filter"]["zeitraum"]["bis"] = "1999-01"
    probe("Zeitraum-Ende", lambda f: _ende_pruefen(x, e, f))
    return ergebnis
