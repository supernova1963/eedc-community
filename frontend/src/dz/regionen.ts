// Namen der Regionen zu den Kürzeln, die der Server sendet (Beschriftung, keine Regel). Welche Regionen wählbar sind,
// sagt allein die Antwort (`filter.optionen.regionen`).
const NAMEN: Record<string, string> = {
  AT: 'Österreich',
  BB: 'Brandenburg',
  BE: 'Berlin',
  BW: 'Baden-Württemberg',
  BY: 'Bayern',
  CH: 'Schweiz',
  HB: 'Bremen',
  HE: 'Hessen',
  HH: 'Hamburg',
  MV: 'Mecklenburg-Vorpommern',
  NI: 'Niedersachsen',
  NW: 'Nordrhein-Westfalen',
  RP: 'Rheinland-Pfalz',
  SH: 'Schleswig-Holstein',
  SL: 'Saarland',
  SN: 'Sachsen',
  ST: 'Sachsen-Anhalt',
  TH: 'Thüringen',
  XX: 'ohne Zuordnung',
  uebrige: 'übrige',
}

export function regionsname(kuerzel: string): string {
  return NAMEN[kuerzel] ?? kuerzel
}

/** Name einer Reihe des Deutschen Wetterdienstes zur Spalte der Quelle (Beschriftung): Umlaute statt der Schreibweise der
 *  Datei, gemeinsame Reihen mit «mit» («Brandenburg mit Berlin»). */
const REIHEN: Record<string, string> = {
  'Baden-Wuerttemberg': 'Baden-Württemberg',
  Thueringen: 'Thüringen',
  'Brandenburg/Berlin': 'Brandenburg mit Berlin',
  'Niedersachsen/Hamburg/Bremen': 'Niedersachsen mit Hamburg und Bremen',
}

export function reihenname(spalte: string): string {
  return REIHEN[spalte] ?? spalte
}
