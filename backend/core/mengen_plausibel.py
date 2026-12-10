"""SoT der Mengen-Plausibilität auf dem Community-Server (N-832, 3.12.2026).

**Das Problem.** Der Server nimmt jede Menge ``≥ 0`` an (``schemas.py::
MonatswertInput``) und rechnete sie in Schnitt, Kleinst-/Höchstwert, Summen und
Verteilungen ein. Ein einziger Monatswert mit einem Einheitenfehler —
Wärmepumpen-Strom 226 492 708,7 kWh bei 709 kWh Wärme — stellte den
Community-Schnitt des Wärmepumpen-Stroms im November 2026 auf 8 Mio. kWh;
Zählerstände statt Monatswerten (Heizwärme 57 664 kWh bei 1 752 kWh Strom)
verzerrten die Wärme.

**Entschieden (Gernot 3.12.2026):** geprüft wird **bei jeder Auswertung**
(Lesepfad). Gespeichert bleibt alles, abgelehnt wird nichts, das Schema bleibt —
eine unmögliche Menge zählt nur nicht mehr mit. Der Rohwert erscheint weiter in
der Monatsliste der eigenen Anlage (``benchmark.py::get_anlage_benchmark``,
``monatswerte``): das ist keine Faltung, sondern die Quelle.

**Regel W — Wärme gegen Strom.** Wärme (Heizung + Warmwasser) eines Monats
höchstens ``MONATS_ARBEITSZAHL_MAX`` × Wärmepumpen-Strom. Verletzt ein Monat
das, zählen **Strom, Heizwärme und Warmwasser** dieses Monats alle drei nicht —
welche der Zahlen falsch ist, ist nicht entscheidbar. Wörtlich genommen trifft
das auch Wärme > 0 bei Strom 0 (oder ohne Strom): Wärme ohne Strom kann keine
Wärmepumpe. Gegen den Strom wird **ohne** den funktionsfremden Abzug geprüft —
die Mengen-Regel soll das Unmögliche sperren, die strengere Fassung mit Abzug
gehört der Kennzahl (``wp_jaz.py::anlagen_jaz``).

**Regel V — Verbraucher gegen Hauszähler.** Ein Verbraucher kann im Monat nicht
mehr Strom ziehen, als Erzeugung + Netzbezug + Batterieentladung + V2H-Entladung
zusammen hergeben — mit dem Abstand ``MONATS_VERBRAUCHER_FAKTOR_MAX`` (Grund
dort: Verbraucher mit eigenem Netzzähler). Verletzt ein Verbraucher-Feld das,
zählt **dieses Feld** des Monats nicht; die übrigen Felder der Zeile bleiben.

* **Verbraucher** (aus ``models.py``): ``wp_stromverbrauch_kwh``,
  ``wallbox_ladung_kwh``, die E-Auto-**Heimladung** ``eauto_ladung_gesamt_kwh −
  eauto_ladung_extern_kwh`` (extern geladen ist kein Strom des Hauses) und
  ``sonstiges_verbrauch_kwh``. Nicht dazu: die Speicher-Ladung (Durchgang, ihr
  Gegenstück steht als Entladung in der Grenze), Balkonkraftwerk (Erzeuger).
* **Mit dem Feld fallen seine Teilmengen** — sie gehören zu derselben Messung,
  und ein Quotient aus Teil und gesperrtem Ganzen wäre schlimmer als keiner:
  ``wallbox_ladung_pv_kwh`` mit der Wallbox, ``eauto_ladung_pv_kwh`` und
  ``eauto_ladung_extern_kwh`` mit dem E-Auto. Eine Kennzahl, deren Nenner das
  Feld ist (PV-Anteil, Verbrauch je 100 km, Arbeitszahl), nimmt den Monat ganz
  heraus; die Kilometer selbst bleiben als Menge stehen.
* **Erzeugung** = der größere Wert aus ``ertrag_kwh`` und ``eigenverbrauch_kwh +
  einspeisung_kwh``. Beleg (Add-on ``services/community_service.py:537/575``,
  ``services/monats_fakten/bau.py:576``, ``fakten.py:88/111``): ``ertrag_kwh``
  trägt nur PV + Balkonkraftwerk, ``eigenverbrauch_kwh`` dagegen kommt aus der
  Erzeugung **hinter dem Hauszähler** und enthält einen weiteren Erzeuger
  (BHKW/Mini-KWK). Eigenverbrauch + Einspeisung ist keine exakte Erzeugung (er
  trägt Speicher-Entladung und V2H schon mit, die Ladung nicht), für eine
  Obergrenze mit Faktor 10 aber die belastbare Auskunft, die der Server hat.
* **Nicht anwendbar** (das Feld zählt): Netzbezug fehlt, Grenze 0, oder die
  Zeile hat keinen ``eigenverbrauch_kwh`` (Client vor v4.0.22) **und** die
  Anlage meldet ``hat_sonstiges`` — dann kann ein weiterer Erzeuger unsichtbar
  hinter dem Zähler sitzen. Die Einschränkung bleibt auch beim Faktor 10: ein
  BHKW-Haus im Winter (PV 50, Netzbezug 10, BHKW 800, Wärmepumpe 700 kWh)
  überschritte das Zehnfache von 60 kWh mit einem echten Wert. Gemessen am
  3.12.2026 ändert sie nichts (396 solcher Zeilen, größter Faktor 0,60) —
  sie schützt vor dem Fall, sie korrigiert keinen.

**Zwei Zugriffsformen, eine Regel** — wie ``wp_jaz.funktionsfremd_abzug_sql`` /
``…_zeile``: die ``*_sql``-Ausdrücke für Abfragen, die ``*_zeile``-Funktionen
für bereits geladene Zeilen (``benchmark.py::get_monats_benchmark``). Wer eine
ändert, ändert beide; die Proben in ``tests/test_mengen_plausibel_n832.py``
fahren beide Formen.

⛔ Unbekannt ist nicht unmöglich: ein fehlendes Verbraucher-Feld zählt (es
trägt ohnehin nichts bei), ein fehlender Netzbezug macht die Regel nicht
anwendbar.

**Die Stellen, die Regel-Felder falten (erhoben 3.12.2026, geschlossen):**

* ``core/wp_jaz.py::anlagen_jaz`` — Arbeitszahl je Anlage (Kachel, Community-Ø,
  Ranking ``jaz``, ``components`` by-region/by-art über ``durchschnitts_jaz``).
* ``api/benchmark.py``: ``berechne_wp_kpis`` (Strom, Wärme), ``berechne_eauto_kpis``
  (Ladung, PV-Anteil, Verbrauch je 100 km; trägt den Community-Ø PV-Anteil),
  ``berechne_wallbox_kpis`` (dto.), ``get_monats_benchmark`` (Zeilen-Form).
* ``api/statistics.py``: ``get_global_totals`` (Summen, „Wärme je kWh Strom"),
  ``_berechne_ranking_wert`` (``eauto_pv_anteil``).
* ``api/stats.py::get_regionen_statistiken`` (Wärme je kWh Strom, Ø Heimladung,
  Ø Wallbox und PV-Anteil).
* ``api/components.py::get_eauto_by_usage`` (PV-Anteil, Verbrauch je 100 km).
* ``dz/bestand.py::_laden`` (Zeilen-Form; «Community-Site: Neu», 10.12.2026) — Wärmepumpen-Strom und
  Wärme für Summen der neuen Seite (Route «Lage»); seit Schritt A4 auch Wallbox-Ladung samt PV-Teil
  (``wallbox_zaehlt_zeile``) und E-Auto-Ladung samt PV-Teil (``eauto_ladung_zaehlt_zeile``), dazu die Arbeitszahl
  über ``core/wp_jaz.py::traegt_arbeitszahl_zeile`` (ruft ``wp_strom_zaehlt_zeile``).
* ``dz/komponenten.py`` («Community-Site: Neu», Schritt A4) — liest die so gefilterten Felder aus dem Bestand:
  Wärmepumpen-Strom und Wärme je Anlage, Arbeitszahl (``core/wp_jaz.py::jaz_aus_zeilen``), Ladung und PV-Anteil
  von E-Auto und Wallbox, Verbrauch je 100 km, Energie je Ladevorgang; gerufen von ``api/dz_waermepumpe.py``,
  ``api/dz_emobilitaet.py`` und den Kurzkarten auf «Lage» (``api/dz.py``).

Nicht betroffen (faltet kein Regel-Feld): Speicher-, BKW-, Ertrags-, Autarkie-,
kWp- und Trend-Auswertungen; ``sonstiges_verbrauch_kwh`` faltet heute niemand.
"""

