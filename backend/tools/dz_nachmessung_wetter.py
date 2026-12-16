"""Nachmessung «Prognose und Wetter im Rückblick» und der Sonnenschein-Blöcke auf «Lage» und «Photovoltaik» (Schritt A6) —
gerufen aus ``python -m tools.dz_nachmessung dz``.

**Zwei eigene Wege.** Die Reihe kommt aus den Rohdateien des Wetterdienstes (:data:`ORDNER`), gelesen mit einem eigenen
Leser und einer eigenen Zuordnung Region → Spalte (bewusst nicht aus ``dz/wetterdienst.py``); Mittel 1991–2020, Prozent
(Σ ÷ Σ) und Abweichung rechnet dieses Modul selbst. Alles aus Anlagen (Ertrag gegen Soll je Monat und je Land, im Teil
«Jahr» die Anlagen je Monat, aufgelaufener Ertrag und Soll als laufende Summe der Monats-Mediane, Jahres-Soll,
Hochrechnung — Gernot 16.12.2026) kommt aus eigenem SQL an der Kopie
(``dz_nachmessung_seiten.laden`` und ``anlagen.soll_jahr_kwh``) und eigener Rechnung; die Liste der Regionen aus einer
eigenen Zählung. Fehlen die zwei Tabellen in der Kopie oder die Rohdateien, ist das ein Fehler mit dem Befehl — nichts
wird übersprungen.

**Raster.** «Prognose und Wetter»: jeder Zeitraum der Seite (jeder wählbare Monat, «12 Monate», jedes Jahr, «Gesamt»)
ohne Region und mit Hessen, Berlin (gemeinsame Reihe) und Österreich (keine Reihe); jede Region der Liste, «ohne
Zuordnung» und Österreich für die Vorgabe, «12 Monate», jedes Jahr und «Gesamt». «Lage»: jeder Zeitraum. «Photovoltaik»:
die Vorgabe, «12 Monate», jedes Jahr und «Gesamt», je ohne Region, jede Region der Liste und Österreich.

**Gegenproben** (:func:`_gegenproben`): je Prüfung ein gestellter Fehler an einer Kopie einer echten Antwort, der erkannt
werden muss.
"""

from __future__ import annotations

import copy
import statistics
import tempfile
from pathlib import Path

from tools.dz_nachmessung_seiten import (
    STELLEN_ERTRAG_MONAT, STELLEN_QUOTE, Daten, gleich_gerundet, laden, monat_aus, text, vergleich, wert_pruefen,
    zwischenrundung,
)

ORDNER = Path.home() / "claude" / "eedc-werkzeug-daten" / "community-kopie" / "dwd"
LADE_BEFEHL = "cd backend && venv/bin/python -m tools.dz_wetter_laden ~/claude/eedc-werkzeug-daten/community-kopie/dwd"


def abruf_hinweis(ordner: Path = ORDNER) -> str:
    """Welche Rohdateien die Nachmessung braucht und wohin sie gehören — ohne selbst etwas abzurufen."""
    from dz import wetterdienst   # erst hier: DATABASE_URL steht dann schon auf der Kopie

    verzeichnisse = " und ".join(f"{wetterdienst.ADRESSE}{v}/" for v, _ in wetterdienst.REIHEN.values())
    return (f"die 24 Monatsdateien regional_averages_sd_01.txt … _12.txt und regional_averages_tm_01.txt … _12.txt "
            f"aus {verzeichnisse} gehören als sd_01.txt … sd_12.txt und tm_01.txt … tm_12.txt nach {ordner}; "
            "der Abruf nach außen läuft nur auf Gernots Wort")
TABELLEN = ("oeffentliche_reihen", "oeffentliche_quellen")

#: Eigene Zuordnung Region → Spalte der Quelle (Auftrag A6 §6), unabhängig von ``dz/wetterdienst.py``.
ZUORDNUNG = {
    "BW": "Baden-Wuerttemberg", "BY": "Bayern", "BB": "Brandenburg", "BE": "Brandenburg/Berlin", "HE": "Hessen",
    "MV": "Mecklenburg-Vorpommern", "NI": "Niedersachsen", "HB": "Niedersachsen/Hamburg/Bremen",
    "HH": "Niedersachsen/Hamburg/Bremen", "NW": "Nordrhein-Westfalen", "RP": "Rheinland-Pfalz", "SH": "Schleswig-Holstein",
    "SL": "Saarland", "SN": "Sachsen", "ST": "Sachsen-Anhalt", "TH": "Thueringen",
}
GEMEINSAM = {"BE", "HB", "HH"}


# ── Eigener Leser der Rohdateien ──────────────────────────────────────────────────────────────────────────


class RohFehlt(RuntimeError):
    pass


