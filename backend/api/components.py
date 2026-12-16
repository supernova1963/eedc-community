"""
EEDC Community - Komponenten Deep-Dive API

Erweiterte Vergleiche für Speicher, Wärmepumpe, E-Auto, etc.
gruppiert nach Klassen und Regionen.
"""

from statistics import median

from fastapi import APIRouter, Depends
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel

from core import get_db
from core.mengen_plausibel import (
    eauto_ladung_pv_sql,
    eauto_ladung_sql,
    eauto_ladung_zaehlt_sql,
    eauto_verbrauch_km_sql,
    eauto_verbrauch_kwh_sql,
    nur_wenn,
)
from core.wp_jaz import anlagen_filter, anlagen_jaz, durchschnitts_jaz
from models import Anlage, Monatswert

router = APIRouter(prefix="/components", tags=["Komponenten Deep-Dives"])


# =============================================================================
# Speicher-Wirkungsgrad: Schutzregeln (eedc F-23, gemeldet von rapahl 2026-08-08)
# =============================================================================
#
# Der Client schickt KEINEN Wirkungsgrad — nur Roh-kWh. Dieser Server bildet
# den Prozentwert selbst, und das ist die einzige Stelle im ganzen System, an
# der aus fremden Rohdaten eine abgeleitete Kennzahl entsteht. Entsprechend
# vorsichtig muss sie sein: Vor diesen Regeln reichte EINE Anlage mit
# kaputten Messstellen, um ein Klassenmittel auf 128,6 % zu heben — ein Wert,
# den ein Nutzer zu Recht gemeldet hat, weil ein Speicher nicht mehr abgeben
# kann, als er aufgenommen hat.

#: Mindestlaufzeit für einen belastbaren Wirkungsgrad. Darunter dominiert der
#: Ladestand-Übertrag über die Zeitraumgrenzen (was am Monatsende im Speicher
#: steht, wird erst im Folgemonat entladen). Bis zum 17.09.2026 war das auch
#: die Schwelle der Zyklen in derselben Zeile — die verlangen seit eedc N-291
#: ein volles Jahr (`ZYKLEN_MIN_MONATE`), weil sie sonst hochrechnen müssten.
WIRKUNGSGRAD_MIN_MONATE = 6

#: Vollladezyklen je Jahr gibt es nur aus einem VOLLEN Jahr im Fenster (eedc
#: N-291, 17.09.2026). Hier stand `(entladung / anzahl_monate) * 12` hinter der
#: Sechs-Monats-Schwelle — dieselbe flache Hochrechnung wie #387 auf der
#: PV-Achse: sechs Sommermonate ergaben zu viele Zyklen, sechs Wintermonate zu
#: wenige, und eine junge Anlage stand mit dem Faktor 2 neben vollen Jahren.
#: Für die Entladung gibt es keinen anlagenindividuellen Maßstab wie die
#: PVGIS-Erwartung der PV — also wird nicht hochgerechnet, sondern gewartet.
#: Der Wirkungsgrad daneben ist ein Quotient zweier Summen und braucht das nicht.
ZYKLEN_MIN_MONATE = 12

#: Physikalisch mögliches Band. Über 100 % kann kein Speicher; unter 50 % auch
#: keiner, der in Betrieb ist. Werte außerhalb sind Messfehler — typisch eine
#: DC- gegen eine AC-Messstelle (siehe Payload-Vertrag in `schemas.py`) oder
#: „Ladung" als reine PV-Ladung gepflegt. Sie werden ÜBERSPRUNGEN, nicht
#: geklemmt: ein geklemmter Wert sähe wie eine Messung aus.
WIRKUNGSGRAD_MIN_PROZENT = 50.0
WIRKUNGSGRAD_MAX_PROZENT = 100.0


