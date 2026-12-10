// Filterzeile: Zeitraum als vier Knöpfe (jüngster Monat · 12 Monate · laufendes Jahr · Gesamt), Region, Größe. Die
// wählbaren Werte kommen aus der Antwort (`filter.optionen`, `kopf.juengster_monat`), nicht aus einer Liste hier. Steht
// in der Adresse ein anderer gültiger Zeitraum (älterer Monat, älteres Jahr), zeigt die Zeile ihn als gewählten Knopf.
import { monatsname } from '../format'
import { regionsname } from '../regionen'
import type { LageAntwort } from '../typen'
import type { Filter, FilterWechsel } from '../useFilter'

const MONAT = /^\d{4}-\d{2}$/

function zeitraumName(z: string): string {
  if (MONAT.test(z)) return monatsname(z)
  if (/^\d{4}$/.test(z)) return `Jahr ${z}`
  return z
}

interface Props {
  antwort: LageAntwort | null
  filter: Filter
  setze: (w: FilterWechsel) => void
}

export function Filterzeile({ antwort, filter, setze }: Props) {
  const juengster = antwort?.kopf.juengster_monat ?? null
  const jahr = juengster ? juengster.slice(0, 4) : null
  const z = filter.z
  const knoepfe: { name: string; z: string | null; an: boolean; aus?: boolean }[] = [
    { name: juengster ? monatsname(juengster) : 'Jüngster Monat', z: null, an: z === null || z === juengster },
    { name: '12 Monate', z: '12m', an: z === '12m' },
    { name: jahr ? `Jahr ${jahr}` : 'Laufendes Jahr', z: jahr, an: z !== null && z === jahr, aus: !jahr },
    { name: 'Gesamt', z: 'gesamt', an: z === 'gesamt' },
  ]
  const anderer = z !== null && !knoepfe.some((k) => k.an) ? z : null
  const optionen = antwort?.filter.optionen
  return (
    <div className="filt">
      <div className="seg" role="group" aria-label="Zeitraum">
        {knoepfe.map((k) => (
          <button key={k.name} type="button" className={k.an ? 'on' : undefined} aria-pressed={k.an} disabled={k.aus}
            onClick={() => setze({ z: k.z })}>
            {k.name}
          </button>
        ))}
        {anderer ? (
          <button type="button" className="on" aria-pressed="true" onClick={() => setze({ z: anderer })}>
            {zeitraumName(anderer)}
          </button>
        ) : null}
      </div>
      <label className="sel">
        <span className="vh">Region</span>
        <select value={filter.r ?? ''} onChange={(e) => setze({ r: e.target.value || null })} disabled={!optionen}>
          <option value="">Alle Regionen</option>
          {optionen?.regionen.map((r) => <option key={r} value={r}>{regionsname(r)}</option>)}
        </select>
      </label>
      <label className="sel">
        <span className="vh">Größe</span>
        <select value={filter.g ?? ''} onChange={(e) => setze({ g: e.target.value || null })} disabled={!optionen}>
          <option value="">Alle Größen</option>
          {optionen?.groessen.map((k) => <option key={k.g} value={k.g}>{k.name}</option>)}
        </select>
      </label>
    </div>
  )
}