class Roh:
    """Die Rohdateien: ``sd``/``tm`` je (Spalte, Jahr, Monat), Stände aus Zeile 1."""

    def __init__(self, ordner: Path):
        self.staende: set[str] = set()
        self.sd = self._lade(ordner, "sd")
        self.tm = self._lade(ordner, "tm")

    def _lade(self, ordner: Path, kurz: str) -> dict:
        werte = {}
        for m in range(1, 13):
            datei = ordner / f"{kurz}_{m:02d}.txt"
            if not datei.is_file():
                raise RohFehlt(f"Rohdatei {datei.name} fehlt in {ordner} — {abruf_hinweis(ordner)}")
            zeilen = datei.read_bytes().decode("latin-1").splitlines()
            self.staende.add(zeilen[0].rsplit(":", 1)[-1].strip())
            kopf = [k.strip() for k in zeilen[1].split(";")]
            for z in zeilen[2:]:
                t = [x.strip() for x in z.split(";")]
                if t and t[0].isdigit():
                    for i, spalte in enumerate(kopf):
                        if i >= 2 and spalte and i < len(t) and t[i]:
                            werte[(spalte, int(t[0]), m)] = float(t[i])
        return werte

    @property
    def stand(self) -> str:
        s = sorted(self.staende)[-1]
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"

    def mittel(self, werte: dict, spalte: str, m: int) -> float:
        return sum(werte[(spalte, j, m)] for j in range(1991, 2021)) / 30

    def sonne(self, spalte: str | None, monat) -> tuple | None:
        """(Stunden, Mittel, Prozent) ungerundet."""
        if spalte is None or (spalte, *monat) not in self.sd:
            return None
        s, mi = self.sd[(spalte, *monat)], self.mittel(self.sd, spalte, monat[1])
        return s, mi, 100 * s / mi

    def temperatur(self, spalte: str | None, monat) -> tuple | None:
        if spalte is None or (spalte, *monat) not in self.tm:
            return None
        t, mi = self.tm[(spalte, *monat)], self.mittel(self.tm, spalte, monat[1])
        return t, mi, t - mi

    def sonne_ueber(self, spalte: str | None, monate) -> tuple | None:
        """(Σ Stunden, Σ Mittel, Prozent, gezählte Monate) über die Monate mit Wert."""
        if spalte is None:
            return None
        gezaehlt = [m for m in monate if (spalte, *m) in self.sd]
        if not gezaehlt:
            return None
        s = sum(self.sd[(spalte, *m)] for m in gezaehlt)
        mi = sum(self.mittel(self.sd, spalte, m[1]) for m in gezaehlt)
        return s, mi, 100 * s / mi, gezaehlt


def spalte_von(region: str | None) -> str | None:
    return "Deutschland" if region is None else ZUORDNUNG.get(region)


# ── Vergleiche ────────────────────────────────────────────────────────────────────────────────────────────


#: Stellen der Reihe des Wetterdienstes, wie die Seite sie zeigt (Schritt A7): Stunden, Grad und Mittel eine, Prozent keine.
STELLEN_REIHE = 1
STELLEN_PROZENT = 0


def sonne_pruefen(ist: dict | None, soll: tuple | None, pfad: str, fehler: list[str], monate: bool = False) -> int:
    """Stunden und Mittel (eine Stelle), Prozent (keine Stelle) gegen den eigenen Leser, genau der einmal kaufmännisch
    gerundete Rohwert (Schritt A7); ohne Reihe ``null``."""
    if soll is None or ist is None:
        if (soll is None) != (ist is None):
            fehler.append(f"{pfad}: Sonnenschein {'fehlt' if ist is None else 'steht ohne Reihe oder Wert'}")
        return 1
    if {"n", "status"} & set(ist):
        fehler.append(f"{pfad}: Wert der Reihe trägt n oder status")
    if not (gleich_gerundet(ist.get("stunden"), soll[0], STELLEN_REIHE)
            and gleich_gerundet(ist.get("mittel"), soll[1], STELLEN_REIHE)
            and gleich_gerundet(ist.get("prozent"), soll[2], STELLEN_PROZENT)):
        fehler.append(f"{pfad}: Stunden, Mittel oder Prozent weichen vom eigenen Leser ab")
    if monate:
        gez = soll[3]
        if (ist.get("monate_gezaehlt"), ist.get("von"), ist.get("bis")) != (len(gez), text(gez[0]), text(gez[-1])):
            fehler.append(f"{pfad}: gezählte Monate weichen ab")
    return 1


def temperatur_pruefen(ist: dict | None, soll: tuple | None, pfad: str, fehler: list[str]) -> int:
    if soll is None or ist is None:
        if (soll is None) != (ist is None):
            fehler.append(f"{pfad}: Temperatur {'fehlt' if ist is None else 'steht ohne Reihe oder Wert'}")
        return 1
    if {"n", "status"} & set(ist):
        fehler.append(f"{pfad}: Wert der Reihe trägt n oder status")
    if not (gleich_gerundet(ist.get("grad"), soll[0], STELLEN_REIHE)
            and gleich_gerundet(ist.get("mittel"), soll[1], STELLEN_REIHE)
            and gleich_gerundet(ist.get("abweichung"), soll[2], STELLEN_REIHE)):
        fehler.append(f"{pfad}: Temperatur, Mittel oder Abweichung weichen vom eigenen Leser ab")
    return 1


