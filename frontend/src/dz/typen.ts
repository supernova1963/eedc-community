// Antworten der Routen der neuen Seite (backend/api/dz*.py) — der Vertrag der Seiten. Die Form eines Werts steht in
// backend/dz/antwort.py; welcher Zustand was bedeutet, zeigt allein wert.tsx.

/** Ein gezeigter Wert: Median oder Summe über `n` Anlagen; Quartile erst ab `kopf.quartile_ab` Anlagen. */
export interface Gezeigt {
  status: 'ok' | 'zusammengelegt' | 'uebrige'
  wert: number
  n: number
  /** Lage: der Durchschnitt derselben Werteliste (arithmetisches Mittel der Werte je Anlage). */
  mittelwert?: number
  q1?: number
  q3?: number
  /** Summen aus Monatswerten: gezählte Monate und der erste davon (JJJJ-MM). */
  monate_gezaehlt?: number
  erster_monat?: string
  /** Ausstattung: Zahl der Anlagen der Gruppe (nur in einem gezeigten Wert, damit nie unter der Mindestgruppe). */
  von?: number
}

/** Unter der Mindestgruppe: kein Wert, keine Anlagenzahl. */
export interface Verborgen {
  status: 'unter_mindestgruppe'
}

export type Wert = Gezeigt | Verborgen

export interface Kopf {
  stand: string
  mindestgruppe: number
  quartile_ab: number
  /** Anlagen des Bestands — über die Antwortform (§2 Regel 19). */
  anlagen: Wert
  monatswerte: number
  regionen: number
  juengster_monat: string | null
  /** Nie unter der Mindestgruppe: der jüngste Monat der Seite ist der jüngste mit Mindestgruppe. */
  juengster_monat_anlagen: number | null
  vormonat_anlagen: Wert | null
  vorlaeufig: boolean
}

export interface Groessenklasse {
  g: string
  name: string
  status: string
}

export interface FilterAntwort {
  z: string
  r: string | null
  g: string | null
  /** Summen gibt es ohne Filter, je Region und je Größe — nicht bei Region und Größe zugleich. */
  mit_summen: boolean
  /** Anlagen der gewählten Gruppe (Meldestand). */
  anlagen: Wert
  zeitraum: Zeitraum
  optionen: { regionen: string[]; groessen: Groessenklasse[]; monate: string[]; jahre: string[] }
}

export interface Zeitraum {
  wert: string
  art: 'monat' | '12m' | 'jahr' | 'gesamt'
  von: string | null
  bis: string | null
  monate: number
  /** «12 Monate» und das laufende Jahr enden vor dem vorläufigen jüngsten Monat; er steht hier (sonst `null`). */
  ohne_vorlaeufigen_monat: string | null
}

/** Median, Durchschnitt, Quartile ab `kopf.quartile_ab` und Anlagenzahl. */
export interface Groesse {
  zeitraum: Wert
  vorjahr: Wert
}

export interface Monatszahl {
  ertrag_je_kwp: Groesse | null
  autarkie_prozent: Groesse | null
  eigenverbrauch_prozent: Groesse | null
}

/** Ohne Filter, je Region und je Größe; jede Summe als Zeile ihrer Reihe mit «übrige». */
export interface Summen {
  anlagen: Wert
  kwp: Wert
  speicher_kwh: Wert
  speicher_kwh_median: Wert
  erzeugt_kwh: Wert
  selbst_verbraucht_kwh: Wert
  wp_waerme_kwh: Wert
  wp_strom_kwh: Wert
  eauto_km: Wert
}

export type MonatsWert = Wert & { monat: string }

export interface Jahresgang {
  jahr: number
  monate: MonatsWert[]
  vorjahr: number
  vorjahr_monate: MonatsWert[]
}

export interface JahresertragNachRegion {
  regionen: (Wert & { region: string })[]
  uebrige: (Wert & { region: string; regionen: number }) | null
}

export interface Ausstattung {
  speicher: Wert
  waermepumpe: Wert
  eauto: Wert
  wallbox: Wert
  balkonkraftwerk: Wert
}

/** Die drei Kurzkarten auf «Lage» (Schritt A4): dieselben Werte wie die Seiten, für die Auswahl der Seite «Lage».
 *  Lagen im Zeitraum sind bei «Gesamt» `null`. */
export interface Kurzkarten {
  speicher: { anteil: Wert; kapazitaet_kwh: Wert; wirkungsgrad: Wert | null }
  waermepumpe: { anteil: Wert; arbeitszahl: Wert | null; strom_kwh: Wert | null }
  emobilitaet: {
    anteil_eauto: Wert
    anteil_wallbox: Wert
    ladung_wallbox_kwh: Wert | null
    pv_anteil_wallbox: Wert | null
    verbrauch_je_100km: Wert | null
  }
}

