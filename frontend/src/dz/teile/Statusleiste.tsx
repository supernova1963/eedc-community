// Stand, Anlagen, Monatswerte, Regionen, jüngster Monat mit Anlagenzahl — alles aus dem Kopf der Antwort; «vorläufig»
// nur nach dem Feld `vorlaeufig` des Servers. Eine Seite kann Angaben anhängen (`zusatz`, etwa den Stand des Wetterdienstes).
import type { ReactNode } from 'react'

import { anlagen, datum, monatsname, zahl } from '../format'
import type { Kopf } from '../typen'
import { WertZahl, zahlOderLuecke } from '../wert'

export function Statusleiste({ kopf, zusatz }: { kopf: Kopf; zusatz?: ReactNode }) {
  return (
    <div className="strip">
      <div className="wrap stripin">
        <span>Stand <b>{datum(kopf.stand)}</b></span>
        <span>Anlagen <b><WertZahl w={kopf.anlagen} format={(x) => zahl(x)} /></b></span>
        <span>Monatswerte <b>{zahl(kopf.monatswerte)}</b></span>
        <span>Regionen <b>{zahl(kopf.regionen)}</b></span>
        {kopf.juengster_monat ? (
          <span>
            Jüngster Monat{' '}
            <b>
              {monatsname(kopf.juengster_monat)}
              {kopf.juengster_monat_anlagen !== null && zahlOderLuecke(kopf.anlagen) !== null
                ? ` · ${zahl(kopf.juengster_monat_anlagen)} von ${anlagen(zahlOderLuecke(kopf.anlagen)!)}` : ''}
              {kopf.vorlaeufig ? <span className="vorl">, vorläufig</span> : null}
            </b>
          </span>
        ) : null}
        {zusatz}
      </div>
    </div>
  )
}
