// Filter der Seite in der Adresse: ?z=…&r=…&g=… (Bau-Konzept §4). Vorgabewerte (jüngster Monat, alle Regionen,
// alle Größen) stehen nicht in der Adresse; ein Wechsel lässt fremde Parameter stehen und legt einen Eintrag im
// Verlauf an, damit «Zurück» die vorige Auswahl herstellt. Ob ein Wert gültig ist, prüft der Server (422).
import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'

export const FILTER_SCHLUESSEL = ['z', 'r', 'g'] as const
export type FilterSchluessel = (typeof FILTER_SCHLUESSEL)[number]

export interface Filter {
  z: string | null
  r: string | null
  g: string | null
}

/** `undefined`: unverändert · `null` oder leer: Vorgabe (aus der Adresse) · sonst: setzen. */
export type FilterWechsel = Partial<Record<FilterSchluessel, string | null>>

export function useFilter() {
  const [params, setParams] = useSearchParams()
  const z = params.get('z')
  const r = params.get('r')
  const g = params.get('g')
  const filter: Filter = useMemo(() => ({ z: z || null, r: r || null, g: g || null }), [z, r, g])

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

  const zuruecksetzen = useCallback(() => setze({ z: null, r: null, g: null }), [setze])

  /** Die Adresse trägt `?anlage=` (alte Verweise mit Kennung). Der Wert wird nicht gelesen. */
  const anlageInAdresse = params.has('anlage')

  return { filter, setze, zuruecksetzen, anlageInAdresse }
}
