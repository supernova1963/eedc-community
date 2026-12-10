// Antwort der Route «Lage» (backend/api/dz.py::get_lage) — der Vertrag der Seite. Die Form eines Werts steht in
// backend/dz/antwort.py; welcher Zustand was bedeutet, zeigt allein wert.tsx.

/** Ein gezeigter Wert: Median oder Summe über `n` Anlagen; Quartile erst ab `kopf.quartile_ab` Anlagen. */
export interface Gezeigt {
  status: 'ok' | 'zusammengelegt' | 'uebrige'
  wert: number
  n: number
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
  /** Summen gibt es ohne Filter und bei gewählter Region, nie mit gewählter Größe (§2 Regel 4). */
  mit_summen: boolean
  /** Anlagen der gewählten Gruppe (Meldestand). */
  anlagen: Wert
  zeitraum: { wert: string; art: 'monat' | '12m' | 'jahr' | 'gesamt'; von: string | null; bis: string | null; monate: number }
  optionen: { regionen: string[]; groessen: Groessenklasse[]; monate: string[]; jahre: string[] }
}

/** Median, Quartile ab `kopf.quartile_ab` und Anlagenzahl — kein Mittelwert (§2 Regel 4). */
export interface Groesse {
  zeitraum: Wert
  vorjahr: Wert
}

export interface Monatszahl {
  ertrag_je_kwp: Groesse | null
  autarkie_prozent: Groesse | null
  eigenverbrauch_prozent: Groesse | null
}

/** Nur ohne Filter und bei gewählter Region. `speicher_kwh` steht neben dem Median erst ab acht Anlagen (§2 Regel 17). */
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
