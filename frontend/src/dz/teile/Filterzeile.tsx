// Filterzeile: Zeitraum als vier Knöpfe (jüngster Monat · 12 Monate · laufendes Jahr · Gesamt) und die Auswahlen der
// Seite (Region, Größe, Klasse der Modulleistung, Klasse der Kapazität oder Bauart — nur die eigenen Filter der Seite). Die wählbaren Werte kommen aus
// der Antwort (`filter.optionen`, `kopf.juengster_monat`), nicht aus einer Liste hier; das laufende Jahr ist das jüngste
// wählbare Jahr der Antwort (ein Jahr, das nur aus einem vorläufigen Januar bestünde, ist nicht wählbar). Steht in der
// Adresse ein anderer gültiger Zeitraum (älterer Monat, älteres Jahr), zeigt die Zeile ihn als gewählten Knopf.
import { monatsname } from '../format'
import { regionsname } from '../regionen'
import type { Groessenklasse, Kopf } from '../typen'
import type { Filter, FilterSchluessel, FilterWechsel } from '../useFilter'

const MONAT = /^\d{4}-\d{2}$/

function zeitraumName(z: string): string {
  if (MONAT.test(z)) return monatsname(z)
  if (/^\d{4}$/.test(z)) return `Jahr ${z}`
  return z
}

export interface FilterOptionen {
  jahre: string[]
  regionen?: string[]
  groessen?: Groessenklasse[]
  /** Klassen der Modulleistung («Balkonkraftwerk», Schlüssel `b`) oder der Kapazität («Speicher», Schlüssel `k`). */
  klassen?: { b?: string; k?: string; name: string; status: string }[]
  /** Wählbare Bauarten der Wärmepumpe («Wärmepumpe»). */
  bauarten?: { w: string; name: string }[]
}

interface Props {
  antwort: { kopf: Kopf; filter: { optionen: FilterOptionen } } | null
  filter: Filter
  setze: (w: FilterWechsel) => void
  /** Die eigenen Filter der Seite (`EIGENE_FILTER`). */
  eigene: readonly FilterSchluessel[]
}

export function Filterzeile({ antwort, filter, setze, eigene }: Props) {
  const juengster = antwort?.kopf.juengster_monat ?? null
  const optionen = antwort?.filter.optionen
  const jahre = optionen?.jahre ?? []
  const jahr = jahre.length ? jahre[jahre.length - 1] : null
  const z = filter.z
  const knoepfe: { name: string; z: string | null; an: boolean; aus?: boolean }[] = [
    { name: juengster ? monatsname(juengster) : 'Jüngster Monat', z: null, an: z === null || z === juengster },
    { name: '12 Monate', z: '12m', an: z === '12m' },
    { name: jahr ? `Jahr ${jahr}` : 'Laufendes Jahr', z: jahr, an: z !== null && z === jahr, aus: !jahr },
    { name: 'Gesamt', z: 'gesamt', an: z === 'gesamt' },
  ]
  const anderer = z !== null && !knoepfe.some((k) => k.an) ? z : null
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
      {eigene.includes('r') ? (
        <label className="sel">
          <span className="vh">Region</span>
          <select value={filter.r ?? ''} onChange={(e) => setze({ r: e.target.value || null })} disabled={!optionen}>
            <option value="">Alle Regionen</option>
            {optionen?.regionen?.map((r) => <option key={r} value={r}>{regionsname(r)}</option>)}
          </select>
        </label>
      ) : null}
      {eigene.includes('g') ? (
        <label className="sel">
          <span className="vh">Größe</span>
          <select value={filter.g ?? ''} onChange={(e) => setze({ g: e.target.value || null })} disabled={!optionen}>
            <option value="">Alle Größen</option>
            {optionen?.groessen?.map((k) => <option key={k.g} value={k.g}>{k.name}</option>)}
          </select>
        </label>
      ) : null}
      {eigene.includes('b') ? (
        <label className="sel">
          <span className="vh">Modulleistung</span>
          <select value={filter.b ?? ''} onChange={(e) => setze({ b: e.target.value || null })} disabled={!optionen}>
            <option value="">Alle Größen</option>
            {optionen?.klassen?.map((k) => <option key={k.b} value={k.b}>{k.name}</option>)}
          </select>
        </label>
      ) : null}
      {eigene.includes('k') ? (
        <label className="sel">
          <span className="vh">Kapazität</span>
          <select value={filter.k ?? ''} onChange={(e) => setze({ k: e.target.value || null })} disabled={!optionen}>
            <option value="">Alle Größen</option>
            {optionen?.klassen?.map((k) => <option key={k.k} value={k.k}>{k.name}</option>)}
          </select>
        </label>
      ) : null}
      {eigene.includes('w') ? (
        <label className="sel">
          <span className="vh">Bauart</span>
          <select value={filter.w ?? ''} onChange={(e) => setze({ w: e.target.value || null })} disabled={!optionen}>
            <option value="">Alle Bauarten</option>
            {optionen?.bauarten?.map((b) => <option key={b.w} value={b.w}>{b.name}</option>)}
          </select>
        </label>
      ) : null}
    </div>
  )
}
