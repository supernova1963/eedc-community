"""
EEDC Community - Erweiterte Statistiken API

Diese Endpoints unterstützen das Community-Feature in eedc-homeassistant.
"""

from datetime import datetime
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, case, distinct
from sqlalchemy.ext.asyncio import AsyncSession
from statistics import median, stdev

from core import get_db
from core.anlage_wiedererkennung import finde_anlage
from core.spez_ertrag import (
    durchschnitt,
    lade_spez_jahresertraege,
    nur_abgeschlossene_monate,
    werte as spez_ertrag_werte,
)
from core.mengen_plausibel import (
    eauto_ladung_pv_sql,
    eauto_ladung_sql,
    eauto_ladung_zaehlt_sql,
    nur_wenn,
    wallbox_zaehlt_sql,
    wp_strom_zaehlt_sql,
    wp_waerme_sql,
    wp_waerme_zaehlt_sql,
)
from core.wp_jaz import (
    MONATS_ARBEITSZAHL_MAX,
    anlagen_jaz,
    funktionsfremd_abzug_sql,
)
from models import Anlage, Monatswert
from schemas import (
    GlobaleStatistik,
    AusstattungsQuoten,
    TypischeAnlage,
    MonatlicheDurchschnitte,
    MonatsDurchschnitt,
    Verteilung,
    VerteilungsBin,
    VerteilungsStatistik,
    Ranking,
    RankingEintrag,
    RegionStatistik,
    CommunityGesamtwerte,
    MonatsSumme,
)
from .aggregations import compute_speicher_stats

router = APIRouter(prefix="/statistics", tags=["Erweiterte Statistiken"])

# Der bisherige Server-Faktor (deutscher Strommix, kg/kWh) — seit N-660 NUR noch
# der Rückfall für Monatswerte ohne geliefertes `co2_vermieden_kg` (Altbestand).
CO2_RUECKFALL_KG_KWH = 0.38


@router.get("/global", response_model=GlobaleStatistik)
async def get_global_statistics(db: AsyncSession = Depends(get_db)):
    """
    Liefert globale Community-Statistiken mit Ausstattungsquoten.

    Verwendet für:
    - Statistiken Tab: Ausstattungsquoten
    - Statistiken Tab: "Die typische Community-Anlage"
    """
    # Anzahl Anlagen
    result = await db.execute(select(func.count(Anlage.id)))
    anzahl_anlagen = result.scalar() or 0

    if anzahl_anlagen == 0:
        return GlobaleStatistik(
            anzahl_anlagen=0,
            anzahl_regionen=0,
            durchschnitt={
                "kwp": 0,
                "spez_ertrag": 0,
                "speicher_kwh": None,
                "autarkie_prozent": None,
                "eigenverbrauch_prozent": None,
            },
            ausstattungsquoten=AusstattungsQuoten(
                speicher=0, waermepumpe=0, eauto=0, wallbox=0, balkonkraftwerk=0
            ),
            typische_anlage=TypischeAnlage(
                kwp=0, ausrichtung="süd", neigung_grad=30, speicher_kwh=None
            ),
            stand=datetime.utcnow().isoformat() + "Z",
        )

    # Anzahl Regionen
    result = await db.execute(select(func.count(distinct(Anlage.region))))
    anzahl_regionen = result.scalar() or 0

    # Durchschnittswerte
    result = await db.execute(select(func.avg(Anlage.kwp)))
    avg_kwp = result.scalar() or 0

    # Speicher-Statistik (SoT-Helper: avg + median + IQR + kWh/kWp)
    speicher = await compute_speicher_stats(db)
    avg_speicher = speicher.avg_kwh

    # Durchschnittlicher spez. Ertrag (Jahresertrag)
    spez_ertrag = await berechne_community_jahresertrag(db)

    # Durchschnittliche Autarkie und Eigenverbrauch
    result = await db.execute(
        select(
            func.avg(Monatswert.autarkie_prozent).label("avg_autarkie"),
            func.avg(Monatswert.eigenverbrauch_prozent).label("avg_eigenverbrauch"),
        )
        .where(Monatswert.autarkie_prozent.isnot(None))
    )
    row = result.one()
    avg_autarkie = row.avg_autarkie
    avg_eigenverbrauch = row.avg_eigenverbrauch

    # Ausstattungsquoten
    result = await db.execute(
        select(
            func.avg(case((Anlage.speicher_kwh > 0, 1.0), else_=0.0)).label("q_speicher"),
            func.avg(case((Anlage.hat_waermepumpe == True, 1.0), else_=0.0)).label("q_wp"),
            func.avg(case((Anlage.hat_eauto == True, 1.0), else_=0.0)).label("q_eauto"),
            func.avg(case((Anlage.hat_wallbox == True, 1.0), else_=0.0)).label("q_wallbox"),
            func.avg(case((Anlage.hat_balkonkraftwerk == True, 1.0), else_=0.0)).label("q_bkw"),
        )
    )
    row = result.one()

    ausstattungsquoten = AusstattungsQuoten(
        speicher=round((row.q_speicher or 0) * 100, 1),
        waermepumpe=round((row.q_wp or 0) * 100, 1),
        eauto=round((row.q_eauto or 0) * 100, 1),
        wallbox=round((row.q_wallbox or 0) * 100, 1),
        balkonkraftwerk=round((row.q_bkw or 0) * 100, 1),
    )

    # Typische Anlage (häufigste Ausrichtung, Median-Neigung)
    result = await db.execute(
        select(Anlage.ausrichtung, func.count(Anlage.id).label("cnt"))
        .group_by(Anlage.ausrichtung)
        .order_by(func.count(Anlage.id).desc())
        .limit(1)
    )
    row = result.first()
    typische_ausrichtung = row.ausrichtung if row else "süd"

    result = await db.execute(select(Anlage.neigung_grad))
    neigungen = [r[0] for r in result.all() if r[0] is not None]
    typische_neigung = int(median(neigungen)) if neigungen else 30

    typische_anlage = TypischeAnlage(
        kwp=round(avg_kwp, 1),
        ausrichtung=typische_ausrichtung,
        neigung_grad=typische_neigung,
        speicher_kwh=round(avg_speicher, 1) if avg_speicher else None,
    )

    return GlobaleStatistik(
        anzahl_anlagen=anzahl_anlagen,
        anzahl_regionen=anzahl_regionen,
        durchschnitt={
            "kwp": round(avg_kwp, 1),
            "spez_ertrag": round(spez_ertrag, 0),
            "speicher_kwh": round(avg_speicher, 1) if avg_speicher else None,
            "speicher_median_kwh": (
                round(speicher.median_kwh, 1) if speicher.median_kwh is not None else None
            ),
            "speicher_p25_kwh": (
                round(speicher.p25_kwh, 1) if speicher.p25_kwh is not None else None
            ),
            "speicher_p75_kwh": (
                round(speicher.p75_kwh, 1) if speicher.p75_kwh is not None else None
            ),
            "speicher_kwh_pro_kwp": (
                round(speicher.avg_kwh_pro_kwp, 2)
                if speicher.avg_kwh_pro_kwp is not None
                else None
            ),
            "anzahl_anlagen_mit_speicher": speicher.n_mit_speicher,
            "autarkie_prozent": round(avg_autarkie, 1) if avg_autarkie else None,
            "eigenverbrauch_prozent": round(avg_eigenverbrauch, 1) if avg_eigenverbrauch else None,
        },
        ausstattungsquoten=ausstattungsquoten,
        typische_anlage=typische_anlage,
        stand=datetime.utcnow().isoformat() + "Z",
    )


