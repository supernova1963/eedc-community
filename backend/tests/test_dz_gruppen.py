"""Gruppenlogik der neuen Seite (``dz/gruppen.py``, ``dz/antwort.py``) — «Community-Site: Neu», Schritt A1.

Durchschnitt neben dem Median, Zeile «übrige» mit Nachrücken (§2 Regel 5), «vorläufig» (§2 Regel 7) und das Ende von
«12 Monate» (§2 Regel 11), Zusammenlegung und Erweiterung (§5). Reine Funktionen, keine Datenbank; jede Regel mit
Gegenprobe im selben Test.

Seit Schritt A5b (Gernot 10.12.2026) ist die Mindestgruppe eins, Quartile ab zwei. Die Tests des Mechanismus setzen
die Schwellen selbst auf drei und fünf (Fixture ``schwellen_drei_fuenf``), damit sie an keiner Konstante hängen; die
Tests unten unter «Schwelle eins» prüfen die echten Konstanten.
"""
from __future__ import annotations

import pytest

from dz import antwort, gruppen
from dz.gruppen import GROESSE, Zeile


def _schluessel(klassen):
    return [k.schluessel for k in klassen]


# ── Zusammenlegung (§5 Regeln 1 bis 4) ─────────────────────────────────────────────────────────────


@pytest.mark.usefixtures("schwellen_drei_fuenf")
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


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_zusammenlegung_unten():
    klassen = gruppen.zusammenlegen(GROESSE, [1, 1, 5, 5, 5, 5, 5, 5])
    assert klassen[0].schluessel == "bis-10"
    assert klassen[0].name == "bis 10 kWp" and klassen[0].status == gruppen.STATUS_ZUSAMMENGELEGT
    assert len(klassen) == 6
    # Gegenprobe: unterste mit drei bleibt.
    assert gruppen.zusammenlegen(GROESSE, [3, 3, 5, 5, 5, 5, 5, 5])[0].schluessel == "bis-2"


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_zusammenlegung_innen_kleinerer_nachbar_und_gleichstand():
    # Innere Klasse (2) mit dem kleineren Nachbarn (4 statt 5).
    klassen = gruppen.zusammenlegen(GROESSE, [5, 2, 4, 5, 5, 5, 5, 5])
    assert _schluessel(klassen)[:3] == ["bis-2", "2-10", "10-15"]
    assert klassen[1].name == "über 2 bis 10 kWp"
    # Gleichstand der Nachbarn: mit dem unteren.
    klassen = gruppen.zusammenlegen(GROESSE, [5, 2, 5, 5, 5, 5, 5, 5])
    assert _schluessel(klassen)[:2] == ["bis-7", "7-10"]


@pytest.mark.usefixtures("schwellen_drei_fuenf")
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


# ── Antwortform: Mindestgruppe, Quartile (gesetzt drei und fünf) ───────────────────────────────────────────────────


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_quartile_ab_fuenf_und_unter_mindestgruppe():
    assert (gruppen.MINDESTGRUPPE, gruppen.QUARTILE_AB) == (3, 5)
    assert antwort.verteilung([1.0, 2.0]) == {"status": gruppen.STATUS_UNTER}
    assert antwort.verteilung([]) == {"status": gruppen.STATUS_UNTER}
    # Durchschnitt: das arithmetische Mittel derselben Werteliste, ab drei Anlagen wie der Median.
    drei = antwort.verteilung([1.0, 2.0, 9.0])
    assert drei == {"wert": 2.0, "mittelwert": 4.0, "n": 3, "status": "ok"}
    assert "q1" not in antwort.verteilung([1.0, 2.0, 3.0, 4.0])
    fuenf = antwort.verteilung([1.0, 2.0, 3.0, 4.0, 5.0])
    assert (fuenf["q1"], fuenf["wert"], fuenf["q3"], fuenf["n"], fuenf["mittelwert"]) == (2.0, 3.0, 4.0, 5, 3.0)
    # Gleiche Stellen wie der Median; ganze Zahlen bei null Stellen.
    assert antwort.verteilung([1.0, 1.0, 2.0], stellen=1)["mittelwert"] == 1.3
    assert antwort.verteilung([1.0, 2.0, 2.0], stellen=0) == {"wert": 2, "mittelwert": 2, "n": 3, "status": "ok"}
    assert antwort.wert(10.0, 2) == {"status": gruppen.STATUS_UNTER}
    assert antwort.wert(10.0, 0) == {"status": gruppen.STATUS_UNTER}
    assert antwort.wert(10.0, 3) == {"wert": 10.0, "n": 3, "status": "ok"}


