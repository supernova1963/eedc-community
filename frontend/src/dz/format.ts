/// <reference types="vite/client" />
// Deutsche Zahlen an einer Stelle: Dezimalkomma, Tausender mit schmalem Leerzeichen, Einheit mit Leerzeichen
// davor («32,4 %»), Monatsnamen. Hier wird nur formatiert und in Einheiten umgerechnet, nichts gerechnet.

/** Schmales geschütztes Leerzeichen als Tausendertrenner («2 099»). */
export const TAUSENDER = ' '
/** Geschütztes Leerzeichen zwischen Zahl und Einheit («32,4 %», «940 kWh/kWp»). */
export const VOR_EINHEIT = ' '

const MONATE = [
  'Januar', 'Februar', 'März', 'April', 'Mai', 'Juni',
  'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember',
]
const MONATE_KURZ = ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez']

const formate = new Map<number, Intl.NumberFormat>()

/** Formatiert ohne Prüfung der Stellen — nur für die zwei Ausnahmen (`achse`, `energie`). */
function formatiert(x: number, stellen: number): string {
  let f = formate.get(stellen)
  if (!f) {
    f = new Intl.NumberFormat('de-DE', { minimumFractionDigits: stellen, maximumFractionDigits: stellen })
    formate.set(stellen, f)
  }
  return f.format(x).replace(/\./g, TAUSENDER)
}

/** Im Testlauf (`vitest`) prüft `zahl`, dass der Wert schon auf seine Stellen genau ist: der Server rundet einmal auf
 * die Stellen, die die Seite zeigt; die Seite formatiert nur (Schritt A7). Im Build ist die Prüfung nicht enthalten. */
const STELLEN_PRUEFEN = import.meta.env.MODE === 'test'

/** Zahl mit `stellen` Nachkommastellen, Dezimalkomma, Tausender mit schmalem Leerzeichen. Die Seite rundet nicht:
 * trägt `x` mehr Stellen, ist das im Testlauf ein Fehler. Die zwei Ausnahmen stehen nur hier: Achsenbeschriftungen
 * (`achse`) und Energie mit Umrechnung in MWh oder GWh (`energie`). */
export function zahl(x: number, stellen = 0): string {
  if (STELLEN_PRUEFEN && Number.isFinite(x) && Number(x.toFixed(stellen)) !== x) {
    throw new Error(`zahl(${x}, ${stellen}): der Wert trägt mehr Stellen, als die Seite zeigt — die Seite würde runden`)
  }
  return formatiert(x, stellen)
}

function ungeprueft(x: number, einheit: string, stellen: number): string {
  return einheit ? `${formatiert(x, stellen)}${VOR_EINHEIT}${einheit}` : formatiert(x, stellen)
}

/** Ausnahme 1: Beschriftung einer Achse (Teilstriche, kein Wert aus der Antwort), mit Einheit auf Wunsch. */
export function achse(x: number, einheit = '', stellen = 0): string {
  return ungeprueft(x, einheit, stellen)
}

/** Zahl mit Einheit, getrennt durch ein geschütztes Leerzeichen. */
export function mitEinheit(x: number, einheit: string, stellen = 0): string {
  return einheit ? `${zahl(x, stellen)}${VOR_EINHEIT}${einheit}` : zahl(x, stellen)
}

/** Anteil in Prozent mit Leerzeichen vor «%». */
export function prozent(x: number, stellen = 1): string {
  return mitEinheit(x, '%', stellen)
}

/** Ausnahme 2: Energie aus kWh, in kWh, MWh oder GWh (nur Einheitenumrechnung; die Summe behält ihre Stelle am Server). */
export function energie(kwh: number): string {
  if (Math.abs(kwh) >= 1_000_000) return ungeprueft(kwh / 1_000_000, 'GWh', 2)
  if (Math.abs(kwh) >= 10_000) return ungeprueft(kwh / 1_000, 'MWh', 1)
  return ungeprueft(kwh, 'kWh', 0)
}

function teile(monat: string): [number, number] {
  const [j, m] = monat.split('-').map(Number)
  return [j, m]
}

/** «2026-11» → «November 2026». */
export function monatsname(monat: string): string {
  const [j, m] = teile(monat)
  return `${MONATE[m - 1]} ${j}`
}

/** «2026-11» → «November». */
export function monatAllein(monat: string): string {
  return MONATE[teile(monat)[1] - 1]
}

/** «2026-11» → «Nov 2026». */
export function monatKurz(monat: string): string {
  const [j, m] = teile(monat)
  return `${MONATE_KURZ[m - 1]} ${j}`
}

/** Monat 1–12 → «Jan». */
export function monatsKuerzel(m: number): string {
  return MONATE_KURZ[m - 1]
}

/** Zeitstempel der Antwort → «10.12.2026». */
export function datum(iso: string): string {
  const [j, m, t] = iso.slice(0, 10).split('-')
  return `${t}.${m}.${j}`
}

/** Das Wort zu einer Anlagenzahl: «Anlage» bei eins, sonst «Anlagen» (neben einer großen Zahl, `<small>`). */
export function anlagenWort(n: number): string {
  return n === 1 ? 'Anlage' : 'Anlagen'
}

/** Anzahl mit Wort («1 Anlage», «60 Anlagen»). */
export function anlagen(n: number): string {
  return `${zahl(n)}${VOR_EINHEIT}${anlagenWort(n)}`
}

/** Zahl mit typografischem Minus («−1,2»); mit `plus` auch «+0,9» (Abweichung). «0,0» ohne Vorzeichen. */
export function mitVorzeichen(x: number, stellen = 1, plus = true): string {
  const t = zahl(Math.abs(x), stellen)
  if (t === zahl(0, stellen)) return t
  return x > 0 ? `${plus ? '+' : ''}${t}` : `−${t}`
}
