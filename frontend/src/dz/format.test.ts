import { describe, expect, it } from 'vitest'

import { TAUSENDER, VOR_EINHEIT, achse, anlagen, datum, energie, mitEinheit, mitVorzeichen, monatKurz, monatsname, prozent, zahl } from './format'

describe('format', () => {
  it('Dezimalkomma, Tausender mit schmalem Leerzeichen, «% » mit Leerzeichen davor', () => {
    expect(zahl(80.0, 1)).toBe('80,0')
    expect(zahl(1234.5, 1)).toBe(`1${TAUSENDER}234,5`)
    expect(zahl(1234568)).toBe(`1${TAUSENDER}234${TAUSENDER}568`)
    expect(zahl(940)).toBe('940')
    expect(prozent(45.6)).toBe(`45,6${VOR_EINHEIT}%`)
    expect(mitEinheit(80.0, 'kWh/kWp', 1)).toBe(`80,0${VOR_EINHEIT}kWh/kWp`)
    // Gegenprobe: kein Punkt als Tausender, kein Punkt als Dezimalzeichen, kein «%» ohne Leerzeichen
    for (const s of [zahl(1234.5, 1), prozent(45.6), zahl(1234568)]) {
      expect(s).not.toMatch(/\./)
      expect(s).not.toMatch(/\d%/)
    }
  })

  it('Einheiten der Energie, Monatsnamen, Datum, Anlagen', () => {
    expect(energie(1234.4)).toBe(`1${TAUSENDER}234${VOR_EINHEIT}kWh`)
    expect(energie(12345.6)).toBe(`12,3${VOR_EINHEIT}MWh`)
    expect(energie(1234567.8)).toBe(`1,23${VOR_EINHEIT}GWh`)
    expect(monatsname('2026-11')).toBe('November 2026')
    expect(monatsname('2020-03')).toBe('März 2020')
    expect(monatKurz('2027-01')).toBe('Jan 2027')
    expect(datum('2030-04-02T08:00:00+00:00')).toBe('02.04.2030')
    expect(anlagen(1)).toBe(`1${VOR_EINHEIT}Anlage`)
    expect(anlagen(100)).toBe(`100${VOR_EINHEIT}Anlagen`)
  })

  it('Schritt A7: die Seite rundet nicht — im Testlauf ist ein Wert mit mehr Stellen, als gezeigt werden, ein Fehler', () => {
    expect(zahl(841.5, 1)).toBe('841,5')
    expect(zahl(-2.5, 1)).toBe('-2,5')
    expect(mitVorzeichen(-0.4, 1)).toBe('−0,4')
    // Gegenprobe: eine Stelle zu viel, eine Rechnung im Client, eine Hälfte bei null Stellen — jeweils rot.
    expect(() => zahl(80.04, 1)).toThrow(/mehr Stellen/)
    expect(() => mitEinheit(512.5, 'km')).toThrow(/mehr Stellen/)
    expect(() => prozent(45.65)).toThrow(/mehr Stellen/)
    expect(() => zahl(98.76 / 2, 1)).toThrow(/mehr Stellen/)
    expect(() => zahl(0.1 + 0.2, 1)).toThrow(/mehr Stellen/)   // Rechen-Rauschen aus dem Client
    // Die zwei Ausnahmen an ihrer einen Stelle: Achsenbeschriftung und Energie mit Umrechnung.
    expect(achse(12.5)).toBe('13')
    expect(achse(2.25, 'kWh', 1)).toBe(`2,3${VOR_EINHEIT}kWh`)
    expect(energie(1234.4)).toBe(`1${TAUSENDER}234${VOR_EINHEIT}kWh`)
  })
})