# ── Die eine Rundung (Schritt A7, Punkt 1) ──────────────────────────────────────────────────────────────────────────


def test_runden_kaufmaennisch_einmal_auf_die_stellen_der_seite():
    """Hälfte weg von der Null, auch negativ; Gleitkomma-Rauschen knapp unter der Hälfte zählt als Hälfte, ein Wert
    deutlich darunter nicht; null Stellen ergeben eine ganze Zahl, nie «−0,0». Erfundene Werte."""
    r = antwort._runden
    assert (r(512.5, 0), r(-512.5, 0), r(0.5, 0), r(1.5, 0), r(2.5, 0)) == (513, -513, 1, 2, 3)
    assert (r(2.675, 2), r(1.005, 2), r(-2.675, 2), r(0.25, 1), r(0.35, 1)) == (2.68, 1.01, -2.68, 0.3, 0.4)
    # Rauschen: 841,4999999999 ist eine gerechnete 841,5 (zwölf gültige Ziffern), 841,49 bleibt darunter.
    assert (r(841.4999999999, 0), r(841.49, 0), r(1234567.8499999999, 1)) == (842, 841, 1234567.9)
    assert r(0.1 + 0.2, 1) == 0.3 and r(72.4567, 0) == 72 and r(21.5482, 1) == 21.5
    assert isinstance(r(72.4567, 0), int) and isinstance(r(21.5482, 1), float)
    assert str(r(-0.04, 1)) == "0.0" and r(0.0, 0) == 0 and isinstance(r(0.0, 0), int)
    # Die Antwortform rundet über dieselbe Funktion.
    assert antwort.wert(512.5, 1, stellen=0)["wert"] == 513
    assert antwort.verteilung([2.675], stellen=2)["wert"] == 2.68
    # Gegenprobe: das eingebaute round() rundet hier anders (zur geraden Ziffer bzw. am binären Wert).
    assert (round(512.5), round(2.675, 2), round(0.25, 1), round(841.4999999999)) == (512, 2.67, 0.2, 841)


# ── Zeile «übrige» mit Nachrücken (§2 Regel 5) ─────────────────────────────────────────────────────


def _gesamt_minus_gezeigt(zeilen, ergebnis):
    return sum(z.summe for z in zeilen) - sum(z.summe for z in ergebnis.gezeigt.values())


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_uebrige_rest_leer_und_rest_ab_drei():
    zeilen = [Zeile("A", 50.0, 5), Zeile("B", 30.0, 3)]
    e = gruppen.mit_uebrige(zeilen)
    assert set(e.gezeigt) == {"A", "B"} and e.uebrige.n == 0
    assert _gesamt_minus_gezeigt(zeilen, e) == 0
    zeilen = [Zeile("A", 50.0, 5), Zeile("B", 10.0, 1), Zeile("C", 20.0, 2)]
    e = gruppen.mit_uebrige(zeilen)
    assert set(e.gezeigt) == {"A"} and (e.uebrige.summe, e.uebrige.n) == (30.0, 3)
    assert e.im_rest == ["B", "C"]


@pytest.mark.usefixtures("schwellen_drei_fuenf")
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


