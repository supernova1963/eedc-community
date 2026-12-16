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

/** Median, Durchschnitt, Quartile ab `kopf.quartile_ab` und Anlagenzahl; `vorjahr` ist bei «Gesamt» `null` (es gibt
 *  keines). Über mehrere Monate zählt jede Anlage mit ihren Monaten (Bau-Konzept §2 Regel 20). */
export interface Groesse {
  zeitraum: Wert
  vorjahr: Wert | null
}

export interface Monatszahl {
  ertrag_je_kwp: Groesse | null
  autarkie_prozent: Groesse | null
  eigenverbrauch_prozent: Groesse | null
}

/** Ohne Filter, je Region, je Größe und bei beiden zugleich; jede Summe als Zeile ihrer Reihe mit «übrige». */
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
  /** Summen gibt es immer, seit Schritt A5b auch bei Region und Größe zugleich. */
  summen: Summen
  jahresgang: Jahresgang | null
  jahresertrag_nach_region: JahresertragNachRegion
  anlagen_mit_daten: MonatsWert[]
  ausstattung: Ausstattung
  kurzkarten: Kurzkarten
  /** Schritt A6: Quelle der öffentlichen Reihe und der Sonnenschein je Land über die Monate des Zeitraums. */
  quelle: Quelle
  sonnenschein: SonnenscheinLage
}

// ── Seite «Photovoltaik» (backend/api/dz_photovoltaik.py) ──────────────────────────────────────────────

/** Säule der festen Klassenreihe (Schritt A6): Anlagenzahl der Rohklasse; eine Klasse ohne Anlage ist ein leerer Platz
 *  (`unter_mindestgruppe`). */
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
  /** Schritt A6: Quelle der öffentlichen Reihe und der Sonnenschein des «Sonnenjahrs». */
  quelle: Quelle
  sonnenschein: ReihenAngabe & { jahr: number; sonnenjahr: SonneUeber | null }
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
  /** Feste Reihe (Schritt A6); `markiert`: die Rohklassen der gewählten Klasse `b`. */
  nach_groesse: { klassen: Saeule[]; ohne_angabe: Wert; markiert: string[] }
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
    /** Regel 22: `anteil` — Anlagen der Gruppe mit mindestens einem Monat Netzladung (Form der Ausstattung);
     *  `anteil_an_ladung` — je Anlage Netzladung geteilt durch Ladung über die Monate mit Netzladung. Ohne Monate `null`. */
    netzladung: { anteil: Wert; anteil_an_ladung: Groesse | null } | null
  }
  /** Zeilen-Liste der festen Reihe: nur Klassen mit Anlage; `markiert`: die Rohklassen der gewählten Klasse `k`. */
  nach_kapazitaet: {
    klassen: { klasse: string; name: string; anlagen: Wert; wirkungsgrad: Wert | null; zyklen: Wert | null }[]
    markiert: string[]
  }
  kapazitaet_verteilung: { klassen: Saeule[]; markiert: string[] }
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

/** Ein Block der Kurzkarten, dessen Anteil-Zeile fehlen kann. */
type OhneAnteil<T, K extends keyof T> = Omit<T, K> & Partial<Pick<T, K>>

/** Ein wählbarer Wert eines Merkmals: Schlüssel der Adresse, Name auf dem Knopf, Teil des Satzes der Gruppe. Regionen
 *  tragen keinen Namen (die Seite nennt sie wie «Lage» über `regionen.ts`). */
export interface RechnerWert {
  schluessel: string
  name: string | null
  satz: string | null
  status: string
  /** Schritt A6: mit den übrigen gewählten Merkmalen gibt es eine Anlage mit Daten im Zeitraum (bei «Gesamt»: eine
   *  Anlage); der gewählte Wert ist immer wählbar. Sonst ist der Knopf grau. */
  waehlbar: boolean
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
    /** Davon mit Ertrag im Zeitraum (in mindestens einem Monat, Regel 20); ohne Monate `null`. */
    mit_daten: Wert | null
  }
  /** «Was diese Anlagen leisten»: dieselben Werte wie «Photovoltaik», «Lage» und die Kurzkarten; ein Block, den die
   *  wirksame Auswahl ausschließt (Speicher «ohne», Wärmepumpe «nein»), ist `null`. Ist ein Merkmal gewählt und wirksam,
   *  fehlt seine Anteil-Zeile (Schritt A6): Speicher gewählt → ohne `speicher.anteil`, Wärmepumpe «ja» → ohne
   *  `waermepumpe.anteil`, E-Auto gewählt → ohne `emobilitaet.anteil_eauto`. */
  leistung: {
    jahresertrag: JahresertragLage
    ertrag_je_kwp: Wert | null
    autarkie_prozent: Wert | null
    eigenverbrauch_prozent: Wert | null
    speicher: OhneAnteil<Kurzkarten['speicher'], 'anteil'> | null
    waermepumpe: OhneAnteil<Kurzkarten['waermepumpe'], 'anteil'> | null
    emobilitaet: OhneAnteil<Kurzkarten['emobilitaet'], 'anteil_eauto'> | null
  }
  jahresgang: { jahr: number; ertrag_je_kwp: MonatsWert[]; autarkie_prozent: MonatsWert[] } | null
}