from sqlalchemy import and_, case, false, func, or_, select, true
from sqlalchemy.orm import aliased

from core.wp_jaz import MONATS_ARBEITSZAHL_MAX, MONATS_VERBRAUCHER_FAKTOR_MAX
from models import Anlage, Monatswert


def _c(spalte):
    return func.coalesce(spalte, 0)


def nur_wenn(bedingung, ausdruck):
    """``ausdruck``, wo ``bedingung`` gilt, sonst ``NULL`` — für ``sum``/``avg``/``count``.

    ``NULL`` statt 0: ``avg`` und ``count`` übergehen die Zeile dann, statt sie
    als Null-Wert mitzuzählen.
    """
    return case((bedingung, ausdruck), else_=None)


# ══ SQL-Form ══════════════════════════════════════════════════════════════════


def wp_waerme_sql():
    """Heizwärme + Warmwasser eines Monats (``NULL`` als 0)."""
    return _c(Monatswert.wp_heizwaerme_kwh) + _c(Monatswert.wp_warmwasser_kwh)


def wp_bilanz_plausibel_sql():
    """Regel W: Wärme ≤ ``MONATS_ARBEITSZAHL_MAX`` × Wärmepumpen-Strom."""
    return wp_waerme_sql() <= MONATS_ARBEITSZAHL_MAX * _c(Monatswert.wp_stromverbrauch_kwh)


