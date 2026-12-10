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

export interface LageAntwort {
  kopf: Kopf
  filter: FilterAntwort
  monatszahl: Monatszahl
  summen: Summen | null
  jahresgang: Jahresgang | null
  jahresertrag_nach_region: JahresertragNachRegion
  anlagen_mit_daten: MonatsWert[]
  ausstattung: Ausstattung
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
  verbreitung_nach_region: JahresertragNachRegion
  nach_groesse: { klassen: Saeule[]; ohne_angabe: Wert; markiert: string | null }
  allein_oder_zusaetzlich: { nur_balkonkraftwerk: Wert; zusaetzlich: Wert; ohne_angabe: Wert }
}
