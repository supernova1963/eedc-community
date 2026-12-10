"""Gruppenlogik der neuen Seite (``dz/gruppen.py``, ``dz/antwort.py``) — «Community-Site: Neu», Schritt A1.

Bau-Konzept Fassung 3: Mindestgruppe drei, Quartile ab fünf (§2 Regel 3), Zeile «übrige» mit Nachrücken
(§2 Regel 5), «vorläufig» (§2 Regel 7), Zusammenlegung und Erweiterung (§5). Reine Funktionen, keine
Datenbank; jede Regel mit Gegenprobe im selben Test.
"""
from __future__ import annotations

from dz import antwort, gruppen
from dz.gruppen import GROESSE, MINDESTGRUPPE, QUARTILE_AB, Zeile


def _schluessel(klassen):
    return [k.schluessel for k in klassen]


# ── Zusammenlegung (§5 Regeln 1 bis 4) ─────────────────────────────────────────────────────────────


def test_zusammenlegung_oben():
    # Erfundene Besetzung: 10 · 20 · 30 · 40 · 30 · 5 · 3 · 1 → «über 40» (1) geht mit «über 30 bis 40» (3) auf.
    klassen = gruppen.zusammenlegen(GROESSE, [10, 20, 30, 40, 30, 5, 3, 1])
    assert _schluessel(klassen) == ["bis-2", "2-7", "7-10", "10-15", "15-25", "25-30", "ueber-30"]
    oben = klassen[-1]
    assert (oben.name, oben.status) == ("über 30 kWp", gruppen.STATUS_ZUSAMMENGELEGT)
    assert klassen[0].status == gruppen.STATUS_OK
    # Gegenprobe: oberste Klasse mit drei Anlagen bleibt stehen.
    assert len(gruppen.zusammenlegen(GROESSE, [10, 20, 30, 40, 30, 5, 3, 3])) == 8
    # Solange die oberste unter drei bleibt, geht es weiter nach unten.
    assert _schluessel(gruppen.zusammenlegen(GROESSE, [5, 5, 5, 5, 5, 5, 1, 1]))[-1] == "ueber-25"


def test_zusammenlegung_unten():
    klassen = gruppen.zusammenlegen(GROESSE, [1, 1, 5, 5, 5, 5, 5, 5])
    assert klassen[0].schluessel == "bis-10"
    assert klassen[0].name == "bis 10 kWp" and klassen[0].status == gruppen.STATUS_ZUSAMMENGELEGT
    assert len(klassen) == 6
    # Gegenprobe: unterste mit drei bleibt.
    assert gruppen.zusammenlegen(GROESSE, [3, 3, 5, 5, 5, 5, 5, 5])[0].schluessel == "bis-2"


def test_zusammenlegung_innen_kleinerer_nachbar_und_gleichstand():
    # Innere Klasse (2) mit dem kleineren Nachbarn (4 statt 5).
    klassen = gruppen.zusammenlegen(GROESSE, [5, 2, 4, 5, 5, 5, 5, 5])
    assert _schluessel(klassen)[:3] == ["bis-2", "2-10", "10-15"]
    assert klassen[1].name == "über 2 bis 10 kWp"
    # Gleichstand der Nachbarn: mit dem unteren.
    klassen = gruppen.zusammenlegen(GROESSE, [5, 2, 5, 5, 5, 5, 5, 5])
    assert _schluessel(klassen)[:2] == ["bis-7", "7-10"]


def test_zusammenlegung_mehrere_innere_kleinste_zuerst():
    # 10 · 2 · 3 · 2 · 4 · …: die kleinste innere zuerst, bei Gleichstand die untere (Index 1) — sie geht mit
    # dem kleineren Nachbarn (3) auf; neu gezählt geht die verbleibende (2) mit 4 statt mit 5.
    klassen = gruppen.zusammenlegen(GROESSE, [10, 2, 3, 2, 4, 10, 10, 10])
    assert _schluessel(klassen) == ["bis-2", "2-10", "10-25", "25-30", "30-40", "ueber-40"]
    # Gegenprobe: von oben abgearbeitet ergäbe sich 2-15 · 15-25 — das ist nicht die Regel.
    assert "2-15" not in _schluessel(klassen)