@router.get("/global/totals", response_model=CommunityGesamtwerte)
async def get_global_totals(db: AsyncSession = Depends(get_db)):
    """
    Liefert aufsummierte Gesamtwerte aller Community-Anlagen.

    Verwendet für:
    - Impact Tab: Hero-Banner, Energie-Bilanz, Komponenten-Übersicht
    """
    # --- Anlage-Aggregate ---
    result = await db.execute(
        select(
            func.count(Anlage.id).label("anzahl"),
            func.sum(Anlage.kwp).label("sum_kwp"),
            func.sum(func.coalesce(Anlage.speicher_kwh, 0)).label("sum_speicher"),
            func.count(case((Anlage.speicher_kwh > 0, 1))).label("n_speicher"),
            func.count(case((Anlage.hat_waermepumpe == True, 1))).label("n_wp"),
            func.count(case((Anlage.hat_eauto == True, 1))).label("n_eauto"),
            func.count(case((Anlage.hat_wallbox == True, 1))).label("n_wallbox"),
            func.count(case((Anlage.hat_balkonkraftwerk == True, 1))).label("n_bkw"),
        )
    )
    anlage_row = result.one()
    anzahl_anlagen = anlage_row.anzahl or 0

    if anzahl_anlagen == 0:
        return CommunityGesamtwerte(
            anzahl_anlagen=0, anzahl_monate_total=0,
            stand=datetime.utcnow().isoformat() + "Z",
            gesamt_kwp=0, gesamt_speicher_kwh=0,
            pv_erzeugung_kwh=0, pv_einspeisung_kwh=0,
            pv_eigenverbrauch_kwh=0, netzbezug_kwh=0,
            speicher_anzahl=0, speicher_ladung_kwh=0, speicher_entladung_kwh=0,
            wp_anzahl=0, wp_stromverbrauch_kwh=0, wp_waerme_kwh=0,
            eauto_anzahl=0, wallbox_anzahl=0, eauto_km=0,
            eauto_ladung_kwh=0, eauto_pv_kwh=0,
            wallbox_ladung_kwh=0, wallbox_pv_kwh=0,
            bkw_anzahl=0, bkw_erzeugung_kwh=0,
            co2_vermieden_kg=0, monatliche_summen=[],
        )

    # --- Monatswerte-Aggregate (ein Query für alle Summen) ---
    result = await db.execute(
        select(
            func.count(Monatswert.id).label("n_monate"),
            func.sum(func.coalesce(Monatswert.ertrag_kwh, 0)).label("sum_ertrag"),
            func.sum(func.coalesce(Monatswert.einspeisung_kwh, 0)).label("sum_einspeisung"),
            func.sum(func.coalesce(Monatswert.netzbezug_kwh, 0)).label("sum_netzbezug"),
            func.sum(func.coalesce(Monatswert.speicher_ladung_kwh, 0)).label("sum_sp_lad"),
            func.sum(func.coalesce(Monatswert.speicher_entladung_kwh, 0)).label("sum_sp_entl"),
            # N-832 (3.12.2026): ein unmöglicher Monat zählt in den Summen der
            # Verbraucher nicht (Regel W/V, `core/mengen_plausibel.py`) — die
            # Zeile bleibt gespeichert, ihre übrigen Felder zählen.
            func.sum(func.coalesce(
                nur_wenn(wp_strom_zaehlt_sql(), Monatswert.wp_stromverbrauch_kwh), 0
            )).label("sum_wp_strom"),
            func.sum(func.coalesce(
                nur_wenn(wp_waerme_zaehlt_sql(), wp_waerme_sql()), 0
            )).label("sum_wp_waerme"),
            func.sum(func.coalesce(Monatswert.eauto_km, 0)).label("sum_eauto_km"),
            # Heimladung aus der Wallbox (13.12.2026): woraus Ladung und PV-Teil
            # des E-Autos gebildet werden, steht nur in `core/mengen_plausibel.py`.
            func.sum(func.coalesce(
                nur_wenn(eauto_ladung_zaehlt_sql(), eauto_ladung_sql()), 0
            )).label("sum_eauto_lad"),
            func.sum(func.coalesce(
                nur_wenn(eauto_ladung_zaehlt_sql(), eauto_ladung_pv_sql()), 0
            )).label("sum_eauto_pv"),
            func.sum(func.coalesce(
                nur_wenn(wallbox_zaehlt_sql(), Monatswert.wallbox_ladung_kwh), 0
            )).label("sum_wb_lad"),
            func.sum(func.coalesce(
                nur_wenn(wallbox_zaehlt_sql(), Monatswert.wallbox_ladung_pv_kwh), 0
            )).label("sum_wb_pv"),
            func.sum(func.coalesce(Monatswert.bkw_erzeugung_kwh, 0)).label("sum_bkw"),
            # N-660: CO₂ je Zeile — geliefert, wo der Client es trägt; die zwei
            # Rückfall-Summen nur über die Zeilen OHNE Wert (s. u.).
            func.sum(Monatswert.co2_vermieden_kg).label("sum_co2_geliefert"),
            func.sum(
                case(
                    (Monatswert.co2_vermieden_kg.is_(None),
                     func.coalesce(Monatswert.ertrag_kwh, 0)),
                    else_=0,
                )
            ).label("sum_ertrag_ohne_co2"),
            func.sum(
                case(
                    (Monatswert.co2_vermieden_kg.is_(None),
                     func.coalesce(Monatswert.einspeisung_kwh, 0)),
                    else_=0,
                )
            ).label("sum_einspeisung_ohne_co2"),
        )
    )
    mw_row = result.one()

    sum_ertrag = float(mw_row.sum_ertrag or 0)
    sum_einspeisung = float(mw_row.sum_einspeisung or 0)
    eigenverbrauch = max(0, sum_ertrag - sum_einspeisung)

    # --- Monatliche Summen (letzte 12 Monate) ---
    result = await db.execute(
        select(
            Monatswert.jahr,
            Monatswert.monat,
            func.sum(func.coalesce(Monatswert.ertrag_kwh, 0)).label("sum_ertrag"),
            func.sum(func.coalesce(Monatswert.einspeisung_kwh, 0)).label("sum_einspeisung"),
            func.count(distinct(Monatswert.anlage_id)).label("n_anlagen"),
        )
        .group_by(Monatswert.jahr, Monatswert.monat)
        .order_by(Monatswert.jahr.desc(), Monatswert.monat.desc())
        .limit(12)
    )
    rows = result.all()

    monatliche_summen = []
    for row in reversed(rows):  # Chronologisch sortieren
        ertrag = float(row.sum_ertrag or 0)
        einspeisung = float(row.sum_einspeisung or 0)
        monatliche_summen.append(MonatsSumme(
            jahr=row.jahr,
            monat=row.monat,
            pv_erzeugung_kwh=round(ertrag, 1),
            eigenverbrauch_kwh=round(max(0, ertrag - einspeisung), 1),
            einspeisung_kwh=round(einspeisung, 1),
            anzahl_anlagen=row.n_anlagen,
        ))

    # ── Die Kennzahl neben den Mengen (07.09.2026, Paket b Schritt 5) ────────
    #
    # ⛔ **Bis hierher rechnete der CLIENT sie** — `CommunityImpact.tsx` teilte
    # die zwei Mengen oben durcheinander und schrieb „Ø JAZ" daneben. Damit
    # standen drei Fehler in einer Zeile: keine der drei Bedingungen (P12 ·
    # W-14 · A5) war angewandt, die Kilowattstunden des Kuehlbetriebs standen im
    # Nenner ohne ihre Kaeltemenge im Zaehler, und der Name behauptete eine
    # Arbeitszahl je Anlage, wo ein Summenquotient stand.
    #
    # ⚠ **Die MENGEN oben tragen nur die Mengen-Regel** (E1 — Mengen summiert,
    # Kennzahlen getrennt): „Waerme erzeugt" und „Strom eingesetzt" sind
    # additiv, und der Impact-Tab ist eine Mengen-Sicht. Seit N-832 fehlt in
    # ihnen allein der unmögliche Monat (Regel W/V), nicht der unbelastbare.
    # ⇒ Wer die zwei sichtbaren Zahlen teilt, bekommt deshalb NICHT diesen
    # Quotienten. Das ist kein Widerspruch, sondern der Unterschied zwischen
    # einer Menge und einer Kennzahl — und genau deshalb traegt die Anzeige
    # den Namen „Waerme je kWh Strom" und die Zahl der Anlagen dahinter.
    _wp_waerme_f = func.coalesce(Monatswert.wp_heizwaerme_kwh, 0) + func.coalesce(
        Monatswert.wp_warmwasser_kwh, 0
    )
    # ⭐ 13.09.2026 (eedc WK-06b / N-454): abgezogen wird die ENTSCHEIDUNG des
    # Clients (`wp_strom_funktionsfremd_abzug_kwh`), nicht die Menge
    # `wp_strom_kuehlen_kwh` — die bleibt eine Menge und steht in den
    # Mengen-Auswertungen oben unveraendert. Der Fallback auf die Menge greift
    # nur fuer Zeilen ohne das neue Feld (Altbestand / Client vor WK-06b) und
    # faellt nicht automatisch weg; Altbestand heilt beim naechsten Voll-Submit.
    # Begruendung im SoT (`core/wp_jaz.py::funktionsfremd_abzug_sql`).
    _wp_strom_f = (
        func.coalesce(Monatswert.wp_stromverbrauch_kwh, 0)
        - funktionsfremd_abzug_sql()
    )
    _wp_q = await db.execute(
        select(
            func.sum(_wp_waerme_f),
            func.sum(_wp_strom_f),
            func.count(distinct(Monatswert.anlage_id)),
        )
        .join(Anlage)
        .where((Anlage.kuehlung_art.is_(None)) | (Anlage.kuehlung_art != "passiv"))
        .where(Monatswert.wp_stromverbrauch_kwh > 0)
        .where(_wp_waerme_f > 0)
        .where(Monatswert.wp_jaz_belastbar.isnot(False))
        .where(_wp_waerme_f <= MONATS_ARBEITSZAHL_MAX * _wp_strom_f)
        # N-832: ein Monat mit unmöglichem Strom trägt keine Kennzahl.
        .where(wp_strom_zaehlt_sql())
    )
    _q = _wp_q.one()
    _wp_quotient = (
        round(_q[0] / _q[1], 2) if _q[0] and _q[1] and _q[1] > 0 else None
    )
    _wp_quotient_n = int(_q[2] or 0) if _wp_quotient is not None else None

    # ── CO₂ aus den gelieferten Monatswerten (eedc N-660, 11.10.2026) ────────
    #
    # ⛔ Bis hierher stand an dieser Stelle `eigenverbrauch × 0,38` über ALLE
    # Zeilen — obwohl der Client seit eedc v4.0.22 (F-47) je Monat
    # `co2_vermieden_kg` liefert, eedcs einzigen CO₂-Kanon (ADR-001/DI-2: PV-
    # Eigenverbrauch × Strommix **plus Wärmepumpe und E-Mobilität**; seit eedc
    # 4.1.5 / N-588 auf dem Eigenverbrauch ohne Wandlungsverluste). Die Wärme-
    # pumpen allein fehlten damit mit rund 22 % der Gemeinschaftssumme.
    #
    # ⭐ Je ZEILE entschieden: Zeilen mit Wert tragen ihren Wert; nur die Zeilen
    # OHNE Wert (Altbestand / Client < v4.0.22, oder ein Monat, dessen Bilanz
    # 0 war — der Client sendet dann keinen Wert) fallen auf die bisherige
    # Rechnung zurück — `max(0, Σ Erzeugung − Σ Einspeisung) × 0,38`, über
    # genau diese Zeilen. Ohne eine einzige gelieferte Zeile ist das bitgleich
    # mit dem alten Ergebnis. Ein `coalesce(sum(co2), sum(ev) × 0,38)` wäre
    # falsch: eine einzige neue Zeile schaltete den Rückfall für den ganzen
    # Altbestand ab (dieselbe Bauform wie `funktionsfremd_abzug_sql`, WK-06b).
    # Der Rückfall fällt nicht automatisch weg; Altbestand heilt beim nächsten
    # Voll-Submit.
    #
    # `pv_eigenverbrauch_kwh` oben bleibt bewusst `Erzeugung − Einspeisung`
    # (Mengen-Sicht des Impact-Tabs) — er ist nicht mehr die Basis des CO₂.
    co2_geliefert = float(mw_row.sum_co2_geliefert or 0)
    co2_rueckfall = max(
        0.0,
        float(mw_row.sum_ertrag_ohne_co2 or 0)
        - float(mw_row.sum_einspeisung_ohne_co2 or 0),
    ) * CO2_RUECKFALL_KG_KWH
    co2_vermieden = co2_geliefert + co2_rueckfall

    return CommunityGesamtwerte(
        anzahl_anlagen=anzahl_anlagen,
        anzahl_monate_total=mw_row.n_monate or 0,
        stand=datetime.utcnow().isoformat() + "Z",
        gesamt_kwp=round(float(anlage_row.sum_kwp or 0), 1),
        gesamt_speicher_kwh=round(float(anlage_row.sum_speicher or 0), 1),
        pv_erzeugung_kwh=round(sum_ertrag, 1),
        pv_einspeisung_kwh=round(sum_einspeisung, 1),
        pv_eigenverbrauch_kwh=round(eigenverbrauch, 1),
        netzbezug_kwh=round(float(mw_row.sum_netzbezug or 0), 1),
        speicher_anzahl=anlage_row.n_speicher or 0,
        speicher_ladung_kwh=round(float(mw_row.sum_sp_lad or 0), 1),
        speicher_entladung_kwh=round(float(mw_row.sum_sp_entl or 0), 1),
        wp_anzahl=anlage_row.n_wp or 0,
        wp_waerme_je_kwh_strom=_wp_quotient,
        wp_quotient_anzahl=_wp_quotient_n,
        wp_stromverbrauch_kwh=round(float(mw_row.sum_wp_strom or 0), 1),
        wp_waerme_kwh=round(float(mw_row.sum_wp_waerme or 0), 1),
        eauto_anzahl=anlage_row.n_eauto or 0,
        wallbox_anzahl=anlage_row.n_wallbox or 0,
        eauto_km=round(float(mw_row.sum_eauto_km or 0), 1),
        eauto_ladung_kwh=round(float(mw_row.sum_eauto_lad or 0), 1),
        eauto_pv_kwh=round(float(mw_row.sum_eauto_pv or 0), 1),
        wallbox_ladung_kwh=round(float(mw_row.sum_wb_lad or 0), 1),
        wallbox_pv_kwh=round(float(mw_row.sum_wb_pv or 0), 1),
        bkw_anzahl=anlage_row.n_bkw or 0,
        bkw_erzeugung_kwh=round(float(mw_row.sum_bkw or 0), 1),
        co2_vermieden_kg=round(co2_vermieden, 1),
        monatliche_summen=monatliche_summen,
    )