def lage_pruefen(ist: dict, werte: list[float], stellen: int, pfad: str, fehler: list[str], genau: bool = False) -> int:
    """Anlagenzahl und Median/Durchschnitt einer Lage gegen die eigene Rechnung (``genau``: Größen aus Punkt 2 von
    Schritt A7, der einmal kaufmännisch gerundete Wert)."""
    n = vergleich(len(werte), ist, pfad, fehler)
    if werte:
        n += wert_pruefen(ist, statistics.median(werte), statistics.fmean(werte), stellen, pfad, fehler, genau=genau)
    return n


# ── Eigene Rechnung aus Anlagen ───────────────────────────────────────────────────────────────────────────


class Eigen:
    def __init__(self, daten: Daten, soll_jahr: dict[int, float | None], ende: tuple, juengster: tuple, regionen_e):
        self.d = daten
        self.soll_jahr = soll_jahr
        self.ende = ende
        self.juengster = juengster
        self.regionen_e = regionen_e   # ``_Erwartung.regionen`` (gezeigt / Rest)

    def gruppe(self, r) -> list[int]:
        return [a.id for a in self.d.anlagen.values() if r is None or a.region == r]

    def quote(self, aid: int, monate) -> float | None:
        teile = [self.d.monate.get((aid, m)) for m in monate]
        if not monate or any(t is None or t[0] is None or t[1] is None or t[1] <= 0 for t in teile):
            return None
        return 100 * sum(t[0] for t in teile) / sum(t[1] for t in teile)

    def traegt(self, aid: int, m) -> bool:
        """Die Zeile des Monats trägt Ertrag und Soll (Soll über null) — eigene Fassung, nicht aus ``dz/seite.py``."""
        t = self.d.monate.get((aid, m))
        return t is not None and t[0] is not None and t[1] is not None and t[1] > 0

    def quote_ueber_monate(self, aid: int, monate) -> float | None:
        """Bau-Konzept §2 Regel 20: Σ Ertrag ÷ Σ Soll über die Monate der Anlage, die beides tragen."""
        teile = [self.d.monate[(aid, m)] for m in monate if self.traegt(aid, m)]
        return 100 * sum(t[0] for t in teile) / sum(t[1] for t in teile) if teile else None

    def quoten(self, ids, monate) -> list[float]:
        return [q for aid in ids if (q := self.quote(aid, monate)) is not None]

    def ertrag_je_kwp(self, ids, m) -> list[float]:
        aus = []
        for aid in ids:
            t = self.d.monate.get((aid, m))
            if t is not None and t[0] is not None and self.d.anlagen[aid].kwp > 0:
                aus.append(t[0] / self.d.anlagen[aid].kwp)
        return aus

    def regionen_mit_reihe(self, gewaehlt: str | None = None) -> list[str]:
        """Regionen des Bestands mit eigener Zuordnung; eine gewählte Region ohne Reihe steht zusätzlich darin."""
        reihe = [*self.regionen_e.gezeigt, *(["uebrige"] if self.regionen_e.uebrige.n else [])]
        return [r for r in reihe if r in ZUORDNUNG or (gewaehlt is not None and r == gewaehlt)]

    def ende_des_jahres(self, jahr: int):
        if jahr > self.ende[0]:
            return None
        return self.ende if jahr == self.ende[0] else (jahr, 12)


def _monate(von, bis) -> list:
    aus, m = [], von
    while m <= bis:
        aus.append(m)
        m = (m[0] + 1, 1) if m[1] == 12 else (m[0], m[1] + 1)
    return aus


def _jahr_der_seite(d: dict) -> int:
    return int(d["filter"]["zeitraum"]["bis"][:4])


# ── Prüfung einer Antwort «Prognose und Wetter» ─────────────────────────────────────────────────────────────


