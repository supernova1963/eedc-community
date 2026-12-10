// Ein Abruf je Seite mit den Filtern der Adresse; Zustände: lädt · Fehler · Antwort. Nur `z`, `r`, `g` gehen in den
// Abruf — kein anderer Parameter der Adresse (auch nicht `anlage`).
import { useEffect, useState } from 'react'

import { routenAdresse } from './pfad'
import type { Filter } from './useFilter'

export type Zustand<T> =
  | { art: 'laedt'; daten: T | null }
  | { art: 'antwort'; daten: T }
  /** 422: ein Filterwert ist dem Server unbekannt (etwa aus einem alten Verweis); `satz` kommt vom Server. */
  | { art: 'unbekannter_filter'; satz: string }
  | { art: 'fehler'; satz: string }

export function abrufAdresse(route: string, filter: Filter): string {
  const suche = new URLSearchParams()
  if (filter.z) suche.set('z', filter.z)
  if (filter.r) suche.set('r', filter.r)
  if (filter.g) suche.set('g', filter.g)
  const s = suche.toString()
  return s ? `${routenAdresse(route)}?${s}` : routenAdresse(route)
}

async function satzAus(antwort: Response): Promise<string | null> {
  try {
    const inhalt = await antwort.json()
    return typeof inhalt?.detail === 'string' ? inhalt.detail : null
  } catch {
    return null
  }
}

export async function abrufen<T>(route: string, filter: Filter, signal?: AbortSignal): Promise<Zustand<T>> {
  let antwort: Response
  try {
    antwort = await fetch(abrufAdresse(route, filter), { signal, headers: { Accept: 'application/json' } })
  } catch (e) {
    if ((e as Error)?.name === 'AbortError') throw e
    return { art: 'fehler', satz: 'Der Server ist nicht erreichbar.' }
  }
  if (antwort.status === 422) {
    return { art: 'unbekannter_filter', satz: (await satzAus(antwort)) ?? 'Ein Filterwert ist unbekannt.' }
  }
  if (!antwort.ok) return { art: 'fehler', satz: `Der Server hat mit Status ${antwort.status} geantwortet.` }
  try {
    return { art: 'antwort', daten: (await antwort.json()) as T }
  } catch {
    return { art: 'fehler', satz: 'Die Antwort des Servers ist nicht lesbar.' }
  }
}

/** Abruf einer Route mit den Filtern; ein neuer Filter bricht den laufenden Abruf ab. */
export function useRoute<T>(route: string, filter: Filter, versuch = 0): Zustand<T> {
  const [zustand, setZustand] = useState<Zustand<T>>({ art: 'laedt', daten: null })
  useEffect(() => {
    const abbruch = new AbortController()
    setZustand((vorher) => ({ art: 'laedt', daten: vorher.art === 'antwort' || vorher.art === 'laedt' ? vorher.daten : null }))
    abrufen<T>(route, filter, abbruch.signal).then(
      (z) => {
        if (!abbruch.signal.aborted) setZustand(z)
      },
      () => undefined,
    )
    return () => abbruch.abort()
  }, [route, filter, versuch])
  return zustand
}
