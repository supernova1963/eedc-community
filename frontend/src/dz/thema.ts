// Hell oder dunkel: dunkel ist die Voreinstellung; die Wahl bleibt im Browser gespeichert. Ohne Speicher (privates
// Fenster, gesperrt) gilt die Voreinstellung, die Seite funktioniert gleich.
import { useCallback, useState } from 'react'

export type Thema = 'dunkel' | 'hell'
const SCHLUESSEL = 'eedc-dz-thema'

export function gespeichertesThema(): Thema {
  try {
    return window.localStorage.getItem(SCHLUESSEL) === 'hell' ? 'hell' : 'dunkel'
  } catch {
    return 'dunkel'
  }
}

export function useThema(): [Thema, () => void] {
  const [thema, setThema] = useState<Thema>(gespeichertesThema)
  const wechseln = useCallback(() => {
    setThema((vorher) => {
      const neu: Thema = vorher === 'hell' ? 'dunkel' : 'hell'
      try {
        window.localStorage.setItem(SCHLUESSEL, neu)
      } catch {
        // ohne Speicher gilt die Wahl bis zum Neuladen
      }
      return neu
    })
  }, [])
  return [thema, wechseln]
}
