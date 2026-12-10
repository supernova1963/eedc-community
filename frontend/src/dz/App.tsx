// Gerüst der neuen Seite: Router unter dem Pfad-Anfang, Kopf, hell und dunkel. Seiten: Lage (A2), Photovoltaik und
// Balkonkraftwerk (A3).
import { BrowserRouter, Route, Routes } from 'react-router-dom'

import { routerBasis } from './pfad'
import { Balkonkraftwerk } from './seiten/Balkonkraftwerk'
import { Fehlt } from './seiten/Fehlt'
import { Lage } from './seiten/Lage'
import { Photovoltaik } from './seiten/Photovoltaik'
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
      <Route path="*" element={<Fehlt />} />
    </Routes>
  )
}

export function Rahmen() {
  const [thema, wechseln] = useThema()
  return (
    <div className={thema === 'hell' ? 'dz hell' : 'dz'}>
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