def test_klassen_bis_einschliesslich_und_speicher():
    assert GROESSE.index(25.0) == GROESSE.index(20.0) and GROESSE.index(25.01) == GROESSE.index(30.0)
    s = gruppen.SPEICHER_JE_KWP
    assert s.spanne(s.index(gruppen.speicher_je_kwp(None, 10)), s.index(0)).name == "ohne"
    assert s.spanne(s.index(0.7), s.index(0.7)).name == "über 0 bis 0,7 kWh je kWp"
    assert s.index(gruppen.speicher_je_kwp(7.0, 10)) == s.index(0.5)   # 0,7 gehört zu «bis 0,7»
    assert s.index(gruppen.speicher_je_kwp(7.1, 10)) == s.index(1.3)   # über 0,7 bis 1,3
    assert s.index(1.31) == 3


# ── Antwortform: Mindestgruppe, Quartile ab fünf ───────────────────────────────────────────────────


def test_quartile_ab_fuenf_und_unter_mindestgruppe():
    assert (MINDESTGRUPPE, QUARTILE_AB) == (3, 5)
    assert antwort.verteilung([1.0, 2.0]) == {"status": gruppen.STATUS_UNTER}
    assert antwort.verteilung([]) == {"status": gruppen.STATUS_UNTER}
    drei = antwort.verteilung([1.0, 2.0, 9.0])
    assert drei == {"wert": 2.0, "n": 3, "status": "ok"}
    assert "q1" not in antwort.verteilung([1.0, 2.0, 3.0, 4.0])
    fuenf = antwort.verteilung([1.0, 2.0, 3.0, 4.0, 5.0])
    assert (fuenf["q1"], fuenf["wert"], fuenf["q3"], fuenf["n"]) == (2.0, 3.0, 4.0, 5)
    assert antwort.wert(10.0, 2) == {"status": gruppen.STATUS_UNTER}
    assert antwort.wert(10.0, 0) == {"status": gruppen.STATUS_UNTER}
    assert antwort.wert(10.0, 3) == {"wert": 10.0, "n": 3, "status": "ok"}


def test_abstandsregel_lagewerte_erlaubt():
    """§2 Regel 16: Abstand 0 und ab 3 zeigen, 1 und 2 nicht — je Obergruppe; ohne Obergruppe immer."""
    assert gruppen.lagewerte_erlaubt(5)
    assert [gruppen.lagewerte_erlaubt(5, [5 + d]) for d in range(5)] == [True, False, False, True, True]
    assert not gruppen.lagewerte_erlaubt(5, [9, 6])          # eine Obergruppe genügt
    assert gruppen.lagewerte_erlaubt(5, [8, 5])
    # In der Antwortform: verborgen wie eine zu kleine Gruppe, ohne Wert und ohne Zahl.
    werte = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert antwort.verteilung(werte, obergruppen=[6]) == {"status": gruppen.STATUS_UNTER}
    assert antwort.verteilung(werte, obergruppen=[7]) == {"status": gruppen.STATUS_UNTER}
    # Gegenprobe: Abstand 0 und 3, und ohne Obergruppe.
    for ober in ([5], [8], []):
        assert antwort.verteilung(werte, obergruppen=ober)["n"] == 5