@pytest.mark.usefixtures("schwellen_drei_fuenf")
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


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_erweiterung_groessenklasse_faellt_nie_weg_wird_verbreitert():
    """Schritt A5 (Gernot 10.12.2026, «Nachbar mit mehr Anlagen»): verbreitert wird zur Nachbarklasse mit mehr
    zählenden Anlagen (Gleichstand: die untere) — nicht mehr zur kleineren nach Regel 3 der Zusammenlegung."""
    # In «über 10 bis 15» nur eine Anlage; Nachbarn: «über 7 bis 10» mit fünf, «über 15 bis 25» mit zwei.
    anlagen = [_anlage(1, kwp=12.0, **_ANDERS)]
    anlagen += [_anlage(10 + i, kwp=9.0) for i in range(5)]
    anlagen += [_anlage(20 + i, kwp=20.0) for i in range(2)]
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH)
    assert e.weggelassen == list(gruppen.ERWEITERUNG_REIHENFOLGE)
    assert e.verbreitert and e.groessenklasse.schluessel == "7-15"   # der Nachbar mit mehr Anlagen
    assert e.groessenklasse.name == "über 7 bis 15 kWp" and e.groessenklasse.status == gruppen.STATUS_ZUSAMMENGELEGT
    assert sorted(e.anlage_ids) == [1, 10, 11, 12, 13, 14]
    # Gegenprobe zur alten Regel: der kleinere Nachbar ergäbe «über 10 bis 25».
    assert e.groessenklasse.schluessel != "10-25"
    # Gleichstand (zwei und zwei): die untere.
    anlagen = [_anlage(1, kwp=12.0), _anlage(10, kwp=9.0), _anlage(11, kwp=9.0), _anlage(20, kwp=20.0),
               _anlage(21, kwp=20.0)]
    e = gruppen.erweitern(anlagen, {}, _klasse(12.0), _ROH)
    assert e.groessenklasse.schluessel == "7-15" and sorted(e.anlage_ids) == [1, 10, 11]
    # Die Größe fällt nie weg: reicht die Klasse, zählen die Anlagen der Nachbarklasse nie.
    anlagen = [_anlage(1, kwp=12.0), _anlage(2, kwp=12.0), _anlage(3, kwp=12.0)] + [_anlage(9, kwp=9.0)]
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH)
    assert sorted(e.anlage_ids) == [1, 2, 3] and e.groessenklasse.schluessel == "10-15" and not e.verbreitert


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_erweiterung_verbreitert_schritt_fuer_schritt_oberste_und_unterste_klasse():
    """Oberste und unterste Klasse haben nur einen Nachbarn; Schritt für Schritt, bis die Mindestgruppe zählt. Reicht die ganze
    Reihe nicht, bleibt es bei der weitesten Gruppe."""
    # «über 40»: eine Anlage; «über 30 bis 40»: eine; «über 25 bis 30»: zwei → zwei Schritte nach unten.
    anlagen = [_anlage(1, kwp=45.0), _anlage(2, kwp=35.0), _anlage(3, kwp=28.0), _anlage(4, kwp=28.0)]
    e = gruppen.erweitern(anlagen, {}, _klasse(45.0), _ROH)
    assert e.groessenklasse.schluessel == "ueber-25" and sorted(e.anlage_ids) == [1, 2, 3, 4]
    # Gegenprobe: mit zwei Anlagen über 40 reicht ein Schritt.
    e = gruppen.erweitern(anlagen + [_anlage(5, kwp=45.0)], {}, _klasse(45.0), _ROH)
    assert e.groessenklasse.schluessel == "ueber-30"
    # «bis 2»: nach oben.
    e = gruppen.erweitern([_anlage(1, kwp=1.0)] + [_anlage(10 + i, kwp=5.0) for i in range(3)], {}, _klasse(1.0), _ROH)
    assert e.groessenklasse.schluessel == "bis-7" and e.verbreitert
    # Die ganze Reihe mit zwei Anlagen: die weiteste Gruppe, keine Mindestgruppe.
    e = gruppen.erweitern([_anlage(1, kwp=1.0), _anlage(2, kwp=45.0)], {}, _klasse(1.0), _ROH)
    assert e.groessenklasse.schluessel == "alle" and sorted(e.anlage_ids) == [1, 2] and e.verbreitert


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_erweiterung_zaehlt_an_der_uebergebenen_menge():
    """Gezählt wird an den übergebenen Anlagen (Rechner: mit Ertrag im Zeitraum); eine Anlage ohne Ertrag zählt nicht,
    gehört aber zur Gruppe. Ohne Menge zählt jede Anlage."""
    anlagen = [_anlage(1), _anlage(2), _anlage(3), _anlage(4, region="BY"), _anlage(5, region="BY")]
    # Ohne Menge: drei Anlagen mit allen Merkmalen — nichts fällt weg.
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH)
    assert e.weggelassen == [] and e.zaehlende_ids == [1, 2, 3]
    # Anlage 3 ohne Ertrag: zwei zählen → die Region fällt weg; die Gruppe trägt auch Anlage 3.
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH, zaehlt={1, 2, 4, 5})
    assert e.weggelassen == ["region"]
    assert sorted(e.anlage_ids) == [1, 2, 3, 4, 5] and sorted(e.zaehlende_ids) == [1, 2, 4, 5]
    # Gegenprobe: zählt Anlage 3, bleibt die Region.
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH, zaehlt={1, 2, 3})
    assert e.weggelassen == [] and sorted(e.anlage_ids) == [1, 2, 3]
    # Verbreitert wird nach zählenden Anlagen: unten zwei Anlagen ohne Ertrag, oben eine mit Ertrag.
    anlagen = [_anlage(1, kwp=12.0), _anlage(2, kwp=12.0), _anlage(10, kwp=9.0), _anlage(11, kwp=9.0),
               _anlage(20, kwp=20.0)]
    e = gruppen.erweitern(anlagen, {}, _klasse(12.0), _ROH, zaehlt={1, 2, 20})
    assert e.groessenklasse.schluessel == "10-25" and sorted(e.zaehlende_ids) == [1, 2, 20]
    # Gegenprobe ohne Menge: unten zwei gegen oben eine — die untere.
    assert gruppen.erweitern(anlagen, {}, _klasse(12.0), _ROH).groessenklasse.schluessel == "7-15"


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_speicher_im_rechner_ohne_bis_10_ueber_10():
    s = gruppen.SPEICHER_RECHNER
    assert [s.spanne(i, i).name for i in range(s.anzahl)] == ["ohne", "bis 10 kWh", "über 10 kWh"]
    assert [s.spanne(i, i).schluessel for i in range(s.anzahl)] == ["ohne", "bis-10", "ueber-10"]
    assert s.index(gruppen.speicher_kwh(None)) == s.index(gruppen.speicher_kwh(0.0)) == s.index(gruppen.speicher_kwh(-1)) == 0
    assert s.index(gruppen.speicher_kwh(10.0)) == 1 and s.index(gruppen.speicher_kwh(10.01)) == 2   # bis einschließlich
    # Zusammengelegt am Bestand: «ohne» mit zwei Anlagen geht in der nächsten Klasse auf.
    assert [k.name for k in gruppen.zusammenlegen(s, [2, 10, 10])] == ["ohne oder bis 10 kWh", "über 10 kWh"]
    # Gegenprobe: die Reihe «Speicher je kWp» behält ihren Namen «über 0 bis 0,7 kWh je kWp».
    assert gruppen.SPEICHER_JE_KWP.spanne(1, 1).name == "über 0 bis 0,7 kWh je kWp"


