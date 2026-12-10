// Eine Fläche der Seite: Titel, Unterzeile, Inhalt (Gestaltung aus dem Mockup, Klasse `p`).
import type { ReactNode } from 'react'

export function Flaeche({ titel, unter, klasse = 'p', id, children }: {
  titel: ReactNode; unter?: ReactNode; klasse?: string; id?: string; children: ReactNode
}) {
  return (
    <section className={klasse} id={id}>
      <div className="ph">
        <div>
          <h2 className="pt">{titel}</h2>
          {unter ? <p className="ps">{unter}</p> : null}
        </div>
      </div>
      {children}
    </section>
  )
}
