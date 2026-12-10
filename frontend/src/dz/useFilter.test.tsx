import { act, render, screen } from '@testing-library/react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { ROUTER_ZUKUNFT } from './App'
import { useFilter, type FilterWechsel } from './useFilter'

let setzen: (w: FilterWechsel) => void = () => undefined
let zurueck: () => void = () => undefined

function Sonde() {
  const { filter, setze, anlageInAdresse } = useFilter()
  const { search } = useLocation()
  const navigate = useNavigate()
  setzen = setze
  zurueck = () => navigate(-1)
  return (
    <>
      <output data-testid="adresse">{search}</output>
      <output data-testid="filter">{JSON.stringify(filter)}</output>
      <output data-testid="anlage">{String(anlageInAdresse)}</output>
    </>
  )
}

function starten(adresse: string) {
  render(
    <MemoryRouter initialEntries={[adresse]} future={ROUTER_ZUKUNFT}>
      <Sonde />
    </MemoryRouter>,
  )
}

const adresse = () => new URLSearchParams(screen.getByTestId('adresse').textContent ?? '')

describe('useFilter', () => {
  it('liest, schreibt, lässt fremde Parameter stehen, Vorgabe nicht in der Adresse, Zurück', () => {
    starten('/?anlage=fremd&z=12m')
    expect(JSON.parse(screen.getByTestId('filter').textContent!)).toEqual({ z: '12m', r: null, g: null, b: null, k: null, w: null })
    expect(screen.getByTestId('anlage').textContent).toBe('true')

    act(() => setzen({ r: 'BY' }))
    expect(adresse().get('r')).toBe('BY')
    expect(adresse().get('z')).toBe('12m')
    expect(adresse().get('anlage')).toBe('fremd')

    // Vorgabe (jüngster Monat, alle Größen): steht nicht in der Adresse
    act(() => setzen({ z: null, g: '' }))
    expect(adresse().has('z')).toBe(false)
    expect(adresse().has('g')).toBe(false)
    expect(adresse().get('r')).toBe('BY')
    expect(adresse().get('anlage')).toBe('fremd')

    // Zurück stellt die vorige Auswahl her
    act(() => zurueck())
    expect(adresse().get('z')).toBe('12m')
    expect(adresse().get('r')).toBe('BY')
    act(() => zurueck())
    expect(adresse().get('z')).toBe('12m')
    expect(adresse().has('r')).toBe(false)
  })

  it('Gegenprobe: ohne Filter in der Adresse sind alle Vorgabe, kein Hinweis auf eine Anlage', () => {
    starten('/')
    expect(JSON.parse(screen.getByTestId('filter').textContent!)).toEqual({ z: null, r: null, g: null, b: null, k: null, w: null })
    expect(screen.getByTestId('anlage').textContent).toBe('false')
    expect(screen.getByTestId('adresse').textContent).toBe('')
  })
})