@router.get("/monthly-averages", response_model=MonatlicheDurchschnitte)
async def get_monthly_averages(
    monate: int = Query(12, ge=1, le=60, description="Anzahl Monate"),
    db: AsyncSession = Depends(get_db),
):
    """
    Liefert monatliche Community-Durchschnitte (spez. Ertrag).

    Verwendet für:
    - PV-Ertrag Tab: Monatliche Vergleichslinie
    - Trends Tab: Community-Trend
    """
    # Letzte ABGESCHLOSSENE Monate ermitteln — der laufende Kalendermonat wäre
    # ein Bruchstück neben ganzen Monaten (Server-F-48, #387; SoT
    # core/spez_ertrag.py::nur_abgeschlossene_monate).
    result = await db.execute(
        select(Monatswert.jahr, Monatswert.monat)
        .where(nur_abgeschlossene_monate())
        .distinct()
        .order_by(Monatswert.jahr.desc(), Monatswert.monat.desc())
        .limit(monate)
    )
    monate_list = result.all()

    durchschnitte = []
    for jahr, monat in reversed(monate_list):  # Chronologisch sortieren
        # Hole alle Monatswerte für diesen Monat mit den zugehörigen Anlagen-kWp
        result = await db.execute(
            select(
                Monatswert.ertrag_kwh,
                Anlage.kwp
            )
            .join(Anlage)
            .where(Monatswert.jahr == jahr)
            .where(Monatswert.monat == monat)
        )
        rows = result.all()

        if not rows:
            continue

        # Berechne spezifischen Ertrag
        spez_ertraege = [r[0] / r[1] for r in rows if r[0] is not None and r[1] and r[1] > 0]

        if spez_ertraege:
            avg_spez = sum(spez_ertraege) / len(spez_ertraege)
            durchschnitte.append(MonatsDurchschnitt(
                jahr=jahr,
                monat=monat,
                spez_ertrag_avg=round(avg_spez, 1),
                anzahl_anlagen=len(spez_ertraege),
            ))

    return MonatlicheDurchschnitte(monate=durchschnitte)


