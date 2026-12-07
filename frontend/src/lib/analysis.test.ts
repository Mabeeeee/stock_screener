import { describe, expect, it } from 'vitest'
import { moveActive, parseInstrumentId } from './analysis'

describe('identifiant dans l’URL', () => {
  it('accepte un entier positif', () => {
    expect(parseInstrumentId('42')).toBe(42)
  })
  it('refuse le reste', () => {
    for (const bad of [null, '', '0', '-3', '4.2', 'abc', '42abc', '99999999999999999999']) {
      expect(parseInstrumentId(bad)).toBeNull()
    }
  })
})

describe('navigation au clavier', () => {
  it('descend puis revient au champ après le dernier', () => {
    expect(moveActive(-1, 3, 'ArrowDown')).toBe(0)
    expect(moveActive(1, 3, 'ArrowDown')).toBe(2)
    expect(moveActive(2, 3, 'ArrowDown')).toBe(-1)
  })
  it('remonte depuis le champ vers le dernier', () => {
    expect(moveActive(-1, 3, 'ArrowUp')).toBe(2)
    expect(moveActive(0, 3, 'ArrowUp')).toBe(-1)
  })
  it('liste vide : reste sur le champ', () => {
    expect(moveActive(-1, 0, 'ArrowDown')).toBe(-1)
  })
})