# ── «Vorläufig» (§2 Regel 7) ──────────────────────────────────────────────────────────────────────

OKT, NOV, DEZ = (2026, 10), (2026, 11), (2026, 12)


@pytest.mark.usefixtures("schwellen_drei_fuenf")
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


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_ende_ohne_vorlaeufigen_monat():
    """§2 Regel 11: «12 Monate» und das laufende Jahr enden am jüngsten Monat, wenn er nicht vorläufig ist, sonst
    an seinem Vormonat."""
    assert gruppen.ende_ohne_vorlaeufigen({OKT: 100, NOV: 60}) == OKT            # vorläufig
    assert gruppen.ende_ohne_vorlaeufigen({OKT: 100, NOV: 80}) == NOV            # nicht vorläufig
    assert gruppen.ende_ohne_vorlaeufigen({(2026, 12): 100, (2027, 1): 10}) == (2026, 12)   # vorläufiger Januar
    assert gruppen.ende_ohne_vorlaeufigen({OKT: 100, NOV: 60, DEZ: 2}) == OKT    # Folgemonat unter drei zählt nicht
    assert gruppen.ende_ohne_vorlaeufigen({OKT: 2}) is None

# ── Summen über mehrere Monate (§2 Regel 14) ───────────────────────────────────────────────────────


