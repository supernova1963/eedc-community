// Die eine Tabelle der Seiten (Schritt A7, `seiten.json`): Adresse, Name in der Navigation, Titel, Beschreibung, «steht
// in der Navigation», «steht in der sitemap». Daraus entstehen die Navigation (`teile/Kopf.tsx`) und der Titel im
// Browser; der Build legt dieselbe Datei neben `index.html` (vite.dz.config.ts), der Server setzt daraus Titel und
// Beschreibung in die ausgelieferte Seite und baut die sitemap (backend/dz/seitenkopf.py).
import tabelle from './seiten.json'

export interface SeitenEintrag {
  pfad: string
  name: string
  titel: string
  beschreibung: string
  navigation: boolean
  sitemap: boolean
}

export const SEITEN_TABELLE: { grundadresse: string; seitenname: string; unbekannt: string; seiten: SeitenEintrag[] } = tabelle

/** Die Einträge der Navigation, in der Reihenfolge der Tabelle. */
export const NAVIGATION = SEITEN_TABELLE.seiten.filter((s) => s.navigation)

/** Titel im Browser für eine Adresse der Seite (ohne Pfad-Anfang); eine unbekannte Adresse trägt den Titel «nicht gefunden». */
export function titelFuer(pfad: string): string {
  const ohneSchraegstrich = pfad.length > 1 ? pfad.replace(/\/+$/, '') : pfad
  return SEITEN_TABELLE.seiten.find((s) => s.pfad === ohneSchraegstrich)?.titel ?? SEITEN_TABELLE.unbekannt
}
