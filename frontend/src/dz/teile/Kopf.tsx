// Marke «eedc Community» und Navigation wie im Mockup. Die Navigation kommt aus der Tabelle der Seiten (`seiten.json`,
// Schritt A7): Lage, Photovoltaik, Balkonkraftwerk, Prognose & Wetter, Speicher, Wärmepumpe, E-Mobilität, Anlage wie meine,
// Daten & Methode; «Datenschutz» und «Impressum» stehen nur im Fuß. Dazu der Umschalter hell und dunkel.
// Die Navigation bleibt eine Zeile; passt sie nicht, schiebt sie seitlich (dz.css), und der gewählte Eintrag steht beim
// Öffnen im sichtbaren Teil. Schmal (Telefon) stehen Marke und Umschalter in einer Zeile, die Navigation darunter.
// Marke: das eedc-Logo als PNG (`public/eedc-logo.png`, 128 × 128 aus `eedc-homeassistant/eedc/icon.png`), gezeigt in
// 26 × 26, `alt=""` (der Text «eedc Community» steht daneben). Nicht das SVG des Logos: es lädt eine Schrift von außen,
// und die Seite lädt nichts von außen. Das «dc» im Logo ist hier orange (#f28a2e) statt grau wie im Add-on
// (`vorschaubild/logo-dc-orange.py`), dieselbe Datei für hell und dunkel.
import { useLayoutEffect, useRef } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'

import { NAVIGATION } from '../seitenTabelle'
import type { Thema } from '../thema'

export const SEITEN = NAVIGATION.map((s) => ({ pfad: s.pfad, name: s.name }))

export function Kopf({ thema, wechseln }: { thema: Thema; wechseln: () => void }) {
  const { search, pathname } = useLocation()
  const nav = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    const n = nav.current
    const an = n?.querySelector<HTMLElement>('a.on')
    if (!n || !an) return
    if (an.offsetLeft < n.scrollLeft || an.offsetLeft + an.offsetWidth > n.scrollLeft + n.clientWidth) {
      n.scrollLeft = an.offsetLeft - (n.clientWidth - an.offsetWidth) / 2
    }
  }, [pathname])
  return (
    <header className="top">
      <div className="wrap topin">
        <Link className="brand" to={{ pathname: '/', search }}>
          <img className="marke" src="/eedc-logo.png" width="26" height="26" alt="" />
          eedc <span>Community</span>
        </Link>
        <nav className="nav" aria-label="Themen" ref={nav}>
          {SEITEN.map((s) => (
            <NavLink key={s.pfad} to={{ pathname: s.pfad, search }} end className={({ isActive }) => (isActive ? 'on' : undefined)}>
              {s.name}
            </NavLink>
          ))}
        </nav>
        <button type="button" className="thema" onClick={wechseln} aria-pressed={thema === 'hell'}>
          {thema === 'hell' ? 'Dunkel' : 'Hell'}
        </button>
      </div>
    </header>
  )
}