@pytest.mark.usefixtures("schwellen_drei_fuenf")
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


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_zusammenlegung_kapazitaet_und_fahrleistung():
    """Schritt A4: die zwei neuen Klassenreihen — Grenzen «bis einschließlich», Zusammenlegung nach §5 (erfundene
    Besetzungen)."""
    k = gruppen.SPEICHER_KAPAZITAET
    assert k.grenzen == (5, 8, 10, 15, 20) and k.index(5.0) == 0 and k.index(5.01) == 1 and k.index(20.01) == 5
    klassen = gruppen.zusammenlegen(k, [10, 10, 2, 10, 10, 1])
    # oben: «über 20» (1) geht mit «über 15 bis 20» auf; innen: «über 8 bis 10» (2) mit dem kleineren Nachbarn (Gleichstand:
    # dem unteren).
    assert _schluessel(klassen) == ["bis-5", "5-10", "10-15", "ueber-15"]
    assert klassen[-1].name == "über 15 kWh" and klassen[1].status == gruppen.STATUS_ZUSAMMENGELEGT
    # Gegenprobe: jede Klasse mit drei bleibt stehen.
    assert len(gruppen.zusammenlegen(k, [3, 3, 3, 3, 3, 3])) == 6
    f = gruppen.FAHRLEISTUNG
    assert f.index(500.0) == 0 and f.index(500.5) == 1 and f.index(1000.0) == 1 and f.index(1000.1) == 2
    assert _schluessel(gruppen.zusammenlegen(f, [2, 10, 20])) == ["bis-1000", "ueber-1000"]
    assert [x.name for x in gruppen.zusammenlegen(f, [3, 10, 20])] == ["bis 500 km", "über 500 bis 1 000 km", "über 1 000 km"]


# ── Schwelle eins, Quartile ab zwei (Schritt A5b, echte Konstanten) ─────────────────────────────────


def test_konstanten_schwelle_eins_band_ab_zwei():
    """Gernot 10.12.2026: «Jetzt kippen: ab einer Anlage», «Band ab zwei Anlagen» — ein Wert aus einer Anlage erscheint
    mit seiner Anlagenzahl, Quartile ab zwei, bei einer Anlage keine; ohne Anlage kein Wert."""
    assert (gruppen.MINDESTGRUPPE, gruppen.QUARTILE_AB) == (1, 2)
    eine = antwort.verteilung([7.5])
    assert eine == {"wert": 7.5, "mittelwert": 7.5, "n": 1, "status": "ok"}   # keine Quartile
    zwei = antwort.verteilung([1.0, 3.0])
    assert (zwei["q1"], zwei["wert"], zwei["q3"], zwei["n"]) == (1.5, 2.0, 2.5, 2)
    assert antwort.wert(42.0, 1) == {"wert": 42.0, "n": 1, "status": "ok"}
    assert antwort.anzahl(1) == {"wert": 1, "n": 1, "status": "ok"}
    # Gegenprobe: ohne Anlage kein Wert, keine Zahl.
    assert antwort.verteilung([]) == antwort.wert(42.0, 0) == antwort.anzahl(0) == {"status": gruppen.STATUS_UNTER}


def test_schwelle_eins_klassen_und_uebrige_nur_bei_null():
    """Mit Mindestgruppe eins: eine leere Klasse wird zusammengelegt, eine Klasse mit einer Anlage nicht; eine Gruppe mit
    einer Anlage hat ihre eigene Zeile, keine «übrige»; die Erweiterung greift erst bei null zählenden Anlagen."""
    klassen = gruppen.zusammenlegen(GROESSE, [1, 4, 0, 6, 1, 0, 0, 1])
    # «über 7 bis 10» (0) geht mit dem kleineren Nachbarn auf; die leeren «über 25 bis 30» und «über 30 bis 40» gehen
    # mit «über 15 bis 25» (eine Anlage) auf; die Klassen mit einer Anlage bleiben je eine eigene oder tragen die Spanne.
    assert _schluessel(klassen) == ["bis-2", "2-10", "10-15", "15-40", "ueber-40"]
    assert klassen[0].status == klassen[-1].status == gruppen.STATUS_OK
    # Gegenprobe: ohne leere Klasse bleibt jede stehen.
    assert len(gruppen.zusammenlegen(GROESSE, [1] * 8)) == 8
    e = gruppen.mit_uebrige([Zeile("A", 50.0, 5), Zeile("B", 7.0, 1), Zeile("C", 0.0, 0)])
    assert set(e.gezeigt) == {"A", "B"} and e.uebrige.n == 0 and e.im_rest == ["C"]
    assert e.zeile_fuer("B") == (e.gezeigt["B"], gruppen.STATUS_OK)
    # Erweiterung: eine zählende Anlage reicht, null nicht.
    anlagen = [_anlage(1), _anlage(2, region="BY")]
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH)
    assert e.weggelassen == [] and e.anlage_ids == [1] and not e.verbreitert
    e = gruppen.erweitern(anlagen, _WAHL, _klasse(12.0), _ROH, zaehlt={2})
    assert e.weggelassen == ["region"] and sorted(e.zaehlende_ids) == [2]
    # «Vorläufig»: ein Folgemonat mit einer Anlage ist der jüngste Monat (er hat die Mindestgruppe).
    assert gruppen.juengster_monat({OKT: 100, NOV: 90, DEZ: 1}) == DEZ
    assert gruppen.ende_ohne_vorlaeufigen({OKT: 100, NOV: 90, DEZ: 1}) == NOV