def grenze_sql():
    """Was der Hauszähler im Monat hergibt: Erzeugung + Netzbezug + Entladung + V2H."""
    ertrag = _c(Monatswert.ertrag_kwh)
    ev_plus_einsp = _c(Monatswert.eigenverbrauch_kwh) + _c(Monatswert.einspeisung_kwh)
    # `case` statt `greatest` — SQLite (Testsuite) kennt `greatest` nicht.
    erzeugung = case((ertrag >= ev_plus_einsp, ertrag), else_=ev_plus_einsp)
    return (
        erzeugung
        + _c(Monatswert.netzbezug_kwh)
        + _c(Monatswert.speicher_entladung_kwh)
        + _c(Monatswert.eauto_v2h_kwh)
    )


def _regel_v_anwendbar_sql():
    # Korrelierte Unterabfrage statt Join: die Ausdrücke sitzen in Abfragen mit
    # und ohne Anlagen-Join. Fehlt die Anlage (darf nicht vorkommen), gilt sie als
    # „hat Sonstiges" — nicht anwendbar, das Feld zählt.
    # Eigener Alias und `correlate_except`: steht die äußere Abfrage selbst mit
    # `anlagen` im Join, korrelierte SQLAlchemy sonst beide Tabellen weg.
    eigene = aliased(Anlage)
    hat_sonstiges = (
        select(eigene.hat_sonstiges)
        .where(eigene.id == Monatswert.anlage_id)
        .correlate_except(eigene)
        .scalar_subquery()
    )
    return and_(
        Monatswert.netzbezug_kwh.isnot(None),
        grenze_sql() > 0,
        or_(
            Monatswert.eigenverbrauch_kwh.isnot(None),
            func.coalesce(hat_sonstiges, true()) == false(),
        ),
    )


def verbraucher_zaehlt_sql(wert):
    """Regel V für den Verbraucher-Ausdruck ``wert``: zählt, außer > Faktor × Grenze."""
    return or_(
        wert.is_(None),
        ~_regel_v_anwendbar_sql(),
        wert <= MONATS_VERBRAUCHER_FAKTOR_MAX * grenze_sql(),
    )