def _im_fenster():
    """Zeitfilter „letzte 12 Monate" — dieselbe Basis wie die Zyklen.

    Vorher lief der Wirkungsgrad kumulativ über alles je Eingereichte, während
    die Zyklen daneben jahresnormiert waren: zwei Zeitbasen in einer Zeile.
    Ein fehlerhafter Altbestand blieb dadurch für immer im Wirkungsgrad, auch
    wenn er aus den Zyklen längst herausgerollt war.
    """
    from api.benchmark import get_zeitraum_filter

    von_jahr, von_monat, bis_jahr, bis_monat = get_zeitraum_filter("letzte_12_monate")
    return and_(
        or_(
            Monatswert.jahr > von_jahr,
            and_(Monatswert.jahr == von_jahr, Monatswert.monat >= von_monat),
        ),
        or_(
            Monatswert.jahr < bis_jahr,
            and_(Monatswert.jahr == bis_jahr, Monatswert.monat <= bis_monat),
        ),
    )


#: Mindestzahl an Anlagen für einen ausgewiesenen Community-Wert. Bestehende
#: Konvention dieses Servers (`benchmark.py::_make_monats_kpi`, `trends.py`) —
#: ein „Median" aus einem einzigen Wert ist kein Median, sondern der Wert genau
#: einer Anlage. In einer anonymen Community wäre er zweierlei: statistisch
#: wertlos und ein Rückschluss auf einen einzelnen Teilnehmer.
MIN_ANLAGEN_FUER_AGGREGAT = 3


def _median(werte: list[float]) -> float | None:
    """Median statt arithmetischem Mittel — ein Ausreißer kippt ihn nicht.

    Bei den hier üblichen Klassengrößen (gut ein Dutzend Anlagen) verschiebt
    ein einzelner Wert von 400 % das arithmetische Mittel um zweistellige
    Prozentpunkte, den Median dagegen um höchstens einen Platz.

    Unterhalb von `MIN_ANLAGEN_FUER_AGGREGAT` gibt es **keinen** Wert: lieber
    ein ehrliches „—" als eine Zahl, die wie ein Vergleich aussieht und keiner
    ist. `anzahl_wirkungsgrad` steht daneben und sagt, woran es lag.
    """
    if len(werte) < MIN_ANLAGEN_FUER_AGGREGAT:
        return None
    return round(median(werte), 1)


# =============================================================================
# Schemas
# =============================================================================

class SpeicherKlasse(BaseModel):
    """Speicher-Statistiken nach Kapazitätsklasse."""
    von_kwh: float
    bis_kwh: float | None
    anzahl: int
    #: MEDIAN des Wirkungsgrads über die letzten 12 Monate, nur aus Anlagen mit
    #: mindestens `WIRKUNGSGRAD_MIN_MONATE` Monaten und plausiblem Wert.
    #: Der Feldname bleibt für Bestandsclients.
    durchschnitt_wirkungsgrad: float | None
    durchschnitt_zyklen: float | None
    durchschnitt_netz_anteil: float | None
    #: Wie viele Anlagen den Wirkungsgrad-Wert tragen — er ist fast immer
    #: kleiner als `anzahl`, und das darf man sehen.
    anzahl_wirkungsgrad: int = 0
    #: Wie viele Anlagen wegen unmöglicher Werte übersprungen wurden. Steht
    #: hier, statt still zu verschwinden: ein Filter, der nichts sagt, sieht
    #: von außen aus wie „es gab nichts zu filtern".
    verworfen_wirkungsgrad: int = 0


class SpeicherByClass(BaseModel):
    """Speicher-Vergleich nach Kapazitätsklassen."""
    klassen: list[SpeicherKlasse]


class WPRegion(BaseModel):
    """Wärmepumpen-Statistiken nach Region."""
    region: str
    anzahl: int
    durchschnitt_jaz: float | None


class WPByRegion(BaseModel):
    """Wärmepumpen-JAZ nach Region."""
    regionen: list[WPRegion]


class WPArtStats(BaseModel):
    """Wärmepumpen-Statistiken nach Art."""
    wp_art: str  # luft_wasser, sole_wasser, grundwasser, luft_luft
    label: str
    anzahl: int
    durchschnitt_jaz: float | None


class WPByArt(BaseModel):
    """Wärmepumpen-JAZ nach Art (Luft-Wasser, Sole-Wasser etc.)."""
    arten: list[WPArtStats]


