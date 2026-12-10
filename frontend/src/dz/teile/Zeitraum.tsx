// Der Zeitraum einer Antwort im Klartext (alle Seiten). Bei «12 Monate» und beim laufenden Jahr nennt der Satz die
// Monate und, wenn der Server ihn auslässt (`ohne_vorlaeufigen_monat`), den vorläufigen jüngsten Monat.
import { monatAllein, monatsname } from '../format'
import type { Zeitraum } from '../typen'

export function zeitraumText(zr: Zeitraum): string {
  if (zr.art === 'monat' && zr.von) return `im ${monatsname(zr.von)}`
  if (zr.art === '12m' && zr.von && zr.bis) return `in 12 Monaten, ${monatsname(zr.von)} bis ${monatsname(zr.bis)}`
  if (zr.art === 'jahr' && zr.von && zr.bis) return `im Jahr ${zr.wert}, ${monatAllein(zr.von)} bis ${monatAllein(zr.bis)}`
  return 'über die ganze Zeit'
}

export function ZeitraumSatz({ zr }: { zr: Zeitraum }) {
  if ((zr.art !== '12m' && zr.art !== 'jahr') || !zr.von || !zr.bis) return null
  const name = zr.art === '12m' ? '12 Monate' : `Jahr ${zr.wert}`
  return (
    <p className="zeitraum-satz">
      {name}: {monatsname(zr.von)} bis {monatsname(zr.bis)}.
      {zr.ohne_vorlaeufigen_monat
        ? ` Der ${monatsname(zr.ohne_vorlaeufigen_monat)} ist noch vorläufig und zählt hier noch nicht.`
        : null}
    </p>
  )
}
