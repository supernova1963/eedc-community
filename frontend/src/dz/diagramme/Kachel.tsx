// Zahlkachel (Bezeichnung, große Zahl, Fußzeile) und Kennzeile (Bezeichnung links, Wert rechts, Zusatz darunter).
import type { ReactNode } from 'react'

export function Zahlkachel({ titel, children, fuss }: { titel: ReactNode; children: ReactNode; fuss?: ReactNode }) {
  return (
    <div className="k">
      <span className="kl">{titel}</span>
      <span className="kv">{children}</span>
      {fuss ? <span className="kn">{fuss}</span> : null}
    </div>
  )
}

/** `zusatz` steht unter der Bezeichnung, `danach` als eigene Zeile nach dem Wert (auch auf Telefonbreite). */
export function Kennzeile({ name, children, zusatz, danach }: { name: ReactNode; children: ReactNode; zusatz?: ReactNode; danach?: ReactNode }) {
  return (
    <div className="stat">
      <span>
        {name}
        {zusatz ? <small className="stat-zus">{zusatz}</small> : null}
      </span>
      <b>{children}</b>
      {danach ? <small className="stat-zus stat-danach">{danach}</small> : null}
    </div>
  )
}
