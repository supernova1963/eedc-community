// Gerüst der neuen Seite: Router unter dem Pfad-Anfang, Kopf, hell und dunkel. Schritt A2: eine Seite, «Lage».
import { BrowserRouter, Route, Routes } from 'react-router-dom'

import { routerBasis } from './pfad'
import { Fehlt } from './seiten/Fehlt'
import { Lage } from './seiten/Lage'
import { Kopf } from './teile/Kopf'
import { useThema } from './thema'

/** Flags der nächsten Hauptversion von React Router: ohne sie warnt Version 6 in der Konsole. */
export const ROUTER_ZUKUNFT = { v7_startTransition: true, v7_relativeSplatPath: true } as const

export function Seiten() {
  return (
    <Routes>
      <Route path="/" element={<Lage />} />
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
