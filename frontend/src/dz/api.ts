// Ein Abruf je Seite mit den Filtern der Adresse; Zustände: lädt · Fehler · Antwort. Nur die eigenen Filter der Seite
// gehen in den Abruf (`EIGENE_FILTER`) — kein anderer Parameter der Adresse (auch nicht `anlage`).
import { useEffect, useState } from 'react'

import { routenAdresse } from './pfad'
import type { MethodeAntwort } from './typen'
import type { Filter, FilterSchluessel } from './useFilter'

export type Zustand<T> =
  | { art: 'laedt'; daten: T | null }
  | { art: 'antwort'; daten: T }
  /** 422: ein Filterwert ist dem Server unbekannt (etwa aus einem alten Verweis); `satz` kommt vom Server. */
  | { art: 'unbekannter_filter'; satz: string }
  | { art: 'fehler'; satz: string }

export function abrufAdresse(route: string, filter: Filter, eigene: readonly FilterSchluessel[]): string {
  const suche = new URLSearchParams()
  for (const k of eigene) {
    const wert = filter[k]
    if (wert) suche.set(k, wert)
  }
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

export async function abrufen<T>(
  route: string, filter: Filter, eigene: readonly FilterSchluessel[], signal?: AbortSignal,
): Promise<Zustand<T>> {
  let antwort: Response
  try {
    antwort = await fetch(abrufAdresse(route, filter, eigene), { signal, headers: { Accept: 'application/json' } })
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

/** Abruf einer Route mit ihren eigenen Filtern; ein neuer Filter bricht den laufenden Abruf ab. Mit `aktiv = false`
 *  ruft der Hook nichts ab (zweiter Abruf auf «Anlage wie meine» nur mit gemerkter Gruppe). */
export function useRoute<T>(
  route: string, filter: Filter, eigene: readonly FilterSchluessel[], versuch = 0, aktiv = true,
): Zustand<T> {
  const [zustand, setZustand] = useState<Zustand<T>>({ art: 'laedt', daten: null })
  const adresse = abrufAdresse(route, filter, eigene)
  useEffect(() => {
    if (!aktiv) {
      setZustand({ art: 'laedt', daten: null })
      return undefined
    }
    const abbruch = new AbortController()
    setZustand((vorher) => ({ art: 'laedt', daten: vorher.art === 'antwort' || vorher.art === 'laedt' ? vorher.daten : null }))
    abrufen<T>(route, filter, eigene, abbruch.signal).then(
      (z) => {
        if (!abbruch.signal.aborted) setZustand(z)
      },
      () => undefined,
    )
    return () => abbruch.abort()
    // Neu abrufen, wenn sich die Adresse des Abrufs ändert — nicht bei einem Filter, den die Seite nicht sendet.
  }, [adresse, versuch, aktiv])
  return zustand
}

const OHNE_FILTER: Filter = { z: null, r: null, g: null, b: null, k: null, w: null, a: null, sp: null, wp: null, ea: null, m: null }

/** Route «Methode» (Schritt A7): ohne Filter — «Daten und Methode» und «Datenschutz». */
export function useMethode(): Zustand<MethodeAntwort> {
  return useRoute<MethodeAntwort>('methode', OHNE_FILTER, [])
}
