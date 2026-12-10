import { describe, expect, it } from 'vitest'

import { pfadAnfang, routenAdresse, routerBasis } from './pfad'

const PFAD = 'Vorschau_pfad-0123456789'

function mitBase(href: string) {
  const base = document.createElement('base')
  base.setAttribute('href', href)
  document.head.prepend(base)
}

describe('pfad', () => {
  it('Pfad-Anfang aus <base>; die Adresse der Route darunter', () => {
    mitBase(`/${PFAD}/`)
    expect(pfadAnfang()).toBe(`/${PFAD}/`)
    expect(routerBasis()).toBe(`/${PFAD}`)
    expect(routenAdresse('lage')).toBe(`/${PFAD}/api/dz/lage`)
  })

  it('Gegenprobe: ohne <base> (npm run dev:dz) gilt «/»', () => {
    expect(pfadAnfang()).toBe('/')
    expect(routerBasis()).toBe('/')
    expect(routenAdresse('lage')).toBe('/api/dz/lage')
  })
})