def wetter_pruefen(d: dict, r, e: Eigen, roh: Roh, fehler: list[str]) -> dict:
    """Alle Zahlen einer Antwort; gibt je Art die Zahl der Prüfungen zurück."""
    zahl = dict.fromkeys(("reihe", "anlagen", "regionen", "quelle"), 0)
    q = d["quelle"]
    zahl["quelle"] += 1
    if (q["name"], q["lizenz"], q["stand"], q["status"]) != ("Deutscher Wetterdienst", "CC BY 4.0", roh.stand, "ok"):
        fehler.append(f"quelle: {q['stand']} {q['status']} gegen Stand der Rohdateien {roh.stand}")
    zahl["regionen"] += 1
    if d["filter"]["optionen"]["regionen"] != e.regionen_mit_reihe(r):
        fehler.append(f"filter.optionen.regionen {d['filter']['optionen']['regionen']} gegen eigene Zählung "
                      f"{e.regionen_mit_reihe(r)}")
    spalte = spalte_von(r)
    ids = e.gruppe(r)
    su = d["sonne_und_ertrag"]
    if (su["reihe"], su["gemeinsam"], su["ohne_reihe"]) != (spalte, r in GEMEINSAM, spalte is None):
        fehler.append(f"sonne_und_ertrag: Reihe {su['reihe']} gemeinsam {su['gemeinsam']} ohne_reihe {su['ohne_reihe']}")
    jahr = _jahr_der_seite(d)
    monate = [m for m in _monate((jahr, 1), (jahr, 12)) if m <= e.juengster]
    if [z["monat"] for z in d["monate"]] != [text(m) for m in monate] or len(su["monate"]) != len(monate):
        fehler.append(f"monate: {len(d['monate'])} Monate gegen {len(monate)} bis zum jüngsten Monat")
        return zahl
    for m, z, s in zip(monate, d["monate"], su["monate"]):
        zahl["reihe"] += sonne_pruefen(z["sonnenschein"], roh.sonne(spalte, m), f"monate.{text(m)}", fehler)
        zahl["reihe"] += temperatur_pruefen(z["temperatur"], roh.temperatur(spalte, m), f"monate.{text(m)}", fehler)
        zahl["reihe"] += sonne_pruefen(s["sonnenschein"], roh.sonne(spalte, m), f"sonne_und_ertrag.{text(m)}", fehler)
        zahl["reihe"] += temperatur_pruefen(s["temperatur"], roh.temperatur(spalte, m), f"sonne_und_ertrag.{text(m)}",
                                            fehler)
        quoten = e.quoten(ids, [m])
        zahl["anlagen"] += lage_pruefen(z["ertrag_gegen_soll"], quoten, STELLEN_QUOTE, f"monate.{text(m)}.egs", fehler,
                                        genau=True)
        zahl["anlagen"] += lage_pruefen(s["ertrag_gegen_soll"], quoten, STELLEN_QUOTE,
                                        f"sonne_und_ertrag.{text(m)}.egs", fehler, genau=True)
        zahl["anlagen"] += lage_pruefen(z["ertrag_je_kwp"], e.ertrag_je_kwp(ids, m), STELLEN_ERTRAG_MONAT,
                                        f"monate.{text(m)}.ejk", fehler, genau=True)
    zahl["reihe"] += _laender_pruefen(d, r, e, roh, fehler, zahl)
    _jahr_pruefen(d, jahr, spalte, ids, e, roh, fehler, zahl)
    return zahl


def _laender_monat(d: dict, roh: Roh):
    zr = d["filter"]["zeitraum"]
    if zr["art"] == "monat":
        return monat_aus(zr["von"])
    alle = _monate(monat_aus(zr["von"]), monat_aus(zr["bis"]))
    mit = [m for m in alle if ("Deutschland", *m) in roh.sd]
    return mit[-1] if mit else alle[-1]


def _laender_pruefen(d: dict, r, e: Eigen, roh: Roh, fehler: list[str], zahl: dict) -> int:
    la = d["laender"]
    monat = _laender_monat(d, roh)
    n = 1
    if la["monat"] != text(monat):
        fehler.append(f"laender.monat {la['monat']} gegen {text(monat)}")
        return n
    im_bestand = {a.region for a in e.d.anlagen.values()}
    soll = sorted({*(x for x in ZUORDNUNG if x not in GEMEINSAM), *(GEMEINSAM & im_bestand)}) + [None]
    if [z["region"] for z in la["zeilen"]] != soll:
        fehler.append(f"laender: Zeilen {[z['region'] for z in la['zeilen']]} gegen {soll}")
        return n
    for z in la["zeilen"]:
        reg = z["region"]
        spalte = spalte_von(reg)
        if (z["reihe"], z["gemeinsam"], z["gewaehlt"]) != (spalte, reg in GEMEINSAM, reg == r or (reg is None and r is None)):
            fehler.append(f"laender.{reg}: Reihe, gemeinsam oder gewählt weichen ab")
        n += sonne_pruefen(z["sonnenschein"], roh.sonne(spalte, monat), f"laender.{reg}", fehler)
        n += temperatur_pruefen(z["temperatur"], roh.temperatur(spalte, monat), f"laender.{reg}", fehler)
        ids = [a.id for a in e.d.anlagen.values() if (a.region == reg if reg else a.region in ZUORDNUNG)]
        zahl["anlagen"] += lage_pruefen(z["ertrag_gegen_soll"], e.quoten(ids, [monat]), STELLEN_QUOTE,
                                        f"laender.{reg}.egs", fehler, genau=True)
    return n


