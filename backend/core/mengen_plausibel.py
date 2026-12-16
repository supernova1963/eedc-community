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
  eauto_ladung_extern_kwh`` (extern geladen ist kein Strom des Hauses; seit
  13.12.2026 nach Regel 1 unten der Wallbox-Wert) und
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

**Woraus die Ladung des E-Autos einer Zeile gebildet wird** (Entscheid Gernot
13.12.2026; Abschnitt «Quelle der E-Auto-Ladung» unten). Die Werte «Heim: gesamt»,
«Heim: PV», «Heim: Netz» am E-Auto sind ein Restbestand; die Heimladung kommt von
der Wallbox. Das Add-on sendet seit v4.0.51 (27.9.2026) als
``eauto_ladung_gesamt_kwh`` nur die Heim-Werte der privaten E-Autos plus Extern,
als ``eauto_km`` aber alle Kilometer der privaten E-Autos, und die Wallbox getrennt
in ``wallbox_ladung_kwh`` (um Dienstwagen gekürzt). Ohne die Regel stand der
«Verbrauch je 100 km» einer Anlage, die nur an der Wallbox lädt, bei Extern ÷ km.
Für Anlagen, deren **letzte Sendung** am oder nach :data:`STICHTAG_HEIMLADUNG_WALLBOX`
liegt (``Anlage.aktualisiert_am`` — gesetzt nur von einer angenommenen Sendung in
``api/submit.py``; das Bereinigungs-Werkzeug hält es fest):

1. Trägt die Zeile eine E-Auto-Ladung und einen Wallbox-Wert über 0, ist der
   Wallbox-Wert die Heimladung; die Heim-Werte am E-Auto zählen nicht. Ladung =
   Wallbox + Extern, PV-Teil = ``wallbox_ladung_pv_kwh``.
2. Hat die Anlage eine Wallbox, die Zeile aber weder einen Wallbox-Wert noch eine
   Heimladung am E-Auto (gesamt − extern ≤ 0), zählt die Zeile für «Verbrauch je
   100 km» nicht (Zähler und Kilometer).
3. Sonst die Werte am E-Auto wie gesendet — auch jede Anlage ohne Wallbox und jede
   Zeile ohne E-Auto-Ladung (eine Zeile nur mit Wallbox bekommt keine E-Auto-Ladung).

Regel V prüft danach die so gebildete Heimladung.

**Verbrauch je 100 km — das Feldpaar geht vor** (Fachregel E-20, Gernot 13.12. und 16.12.2026). Das Add-on sendet
in der Fassung, die das Paar kennt, je Monat einer Anlage mit E-Auto ``eauto_verbrauch_basis_kwh`` (Heimladung je
privatem Auto mit Kilometern und Energie plus Extern) und ``eauto_verbrauch_basis_km`` (die Kilometer dieser Autos);
der Server rechnet es nicht nach.

* **Zeile mit Paar** (beide Felder nicht ``NULL``): es zählt nur das Paar — Zähler ``eauto_verbrauch_basis_kwh``,
  Kilometer ``eauto_verbrauch_basis_km``; die Zeile zählt, wenn beide über 0 liegen (**0/0 heißt «kein Wert»**) und
  der Zähler Regel V hält (dieselbe Grenze wie an der Heimladung; Extern im Zähler macht sie nur strenger). Regel 1
  und Regel 2 gelten für diese Zeile beim Verbrauch nicht.
* **Zeile ohne Paar** (``NULL`` — Altbestand und ältere Add-on-Fassungen; «Alte Regel bis neu gesendet»): Regel V
  an der Heimladung, Regel 1 bis 3 wie oben, und die Zeile zählt nur mit ``eauto_km`` über 0 — vorher trug eine
  Zeile ohne Kilometer ihre Ladung in den Zähler der Abfragen, die über Monate summieren (``berechne_eauto_kpis``;
  gemessen an der Kopie vom 10.12.2026: zwei Anlagen, 47,2 → 20,1 und 17,1 → 13,6 kWh/100 km).
* Weitere Auswahlregeln am Paar gibt es nicht; abgewiesen wird keine Sendung. Ladung, PV-Teil, Kilometer als
  Menge und Heimladung (``eauto_ladung_*``, ``eauto_km``) bleiben unberührt — das Paar trägt nur den Verbrauch.