@router.get("/regional", response_model=list[RegionStatistik])
async def get_regional_statistics(db: AsyncSession = Depends(get_db)):
    """
    Liefert Statistiken pro Region für Deutschland-Karte.

    Verwendet für:
    - Regional Tab: Choropleth-Karte
    - Regional Tab: Bundesland-Vergleich
    """
    from api.stats import get_regionen_statistiken
    return await get_regionen_statistiken(db)


@router.get("/regional/{region}", response_model=RegionStatistik)
async def get_region_detail(
    region: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Liefert Detail-Statistiken für eine bestimmte Region.
    """
    from api.stats import get_regionen_statistiken

    region = region.upper()
    regionen = await get_regionen_statistiken(db)

    for r in regionen:
        if r.region == region:
            return r

    # Region nicht gefunden - leere Statistik
    return RegionStatistik(
        region=region,
        anzahl_anlagen=0,
        durchschnitt_kwp=0,
        durchschnitt_spez_ertrag=0,
        durchschnitt_autarkie=None,
        anteil_mit_speicher=0,
        anteil_mit_waermepumpe=0,
        anteil_mit_eauto=0,
        anteil_mit_wallbox=0,
        anteil_mit_balkonkraftwerk=0,
    )


# =============================================================================
# Verteilungen (Histogramme)
# =============================================================================

METRIC_CONFIG = {
    "kwp": {"label": "Anlagengröße", "einheit": "kWp", "bins": [0, 5, 8, 10, 12, 15, 20, 30, 50, 100]},
    "spez_ertrag": {"label": "Spez. Jahresertrag", "einheit": "kWh/kWp", "bins": [0, 700, 800, 850, 900, 950, 1000, 1050, 1100, 1200]},
    "speicher_kwh": {"label": "Speicherkapazität", "einheit": "kWh", "bins": [0, 5, 8, 10, 12, 15, 20, 30, 50]},
    "autarkie": {"label": "Autarkiegrad", "einheit": "%", "bins": [0, 30, 40, 50, 60, 70, 80, 90, 100]},
    "neigung": {"label": "Neigungswinkel", "einheit": "°", "bins": [0, 10, 20, 25, 30, 35, 40, 45, 60, 90]},
}


@router.get("/distributions/{metric}", response_model=Verteilung)
async def get_distribution(
    metric: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Liefert Verteilungsdaten für Histogramme.

    Verfügbare Metriken: kwp, spez_ertrag, speicher_kwh, autarkie, neigung

    Verwendet für:
    - PV-Ertrag Tab: Histogramm
    - Statistiken Tab: Verteilungskurven
    """
    if metric not in METRIC_CONFIG:
        # Fallback für unbekannte Metrik
        return Verteilung(
            metric=metric,
            einheit="",
            bins=[],
            statistik=VerteilungsStatistik(min=0, max=0, median=0, durchschnitt=0, stdabweichung=0),
        )

    config = METRIC_CONFIG[metric]
    werte = await _hole_metrik_werte(db, metric)

    if not werte:
        return Verteilung(
            metric=metric,
            einheit=config["einheit"],
            bins=[],
            statistik=VerteilungsStatistik(min=0, max=0, median=0, durchschnitt=0, stdabweichung=0),
        )

    # Bins erstellen
    bin_grenzen = config["bins"]
    bins = []
    for i in range(len(bin_grenzen) - 1):
        von = bin_grenzen[i]
        bis = bin_grenzen[i + 1]
        anzahl = len([w for w in werte if von <= w < bis])
        bins.append(VerteilungsBin(von=von, bis=bis, anzahl=anzahl))

    # Statistiken
    werte_sorted = sorted(werte)
    stat = VerteilungsStatistik(
        min=round(min(werte), 1),
        max=round(max(werte), 1),
        median=round(median(werte), 1),
        durchschnitt=round(sum(werte) / len(werte), 1),
        stdabweichung=round(stdev(werte), 1) if len(werte) > 1 else 0,
    )

    return Verteilung(
        metric=metric,
        einheit=config["einheit"],
        bins=bins,
        statistik=stat,
    )


async def _hole_metrik_werte(db: AsyncSession, metric: str) -> list[float]:
    """Holt die Werte für eine bestimmte Metrik."""
    if metric == "kwp":
        result = await db.execute(select(Anlage.kwp).where(Anlage.kwp > 0))
        return [r[0] for r in result.all() if r[0] is not None]

    elif metric == "speicher_kwh":
        result = await db.execute(select(Anlage.speicher_kwh).where(Anlage.speicher_kwh > 0))
        return [r[0] for r in result.all() if r[0] is not None]

    elif metric == "neigung":
        result = await db.execute(select(Anlage.neigung_grad))
        return [float(r[0]) for r in result.all() if r[0] is not None]

    elif metric == "autarkie":
        result = await db.execute(
            select(Monatswert.autarkie_prozent)
            .where(Monatswert.autarkie_prozent.isnot(None))
        )
        return [r[0] for r in result.all() if r[0] is not None]

    elif metric == "spez_ertrag":
        # Spez. Jahresertrag je Anlage — die Vergleichsgruppe des SoT
        # (core/spez_ertrag.py, #387): dieselben Zahlen wie Rangliste und
        # Durchschnitt, sonst widerspräche die Verteilung der Liste.
        return spez_ertrag_werte(await lade_spez_jahresertraege(db))

    return []


# =============================================================================
# Rankings (Top-Listen)
# =============================================================================

RANKING_CONFIG = {
    "spez_ertrag": {"label": "Spezifischer Ertrag", "einheit": "kWh/kWp"},
    "autarkie": {"label": "Autarkiegrad", "einheit": "%"},
    "speicher_effizienz": {"label": "Speicher-Wirkungsgrad", "einheit": "%"},
    "jaz": {"label": "Wärmepumpe JAZ", "einheit": ""},
    "eauto_pv_anteil": {"label": "E-Auto PV-Anteil", "einheit": "%"},
}



#: Der Zeitraum, den die Ranglisten tatsächlich rechnen.
#:
#: ⛔ Hier stand bis zum 07.09.2026 pauschal `"12_monate"` — in JEDER Antwort, für
#: JEDE Kategorie. Nachgemessen: Im gesamten Ranking-Zweig von `_berechne_ranking`
#: steht **kein einziger Zeitfilter**. Spez. Ertrag, Autarkie, Speicher-Effizienz,
#: JAZ und E-Auto-PV-Anteil rechnen über die **komplette Historie** jeder Anlage.
#: Eine Anlage mit vier Jahren Daten stand damit gegen eine mit vier Monaten, und
#: beide unter derselben Zeitraum-Angabe.
#:
#: ⚑ Das Feld hat heute keinen Konsumenten — es steht aber in der öffentlichen API,
#: und eine Angabe, die niemand liest, ist trotzdem eine Aussage. Sie sagt jetzt die
#: Wahrheit, statt eine Periode zu behaupten, die es nicht gibt.
#:
#: ⚠ **Das ist NICHT die Lösung, sondern ihre ehrliche Zwischenstufe.** Der
#: periodenbezogene Rang (Monat/Jahr) ist eigener Gegenstand — eedc-homeassistant
#: Issue #338; dort ist dieser Befund als Korrektur der Ausgangslage vermerkt.
RANKING_ZEITRAUM = "gesamter_zeitraum"


@router.get("/rankings/{category}", response_model=Ranking)
async def get_ranking(
    category: str,
    limit: int = Query(10, ge=1, le=50, description="Anzahl Einträge"),
    anlage_hash: str | None = Query(None, description="Eigene Anlage für Rang-Anzeige"),
    db: AsyncSession = Depends(get_db),
):
    """
    Liefert anonyme Top-N Ranglisten.

    Verfügbare Kategorien: spez_ertrag, autarkie, speicher_effizienz, jaz, eauto_pv_anteil

    Verwendet für:
    - Statistiken Tab: Top-10-Listen
    """
    if category not in RANKING_CONFIG:
        return Ranking(
            category=category,
            label=category,
            einheit="",
            zeitraum=RANKING_ZEITRAUM,
            ranking=[],
        )

    config = RANKING_CONFIG[category]
    ranking_daten = await _berechne_ranking(db, category)

    # Sortieren (absteigend) und limitieren
    ranking_daten.sort(key=lambda x: x["wert"], reverse=True)

    # Eigenen Rang finden
    eigener_rang = None
    eigener_wert = None
    # Kennung über Eintrag oder Alias auflösen (eedc N-833) — verglichen wird
    # mit der Kennung des Eintrags selbst.
    eigene = await finde_anlage(db, anlage_hash) if anlage_hash else None
    if eigene is not None:
        for i, entry in enumerate(ranking_daten):
            if entry.get("hash") == eigene.anlage_hash:
                eigener_rang = i + 1
                eigener_wert = entry["wert"]
                break

    # Top N
    top_entries = []
    for i, entry in enumerate(ranking_daten[:limit]):
        top_entries.append(RankingEintrag(
            rang=i + 1,
            wert=round(entry["wert"], 1),
            region=entry["region"],
            kwp=round(entry["kwp"], 1),
            basis_monate=entry.get("basis_monate"),
        ))

    return Ranking(
        category=category,
        label=config["label"],
        einheit=config["einheit"],
        zeitraum=RANKING_ZEITRAUM,
        ranking=top_entries,
        eigener_rang=eigener_rang,
        eigener_wert=round(eigener_wert, 1) if eigener_wert else None,
    )


async def _berechne_ranking(db: AsyncSession, category: str) -> list[dict]:
    """Berechnet Ranking-Daten für eine Kategorie."""
    anlagen_result = await db.execute(select(Anlage))
    anlagen = anlagen_result.scalars().all()

    # Spez. Ertrag: ein Bündel-Load aus dem SoT statt einer Abfrage je Anlage
    # (core/spez_ertrag.py, #387). `basis_monate` wandert in die Zeile, damit
    # ein hochgerechneter Eintrag in der Liste als solcher lesbar ist.
    spez_ertraege = (
        await lade_spez_jahresertraege(db) if category == "spez_ertrag" else {}
    )

    ranking = []

    for anlage in anlagen:
        if category == "spez_ertrag":
            eintrag = spez_ertraege.get(anlage.id)
            wert = eintrag.wert if eintrag is not None else None
            basis_monate = eintrag.basis_monate if eintrag is not None else None
        else:
            wert = await _berechne_ranking_wert(db, anlage, category)
            basis_monate = None
        if wert is not None:
            ranking.append({
                "hash": anlage.anlage_hash,
                "wert": wert,
                "region": anlage.region,
                "kwp": anlage.kwp,
                "basis_monate": basis_monate,
            })

    return ranking


async def _berechne_ranking_wert(db: AsyncSession, anlage, category: str) -> float | None:
    """Berechnet den Ranking-Wert für eine Anlage und Kategorie.

    ``spez_ertrag`` läuft nicht mehr hier durch — `_berechne_ranking` lädt ihn
    als Bündel aus dem SoT (core/spez_ertrag.py, #387).
    """
    if category == "autarkie":
        result = await db.execute(
            select(func.avg(Monatswert.autarkie_prozent))
            .where(Monatswert.anlage_id == anlage.id)
            .where(Monatswert.autarkie_prozent.isnot(None))
        )
        return result.scalar()

    elif category == "speicher_effizienz":
        if not anlage.speicher_kwh or anlage.speicher_kwh <= 0:
            return None

        result = await db.execute(
            select(
                func.sum(Monatswert.speicher_ladung_kwh),
                func.sum(Monatswert.speicher_entladung_kwh),
            )
            .where(Monatswert.anlage_id == anlage.id)
            .where(Monatswert.speicher_ladung_kwh.isnot(None))
            .where(Monatswert.speicher_entladung_kwh.isnot(None))
        )
        row = result.one()
        if row[0] and row[1] and row[0] > 0:
            # eedc F-23: dieselbe Plausibilitätsgrenze wie in der
            # Komponenten-Auswertung. Ohne sie führte die Rangliste „Top
            # Wirkungsgrad" ausgerechnet die Anlage an, deren Messstellen
            # nicht zusammenpassen — ein Ranking, das den kaputtesten
            # Datensatz belohnt.
            from api.components import (
                WIRKUNGSGRAD_MAX_PROZENT,
                WIRKUNGSGRAD_MIN_PROZENT,
            )

            wirkungsgrad = (row[1] / row[0]) * 100
            if WIRKUNGSGRAD_MIN_PROZENT <= wirkungsgrad <= WIRKUNGSGRAD_MAX_PROZENT:
                return wirkungsgrad
        return None

    elif category == "jaz":
        if not anlage.hat_waermepumpe:
            return None

        # ⭐ 06.09.2026 — dieselbe Groesse wie jeder andere Vergleichswert, also
        # derselbe SoT (`core/wp_jaz.py`). Hier stand bis dahin eine eigene
        # Summen-Query; sie trug den P12-Filter (Kommentar unten, weiter
        # gueltig), aber **nicht** den Kuehlstrom-Abzug (W-14). In einem
        # RANKING wiegt das doppelt: Wer kuehlt, hatte diesen Strom im Nenner,
        # ohne dass die Kaeltemenge irgendwo im Zaehler steht — er stand damit
        # systematisch weiter hinten als jemand, der nicht kuehlt.
        #
        # eedc ADR-002/P12 (die Begruendung von hier, unveraendert gueltig):
        # Diese Zahl geht in ein **Ranking** — eine Anlage, deren Zaehler und
        # Nenner verschieden abgegrenzt sind, stuende dort gegen Anlagen, deren
        # Zahl dasselbe misst.
        return await anlagen_jaz(db, anlage.id)

    elif category == "eauto_pv_anteil":
        if not anlage.hat_eauto:
            return None

        result = await db.execute(
            select(
                # Heimladung aus der Wallbox (13.12.2026, `core/mengen_plausibel.py`).
                func.sum(eauto_ladung_sql()),
                func.sum(eauto_ladung_pv_sql()),
            )
            .where(Monatswert.anlage_id == anlage.id)
            .where(Monatswert.eauto_ladung_gesamt_kwh.isnot(None))
            # N-832: ein Monat mit unmöglicher Ladung (Regel V) zählt nicht.
            .where(eauto_ladung_zaehlt_sql())
        )
        row = result.one()
        if row[0] and row[0] > 0:
            pv = row[1] or 0
            return (pv / row[0]) * 100
        return None

    return None


# =============================================================================
# Hilfsfunktionen
# =============================================================================

async def berechne_community_jahresertrag(db: AsyncSession) -> float:
    """Mittlerer spezifischer Jahresertrag der Vergleichsgruppe.

    Seit #387 (17.09.2026) dieselbe Grundgesamtheit wie Rangliste, Histogramm
    und Add-on-Vergleich — SoT ``core/spez_ertrag.py``. Das war **F-46**:
    Website 862,0 gegen Add-on 688,5 für dieselbe Größe am selben Tag.
    """
    return durchschnitt(await lade_spez_jahresertraege(db))