export interface LageAntwort {
  kopf: Kopf
  filter: FilterAntwort
  monatszahl: Monatszahl
  summen: Summen | null
  jahresgang: Jahresgang | null
  jahresertrag_nach_region: JahresertragNachRegion
  anlagen_mit_daten: MonatsWert[]
  ausstattung: Ausstattung
  kurzkarten: Kurzkarten
}

// ── Seite «Photovoltaik» (backend/api/dz_photovoltaik.py) ──────────────────────────────────────────────

/** Säule einer Klassenreihe: Anlagenzahl der Klasse (zusammengelegt an der gezeigten Menge). */
export type Saeule = Wert & { klasse: string; name: string }

/** Lage des Jahresertrags und die Zahl der hochgerechneten Anlagen darunter (weniger als zwölf Monate). */
export interface JahresertragLage {
  lage: Wert
  davon_hochgerechnet: Wert
}

export interface PhotovoltaikAntwort {
  kopf: Kopf
  filter: FilterAntwort
  kennzahlen: {
    jahresertrag: JahresertragLage
    kwp: Wert
    neigung_grad: Wert
    haeufigste_ausrichtung: Wert & { ausrichtung?: string }
    bester_monat: MonatsWert | null
    schwaechster_monat: MonatsWert | null
  }
  verteilung_jahresertrag: { klassen: Saeule[] }
  nach_ausrichtung: (Wert & { ausrichtung: string })[]
  ertrag_gegen_soll: {
    monate: MonatsWert[]
    jahre: (Wert & { jahr: number; bis: string })[]
    jahr: number | null
    bester_monat: MonatsWert | null
    schwaechster_monat: MonatsWert | null
  }
  anlagengroesse: { klassen: Saeule[]; markiert: string[] }
  nach_inbetriebnahme: (JahresertragLage & { klasse: string; name: string })[]
}

// ── Seite «Balkonkraftwerk» (backend/api/dz_balkonkraftwerk.py) ────────────────────────────────────────

export interface Modulklasse {
  b: string
  name: string
  status: string
}

export interface BalkonkraftwerkAntwort {
  kopf: Kopf
  filter: {
    z: string
    b: string | null
    anlagen: Wert
    zeitraum: Zeitraum
    optionen: { klassen: Modulklasse[]; monate: string[]; jahre: string[] }
  }
  kennzahlen: {
    anteil: Wert
    erzeugt_kwh: Wert
    /** Form der Monatszahl auf «Lage»; bei «Gesamt» `null`. */
    erzeugung_je_geraet: Groesse | null
    ertrag_je_kwp: Groesse | null
  }
  erzeugung_je_monat: Jahresgang | null
  balkon_gegen_dach: { jahr: number; monate: { monat: string; balkon: Wert; dach: Wert }[] } | null
  /** Zeilen der Regionen-Reihe; `regionen_ohne_wert` zählt die Regionen ohne Wert (keine Anlagenzahl). */
  verbreitung_nach_region: JahresertragNachRegion & { regionen_ohne_wert: number }
  nach_groesse: { klassen: Saeule[]; ohne_angabe: Wert; markiert: string | null }
  allein_oder_zusaetzlich: { nur_balkonkraftwerk: Wert; zusaetzlich: Wert; ohne_angabe: Wert }
}

// ── Seiten «Speicher», «Wärmepumpe», «E-Mobilität» (backend/api/dz_speicher.py, dz_waermepumpe.py, dz_emobilitaet.py) ──

/** Filter einer Seite mit eigenem Filter: Zeitraum, Anlagenzahl der Gruppe, wählbare Werte. */
interface SeitenFilter<O> {
  z: string
  anlagen: Wert
  zeitraum: Zeitraum
  optionen: O & { monate: string[]; jahre: string[] }
}

export interface Kapazitaetsklasse {
  k: string
  name: string
  status: string
}

/** Lage einer Menge je Anlage im Zeitraum (`null` bei «Gesamt») und ihre Summe (Summe der gezeigten Monatszellen). */
export interface LageUndSumme {
  lage: Groesse | null
  summe: Wert
}

export interface SpeicherAntwort {
  kopf: Kopf
  filter: SeitenFilter<{ klassen: Kapazitaetsklasse[] }> & { k: string | null }
  kennzahlen: {
    anteil: Wert
    kapazitaet_kwh: { lage: Wert; summe: Wert }
    speicher_je_kwp: Wert
    /** `ausserhalb`: Anlagen, deren Wert außerhalb des Bandes liegt (zählen nicht). */
    wirkungsgrad: (Groesse & { ausserhalb: Wert }) | null
    zyklen: Groesse | null
    geladen_kwh: Wert
    entladen_kwh: Wert
  }
  nach_kapazitaet: {
    klassen: { klasse: string; name: string; anlagen: Wert; wirkungsgrad: Wert | null; zyklen: Wert | null }[]
    markiert: string | null
  }
  kapazitaet_verteilung: { klassen: Saeule[]; markiert: string | null }
  autarkie_nach_speicher: { jahr: number; linien: { klasse: string; name: string; monate: MonatsWert[] }[] } | null
  je_monat: { wirkungsgrad: Jahresgang | null; zyklen: Jahresgang | null }
}

