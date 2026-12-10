// Filter der Seiten in der Adresse: ?z=…&r=…&g=…&b=…&k=…&w=… (Bau-Konzept §4; `b` ist die Klasse der Modulleistung auf
// «Balkonkraftwerk», `k` die Klasse der Kapazität auf «Speicher», `w` die Bauart auf «Wärmepumpe»). Vorgabewerte (jüngster Monat, alle Regionen, alle Größen, alle Klassen) stehen nicht in der
// Adresse; ein Wechsel lässt fremde Parameter stehen und legt einen Eintrag im Verlauf an, damit «Zurück» die vorige
// Auswahl herstellt. Jede Seite sendet nur ihre eigenen Filter (`EIGENE_FILTER`); die übrigen bleiben in der Adresse
// für die anderen Seiten stehen. Ob ein Wert gültig ist, prüft der Server (422).
import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'

export const FILTER_SCHLUESSEL = ['z', 'r', 'g', 'b', 'k', 'w'] as const
export type FilterSchluessel = (typeof FILTER_SCHLUESSEL)[number]

/** Die Filter, die eine Route kennt und die ihre Seite sendet. */
export const EIGENE_FILTER = {
  lage: ['z', 'r', 'g'],
  photovoltaik: ['z', 'r', 'g'],
  balkonkraftwerk: ['z', 'b'],
  speicher: ['z', 'k'],
  waermepumpe: ['z', 'w'],
  emobilitaet: ['z'],
} as const satisfies Record<string, readonly FilterSchluessel[]>

export interface Filter {
  z: string | null
  r: string | null
  g: string | null
  b: string | null
  k: string | null
  w: string | null
}

/** `undefined`: unverändert · `null` oder leer: Vorgabe (aus der Adresse) · sonst: setzen. */
export type FilterWechsel = Partial<Record<FilterSchluessel, string | null>>

export function useFilter() {
  const [params, setParams] = useSearchParams()
  const z = params.get('z')
  const r = params.get('r')
  const g = params.get('g')
  const b = params.get('b')
  const k = params.get('k')
  const w = params.get('w')
  const filter: Filter = useMemo(
    () => ({ z: z || null, r: r || null, g: g || null, b: b || null, k: k || null, w: w || null }), [z, r, g, b, k, w])

  const setze = useCallback(
    (wechsel: FilterWechsel) => {
      setParams((vorher) => {
        const neu = new URLSearchParams(vorher)
        for (const schluessel of FILTER_SCHLUESSEL) {
          if (!(schluessel in wechsel)) continue
          const wert = wechsel[schluessel]
          if (wert) neu.set(schluessel, wert)
          else neu.delete(schluessel)
        }
        return neu
      })
    },
    [setParams],
  )

  /** Setzt die genannten Filter (Vorgabe: alle) auf ihre Vorgabe zurück. */
  const zuruecksetzen = useCallback(
    (schluessel: readonly FilterSchluessel[] = FILTER_SCHLUESSEL) =>
      setze(Object.fromEntries(schluessel.map((k) => [k, null])) as FilterWechsel),
    [setze],
  )

  /** Die Adresse trägt `?anlage=` (alte Verweise mit Kennung). Der Wert wird nicht gelesen. */
  const anlageInAdresse = params.has('anlage')

  return { filter, setze, zuruecksetzen, anlageInAdresse }
}
