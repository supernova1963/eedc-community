// Jede andere Adresse unter dem Pfad: ein Satz mit Verweis zur Lage — nicht still die Lage.
import { Link } from 'react-router-dom'

import { Fuss } from '../teile/Fuss'

export function Fehlt() {
  return (
    <main className="wrap">
      <div className="head">
        <div>
          <h1>Diese Seite gibt es nicht</h1>
          <p className="lead"><Link to="/">Zur Lage der Community</Link></p>
        </div>
      </div>
      <Fuss />
    </main>
  )
}