def test_abstandsregel_mehrere_stufen():
    """§2 Regel 16, mehrere Stufen: ist eine Obergruppe selbst nach der Regel verborgen, zählen ihre Obergruppen mit.

    Zelle = Region = Größe (je drei Anlagen), ganze Community eine oder zwei mehr: Region und Größe sind verborgen
    (Abstand zur Community 1 oder 2), die Zelle hätte zu ihnen Abstand 0 — sie zeigte deren Werte.
    """
    O = gruppen.Obergruppe
    for mehr in (1, 2):
        alle = O(3 + mehr)
        assert not gruppen.lagewerte_erlaubt(3, [O(3, (alle,))])            # Region verborgen
        assert not gruppen.lagewerte_erlaubt(3, [O(3, (alle,)), O(3, (alle,))])
        # Gegenprobe: nur eine Stufe gezählt (die Obergruppen ohne ihre eigenen) zeigte die Zelle.
        assert gruppen.lagewerte_erlaubt(3, [3, 3])
    # Abstand 0 oder 3 zur Community: Region und Größe gezeigt, die Zelle auch.
    for mehr in (0, 3):
        alle = O(3 + mehr)
        assert gruppen.lagewerte_erlaubt(3, [O(3, (alle,)), O(3, (alle,))])
    # Eine gezeigte Obergruppe hält die Stufen darüber ab: Region 6 (Community 9, Abstand 3), Zelle 3 (Abstand 3).
    assert gruppen.lagewerte_erlaubt(3, [O(6, (O(9),))])
    # Drei Stufen: Zelle 3 · darüber 3 · darüber 3 · ganz oben 4 — die beiden mittleren sind verborgen (sie zeigten
    # über den Abstand 0 die Werte der nächsten), also zählt die oberste mit: Abstand 1.
    assert not gruppen.lagewerte_erlaubt(3, [O(3, (O(3, (O(4),)),))])
    assert gruppen.lagewerte_erlaubt(3, [O(3, (O(3, (O(6),)),))])          # Gegenprobe: oben Abstand 3


def test_uebrige_mit_schwelle_acht_regel_17():
    """§2 Regel 17: die Reihe einer Summe neben Lagewerten entsteht mit der Schwelle acht (Regel 5 mit Nachrücken)."""
    assert gruppen.SUMME_NEBEN_LAGE_AB == 8
    zeilen = [Zeile("A", 70.0, 7), Zeile("B", 100.0, 10), Zeile("C", 120.0, 12)]
    e = gruppen.mit_uebrige(zeilen, gruppen.SUMME_NEBEN_LAGE_AB)
    # A (7) geht in den Rest; Rest 7 < 8 → die kleinste gezeigte (B) rückt nach.
    assert set(e.gezeigt) == {"C"} and e.im_rest == ["A", "B"] and (e.uebrige.summe, e.uebrige.n) == (170.0, 17)
    assert e.zeile_fuer("A") == (e.uebrige, gruppen.STATUS_UEBRIGE)
    assert _gesamt_minus_gezeigt(zeilen, e) == 170.0 != 70.0
    # Gegenprobe: mit der Mindestgruppe als Schwelle stünde A allein da (Gesamt minus Gezeigtes = nichts).
    assert set(gruppen.mit_uebrige(zeilen).gezeigt) == {"A", "B", "C"}
    # Ab acht steht jede Region selbst.
    e = gruppen.mit_uebrige([Zeile("A", 80.0, 8), Zeile("C", 120.0, 12)], gruppen.SUMME_NEBEN_LAGE_AB)
    assert set(e.gezeigt) == {"A", "C"} and e.uebrige.n == 0


# ── Zeile «übrige» mit Nachrücken (§2 Regel 5) ─────────────────────────────────────────────────────


def _gesamt_minus_gezeigt(zeilen, ergebnis):
    return sum(z.summe for z in zeilen) - sum(z.summe for z in ergebnis.gezeigt.values())


def test_uebrige_rest_leer_und_rest_ab_drei():
    zeilen = [Zeile("A", 50.0, 5), Zeile("B", 30.0, 3)]
    e = gruppen.mit_uebrige(zeilen)
    assert set(e.gezeigt) == {"A", "B"} and e.uebrige.n == 0
    assert _gesamt_minus_gezeigt(zeilen, e) == 0
    zeilen = [Zeile("A", 50.0, 5), Zeile("B", 10.0, 1), Zeile("C", 20.0, 2)]
    e = gruppen.mit_uebrige(zeilen)
    assert set(e.gezeigt) == {"A"} and (e.uebrige.summe, e.uebrige.n) == (30.0, 3)
    assert e.im_rest == ["B", "C"]


