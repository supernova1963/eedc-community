// Kopf der Seite (11.12.2026): die Marke ist das eedc-Logo als Bild aus public/ (nicht mehr Ring und Punkt), schmückend
// (alt=""), der Name der Marke kommt aus dem Text daneben. Dass die Datei in public/ liegt und als PNG hinausgeht, prüft
// backend/tests/test_dz_wurzel.py.
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { ROUTER_ZUKUNFT } from '../App'
import { Kopf } from './Kopf'

describe('Kopf', () => {
  it('zeigt das eedc-Logo als Bild aus public/ neben «eedc Community», ohne Ring und Punkt', () => {
    const { container } = render(
      <MemoryRouter future={ROUTER_ZUKUNFT}>
        <Kopf thema="dunkel" wechseln={() => {}} />
      </MemoryRouter>,
    )
    const marke = screen.getByRole('link', { name: 'eedc Community' })
    const bilder = marke.querySelectorAll('img')
    expect(bilder).toHaveLength(1)
    const logo = bilder[0]
    expect(logo.getAttribute('src')).toBe('/eedc-logo.png')
    expect(logo.getAttribute('alt')).toBe('')
    expect(logo.getAttribute('width')).toBe('26')
    expect(logo.getAttribute('height')).toBe('26')
    // Gegenprobe: die alte Marke (Ring und Punkt als SVG) steht nicht mehr im Kopf; das Bild ist schmückend und hat
    // keine eigene Rolle «img» (der Name der Marke steht im Text, nicht doppelt im Bild).
    expect(container.querySelector('svg, .marke-ring, .marke-punkt')).toBeNull()
    expect(screen.queryByRole('img')).toBeNull()
    expect(logo.getAttribute('src')).not.toMatch(/^https?:/)
  })
})