class EAutoKlasse(BaseModel):
    """E-Auto-Statistiken nach Nutzungsintensität."""
    klasse: str
    beschreibung: str
    anzahl: int
    durchschnitt_pv_anteil: float | None
    durchschnitt_verbrauch_100km: float | None


class EAutoByUsage(BaseModel):
    """E-Auto-Vergleich nach Nutzungsklassen."""
    klassen: list[EAutoKlasse]


# =============================================================================
# Endpoints
# =============================================================================

@router.get("/speicher/by-class", response_model=SpeicherByClass)
async def get_speicher_by_class(db: AsyncSession = Depends(get_db)):
    """
    Liefert Speicher-Statistiken gruppiert nach Kapazitätsklassen.

    Klassen: 5-10 kWh, 10-15 kWh, >15 kWh

    Verwendet für:
    - Komponenten Tab: Speicher-Vergleich nach Größe
    """
    # Definiere Kapazitätsklassen.
    #
    # eedc #F-23: Die Klasse unter 5 kWh fehlte — Anlagen mit kleinem Speicher
    # tauchten in dieser Auswertung überhaupt nicht auf, und die ausgewiesene
    # Anlagenzahl (Summe der Klassen) war entsprechend zu klein. Die Grenzen
    # entsprechen jetzt denen, die der Client für die „(Du)"-Markierung nutzt.
    klassen_def = [
        (0, 5, "bis 5 kWh"),
        (5, 10, "5-10 kWh"),
        (10, 15, "10-15 kWh"),
        (15, None, ">15 kWh"),
    ]

    klassen = []

    for von, bis, label in klassen_def:
        # Anlagen in dieser Klasse. `> 0` statt `>= 0`, damit Anlagen ohne
        # Speicher nicht in die unterste Klasse fallen.
        query = select(Anlage).where(Anlage.speicher_kwh > von if von == 0 else Anlage.speicher_kwh >= von)
        if bis is not None:
            query = query.where(Anlage.speicher_kwh < bis)

        anlagen_result = await db.execute(query)
        anlagen = anlagen_result.scalars().all()

        if not anlagen:
            klassen.append(SpeicherKlasse(
                von_kwh=von,
                bis_kwh=bis,
                anzahl=0,
                durchschnitt_wirkungsgrad=None,
                durchschnitt_zyklen=None,
                durchschnitt_netz_anteil=None,
            ))
            continue

        # Statistiken berechnen
        wirkungsgrade = []
        zyklen_liste = []
        netz_anteile = []
        verworfen_wirkungsgrad = 0

        for anlage in anlagen:
            # Monatswerte für diese Anlage — auf dasselbe Zeitfenster begrenzt,
            # das die Zyklen weiter unten verwenden (eedc F-23). Vorher lief
            # der Wirkungsgrad KUMULATIV über alles je Eingereichte, während
            # die Zyklen daneben auf 12 Monate normiert waren: zwei Zeitbasen
            # in einer Tabellenzeile. Ein fehlerhafter Altbestand aus 2021 hat
            # den Wirkungsgrad dauerhaft verseucht, obwohl er aus den Zyklen
            # längst herausgerollt war.
            result = await db.execute(
                select(
                    func.sum(Monatswert.speicher_ladung_kwh),
                    func.sum(Monatswert.speicher_entladung_kwh),
                    func.sum(Monatswert.speicher_ladung_netz_kwh),
                    func.count(Monatswert.id),
                )
                .where(Monatswert.anlage_id == anlage.id)
                .where(Monatswert.speicher_ladung_kwh.isnot(None))
                .where(_im_fenster())
            )
            row = result.one()

            ladung = row[0] or 0
            entladung = row[1] or 0
            netz_ladung = row[2] or 0
            monate_mit_ladung = row[3] or 0

            # Wirkungsgrad — mit denselben zwei Schutzregeln, die die Zyklen
            # in derselben Zeile schon immer hatten, plus einer dritten:
            #
            #   1. Mindestlaufzeit: unter WIRKUNGSGRAD_MIN_MONATE dominiert der
            #      Ladestand-Übertrag über die Zeitraumgrenzen.
            #   2. Plausibilität: über 100 % kann kein Speicher, unter 50 %
            #      auch keiner — solche Werte sind Messfehler (typisch: eine
            #      DC-Messstelle gegen eine AC-Messstelle, oder „Ladung" als
            #      reine PV-Ladung gepflegt). Sie fließen NICHT ins Mittel.
            #      Der Server rechnet nicht nach, aber er nimmt auch nicht
            #      alles an: die Rohwerte bleiben unangetastet, nur diese
            #      Auswertung überspringt sie.
            #   3. Median statt Mittelwert (unten) — robust gegen den Rest.
            if ladung > 0:
                if monate_mit_ladung >= WIRKUNGSGRAD_MIN_MONATE:
                    wirkungsgrad = (entladung / ladung) * 100
                    if WIRKUNGSGRAD_MIN_PROZENT <= wirkungsgrad <= WIRKUNGSGRAD_MAX_PROZENT:
                        wirkungsgrade.append(wirkungsgrad)
                    else:
                        verworfen_wirkungsgrad += 1

                # Netz-Anteil ist ein Anteil, kein Quotient zweier Messstellen —
                # er kann konstruktionsbedingt nicht über 100 % gehen und
                # braucht die Mindestlaufzeit nicht.
                netz_anteile.append(min(100.0, (netz_ladung / ladung) * 100))

            # Zyklen pro Jahr (basierend auf Kapazität)
            if anlage.speicher_kwh and anlage.speicher_kwh > 0:
                # Anzahl Monate
                monate_result = await db.execute(
                    select(func.count(Monatswert.id))
                    .where(Monatswert.anlage_id == anlage.id)
                    .where(Monatswert.speicher_entladung_kwh.isnot(None))
                    .where(_im_fenster())
                )
                anzahl_monate = monate_result.scalar() or 0

                # Zwölf Entlade-Monate im Fenster = ein Jahr; keine Hochrechnung
                # (eedc N-291, Begründung bei `ZYKLEN_MIN_MONATE`).
                if anzahl_monate >= ZYKLEN_MIN_MONATE and entladung > 0:
                    zyklen_liste.append(entladung / anlage.speicher_kwh)

        klassen.append(SpeicherKlasse(
            von_kwh=von,
            bis_kwh=bis,
            anzahl=len(anlagen),
            # Median: ein einzelner absurder Wert kippt ihn nicht. Genau das
            # war die Ursache der 128,6 %, die ein Nutzer am 08.08. gemeldet hat.
            durchschnitt_wirkungsgrad=_median(wirkungsgrade),
            # Median wie die beiden Nachbarn — bis zum 17.09.2026 stand hier als
            # einzige Zahl der Zeile ein arithmetisches Mittel, in dem ein
            # Ausreißer voll durchschlug (eedc N-291).
            durchschnitt_zyklen=_median(zyklen_liste),
            durchschnitt_netz_anteil=_median(netz_anteile),
            anzahl_wirkungsgrad=len(wirkungsgrade),
            verworfen_wirkungsgrad=verworfen_wirkungsgrad,
        ))

    return SpeicherByClass(klassen=klassen)