def test_uebrige_nachruecken_kleinste_und_gleichstand():
    # Rest eine Anlage → die kleinste gezeigte Gruppe (4) rückt nach.
    zeilen = [Zeile("A", 40.0, 4), Zeile("B", 90.0, 9), Zeile("C", 7.0, 1)]
    e = gruppen.mit_uebrige(zeilen)
    assert set(e.gezeigt) == {"B"} and (e.uebrige.summe, e.uebrige.n) == (47.0, 5)
    # Gegenprobe ohne Nachrücken: Gesamt minus Gezeigtes wäre die Summe der einen Anlage C.
    assert _gesamt_minus_gezeigt(zeilen, e) == 47.0 != 7.0
    # Gleichstand (A und B je 4): die erste der Reihe rückt nach.
    zeilen = [Zeile("A", 40.0, 4), Zeile("B", 44.0, 4), Zeile("C", 7.0, 2), Zeile("D", 90.0, 9)]
    e = gruppen.mit_uebrige(zeilen)
    assert set(e.gezeigt) == {"B", "D"} and e.im_rest == ["A", "C"]
    # Nur eine Gruppe abgefragt: A steht im Rest → die Zeile «übrige», B → die eigene.
    assert e.zeile_fuer("A") == (e.uebrige, gruppen.STATUS_UEBRIGE)
    assert e.zeile_fuer("B") == (e.gezeigt["B"], gruppen.STATUS_OK)
    # Rest zwei, aber keine gezeigte Gruppe mehr: der Rest bleibt unter drei (die Antwort verbirgt ihn).
    e = gruppen.mit_uebrige([Zeile("A", 1.0, 1), Zeile("B", 1.0, 1)])
    assert not e.gezeigt and e.uebrige.n == 2


# ── Erweiterung im Rechner (§5) ────────────────────────────────────────────────────────────────────

_WAHL = dict(region="NW", ausrichtung="süd", eauto=True, waermepumpe=True, speicherklasse="0-0.7")
_ANDERS = dict(region="BY", ausrichtung="ost", eauto=False, waermepumpe=False, speicherklasse="ohne")
_ROH = [GROESSE.spanne(i, i) for i in range(GROESSE.anzahl)]


def _anlage(nr, kwp=12.0, **abweichend):
    return gruppen.RechnerAnlage(id=nr, kwp=kwp, **{**_WAHL, **abweichend})


def _klasse(kwp):
    return gruppen.klasse_fuer(_ROH, GROESSE, kwp)


def test_erweiterung_je_stufe():
    reihenfolge = gruppen.ERWEITERUNG_REIHENFOLGE
    for stufe in range(len(reihenfolge)):
        # Eine Anlage passt genau; zwei weichen in den ersten stufe+1 Merkmalen ab.
        weg = {k: _ANDERS[k] for k in reihenfolge[: stufe + 1]}
        anlagen = [_anlage(1), _anlage(2, **weg), _anlage(3, **weg)]
        e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH)
        assert e.weggelassen == list(reihenfolge[: stufe + 1]), stufe
        assert sorted(e.anlage_ids) == [1, 2, 3] and not e.verbreitert
    # Gegenprobe: reicht die Gruppe, fällt nichts weg.
    anlagen = [_anlage(1), _anlage(2), _anlage(3), _anlage(4, region="BY")]
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH)
    assert e.weggelassen == [] and sorted(e.anlage_ids) == [1, 2, 3]


def test_erweiterung_groessenklasse_faellt_nie_weg_wird_verbreitert():
    # In «über 10 bis 15» nur eine Anlage; Nachbarn: «über 7 bis 10» mit fünf, «über 15 bis 25» mit zwei.
    anlagen = [_anlage(1, kwp=12.0, **_ANDERS)]
    anlagen += [_anlage(10 + i, kwp=9.0) for i in range(5)]
    anlagen += [_anlage(20 + i, kwp=20.0) for i in range(2)]
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH)
    assert e.weggelassen == list(gruppen.ERWEITERUNG_REIHENFOLGE)
    assert e.verbreitert and e.groessenklasse.schluessel == "10-25"   # der kleinere Nachbar
    assert sorted(e.anlage_ids) == [1, 20, 21]
    # Gegenprobe: die fünf Anlagen der Nachbarklasse zählen nie, solange die Klasse genügt.
    anlagen = [_anlage(1, kwp=12.0), _anlage(2, kwp=12.0), _anlage(3, kwp=12.0)] + [_anlage(9, kwp=9.0)]
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH)
    assert sorted(e.anlage_ids) == [1, 2, 3] and e.groessenklasse.schluessel == "10-15"


# ── «Vorläufig» (§2 Regel 7) ──────────────────────────────────────────────────────────────────────

OKT, NOV, DEZ = (2026, 10), (2026, 11), (2026, 12)