def _jahr_pruefen(d: dict, jahr: int, spalte, ids, e: Eigen, roh: Roh, fehler: list[str], zahl: dict) -> None:
    """Teil «Jahr» (Gernot 16.12.2026): je Monat die Anlagen, deren Zeile Ertrag und Soll trägt; Punkt = laufende Summe der
    ungerundeten Monats-Mediane, einmal gerundet, n = Anlagen des Monats, ab einem Monat unter der Mindestgruppe kein Wert;
    Hochrechnung = letzter Punkt Ertrag + (Median Jahres-Soll − letzter Punkt Soll), sonst kein Wert."""
    from dz.gruppen import MINDESTGRUPPE, STATUS_UNTER

    j = d["jahr"]
    ende = e.ende_des_jahres(jahr)
    if ende is None:
        if j is not None:
            fehler.append(f"jahr {jahr}: Teil «Jahr» nach dem Ende")
        return
    monate = _monate((jahr, 1), ende)
    kandidaten = [aid for aid in ids if e.d.anlagen[aid].kwp > 0]
    je_monat = {m: [aid for aid in kandidaten if e.traegt(aid, m)] for m in monate}
    mit = [aid for aid in kandidaten if any(aid in je_monat[m] for m in monate)]
    zahl["anlagen"] += vergleich(len(mit), j["anlagen"], "jahr.anlagen", fehler)
    if (j["von"], j["bis"]) != (text(monate[0]), text(monate[-1])):
        fehler.append(f"jahr: {j['von']}–{j['bis']} gegen {text(monate[0])}–{text(monate[-1])}")
    if len(j["aufgelaufen"]) != len(monate):
        fehler.append("jahr.aufgelaufen: Zahl der Monate")
        return
    kwp = {aid: e.d.anlagen[aid].kwp for aid in mit}
    se = ss = 0.0
    luecke = False
    for m, a in zip(monate, j["aufgelaufen"]):
        anl = je_monat[m]
        luecke = luecke or len(anl) < MINDESTGRUPPE
        for teil, i in (("ertrag_je_kwp", 0), ("soll_je_kwp", 1)):
            ist = a[teil]
            pfad = f"jahr.aufgelaufen.{text(m)}.{teil}"
            if luecke:
                if ist != {"status": STATUS_UNTER}:
                    fehler.append(f"{pfad}: erwartet unter_mindestgruppe (Monat ohne Mindestgruppe bis hier)")
                zahl["anlagen"] += 1
                continue
            summe = (se if i == 0 else ss) + statistics.median(e.d.monate[(aid, m)][i] / kwp[aid] for aid in anl)
            if i == 0:
                se = summe
            else:
                ss = summe
            if set(ist) != {"wert", "n", "status"} or ist["n"] != len(anl) or not gleich_gerundet(ist["wert"], summe, 0):
                fehler.append(f"{pfad}: Punkt weicht von der laufenden Summe der Monats-Mediane ab")
            zahl["anlagen"] += 1
    zahl["anlagen"] += lage_pruefen(j["ertrag_gegen_soll"],
                                    [q for aid in mit if (q := e.quote_ueber_monate(aid, monate)) is not None],
                                    STELLEN_QUOTE, "jahr.egs", fehler, genau=True)
    sj = [e.soll_jahr[aid] / kwp[aid] for aid in mit if e.soll_jahr.get(aid) and e.soll_jahr[aid] > 0]
    zahl["anlagen"] += lage_pruefen(j["soll_jahr_je_kwp"], sj, 0, "jahr.soll_jahr", fehler)
    laufend = jahr == e.ende[0] and e.ende[1] < 12
    if not laufend:
        if j["hochrechnung"] is not None:
            fehler.append(f"jahr {jahr}: Hochrechnung in einem abgeschlossenen Jahr")
    else:
        h = j["hochrechnung"]
        if h is None or h.get("abgeleitet") is not True:
            fehler.append(f"jahr {jahr}: Hochrechnung fehlt oder ist nicht als abgeleitet gekennzeichnet")
        else:
            rest = statistics.median(sj) - ss if sj else None
            if luecke or len(sj) < MINDESTGRUPPE or rest is None or rest < 0:
                if h["lage"] != {"status": STATUS_UNTER}:
                    fehler.append(f"jahr {jahr}: Hochrechnung erwartet ohne Wert")
            elif (set(h["lage"]) != {"wert", "n", "status"} or h["lage"]["n"] != len(sj)
                  or not gleich_gerundet(h["lage"]["wert"], se + rest, 0)):
                fehler.append(f"jahr {jahr}: Hochrechnung weicht von der eigenen Rechnung ab")
            zahl["anlagen"] += 1
    zahl["reihe"] += sonne_pruefen(j["sonnenschein"], roh.sonne_ueber(spalte, monate), "jahr.sonnenschein", fehler,
                                   monate=True)


