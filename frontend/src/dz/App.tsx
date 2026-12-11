// Gerüst der neuen Seite: Router unter dem Pfad-Anfang, Kopf, hell und dunkel, Titel im Browser aus der Tabelle der
// Seiten. Seiten: Lage (A2), Photovoltaik und Balkonkraftwerk (A3), Speicher, Wärmepumpe und E-Mobilität (A4), Anlage
// wie meine (A5), Prognose und Wetter (A6), Daten und Methode, Datenschutz und Impressum (A7).
import { useEffect } from 'react'
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom'

import { routerBasis } from './pfad'
import { titelFuer } from './seitenTabelle'
import { Balkonkraftwerk } from './seiten/Balkonkraftwerk'
import { DatenUndMethode } from './seiten/DatenUndMethode'
import { Datenschutz } from './seiten/Datenschutz'
import { Emobilitaet } from './seiten/Emobilitaet'
import { Fehlt } from './seiten/Fehlt'
import { Impressum } from './seiten/Impressum'
import { Lage } from './seiten/Lage'
import { Photovoltaik } from './seiten/Photovoltaik'
import { Rechner } from './seiten/Rechner'
import { Speicher } from './seiten/Speicher'
import { Waermepumpe } from './seiten/Waermepumpe'
import { Wetter } from './seiten/Wetter'
import { Kopf } from './teile/Kopf'
import { useThema } from './thema'

/** Flags der nächsten Hauptversion von React Router: ohne sie warnt Version 6 in der Konsole. */
export const ROUTER_ZUKUNFT = { v7_startTransition: true, v7_relativeSplatPath: true } as const

export function Seiten() {
  return (
    <Routes>
      <Route path="/" element={<Lage />} />
      <Route path="/photovoltaik" element={<Photovoltaik />} />
      <Route path="/balkonkraftwerk" element={<Balkonkraftwerk />} />
      <Route path="/prognose-und-wetter" element={<Wetter />} />
      <Route path="/speicher" element={<Speicher />} />
      <Route path="/waermepumpe" element={<Waermepumpe />} />
      <Route path="/e-mobilitaet" element={<Emobilitaet />} />
      <Route path="/anlage-wie-meine" element={<Rechner />} />
      <Route path="/daten-und-methode" element={<DatenUndMethode />} />
      <Route path="/datenschutz" element={<Datenschutz />} />
      <Route path="/impressum" element={<Impressum />} />
      <Route path="*" element={<Fehlt />} />
    </Routes>
  )
}

/** Schritt A7: `document.title` folgt beim Wechsel der Seite der Tabelle der Seiten. */
function TitelImBrowser() {
  const { pathname } = useLocation()
  useEffect(() => {
    document.title = titelFuer(pathname)
  }, [pathname])
  return null
}

export function Rahmen() {
  const [thema, wechseln] = useThema()
  return (
    <div className={thema === 'hell' ? 'dz hell' : 'dz'}>
      <TitelImBrowser />
      <Kopf thema={thema} wechseln={wechseln} />
      <Seiten />
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter basename={routerBasis()} future={ROUTER_ZUKUNFT}>
      <Rahmen />
    </BrowserRouter>
  )
}