@router.get("/waermepumpe/by-region", response_model=WPByRegion)
async def get_wp_by_region(db: AsyncSession = Depends(get_db)):
    """
    Liefert Wärmepumpen-JAZ gruppiert nach Region (Klimazone).

    Verwendet für:
    - Komponenten Tab: WP-Vergleich nach Region
    """
    # Alle Regionen mit Wärmepumpe. ⚠ Die Zahl aus DIESER Gruppierung ist NICHT
    # die Zahl, die neben dem Balken steht — sie zählt Besitzer, nicht Beiträge
    # (s. `durchschnitts_jaz`). Sie dient hier nur der Regionen-Liste.
    result = await db.execute(
        select(Anlage.region)
        .where(Anlage.hat_waermepumpe == True)  # noqa: E712
        .group_by(Anlage.region)
    )
    regionen_raw = result.all()

    regionen = []

    for (region_code,) in regionen_raw:
        # JAZ für diese Region berechnen
        # ⭐ 06.09.2026 — EIN Rechenweg (`core/wp_jaz.py`). Hier stand bis dahin
        # eine eigene Summen-Query, der **zwei** Bedingungen der Kachel-Formel
        # fehlten: der Kühlstrom-Abzug (W-14) und der Ausschluss passiv
        # gekühlter Anlagen (A5). Der Balken stand deshalb unter einer Kachel,
        # die dieselbe Größe anders rechnete (rapahl, PN 92196).
        anlagen_result = await db.execute(
            anlagen_filter().where(Anlage.region == region_code)
        )
        anlage_ids = [row[0] for row in anlagen_result.all()]
        schnitt, beitraege = await durchschnitts_jaz(db, anlage_ids)

        regionen.append(WPRegion(
            region=region_code,
            anzahl=beitraege,
            durchschnitt_jaz=round(schnitt, 2) if schnitt is not None else None,
        ))

    regionen.sort(key=lambda r: r.anzahl, reverse=True)
    return WPByRegion(regionen=regionen)


