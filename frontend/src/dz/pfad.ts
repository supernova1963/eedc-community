// Pfad-Anfang der Seite zur Laufzeit. Der Server setzt <base href="/<Vorschau-Pfad>/"> in die ausgelieferte Seite
// (backend/dz/vorschau.py); der Build kennt den Pfad nicht. Ohne <base> (npm run dev:dz) gilt «/».

/** Pfad-Anfang mit Schrägstrich am Ende: «/<Pfad>/» oder «/». */
export function pfadAnfang(doc: Document = document): string {
  if (!doc.querySelector('base[href]')) return '/'
  const pfad = new URL(doc.baseURI).pathname
  return pfad.endsWith('/') ? pfad : pfad.replace(/[^/]*$/, '')
}

/** `basename` des Routers: der Pfad-Anfang ohne Schrägstrich am Ende («/<Pfad>» oder «/»). */
export function routerBasis(doc: Document = document): string {
  const anfang = pfadAnfang(doc)
  return anfang === '/' ? '/' : anfang.replace(/\/$/, '')
}

/** Adresse einer Route der Seite: «/<Pfad>/api/dz/<name>». */
export function routenAdresse(name: string, doc: Document = document): string {
  return `${pfadAnfang(doc)}api/dz/${name}`
}