def lage_block_pruefen(d: dict, e: Eigen, roh: Roh, fehler: list[str]) -> int:
    zr = d["filter"]["zeitraum"]
    monate = _monate(monat_aus(zr["von"]), monat_aus(zr["bis"]))
    s = d["sonnenschein"]
    n = 1
    if [z["region"] for z in s["regionen"]] != sorted(ZUORDNUNG):
        fehler.append("lage.sonnenschein: Liste der Regionen gegen die eigene Zuordnung (jede Region mit Reihe)")
        return n
    for z in s["regionen"]:
        if (z["reihe"], z["gemeinsam"]) != (ZUORDNUNG[z["region"]], z["region"] in GEMEINSAM):
            fehler.append(f"lage.sonnenschein.{z['region']}: Reihe oder gemeinsam")
        n += sonne_pruefen(z["sonnenschein"], roh.sonne_ueber(ZUORDNUNG[z["region"]], monate),
                           f"lage.sonnenschein.{z['region']}", fehler, monate=True)
    n += sonne_pruefen(s["deutschland"], roh.sonne_ueber("Deutschland", monate), "lage.sonnenschein.deutschland",
                       fehler, monate=True)
    return n


def pv_block_pruefen(d: dict, r, e: Eigen, roh: Roh, fehler: list[str]) -> int:
    s = d["sonnenschein"]
    spalte = spalte_von(r)
    jahr = _jahr_der_seite(d)
    if (s["reihe"], s["gemeinsam"], s["ohne_reihe"], s["jahr"]) != (spalte, r in GEMEINSAM, spalte is None, jahr):
        fehler.append(f"photovoltaik r={r}: Reihe, gemeinsam, ohne_reihe oder Jahr")
    ende = e.ende_des_jahres(jahr)
    monate = _monate((jahr, 1), ende) if ende else []
    return sonne_pruefen(s["sonnenjahr"], roh.sonne_ueber(spalte, monate) if monate else None,
                         f"photovoltaik r={r} sonnenjahr", fehler, monate=True)


# ── Ablauf ────────────────────────────────────────────────────────────────────────────────────────────────


async def tabellen_pruefen(engine, tabellen=TABELLEN) -> list[str]:
    from sqlalchemy import inspect

    async with engine.connect() as conn:
        da = await conn.run_sync(lambda s: {t for t in tabellen if inspect(s).has_table(t)})
    fehlt = [t for t in tabellen if t not in da]
    return [f"wetter: Tabelle {', '.join(fehlt)} fehlt in der Kopie — laden: {LADE_BEFEHL}"] if fehlt else []


async def pruefen(client, engine, zaehlung, erwartung, routen: str, ordner: Path = ORDNER) -> list[str]:
    from sqlalchemy import text as sql

    from tools.dz_nachmessung import _ende_pruefen, _form_pruefen, _nackt_pruefen

    fehler = await tabellen_pruefen(engine)
    try:
        roh = Roh(ordner)
    except RohFehlt as f:
        fehler.append(f"wetter: {f}")
    if fehler:
        print("dz wetter: " + " · ".join(fehler))
        return fehler
    async with engine.connect() as conn:
        soll_jahr = dict((await conn.execute(sql("select id, soll_jahr_kwh from anlagen"))).all())
        gespeichert = (await conn.execute(sql("select count(*) from oeffentliche_reihen"))).scalar_one()
    daten = await laden(engine, zaehlung._jetzt_index())
    juengster, _, ende = erwartung.ende
    e = Eigen(daten, soll_jahr, ende, juengster, erwartung.regionen)
    basis = routen
    start = (await client.get(f"{basis}/wetter")).json()
    opt = start["filter"]["optionen"]
    zs_alle = [*opt["monate"], "12m", *opt["jahre"], "gesamt"]
    zs_breit = [None, "12m", *opt["jahre"], "gesamt"]
    rs_breit = [None, *opt["regionen"], "XX", "AT"]
    raster = [(z, r) for z in zs_alle for r in (None, "HE", "BE", "AT")]
    raster += [(z, r) for z in zs_breit for r in rs_breit if (z, r) not in raster]
    zahl = dict.fromkeys(("aufrufe", "reihe", "anlagen", "regionen", "quelle", "form", "lage", "pv"), 0)
    antworten = {}
    for z, r in raster:
        params = {k: v for k, v in (("z", z), ("r", r)) if v is not None}
        a = await client.get(f"{basis}/wetter", params=params)
        zahl["aufrufe"] += 1
        if a.status_code != 200:
            fehler.append(f"wetter {params}: Status {a.status_code}")
            continue
        d = a.json()
        antworten[(z, r)] = d
        vorher = len(fehler)
        zahl["form"] += _form_pruefen(d, "", fehler) + _nackt_pruefen(d, fehler) + _ende_pruefen(d, erwartung, fehler)
        for k, v in wetter_pruefen(d, r, e, roh, fehler).items():
            zahl[k] += v
        for i in range(vorher, len(fehler)):
            fehler[i] = f"wetter {params} {fehler[i]}"
    lage = {}
    for z in [*opt["monate"], "12m", *opt["jahre"], "gesamt"]:
        d = (await client.get(f"{basis}/lage", params={"z": z})).json()
        lage[z] = d
        zahl["lage"] += lage_block_pruefen(d, e, roh, fehler)
    pv = {}
    for z in zs_breit:
        for r in [None, *opt["regionen"], "AT"]:
            params = {k: v for k, v in (("z", z), ("r", r)) if v is not None}
            d = (await client.get(f"{basis}/photovoltaik", params=params)).json()
            pv[(z, r)] = d
            zahl["pv"] += pv_block_pruefen(d, r, e, roh, fehler)
            if d["quelle"]["stand"] != roh.stand:
                fehler.append(f"photovoltaik {params}: quelle.stand")
    proben = _gegenproben(antworten, lage, pv, e, roh, opt)
    proben.append(("Tabelle fehlt", bool(await tabellen_pruefen(engine, ("oeffentliche_reihen_gestellt_fehlt",)))))
    with tempfile.TemporaryDirectory() as leer:
        try:
            Roh(Path(leer))
            proben.append(("Rohdatei fehlt", False))
        except RohFehlt:
            proben.append(("Rohdatei fehlt", True))
    print(f"dz wetter: {zahl['aufrufe']} Aufrufe «Prognose und Wetter» ({len(zs_alle)} Zeiträume × ohne Region, Hessen, "
          f"Berlin, Österreich; {len(zs_breit)} Zeiträume × {len(rs_breit)} Regionen), {len(lage)} «Lage», {len(pv)} "
          f"«Photovoltaik»; {gespeichert} gespeicherte Werte der Reihe; {zahl['reihe']} Werte der Reihe gegen den eigenen "
          f"Leser (Stunden, Mittel, Prozent, Temperatur, Abweichung), {zahl['anlagen']} Werte aus Anlagen gegen eigene "
          f"Rechnung, {zahl['regionen']} Listen der Regionen, {zahl['quelle']} Quellen, {zahl['form']} Form, "
          f"{zahl['lage']} Werte im Block «Lage», {zahl['pv']} Sonnenjahre; {len(fehler)} Fehler")
    print("  Gegenproben (gestellter Fehler erkannt): " + " · ".join(f"{k} {'ja' if v else 'NEIN'}" for k, v in proben))
    fehler += [f"wetter Gegenprobe «{k}» nicht erkannt" for k, v in proben if not v]
    return fehler