Leser (erhoben 13.12.2026):
``dz/bestand.py::_laden`` (Ladung, PV-Teil, Zähler und Kilometer des Verbrauchs) ·
``api/benchmark.py``: ``berechne_eauto_kpis`` (auch der Community-Ø PV-Anteil),
``get_monats_benchmark`` · ``api/statistics.py``: ``get_global_totals``,
``_berechne_ranking_wert`` (``eauto_pv_anteil``) · ``api/stats.py::get_regionen_statistiken``
(Ø Heimladung über :func:`eauto_heimladung_sql`) · ``api/components.py::get_eauto_by_usage``
· Nachmessung ``tools/dz_nachmessung_komponenten.py``. Wer eine neue Stelle baut, die die
Ladung des E-Autos faltet, nimmt sie von hier.
"""

from datetime import datetime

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
    """Die Heimladung des E-Autos (``NULL``, wenn die Zeile keine E-Auto-Ladung trägt): der Wallbox-Wert, wo
    :func:`wallbox_ist_heimladung_sql` gilt, sonst gesamt − extern am E-Auto."""
    return case(
        (wallbox_ist_heimladung_sql(), Monatswert.wallbox_ladung_kwh),
        else_=Monatswert.eauto_ladung_gesamt_kwh - _c(Monatswert.eauto_ladung_extern_kwh),
    )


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


# ══ Quelle der E-Auto-Ladung (Entscheid Gernot 13.12.2026; Regel im Docstring des Moduls) ══════════════

#: Release des Add-ons v4.0.51 (N-555 Stufe 2): ab hier sendet es die Wallbox getrennt von den Heim-Werten am E-Auto.
#: Verglichen wird mit ``Anlage.aktualisiert_am`` (UTC ohne Zone, wie gespeichert).
STICHTAG_HEIMLADUNG_WALLBOX = datetime(2026, 9, 27)


def _regel_gilt_sql(mit_wallbox: bool = False):
    """Die Anlage der Zeile hat zuletzt am oder nach dem Stichtag gesendet (und hat eine Wallbox)."""
    # Eigener Alias und `correlate_except` wie bei `_regel_v_anwendbar_sql`.
    eigene = aliased(Anlage)
    bedingungen = [eigene.id == Monatswert.anlage_id, eigene.aktualisiert_am >= STICHTAG_HEIMLADUNG_WALLBOX]
    if mit_wallbox:
        bedingungen.append(eigene.hat_wallbox == true())
    return select(eigene.id).where(*bedingungen).correlate_except(eigene).exists()


def wallbox_ist_heimladung_sql():
    """Regel 1: die Zeile trägt eine E-Auto-Ladung und einen Wallbox-Wert über 0, die Anlage sendet seit dem Stichtag."""
    return and_(
        Monatswert.eauto_ladung_gesamt_kwh.isnot(None),
        Monatswert.wallbox_ladung_kwh > 0,
        _regel_gilt_sql(),
    )


def eauto_ladung_sql():
    """Die Ladung des E-Autos (Heimladung + extern): Wallbox + extern nach Regel 1, sonst ``eauto_ladung_gesamt_kwh``."""
    return case(
        (wallbox_ist_heimladung_sql(), Monatswert.wallbox_ladung_kwh + _c(Monatswert.eauto_ladung_extern_kwh)),
        else_=Monatswert.eauto_ladung_gesamt_kwh,
    )


def eauto_ladung_pv_sql():
    """Der PV-Teil der Ladung des E-Autos: ``wallbox_ladung_pv_kwh`` nach Regel 1, sonst ``eauto_ladung_pv_kwh``."""
    return case(
        (wallbox_ist_heimladung_sql(), Monatswert.wallbox_ladung_pv_kwh),
        else_=Monatswert.eauto_ladung_pv_kwh,
    )


def _verbrauch_regel_sql():
    """Regel 2 (nie ``NULL``): zählt, außer Anlage mit Wallbox seit dem Stichtag, ohne Wallbox-Wert und ohne
    Heimladung am E-Auto."""
    return or_(
        _c(Monatswert.wallbox_ladung_kwh) > 0,
        _c(Monatswert.eauto_ladung_gesamt_kwh) - _c(Monatswert.eauto_ladung_extern_kwh) > 0,
        ~_regel_gilt_sql(mit_wallbox=True),
    )


# ══ «Verbrauch je 100 km»: das Feldpaar geht vor (Fachregel E-20, Gernot 13.12. und 16.12.2026) ══════════
#
# Kein Leser bildet Zähler oder Nenner des Verbrauchs selbst; alle nehmen die drei Funktionen hier (SQL) bzw. unten
# (Zeile). Regel im Docstring des Moduls, Abschnitt «Verbrauch je 100 km».


def eauto_verbrauch_paar_sql():
    """Die Zeile trägt das Feldpaar «Ladung je 100 km» (beide Felder nicht ``NULL``)."""
    return and_(Monatswert.eauto_verbrauch_basis_kwh.isnot(None), Monatswert.eauto_verbrauch_basis_km.isnot(None))


def _verbrauch_paar_zaehlt_sql():
    """Zeile mit Paar: beide Werte über 0 (0/0 = kein Wert) und Regel V am Zähler des Paars."""
    return and_(
        _c(Monatswert.eauto_verbrauch_basis_kwh) > 0,
        _c(Monatswert.eauto_verbrauch_basis_km) > 0,
        verbraucher_zaehlt_sql(Monatswert.eauto_verbrauch_basis_kwh),
    )


def _verbrauch_rueckfall_zaehlt_sql():
    """Zeile ohne Paar: Regel V an der Heimladung, Regel 2 und Kilometer über 0."""
    return and_(eauto_ladung_zaehlt_sql(), _verbrauch_regel_sql(), _c(Monatswert.eauto_km) > 0)


def eauto_verbrauch_zaehlt_sql():
    """Die Zeile zählt für «Verbrauch je 100 km»: mit Paar nach dem Paar, sonst nach der Rückfall-Regel (nie ``NULL``)."""
    paar = eauto_verbrauch_paar_sql()
    return or_(and_(paar, _verbrauch_paar_zaehlt_sql()), and_(~paar, _verbrauch_rueckfall_zaehlt_sql()))


def eauto_verbrauch_kwh_sql():
    """Zähler von «Verbrauch je 100 km» (``NULL``, wo die Zeile nicht zählt) — für ``sum``."""
    return nur_wenn(eauto_verbrauch_zaehlt_sql(),
                    case((eauto_verbrauch_paar_sql(), Monatswert.eauto_verbrauch_basis_kwh), else_=eauto_ladung_sql()))


def eauto_verbrauch_km_sql():
    """Kilometer von «Verbrauch je 100 km» (``NULL``, wo die Zeile nicht zählt) — für ``sum``."""
    return nur_wenn(eauto_verbrauch_zaehlt_sql(),
                    case((eauto_verbrauch_paar_sql(), Monatswert.eauto_verbrauch_basis_km), else_=Monatswert.eauto_km))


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


def eauto_heimladung_zeile(mw, anlage):
    """Wortgleich zu :func:`eauto_heimladung_sql`."""
    if mw.eauto_ladung_gesamt_kwh is None:
        return None
    if wallbox_ist_heimladung_zeile(mw, anlage):
        return mw.wallbox_ladung_kwh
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
    return verbraucher_zaehlt_zeile(mw, anlage, eauto_heimladung_zeile(mw, anlage))


# ── Quelle der E-Auto-Ladung, Zeilen-Form (wortgleich zur SQL-Form oben) ──


def _regel_gilt_zeile(anlage, mit_wallbox: bool = False) -> bool:
    if anlage is None or anlage.aktualisiert_am is None or anlage.aktualisiert_am < STICHTAG_HEIMLADUNG_WALLBOX:
        return False
    return not mit_wallbox or anlage.hat_wallbox is True


def wallbox_ist_heimladung_zeile(mw, anlage) -> bool:
    return (
        mw.eauto_ladung_gesamt_kwh is not None
        and mw.wallbox_ladung_kwh is not None
        and mw.wallbox_ladung_kwh > 0
        and _regel_gilt_zeile(anlage)
    )


def eauto_ladung_zeile(mw, anlage):
    if wallbox_ist_heimladung_zeile(mw, anlage):
        return mw.wallbox_ladung_kwh + _z(mw.eauto_ladung_extern_kwh)
    return mw.eauto_ladung_gesamt_kwh


def eauto_ladung_pv_zeile(mw, anlage):
    if wallbox_ist_heimladung_zeile(mw, anlage):
        return mw.wallbox_ladung_pv_kwh
    return mw.eauto_ladung_pv_kwh


def _verbrauch_regel_zeile(mw, anlage) -> bool:
    return (
        _z(mw.wallbox_ladung_kwh) > 0
        or _z(mw.eauto_ladung_gesamt_kwh) - _z(mw.eauto_ladung_extern_kwh) > 0
        or not _regel_gilt_zeile(anlage, mit_wallbox=True)
    )


# ── «Verbrauch je 100 km», Zeilen-Form (wortgleich zur SQL-Form oben) ──


def eauto_verbrauch_paar_zeile(mw) -> bool:
    return mw.eauto_verbrauch_basis_kwh is not None and mw.eauto_verbrauch_basis_km is not None


def eauto_verbrauch_zaehlt_zeile(mw, anlage) -> bool:
    if eauto_verbrauch_paar_zeile(mw):
        return (
            mw.eauto_verbrauch_basis_kwh > 0
            and mw.eauto_verbrauch_basis_km > 0
            and verbraucher_zaehlt_zeile(mw, anlage, mw.eauto_verbrauch_basis_kwh)
        )
    return (
        eauto_ladung_zaehlt_zeile(mw, anlage)
        and _verbrauch_regel_zeile(mw, anlage)
        and _z(mw.eauto_km) > 0
    )


def eauto_verbrauch_kwh_zeile(mw, anlage):
    if not eauto_verbrauch_zaehlt_zeile(mw, anlage):
        return None
    return mw.eauto_verbrauch_basis_kwh if eauto_verbrauch_paar_zeile(mw) else eauto_ladung_zeile(mw, anlage)


def eauto_verbrauch_km_zeile(mw, anlage):
    if not eauto_verbrauch_zaehlt_zeile(mw, anlage):
        return None
    return mw.eauto_verbrauch_basis_km if eauto_verbrauch_paar_zeile(mw) else mw.eauto_km