# ── Feste Reihe und wählbare Werte (Schritt A6) ─────────────────────────────────────────────────────


@pytest.mark.usefixtures("schwellen_drei_fuenf")
def test_feste_reihe_saeulen_und_zeilen_liste():
    """Gernot 11.12.2026 («Nicht mehr zusammenlegen»): Säulen tragen jede Rohklasse mit eigenem Namen, leere als leeren
    Platz; die Zeilen-Liste nur Klassen mit Anlage. Unabhängig von der Schwelle; nichts heißt «alle»."""
    merkmal = {1: 1.5, 2: 12.0, 3: 12.0, 4: 50.0}
    saeulen = gruppen.feste_reihe(GROESSE, merkmal)
    assert [(k.schluessel, ids) for k, ids in saeulen] == [
        ("bis-2", [1]), ("2-7", []), ("7-10", []), ("10-15", [2, 3]), ("15-25", []), ("25-30", []), ("30-40", []),
        ("ueber-40", [4])]
    assert {k.status for k, _ in saeulen} == {gruppen.STATUS_OK}
    # Der leere Platz wird über die Antwortform zu «unter_mindestgruppe»; eine Klasse unter der Schwelle ebenso.
    assert antwort.anzahl(len(saeulen[1][1])) == antwort.anzahl(len(saeulen[3][1])) == {"status": gruppen.STATUS_UNTER}
    zeilen = gruppen.feste_reihe(GROESSE, merkmal, nur_mit_anlage=True)
    assert [k.name for k, _ in zeilen] == ["bis 2 kWp", "über 10 bis 15 kWp", "über 40 kWp"]
    jahre = gruppen.feste_reihe(gruppen.jahresreihe(2026, 2030), {1: 2026, 2: 2029}, nur_mit_anlage=True)
    assert [k.name for k, _ in jahre] == ["2026", "2029"]
    # Gegenprobe: zusammengelegt an denselben Werten gäbe es weniger Klassen mit Spannen-Namen.
    assert _schluessel(gruppen.zusammengelegte_reihe(GROESSE, merkmal.values())) == ["alle"]
    assert _schluessel(gruppen.zusammengelegte_reihe(gruppen.jahresreihe(2026, 2030), (2026, 2029))) == ["alle"]
    # Markierte Plätze einer zusammengelegten Klasse der Filterzeile: ihre Rohklassen.
    assert gruppen.rohschluessel(GROESSE, GROESSE.spanne(0, 2)) == ["bis-2", "2-7", "7-10"]
    assert gruppen.rohschluessel(GROESSE, GROESSE.spanne(3, 3)) == ["10-15"]


def test_wahlbar_zaehlt_wie_die_erweiterung():
    """Ein Wert ist wählbar, wenn ``zaehlende_anlagen`` — dieselbe Zählung wie ``erweitern`` — die Mindestgruppe trägt;
    dann erweitert ``erweitern`` nicht. Gegenprobe: nicht wählbar ⇒ ``erweitern`` lässt weg."""
    anlagen = [_anlage(1), _anlage(2, region="BY"), _anlage(3, region="BY", kwp=5.0)]
    klasse = _klasse(12.0)
    for merkmale, zaehlt, soll in (({"region": "NW"}, None, True), ({"region": "BY"}, {1}, False),
                                   ({"region": "BY"}, {2}, True), ({"region": "HE"}, None, False),
                                   ({"region": "BY", "eauto": False}, None, False)):
        assert gruppen.ist_waehlbar(anlagen, merkmale, klasse, zaehlt) is soll, merkmale
        e = gruppen.erweitern(anlagen, merkmale, klasse, _ROH, zaehlt)
        assert (e.weggelassen == [] and not e.verbreitert) is soll, merkmale
    assert gruppen.zaehlende_anlagen(anlagen, {"region": "BY"}, klasse, None) == [2]   # Anlage 3 in anderer Klasse
    assert gruppen.zaehlende_anlagen(anlagen, {"region": "BY"}, _klasse(5.0), None) == [3]