def _gegenproben(antworten: dict, lage: dict, pv: dict, e: Eigen, roh: Roh, opt: dict) -> list[tuple[str, bool]]:
    """Je Prüfung ein gestellter Fehler an einer Kopie einer echten Antwort."""
    proben: list[tuple[str, bool]] = []
    vorgabe = antworten[(None, None)]
    jahr_laufend = vorgabe if vorgabe["jahr"] and vorgabe["jahr"]["hochrechnung"] else None
    abgeschlossen = next(d for (z, r), d in antworten.items() if r is None and z in opt["jahre"]
                         and d["jahr"] and d["jahr"]["hochrechnung"] is None)

    def probe(name: str, d: dict, r, aendern, pruefung=None) -> None:
        kopie = copy.deepcopy(d)
        aendern(kopie)
        f: list[str] = []
        if pruefung is None:
            wetter_pruefen(kopie, r, e, roh, f)
        else:
            pruefung(kopie, f)
        proben.append((name, bool(f)))

    def erster(liste, schluessel):
        return next(x for x in liste if x[schluessel] is not None)

    probe("Stunden", vorgabe, None, lambda k: erster(k["monate"], "sonnenschein")["sonnenschein"].__setitem__(
        "stunden", erster(k["monate"], "sonnenschein")["sonnenschein"]["stunden"] + 1))
    probe("Mittel", vorgabe, None, lambda k: k["laender"]["zeilen"][0]["sonnenschein"].__setitem__(
        "mittel", k["laender"]["zeilen"][0]["sonnenschein"]["mittel"] + 1))
    probe("Prozent", vorgabe, None, lambda k: k["jahr"]["sonnenschein"].__setitem__(
        "prozent", k["jahr"]["sonnenschein"]["prozent"] + 1))
    probe("Temperatur", vorgabe, None, lambda k: k["sonne_und_ertrag"]["monate"][0]["temperatur"].__setitem__(
        "grad", k["sonne_und_ertrag"]["monate"][0]["temperatur"]["grad"] + 0.5))
    probe("Abweichung", vorgabe, None, lambda k: k["laender"]["zeilen"][-1]["temperatur"].__setitem__(
        "abweichung", k["laender"]["zeilen"][-1]["temperatur"]["abweichung"] + 0.5))
    # Schritt A7, gestellter Fehler: eine Zwischenrundung des Prozents (erst eine Stelle, dann ganz) an einer Zeile der
    # Länder, bei der sie etwas ändert.
    monat = _laender_monat(vorgabe, roh)
    stelle = next(((i, zw) for i, z in enumerate(vorgabe["laender"]["zeilen"])
                   if z["sonnenschein"] and (s_ := roh.sonne(spalte_von(z["region"]), monat))
                   and (zw := zwischenrundung(s_[2], STELLEN_PROZENT)) is not None), None)
    if stelle is not None:
        probe("Zwischenrundung Prozent", vorgabe, None, lambda k: k["laender"]["zeilen"][stelle[0]]["sonnenschein"]
              .__setitem__("prozent", int(stelle[1])))
    else:
        proben.append(("Zwischenrundung Prozent: keine Zeile, an der sie etwas ändert", False))
    probe("Wert der Reihe mit n", vorgabe, None, lambda k: k["monate"][0]["sonnenschein"].__setitem__("n", 5))
    probe("Region ohne Reihe trägt Werte", antworten[(None, "AT")], "AT",
          lambda k: k["monate"][0].__setitem__("sonnenschein", copy.deepcopy(vorgabe["monate"][0]["sonnenschein"])))
    probe("gemeinsame Reihe", antworten[(None, "BE")], "BE",
          lambda k: k["sonne_und_ertrag"].__setitem__("gemeinsam", False))
    probe("Spalte «Ertrag gegen Soll» je Land", vorgabe, None, lambda k: _n_plus(
        next(z["ertrag_gegen_soll"] for z in k["laender"]["zeilen"] if "n" in z["ertrag_gegen_soll"])))
    probe("Teil «Jahr»: Anlagen mit mindestens einem Monat", vorgabe, None, lambda k: _n_plus(k["jahr"]["anlagen"]))
    probe("Teil «Jahr»: Anlagen eines Monats", vorgabe, None, lambda k: _n_plus(k["jahr"]["aufgelaufen"][0]["ertrag_je_kwp"]))
    probe("aufgelaufener Ertrag", vorgabe, None, lambda k: _wert_plus(k["jahr"]["aufgelaufen"][-1]["ertrag_je_kwp"], 5))
    probe("aufgelaufenes Soll", vorgabe, None, lambda k: _wert_plus(k["jahr"]["aufgelaufen"][-1]["soll_je_kwp"], 5))
    probe("Jahres-Soll", vorgabe, None, lambda k: _wert_plus(k["jahr"]["soll_jahr_je_kwp"], 5))
    if jahr_laufend:
        probe("Hochrechnung", jahr_laufend, None, lambda k: _wert_plus(k["jahr"]["hochrechnung"]["lage"], 5))
    else:
        proben.append(("Hochrechnung (kein laufendes Jahr an der Kopie)", False))
    probe("Hochrechnung im abgeschlossenen Jahr", abgeschlossen, None, lambda k: k["jahr"].__setitem__(
        "hochrechnung", {"abgeleitet": True, "lage": {"wert": 1, "n": 1, "status": "ok"}}))
    probe("Liste der Regionen", vorgabe, None, lambda k: k["filter"]["optionen"]["regionen"].append("AT"))
    probe("Liste der Regionen: gewählte Region ohne Reihe fehlt", antworten[(None, "AT")], "AT",
          lambda k: k["filter"]["optionen"]["regionen"].remove("AT"))
    probe("Stand der Quelle", vorgabe, None, lambda k: k["quelle"].__setitem__("stand", "2000-01-01"))
    probe("Länder-Monat", vorgabe, None, lambda k: k["laender"].__setitem__("monat", "2000-01"))
    z_lage = next(iter(lage))
    probe("Block «Lage»", lage[z_lage], None,
          lambda k: _wert_plus(erster(k["sonnenschein"]["regionen"], "sonnenschein")["sonnenschein"], 1, "stunden"),
          lambda k, f: lage_block_pruefen(k, e, roh, f))
    probe("Block «Lage»: gezählte Monate", lage["12m"], None,
          lambda k: k["sonnenschein"]["deutschland"].__setitem__("monate_gezaehlt", 11),
          lambda k, f: lage_block_pruefen(k, e, roh, f))
    probe("Sonnenjahr «Photovoltaik»", pv[(None, None)], None,
          lambda k: _wert_plus(k["sonnenschein"]["sonnenjahr"], 1, "prozent"),
          lambda k, f: pv_block_pruefen(k, None, e, roh, f))
    probe("Sonnenjahr ohne Reihe", pv[(None, "AT")], "AT",
          lambda k: k["sonnenschein"].__setitem__("sonnenjahr", copy.deepcopy(pv[(None, None)]["sonnenschein"]["sonnenjahr"])),
          lambda k, f: pv_block_pruefen(k, "AT", e, roh, f))
    return proben


def _n_plus(wert: dict) -> None:
    wert["n"] = wert.get("n", 0) + 1


def _wert_plus(wert: dict, um: float, schluessel: str = "wert") -> None:
    wert[schluessel] = wert[schluessel] + um
