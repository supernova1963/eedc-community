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