WP_ART_LABELS = {
    "luft_wasser": "Luft-Wasser",
    "sole_wasser": "Sole-Wasser",
    "grundwasser": "Grundwasser",
    "luft_luft": "Luft-Luft",
}


@router.get("/waermepumpe/by-art", response_model=WPByArt)
async def get_wp_by_art(db: AsyncSession = Depends(get_db)):
    """
    Liefert Wärmepumpen-JAZ gruppiert nach Wärmepumpenart.

    Ermöglicht fairen Vergleich: Luft-Wasser vs. Sole-Wasser vs. Grundwasser.
    """
    arten = []

    for wp_art, label in WP_ART_LABELS.items():
        # Anlagen mit dieser WP-Art
        # ⭐ 06.09.2026 — derselbe SoT wie Kachel und Regionalbalken.
        # ⚠ Die P12-Begründung von hier bleibt gültig und wiegt bei dieser Sicht
        # zusätzlich: Eine Anlage mit Wärmepumpe UND Split-Klimaanlage meldet
        # nur die Bauart ihres ersten Geräts und stünde sonst im Vergleichswert
        # **reiner** Anlagen dieser Bauart.
        result = await db.execute(anlagen_filter(wp_art=wp_art))
        anlage_ids = [row[0] for row in result.all()]

        if not anlage_ids:
            arten.append(WPArtStats(
                wp_art=wp_art,
                label=label,
                anzahl=0,
                durchschnitt_jaz=None,
            ))
            continue

        schnitt, beitraege = await durchschnitts_jaz(db, anlage_ids)
        arten.append(WPArtStats(
            wp_art=wp_art,
            label=label,
            anzahl=beitraege,
            durchschnitt_jaz=round(schnitt, 2) if schnitt is not None else None,
        ))

    return WPByArt(arten=arten)


