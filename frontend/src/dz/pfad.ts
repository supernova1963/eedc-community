// Pfad-Anfang der Seite zur Laufzeit aus <base>. Der Server setzt seit dem Umschalten (Schritt A8) <base href="/"> in die
// ausgelieferte Seite (backend/dz/wurzel.py); ein anderer Anfang (Seite unter einem Unterpfad) ginge über denselben Weg.
// Ohne <base> (npm run dev) gilt «/».

/** Pfad-Anfang mit Schrägstrich am Ende: «/» (oder «/<Unterpfad>/»). */
export function pfadAnfang(doc: Document = document): string {
  if (!doc.querySelector('base[href]')) return '/'
  const pfad = new URL(doc.baseURI).pathname
  return pfad.endsWith('/') ? pfad : pfad.replace(/[^/]*$/, '')
}

/** `basename` des Routers: der Pfad-Anfang ohne Schrägstrich am Ende («/» oder «/<Unterpfad>»). */
export function routerBasis(doc: Document = document): string {
  const anfang = pfadAnfang(doc)
  return anfang === '/' ? '/' : anfang.replace(/\/$/, '')
}

/** Adresse einer Route der Seite: «/api/dz/<name>» (unter einem Unterpfad «/<Unterpfad>/api/dz/<name>»). */
export function routenAdresse(name: string, doc: Document = document): string {
  return `${pfadAnfang(doc)}api/dz/${name}`
}
