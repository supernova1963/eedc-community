"""SoT der Wärmepumpen-Arbeitszahl auf dem Community-Server.

**Das Problem, das dieses Modul löst (06.09.2026, rapahl per PN 92196).**
Der Server bildete die JAZ an zwei Orten mit zwei verschiedenen Formeln — und
beide standen im selben Bildschirm untereinander:

* die **Kachel** (`api/benchmark.py`, „−19,1 % vs. Ø") und
* der **Balken** darunter (`api/components.py`, „JAZ nach Region").

Gemessen am 06.09.2026 an der öffentlichen API: Der Ø hinter der Kachel lag bei
rund **4,45**, der bauartgefilterte Schnitt derselben Community über
``/components/waermepumpe/by-art`` bei **3,99**. Zwei Zahlen über dieselbe
Grundgesamtheit, eine Seite.

⭐ **Die drei Unterschiede — und die Pointe: die vollständige Formel stand an
KEINER der beiden Stellen.** Jede hatte zwei von drei Bedingungen:

============================  ==================  ==================
Bedingung                     Kachel (vorher)     Balken (vorher)
============================  ==================  ==================
P12 ``wp_jaz_belastbar``      **fehlte**          vorhanden
W-14 Kühlstrom-Abzug          vorhanden           **fehlte**
Passiv gekühlt ausgeschl.     vorhanden           **fehlte**
============================  ==================  ==================

Deshalb gibt es hier **einen** Ort und keine dritte Variante.

**Die Regel, aus dem eedc-SOLL Wärme/Klima übernommen:**

* **P12 (ADR-002)** — ein Monatswert, dessen Zähler und Nenner verschieden
  abgegrenzt sind, trägt keine Arbeitszahl. Der Server hat die Geräte nie
  gesehen; ``wp_jaz_belastbar`` ist die Auskunft des Clients darüber, ob er
  darf. ``NULL`` (Altbestand) zählt mit — unbekannt ist nicht verboten.
  ⭐ Seit dem 06.09.2026 trägt das Flag **zwei** Hälften: die Abgrenzung *und*
  die Herkunft (gerechnete Wärme aus ``Strom × gepflegter JAZ`` sperrt die
  Kennzahl, weil sie den gepflegten Wert nur zurückgibt).
* **W-14 (SOLL §4.2 Fall 4)** — der funktionsfremde Strom gehört nicht in den
  Nenner. Die abgeführte Kältemenge steht in keinem Zähler; wer kühlt, stünde
  sonst systematisch schlechter da als wer es nicht tut.
  ⭐ Seit dem 13.09.2026 (eedc **WK-06b**, SOLL §4.1 „Ergänzung zu E7") sagt der
  **Client**, wieviel abgezogen werden darf — ``wp_strom_funktionsfremd_abzug_kwh``
  statt der Menge ``wp_strom_kuehlen_kwh``. Der Grund ist derselbe wie bei P12:
  Die Frage *„steht dieser Anteil überhaupt im Nenner?"* hängt am **Gerät**, und
  Geräte hat der Server nie gesehen. ``funktionsfremd_abzug_sql`` /
  ``funktionsfremd_abzug_zeile`` sind die einzigen zwei Stellen, an denen die
  Regel steht.
* **A5 (SOLL §4.1/§7)** — passiv gekühlte Anlagen zählen nicht in einen
  gemeinsamen Durchschnitt. Passive Kühlung läuft nur über Umwälzpumpen, ihre
  Effizienz liegt um ein Vielfaches höher. Ihre **eigene** Kennzahl bleibt
  richtig und wird weiter angezeigt.

⛔ **Die Prädikate hier sperren nur die KENNZAHL, nie die MENGE** (eedc E1 —
Mengen summiert, Kennzahlen getrennt). Strom-, Heiz- und Warmwassersummen
bleiben additiv und fließen in alle Mengen-Auswertungen — **außer** der Monat ist
unmöglich (N-832, 3.12.2026): dann sperrt ``core/mengen_plausibel.py`` die Mengen
selbst (Regel W: Wärme über ``MONATS_ARBEITSZAHL_MAX`` × Strom; Regel V: Strom über
``MONATS_VERBRAUCHER_FAKTOR_MAX`` × Hauszähler), und ein solcher Monat trägt auch
keine Kennzahl (Filter in :func:`anlagen_jaz`).
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Anlage, Monatswert


#: Obergrenze der **Monats**-Arbeitszahl, ab der eine Zeile keine Kennzahl mehr
#: trägt (07.09.2026, Paket b Schritt 6).
#:
#: **Warum es sie braucht.** Am 07.09. stand in der Regionalkarte des Add-ons
#: für Sachsen eine „JAZ" von **13,67**, und im Anlagen-Ranking eine **13,8** —
#: beide Werte passieren P12, W-14 und A5 vollständig. Eine Jahresarbeitszahl
#: von 13 gibt es nicht; eine gute Sole-Wasser-Anlage erreicht rund 5.
#:
#: **Was die Ursache ist, sagt das eedc-SOLL Wärme/Klima §3.2b, Fall A7:**
#: „Bivalent: Gaskessel speist denselben Heizkreis, sein Strom fehlt — Q zu groß
#: ⇒ Zahl zu hoch." Ein Wärmemengenzähler hinter Kessel **und** Wärmepumpe misst
#: die Wärme beider und teilt sie durch den Strom einer. Der Server kann das
#: nicht auflösen — er hat die Geräte nie gesehen. Er kann nur aufhören, die
#: Zahl zu behaupten.
#:
#: ⚠ **Die Grenze sitzt auf der MONATSZEILE, nicht auf dem Jahreswert.** Eine
#: Monats-Arbeitszahl streut stärker: Sole-Wasser im Übergangsmonat kann legitim
#: über 6 liegen, ein Warmwasser-only-Sommermonat legitim bei 2. Deshalb ist der
#: Wert bewusst hoch gesetzt — er soll das Unmögliche sperren, nicht das
#: Ungewöhnliche.
#:
#: ⚑ **Kalibrierung, und ihre Grenze:** Am 07.09. über die öffentliche API
#: gemessen — von 43 beitragenden Anlagen liegt **eine** über 10 und **zwei**
#: über 8; über 6 sind es fünf, weshalb 6 als Grenze gute Anlagen träfe. Die
#: Verteilung der **Monatszeilen** ist damit NICHT gemessen (sie ist von außen
#: nicht sichtbar). Wer sie messen kann, kalibriert nach.
MONATS_ARBEITSZAHL_MAX: float = 10.0

#: Ab hier ist eine Monats-Arbeitszahl auffällig, aber nicht unmöglich — der
#: Wert gehört NICHT hierher, sondern in den Daten-Checker des Add-ons, der das
#: Gerät kennt. Er steht hier nur als benannter Bezugspunkt.
MONATS_ARBEITSZAHL_AUFFAELLIG: float = 7.0

#: Abstand der Regel V (N-832, Entscheid Gernot 3.12.2026): ein Verbraucher-Feld
#: eines Monats (Wärmepumpen-Strom, Wallbox, E-Auto-Heimladung, Sonstiges) zählt
#: erst dann nicht, wenn es **mehr als das Zehnfache** dessen ist, was der
#: Hauszähler hergibt (Erzeugung + Netzbezug + Batterieentladung + V2H; SoT
#: ``core/mengen_plausibel.py``).
#:
#: **Warum nicht das Einfache.** Verbraucher mit **eigenem Netzzähler**
#: (Wärmepumpentarif, Wallbox nach §14a) stehen nicht im Netzbezug des
#: Hauszählers — ihr Monat darf die Hausbilanz übersteigen. Gemessen am
#: 3.12.2026 an der Server-Datenbank: mit dem Faktor 1 träfe die Regel 23 Felder
#: in 21 Zeilen, darunter Wärmepumpen-Monate mit Arbeitszahl 2,72 (echte Werte);
#: der größte Faktor nach dem Einheitenfehler (84 085) lag bei 4,5.
#: ⇒ Gesperrt wird das **Unmögliche** (Einheit, Zählerstand statt Monatswert),
#: nicht das Ungewöhnliche — dieselbe Haltung wie bei ``MONATS_ARBEITSZAHL_MAX``,
#: aber eine **eigene** Größe: wer den einen Faktor ändert, ändert nicht still
#: den anderen.
MONATS_VERBRAUCHER_FAKTOR_MAX: float = 10.0


def funktionsfremd_abzug_sql():
    """Was vom JAZ-Nenner abgezogen wird — als SQL-Ausdruck, **je Zeile**.

    ⭐ **Der Client entscheidet, der Server rechnet nicht nach** (13.09.2026,
    eedc **WK-06b** / N-454; SOLL Wärme/Klima §4.1 „Ergänzung zu E7").
    ``wp_strom_funktionsfremd_abzug_kwh`` ist die Entscheidung *„soviel darf vom
    Nenner weg"* — Kühlen **plus Lüften und Entfeuchten**, und nur, soweit der
    Anteil im Nenner auch drinsteht. Das hängt am Gerät (getrennte
    Strommessung? gemessener oder abgeleiteter Anteil?), und Geräte hat der
    Server nie gesehen.

    ⛔ **Warum es das zweite Feld überhaupt gibt.** Bis hierher zog der Server
    die **Menge** ``wp_strom_kuehlen_kwh`` ab und deutete sie damit um. Bei einer
    Anlage, die Heizen und Warmwasser getrennt misst und ihren Kühlanteil aus dem
    Betriebsmodus **ableitet**, ist dieser Anteil ein Ausschnitt genau der zwei
    Zähler, die den Nenner bilden — ihn abzuziehen kürzt eine Messung um eine
    Verteilung ihrer selbst. Gemessen an derselben Anlage (Fixture ``MONAT_F5_F3``):
    **3,79** im Add-on gegen **4,24** hier, rund 12 %, und der höhere Wert ging in
    **fremde** Vergleichswerte.

    ⚠ **Der Fallback auf die Menge bleibt, und er fällt nicht automatisch weg.**
    ``NULL`` heißt „Altbestand oder Client vor WK-06b" — für solche Zeilen gilt
    unverändert das bisherige Verhalten. Altbestand heilt beim nächsten
    **Voll-Submit**, nicht durch ein Datum. Eine ``0.0`` dagegen ist eine Aussage:
    *entschieden, es ist nichts abzuziehen.*

    ⛔ **``coalesce`` steht INNEN, die Summe außen.** ``sum(coalesce(abzug,
    menge, 0))`` entscheidet je Monatszeile; ``coalesce(sum(abzug), sum(menge))``
    wäre etwas anderes — eine einzige neue Zeile schaltete dann den Fallback für
    den ganzen Zeitraum ab. Eine Anlage darf beides nebeneinander haben.
    """
    return func.coalesce(
        Monatswert.wp_strom_funktionsfremd_abzug_kwh,
        Monatswert.wp_strom_kuehlen_kwh,
        0,
    )


def funktionsfremd_abzug_zeile(mw) -> float:
    """Dieselbe Regel für eine bereits geladene ORM-Zeile (Python-Zweig).

    Wortgleich zu :func:`funktionsfremd_abzug_sql` — sie steht hier zweimal,
    weil zwei Zugriffsformen existieren, **nicht** weil es zwei Regeln gäbe. Wer
    eine ändert, ändert beide; die Proben fahren jede Stelle einzeln.

    ⚠ ``or 0`` erst **nach** der ``is not None``-Frage: ``0.0`` ist eine gültige
    Entscheidung und darf nicht in den Fallback laufen.
    """
    if mw.wp_strom_funktionsfremd_abzug_kwh is not None:
        return mw.wp_strom_funktionsfremd_abzug_kwh
    return mw.wp_strom_kuehlen_kwh or 0.0


def anlagen_filter(*, wp_art: str | None = None):
    """Das Anlagen-Prädikat für jeden JAZ-Vergleichswert.

    Wärmepumpe vorhanden, **nicht** passiv gekühlt (A5), optional auf eine
    Bauart eingegrenzt. ``kuehlung_art IS NULL`` ist Altbestand und zählt mit:
    unbekannt ist nicht passiv.
    """
    query = select(Anlage.id).where(
        Anlage.hat_waermepumpe == True,  # noqa: E712 — SQLAlchemy-Ausdruck
        (Anlage.kuehlung_art.is_(None)) | (Anlage.kuehlung_art != "passiv"),
    )
    if wp_art:
        query = query.where(Anlage.wp_art == wp_art)
    return query


async def anlagen_jaz(
    db: AsyncSession,
    anlage_id: int,
    *,
    von_jahr: int = 2020,
    von_monat: int = 1,
    bis_jahr: int = 2099,
    bis_monat: int = 12,
) -> float | None:
    """Die Arbeitszahl EINER Anlage über einen Zeitraum — oder ``None``.

    ``None`` heißt „nicht bildbar" und ist keine 0. Die Gründe, in der
    Reihenfolge der Prädikate unten:

    * kein Strom erfasst;
    * keine belastbaren Monate (**P12**);
    * jede Zeile über der Plausibilitätsgrenze (**`MONATS_ARBEITSZAHL_MAX`**);
    * keine Zeile mit Wärme (**Zeitraum**, SOLL §4.2 Fall 3);
    * der ganze Strom ist abzuziehen (**W-14** — der Abzug erreicht den
      Gesamtstrom; s. :func:`funktionsfremd_abzug_sql`).

    ⛔ **Alle Prädikate sperren die KENNZAHL, nie die MENGE** (E1). Strom-,
    Heiz- und Warmwassersummen laufen über eigene Queries — eine Zeile, die hier
    ausgeschlossen wird, zählt in jeder Mengen-Auswertung mit, sofern sie nicht
    selbst unmöglich ist (N-832, ``core/mengen_plausibel.py``).
    """
    # Lokal importiert: `mengen_plausibel` liest die Konstanten dieses Moduls.
    from core.mengen_plausibel import wp_strom_zaehlt_sql

    result = await db.execute(
        select(
            func.sum(Monatswert.wp_stromverbrauch_kwh),
            func.sum(Monatswert.wp_heizwaerme_kwh),
            func.sum(Monatswert.wp_warmwasser_kwh),
            # WK-06b: der ABZUG (Client-Entscheidung, Fallback auf die Menge),
            # nicht die Menge selbst — s. `funktionsfremd_abzug_sql`.
            func.sum(funktionsfremd_abzug_sql()),
        )
        .where(Monatswert.anlage_id == anlage_id)
        .where(
            (Monatswert.jahr > von_jahr)
            | ((Monatswert.jahr == von_jahr) & (Monatswert.monat >= von_monat))
        )
        .where(
            (Monatswert.jahr < bis_jahr)
            | ((Monatswert.jahr == bis_jahr) & (Monatswert.monat <= bis_monat))
        )
        # P12: der Filter steht in der QUERY, nicht hinter der Summe — sonst
        # mischte EIN Monat mit verschieden abgegrenztem Zähler und Nenner die
        # ganze Anlagenzahl.
        .where(Monatswert.wp_jaz_belastbar.isnot(False))
        # ── Zwei weitere Zeilenprädikate, aus derselben Überlegung (07.09.2026) ──
        #
        # (1) PLAUSIBILITÄT: eine Zeile, deren eigene Arbeitszahl über
        #     `MONATS_ARBEITSZAHL_MAX` liegt, trägt keine Kennzahl. Als
        #     Ungleichung statt als Division formuliert — so bleibt es EINE
        #     Query, und die Division durch null stellt sich nicht.
        .where(
            (
                func.coalesce(Monatswert.wp_heizwaerme_kwh, 0)
                + func.coalesce(Monatswert.wp_warmwasser_kwh, 0)
            )
            <= MONATS_ARBEITSZAHL_MAX
            * (
                func.coalesce(Monatswert.wp_stromverbrauch_kwh, 0)
                # WK-06b — derselbe Nenner wie unten. Stünde hier weiter die
                # MENGE, prüfte die Ungleichung eine andere Arbeitszahl als die,
                # die am Ende herauskommt: Im Sommerfall (fast der ganze Strom
                # ins Kühlen, Abzug aber 0) ginge der Ausdruck gegen null und
                # das Prädikat schlösse die Zeile aus — die Anlage verschwände
                # still aus der Statistik, statt ihre Zahl beizutragen.
                - funktionsfremd_abzug_sql()
            )
        )
        # (2) ZEITRAUM (SOLL §4.2 Fall 3): Eine Zeile mit Strom, aber ganz ohne
        #     Wärme, deckt einen Zeitraum ab, den der Zähler nicht abdeckt — sie
        #     senkt die Anlagenzahl, ohne dass ihr eine Wärmemenge gegenübersteht.
        #     ⛔ **Dieser Riegel ist TRAGEND, nicht Altbestands-Absicherung.**
        #     Hier stand bis zum 12.09.2026: „Der Fall ist Altbestand — seit dem
        #     02.09.2026 setzt der Client dafür `wp_jaz_belastbar = False`."
        #     Das galt nie ganz und gilt seit N-441 ausdrücklich nicht mehr: Der
        #     Client sperrt eine Zeile **ohne jede Wärme** bewusst NICHT (sie ist
        #     keine Aussage über Geräte, und der genauere Satz „kein
        #     Wärmemengenzähler zugeordnet" steht lokal davor). Solche Zeilen
        #     kommen also mit `wp_jaz_belastbar = True` an — dass sie die
        #     Anlagenzahl nicht senken, entscheidet **allein diese Zeile hier**.
        #     Dasselbe leisten `stats.py`, `statistics.py` und `benchmark.py` an
        #     ihren vier Stellen; wer einen der Riegel entfernt, senkt die
        #     Arbeitszahl jeder Anlage mit einem stromlosen Wärme-Monat.
        #     ⛔ Die MENGE der Zeile bleibt in jeder Mengen-Auswertung stehen (E1)
        #     — gesperrt ist allein ihr Beitrag zur Kennzahl.
        .where(
            (
                func.coalesce(Monatswert.wp_heizwaerme_kwh, 0)
                + func.coalesce(Monatswert.wp_warmwasser_kwh, 0)
            )
            > 0
        )
        # (3) N-832 (3.12.2026): ein Monat, dessen Strom selbst unmöglich ist
        #     (Regel V: über das Zehnfache des Hauszählers, z. B. 226 Mio. kWh
        #     bei 709 kWh Wärme), trägt keine Arbeitszahl — er zöge die Anlage
        #     sonst gegen 0. Regel W ist durch (1) schon abgedeckt.
        .where(wp_strom_zaehlt_sql())
    )
    row = result.first()
    if not row or not row[0]:
        return None

    strom, heiz, ww, abzug = row
    strom = strom or 0
    # Nie negativ, nie größer als der Gesamtstrom — der Client hält die
    # Invariante bereits, hier steht sie als Zusicherung gegen Altbestand.
    abzug = min(max(abzug or 0, 0), max(strom, 0))
    # W-14: der Nenner ist der Strom, der zu DIESER Wärme gehört.
    strom_waerme = strom - abzug
    if strom_waerme <= 0:
        return None

    waerme_gesamt = (heiz or 0) + (ww or 0)
    if waerme_gesamt <= 0:
        return None
    return waerme_gesamt / strom_waerme


async def durchschnitts_jaz(db: AsyncSession, anlage_ids) -> tuple[float | None, int]:
    """Mittelwert der Anlagen-JAZ über eine Menge von Anlagen — **und ihre Zahl**.

    Ungewichtet: jede Anlage zählt einmal, unabhängig von ihrer Größe. Das ist
    die bestehende Bedeutung des Vergleichswerts und wird hier bewusst nicht
    geändert; es stand nur nie an einer Stelle, dass es so ist.

    ⭐ **Warum die Anzahl mitkommt.** Sie ist die Zahl der Anlagen, die
    tatsächlich einen Wert beigetragen haben — nicht die der Anlagen, die eine
    Wärmepumpe *besitzen*. Bis zum 06.09.2026 zählte ``by-region`` die zweite
    Menge und rechnete mit der ersten: „(54 Anlagen)" stand über einem Bild,
    das weniger zeigte. Wer eine Zahl neben einen Wert schreibt, schreibt die
    Zahl, aus der der Wert entstanden ist.
    """
    werte = []
    for aid in anlage_ids:
        jaz = await anlagen_jaz(db, aid)
        if jaz is not None:
            werte.append(jaz)
    if not werte:
        return None, 0
    return sum(werte) / len(werte), len(werte)


# ══ Zeilen-Form (bereits geladene Zeilen) — «Community-Site: Neu», Schritt A4, 10.12.2026 ══════════════════
#
# Zwei Zugriffsformen, EINE Regel — wie `funktionsfremd_abzug_sql` / `…_zeile`: `anlagen_jaz` und
# `anlagen_filter` sind die Abfrage-Form, die drei Funktionen unten die Form für Zeilen, die schon geladen sind
# (Monatsreihen und Gruppen der neuen Seite, `dz/bestand.py`). Sie stehen hier zweimal, weil es zwei
# Zugriffsformen gibt, **nicht** weil es zwei Regeln gäbe. Wer eine ändert, ändert beide; die Proben
# (`tests/test_dz_komponenten.py`, Nachmessung `tools/dz_nachmessung_jaz.py`) fahren beide Formen gegeneinander.
# `api/benchmark.py::get_monats_benchmark` hat seine eigene Zeilen-Form und bleibt, wie sie ist.


def traegt_arbeitszahl_zeile(mw, anlage) -> bool:
    """Diese Monatszeile trägt eine Arbeitszahl — wortgleich zu den Zeilen-Bedingungen von :func:`anlagen_jaz`.

    In der Reihenfolge dort: **P12** (``wp_jaz_belastbar is not False``; ``None`` zählt mit) · Plausibilität
    (Wärme höchstens ``MONATS_ARBEITSZAHL_MAX`` × (Strom − Abzug), der Abzug nach
    :func:`funktionsfremd_abzug_zeile`, fehlende Werte als 0 wie ``coalesce``) · **Zeitraum** (Wärme über null) ·
    **N-832** (``wp_strom_zaehlt_zeile`` aus ``core/mengen_plausibel``, Regel W und V). ``anlage`` ist die
    Anlage der Zeile (für Regel V; ``None`` gilt dort als «hat Sonstiges»).

    ⛔ Sperrt nur die KENNZAHL, nie die MENGE (E1) — wie die Abfrage-Form.
    """
    # Lokal importiert: `mengen_plausibel` liest die Konstanten dieses Moduls.
    from core.mengen_plausibel import wp_strom_zaehlt_zeile

    waerme = (mw.wp_heizwaerme_kwh or 0) + (mw.wp_warmwasser_kwh or 0)
    strom = mw.wp_stromverbrauch_kwh or 0
    return (
        mw.wp_jaz_belastbar is not False
        and waerme <= MONATS_ARBEITSZAHL_MAX * (strom - funktionsfremd_abzug_zeile(mw))
        and waerme > 0
        and wp_strom_zaehlt_zeile(mw, anlage)
    )


def anlage_zaehlt_zeile(anlage, *, wp_art: str | None = None) -> bool:
    """Das Anlagen-Prädikat für eine geladene Anlage — wortgleich zu :func:`anlagen_filter`.

    Wärmepumpe vorhanden, **nicht** passiv gekühlt (A5), optional auf eine Bauart eingegrenzt.
    ``kuehlung_art is None`` ist Altbestand und zählt mit: unbekannt ist nicht passiv.
    """
    if anlage.hat_waermepumpe is not True:
        return False
    if anlage.kuehlung_art is not None and anlage.kuehlung_art == "passiv":
        return False
    if wp_art and anlage.wp_art != wp_art:
        return False
    return True


def jaz_aus_zeilen(zeilen) -> float | None:
    """Die Arbeitszahl aus einer Menge tragender Zeilen — wortgleich zum Schluss von :func:`anlagen_jaz`.

    ``zeilen``: Zeilen, für die :func:`traegt_arbeitszahl_zeile` gilt (der Aufrufer wählt sie, wie die
    ``where``-Bedingungen der Abfrage). Summen wie ``sum`` in SQL (fehlende Werte übergangen; ohne Wert ``None``),
    der Abzug je Zeile nach :func:`funktionsfremd_abzug_zeile`, begrenzt auf null bis Gesamtstrom. ``None`` heißt
    «nicht bildbar» und ist keine 0 — ohne Strom, wenn der ganze Strom abzuziehen ist, ohne Wärme.
    """
    def summe(werte):
        werte = [w for w in werte if w is not None]
        return sum(werte) if werte else None

    zeilen = list(zeilen)
    strom = summe(z.wp_stromverbrauch_kwh for z in zeilen)
    if not strom:
        return None
    heiz = summe(z.wp_heizwaerme_kwh for z in zeilen)
    ww = summe(z.wp_warmwasser_kwh for z in zeilen)
    abzug = summe(funktionsfremd_abzug_zeile(z) for z in zeilen)
    # Nie negativ, nie größer als der Gesamtstrom (wie in `anlagen_jaz`).
    abzug = min(max(abzug or 0, 0), max(strom, 0))
    strom_waerme = strom - abzug
    if strom_waerme <= 0:
        return None
    waerme_gesamt = (heiz or 0) + (ww or 0)
    if waerme_gesamt <= 0:
        return None
    return waerme_gesamt / strom_waerme