@router.get("/eauto/by-usage", response_model=EAutoByUsage)
async def get_eauto_by_usage(db: AsyncSession = Depends(get_db)):
    """
    Liefert E-Auto-Statistiken gruppiert nach Nutzungsintensität.

    Klassen: Wenig (<500 km/Monat), Mittel (500-1000), Viel (>1000)

    Verwendet für:
    - Komponenten Tab: E-Auto-Vergleich nach Nutzung
    """
    # Alle Anlagen mit E-Auto
    anlagen_result = await db.execute(
        select(Anlage).where(Anlage.hat_eauto == True)
    )
    anlagen = anlagen_result.scalars().all()

    # Kategorisieren
    wenig = {"anzahl": 0, "pv_anteile": [], "verbraeuche": []}
    mittel = {"anzahl": 0, "pv_anteile": [], "verbraeuche": []}
    viel = {"anzahl": 0, "pv_anteile": [], "verbraeuche": []}

    for anlage in anlagen:
        # N-832 (3.12.2026): die Ladung eines unmöglichen Monats (Regel V,
        # `core/mengen_plausibel.py`) zählt nicht, mit ihr ihr PV-Teil. Die
        # Kilometer bleiben für die Nutzungsklasse; in den Verbrauch je 100 km
        # gehen sie nur aus den Monaten ein, deren Ladung zählt.
        # Heimladung aus der Wallbox (13.12.2026): Ladung, PV-Teil sowie Zähler
        # und Kilometer des Verbrauchs bildet nur `core/mengen_plausibel.py`.
        zaehlt = eauto_ladung_zaehlt_sql()
        # Feldpaar (E-20, 16.12.2026): eine Zeile ohne `eauto_km`, die das Paar mit km > 0 trägt, zählt mit; ihre
        # Kilometer für die Nutzungsklasse sind die km des Paars.
        km_klasse = func.coalesce(Monatswert.eauto_km, Monatswert.eauto_verbrauch_basis_km)
        result = await db.execute(
            select(
                func.sum(km_klasse),
                func.sum(nur_wenn(zaehlt, eauto_ladung_sql())),
                func.sum(nur_wenn(zaehlt, eauto_ladung_pv_sql())),
                func.count(Monatswert.id),
                func.sum(eauto_verbrauch_km_sql()),
                func.sum(eauto_verbrauch_kwh_sql()),
            )
            .where(Monatswert.anlage_id == anlage.id)
            .where(or_(Monatswert.eauto_km.isnot(None), Monatswert.eauto_verbrauch_basis_km > 0))
        )
        row = result.one()

        km_gesamt = row[0] or 0
        ladung_gesamt = row[1] or 0
        ladung_pv = row[2] or 0
        anzahl_monate = row[3] or 0
        km_mit_ladung = row[4] or 0
        ladung_verbrauch = row[5] or 0

        if anzahl_monate == 0:
            continue

        km_pro_monat = km_gesamt / anzahl_monate

        # PV-Anteil
        pv_anteil = (ladung_pv / ladung_gesamt * 100) if ladung_gesamt > 0 else None

        # Verbrauch pro 100km
        verbrauch = (ladung_verbrauch / km_mit_ladung * 100) if km_mit_ladung > 0 else None

        # Kategorisieren
        if km_pro_monat < 500:
            kategorie = wenig
        elif km_pro_monat < 1000:
            kategorie = mittel
        else:
            kategorie = viel

        kategorie["anzahl"] += 1
        if pv_anteil is not None:
            kategorie["pv_anteile"].append(pv_anteil)
        if verbrauch is not None:
            kategorie["verbraeuche"].append(verbrauch)

    klassen = [
        EAutoKlasse(
            klasse="wenig",
            beschreibung="<500 km/Monat",
            anzahl=wenig["anzahl"],
            durchschnitt_pv_anteil=round(sum(wenig["pv_anteile"]) / len(wenig["pv_anteile"]), 1) if wenig["pv_anteile"] else None,
            durchschnitt_verbrauch_100km=round(sum(wenig["verbraeuche"]) / len(wenig["verbraeuche"]), 1) if wenig["verbraeuche"] else None,
        ),
        EAutoKlasse(
            klasse="mittel",
            beschreibung="500-1000 km/Monat",
            anzahl=mittel["anzahl"],
            durchschnitt_pv_anteil=round(sum(mittel["pv_anteile"]) / len(mittel["pv_anteile"]), 1) if mittel["pv_anteile"] else None,
            durchschnitt_verbrauch_100km=round(sum(mittel["verbraeuche"]) / len(mittel["verbraeuche"]), 1) if mittel["verbraeuche"] else None,
        ),
        EAutoKlasse(
            klasse="viel",
            beschreibung=">1000 km/Monat",
            anzahl=viel["anzahl"],
            durchschnitt_pv_anteil=round(sum(viel["pv_anteile"]) / len(viel["pv_anteile"]), 1) if viel["pv_anteile"] else None,
            durchschnitt_verbrauch_100km=round(sum(viel["verbraeuche"]) / len(viel["verbraeuche"]), 1) if viel["verbraeuche"] else None,
        ),
    ]

    return EAutoByUsage(klassen=klassen)