export interface Bauart {
  w: string
  name: string
}

export interface WaermepumpeAntwort {
  kopf: Kopf
  filter: SeitenFilter<{ bauarten: Bauart[] }> & { w: string | null }
  kennzahlen: {
    anteil: Wert
    arbeitszahl: Groesse | null
    strom_kwh: LageUndSumme
    waerme_kwh: LageUndSumme
  }
  nach_bauart: { bauarten: (Bauart & { anlagen: Wert; arbeitszahl: Wert | null })[]; markiert: string | null }
  nach_region: JahresertragNachRegion | null
  arbeitszahl_je_monat: Jahresgang | null
  strom_je_monat: Jahresgang | null
}

export interface EmobilitaetAntwort {
  kopf: Kopf
  filter: { z: string; zeitraum: Zeitraum; optionen: { monate: string[]; jahre: string[] } }
  kennzahlen: {
    anteil_eauto: Wert
    anteil_wallbox: Wert
    km: Wert
    ladung_wallbox_kwh: Wert
    ladung_eauto_kwh: Wert
    km_je_anlage: Groesse | null
    ladung_eauto_kwh_je_anlage: Groesse | null
    pv_anteil_eauto: Groesse | null
    ladung_wallbox_kwh_je_anlage: Groesse | null
    pv_anteil_wallbox: Groesse | null
    verbrauch_je_100km: Groesse | null
    ladevorgaenge: Groesse | null
    energie_je_ladevorgang_kwh: Groesse | null
  }
  nach_fahrleistung: {
    klassen: { klasse: string; name: string; anlagen: Wert; pv_anteil_eauto: Wert | null; verbrauch_je_100km: Wert | null }[]
  }
  pv_anteil_wallbox_je_monat: Jahresgang | null
  verbrauch_je_monat: Jahresgang | null
  ladevorgaenge_je_monat: { ladevorgaenge: Jahresgang | null; energie_je_ladevorgang: Jahresgang | null }
}

// ── Seite «Anlage wie meine» (backend/api/dz_rechner.py, backend/dz/rechner.py; Schritt A5) ─────────────────

export type RechnerMerkmal = 'g' | 'r' | 'a' | 'sp' | 'wp' | 'ea'

/** Ein wählbarer Wert eines Merkmals: Schlüssel der Adresse, Name auf dem Knopf, Teil des Satzes der Gruppe. Regionen
 *  tragen keinen Namen (die Seite nennt sie wie «Lage» über `regionen.ts`). */
export interface RechnerWert {
  schluessel: string
  name: string | null
  satz: string | null
  status: string
}

export interface RechnerAntwort {
  kopf: Kopf
  filter: {
    z: string
    g: string | null
    r: string | null
    a: string | null
    sp: string | null
    wp: string | null
    ea: string | null
    zeitraum: Zeitraum
    optionen: {
      merkmale: { merkmal: RechnerMerkmal; name: string; werte: RechnerWert[] }[]
      /** Die Größenklasse ohne `g`: die mit den meisten Anlagen. */
      groesse_vorgabe: string
      monate: string[]
      jahre: string[]
    }
  }
  /** Die wirksame Auswahl in fester Reihenfolge; die Seite bildet daraus den Satz der Gruppe und leitet nichts ab. */
  gruppe: {
    merkmale: {
      merkmal: RechnerMerkmal
      name: string
      weggelassen: boolean
      /** Nur an der Größe: ohne `g` in der Adresse gilt die Vorgabe. */
      vorgabe?: boolean
      gewaehlt: { schluessel: string; name: string | null; satz: string | null } | null
    }[]
    /** In der Reihenfolge des Weglassens. */
    weggelassen: { merkmal: RechnerMerkmal; name: string }[]
    groessenklasse: { g: string; name: string; status: string; verbreitert: boolean }
    anlagen: Wert
    /** Davon mit Ertrag im Zeitraum (über mehrere Monate in jedem Monat); bei «Gesamt» `null`. */
    mit_daten: Wert | null
  }
  /** «Was diese Anlagen leisten»: dieselben Werte wie «Photovoltaik», «Lage» und die Kurzkarten; ein Block, den die
   *  wirksame Auswahl ausschließt (Speicher «ohne», Wärmepumpe «nein»), ist `null`. */
  leistung: {
    jahresertrag: JahresertragLage
    ertrag_je_kwp: Wert | null
    autarkie_prozent: Wert | null
    eigenverbrauch_prozent: Wert | null
    speicher: Kurzkarten['speicher'] | null
    waermepumpe: Kurzkarten['waermepumpe'] | null
    emobilitaet: Kurzkarten['emobilitaet'] | null
  }
  jahresgang: { jahr: number; ertrag_je_kwp: MonatsWert[]; autarkie_prozent: MonatsWert[] } | null
}