def eauto_heimladung_sql():
    """Die Heimladung des E-Autos: gesamt − extern (``NULL``, wenn gesamt fehlt)."""
    return Monatswert.eauto_ladung_gesamt_kwh - _c(Monatswert.eauto_ladung_extern_kwh)


def wp_strom_zaehlt_sql():
    """Wärmepumpen-Strom (und jede WP-Kennzahl des Monats): Regel W und Regel V."""
    return and_(
        wp_bilanz_plausibel_sql(),
        verbraucher_zaehlt_sql(Monatswert.wp_stromverbrauch_kwh),
    )


def wp_waerme_zaehlt_sql():
    """Heizwärme und Warmwasser: nur Regel W (Regel V sperrt allein den Strom)."""
    return wp_bilanz_plausibel_sql()


def wallbox_zaehlt_sql():
    """Wallbox-Ladung samt PV-Anteil der Ladung: Regel V."""
    return verbraucher_zaehlt_sql(Monatswert.wallbox_ladung_kwh)


def eauto_ladung_zaehlt_sql():
    """E-Auto-Ladung (gesamt, PV, extern): Regel V an der Heimladung."""
    return verbraucher_zaehlt_sql(eauto_heimladung_sql())


def sonstiges_zaehlt_sql():
    """Sonstiger Verbrauch: Regel V. (Am 3.12.2026 faltet ihn keine Auswertung.)"""
    return verbraucher_zaehlt_sql(Monatswert.sonstiges_verbrauch_kwh)


# ══ Zeilen-Form (bereits geladene ORM-Zeilen) ═════════════════════════════════


def _z(wert) -> float:
    return wert if wert is not None else 0.0


def wp_bilanz_plausibel_zeile(mw) -> bool:
    """Regel W, wortgleich zu :func:`wp_bilanz_plausibel_sql`."""
    waerme = _z(mw.wp_heizwaerme_kwh) + _z(mw.wp_warmwasser_kwh)
    return waerme <= MONATS_ARBEITSZAHL_MAX * _z(mw.wp_stromverbrauch_kwh)


def grenze_zeile(mw) -> float:
    """Wortgleich zu :func:`grenze_sql`."""
    erzeugung = max(_z(mw.ertrag_kwh), _z(mw.eigenverbrauch_kwh) + _z(mw.einspeisung_kwh))
    return (
        erzeugung
        + _z(mw.netzbezug_kwh)
        + _z(mw.speicher_entladung_kwh)
        + _z(mw.eauto_v2h_kwh)
    )


def verbraucher_zaehlt_zeile(mw, anlage, wert) -> bool:
    """Regel V, wortgleich zu :func:`verbraucher_zaehlt_sql`."""
    if wert is None or mw.netzbezug_kwh is None:
        return True
    grenze = grenze_zeile(mw)
    if grenze <= 0:
        return True
    if mw.eigenverbrauch_kwh is None and (anlage is None or anlage.hat_sonstiges is not False):
        return True
    return wert <= MONATS_VERBRAUCHER_FAKTOR_MAX * grenze


def eauto_heimladung_zeile(mw):
    if mw.eauto_ladung_gesamt_kwh is None:
        return None
    return mw.eauto_ladung_gesamt_kwh - _z(mw.eauto_ladung_extern_kwh)


def wp_strom_zaehlt_zeile(mw, anlage) -> bool:
    return wp_bilanz_plausibel_zeile(mw) and verbraucher_zaehlt_zeile(
        mw, anlage, mw.wp_stromverbrauch_kwh
    )


def wp_waerme_zaehlt_zeile(mw) -> bool:
    return wp_bilanz_plausibel_zeile(mw)


def wallbox_zaehlt_zeile(mw, anlage) -> bool:
    return verbraucher_zaehlt_zeile(mw, anlage, mw.wallbox_ladung_kwh)


def eauto_ladung_zaehlt_zeile(mw, anlage) -> bool:
    return verbraucher_zaehlt_zeile(mw, anlage, eauto_heimladung_zeile(mw))