def test_vorlaeufig():
    # Unter 80 % des Vormonats (erfunden: 60 von 100, Schwelle 80).
    assert gruppen.ist_vorlaeufig({OKT: 100, NOV: 60})
    assert gruppen.juengster_monat({OKT: 100, NOV: 60}) == NOV
    # Ab 80 %: nicht mehr.
    assert not gruppen.ist_vorlaeufig({OKT: 100, NOV: 80})
    assert gruppen.ist_vorlaeufig({OKT: 100, NOV: 79})
    # Folgemonat mit ein oder zwei Anlagen ändert nichts.
    assert gruppen.juengster_monat({OKT: 100, NOV: 60, DEZ: 2}) == NOV
    assert gruppen.ist_vorlaeufig({OKT: 100, NOV: 60, DEZ: 2})
    # Folgemonat erreicht die Mindestgruppe: er ist der jüngste Monat; November ist es nicht mehr.
    assert gruppen.juengster_monat({OKT: 100, NOV: 60, DEZ: 3}) == DEZ
    assert gruppen.ist_vorlaeufig({OKT: 100, NOV: 60, DEZ: 3})          # gilt jetzt dem Dezember
    assert not gruppen.ist_vorlaeufig({OKT: 100, NOV: 60, DEZ: 50})     # 50 ≥ 80 % von 60
    # Ein älterer Monat wird nie vorläufig: Oktober (10 von 100) zählt nicht, nur der jüngste.
    assert not gruppen.ist_vorlaeufig({(2026, 9): 100, OKT: 10, NOV: 90})


# ── Summen über mehrere Monate (§2 Regel 14) ───────────────────────────────────────────────────────


def test_reihe_ueber_monate_je_monat_eigene_zelle_oder_rest():
    # Anlagen 1–5 Gruppe A, 6–8 Gruppe B, 9 (Januar) bzw. 9–11 (Februar) Gruppe C.
    gruppe = {**{i: "A" for i in range(1, 6)}, **{i: "B" for i in range(6, 9)}, **{i: "C" for i in range(9, 12)}}
    jan = {**{i: 10.0 for i in range(1, 6)}, 6: 2.0, 7: 2.0, 8: 2.0, 9: 7.0}   # C (1) im Rest, B (3) rückt nach
    feb = {**{i: 10.0 for i in range(1, 6)}, 6: 3.0, 7: 3.0, 8: 3.0, 9: 1.0, 10: 1.0, 11: 1.0}
    je_monat = {(2024, 1): jan, (2024, 2): feb}

    def summe(gefragt):
        return gruppen.reihe_ueber_monate(je_monat, gruppe.get, ["A", "B", "C"], gefragt)

    a, b, c, rest = summe("A"), summe("B"), summe("C"), summe(gruppen.UEBRIGE)
    assert (a.summe, a.monate, len(a.anlagen), a.status) == (100.0, [(2024, 1), (2024, 2)], 5, "ok")
    assert (b.summe, b.monate) == (9.0, [(2024, 2)])            # Januar von B steht im Rest
    assert (c.summe, c.monate, len(c.anlagen)) == (3.0, [(2024, 2)], 3)
    assert (rest.summe, rest.monate, len(rest.anlagen), rest.status) == (13.0, [(2024, 1)], 4, "uebrige")
    # Gegenprobe: Gesamt minus Gezeigtes ist genau der Rest (vier Anlagen), nicht die eine Anlage 9.
    gesamt = gruppen.reihe_ueber_monate(je_monat)
    assert gesamt.summe - a.summe - b.summe - c.summe == rest.summe != 7.0
    # Ganze Community: ein Monat unter drei Anlagen zählt nicht.
    frueh = gruppen.reihe_ueber_monate({**je_monat, (2023, 12): {1: 99.0, 2: 99.0}})
    assert (frueh.summe, frueh.monate[0]) == (gesamt.summe, (2024, 1))
    # Keine eigene Zelle in keinem Monat → die Zeile «übrige».
    nur_jan = gruppen.reihe_ueber_monate({(2024, 1): jan}, gruppe.get, ["A", "B", "C"], "B")
    assert (nur_jan.status, nur_jan.summe) == ("uebrige", 13.0)