// ── Öffentliche Reihe des Deutschen Wetterdienstes und Seite «Prognose und Wetter» (backend/dz/wetterdienst.py,
//    backend/api/dz_wetter.py; Schritt A6) ──────────────────────────────────────────────────────────────────────
// Werte der Reihe stehen unter eigenen Schlüsseln und tragen nie `n` oder `status` der Antwortform; sie werden nie mit
// Werten aus Anlagen verrechnet. `null`: die Reihe führt keinen Wert (oder die Quelle fehlt).

export interface Quelle {
  name: string
  lizenz: string
  adresse: string
  /** Stand der Quelle (JJJJ-MM-TT); `null`, solange nichts gespeichert ist. */
  stand: string | null
  abgerufen: string | null
  status: 'ok' | 'fehlt'
}

/** Sonnenschein eines Monats: Stunden, Mittel 1991–2020 in Stunden, Prozent des Mittels. */
export interface Sonne {
  stunden: number
  mittel: number
  prozent: number
}

/** Sonnenschein über mehrere Monate: nur Monate mit Wert der Reihe zählen; welche, steht dabei. */
export interface SonneUeber extends Sonne {
  monate_gezaehlt: number
  von: string
  bis: string
}

/** Temperatur eines Monats: Grad, Mittel 1991–2020, Abweichung vom Mittel. */
export interface Temperatur {
  grad: number
  mittel: number
  abweichung: number
}

/** Welche Reihe eine Region hat: Name der Spalte der Quelle (`null` ohne Reihe), gemeinsame Reihe, keine Reihe. */
export interface ReihenAngabe {
  reihe: string | null
  gemeinsam: boolean
  ohne_reihe: boolean
}

/** «Lage»: jede Region mit Reihe (auch ohne Anlage); ein Kürzel, das fehlt, hat keine Reihe. */
export interface SonnenscheinLage {
  regionen: { region: string; reihe: string; gemeinsam: boolean; sonnenschein: SonneUeber | null }[]
  deutschland: SonneUeber | null
}

export interface WetterMonat {
  monat: string
  ertrag_gegen_soll: Wert
  sonnenschein: Sonne | null
  temperatur: Temperatur | null
}

export interface LandZeile {
  /** `null`: Deutschland. */
  region: string | null
  reihe: string
  gemeinsam: boolean
  gewaehlt: boolean
  sonnenschein: Sonne | null
  temperatur: Temperatur | null
  ertrag_gegen_soll: Wert
}

export interface WetterJahr {
  jahr: number
  von: string
  bis: string
  /** Anlagen der Gruppe mit kWp über null und mindestens einem Monat mit Ertrag und Soll, Januar bis zum Ende
   *  (Gernot 16.12.2026: jede Anlage zählt in den Monaten, die sie gesendet hat). */
  anlagen: Wert
  /** Je Monat: laufende Summe der Monats-Mediane (Ertrag bzw. Soll je kWp der Anlagen, die den Monat tragen), einmal
   *  gerundet; `n` = Anlagen dieses Monats; ohne Durchschnitt und Quartile. Ab einem Monat unter der Mindestgruppe
   *  `unter_mindestgruppe`, auch alle späteren. */
  aufgelaufen: { monat: string; ertrag_je_kwp: Wert; soll_je_kwp: Wert }[]
  ertrag_gegen_soll: Wert
  soll_jahr_je_kwp: Wert
  /** Nur im laufenden Jahr: letzter Punkt Ertrag plus (Median Jahres-Soll − letzter Punkt Soll), je kWp, abgeleitet;
   *  `n` = Anlagen mit Jahres-Soll; `unter_mindestgruppe` ohne letzten Punkt, ohne Jahres-Soll oder bei negativem Rest. */
  hochrechnung: { abgeleitet: true; lage: Wert } | null
  sonnenschein: SonneUeber | null
}

export interface WetterAntwort {
  kopf: Kopf
  filter: {
    z: string
    r: string | null
    anlagen: Wert
    zeitraum: Zeitraum
    /** Nur Regionen des Bestands mit Reihe. */
    optionen: { regionen: string[]; monate: string[]; jahre: string[] }
  }
  quelle: Quelle
  sonne_und_ertrag: ReihenAngabe & { jahr: number; monate: WetterMonat[] }
  laender: { monat: string | null; zeilen: LandZeile[] }
  /** `null`, wenn das Jahr der Seite noch keinen abgeschlossenen Monat hat. */
  jahr: WetterJahr | null
  monate: (WetterMonat & { ertrag_je_kwp: Wert })[]
}

// ── Route «Methode» (Schritt A7, backend/api/dz_methode.py) ──────────────────────────────────────────────────────

/** Eine Rohklasse der Größe: Schlüssel, Name und Grenzen in kWp (`ueber` ausschließlich, `bis` einschließlich). */
export interface Groessenklasse {
  klasse: string
  name: string
  ueber: number | null
  bis: number | null
}

/** Antwort für «Daten und Methode», «Datenschutz» und «Impressum»: Kopf, Quelle ohne Werte, Klassen, offene Dateien. */
export interface MethodeAntwort {
  kopf: Kopf
  quelle: Quelle
  groessenklassen: { einheit: string; grenzen: number[]; klassen: Groessenklasse[] }
  offene_daten: { name: string; formate: string[] }[]
}
