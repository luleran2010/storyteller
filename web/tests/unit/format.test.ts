import { describe, expect, it } from 'vitest'
import { formatNumber, formatValue } from '@/lib/format'
import { sseParser } from '@/api/client'

describe('formatNumber (ValueCell)', () => {
  it('keeps at most 4 significant digits and never rounds integers', () => {
    expect(formatNumber('18593.620')).toBe('18,594')
    expect(formatNumber('90.00599329342009478509793664')).toBe('90.01')
    expect(formatNumber('383.84')).toBe('383.8')
    expect(formatNumber('1284000')).toBe('1,284,000')
    expect(formatNumber('0.012345')).toBe('0.01235')
  })
  it('never adds digits the API did not send', () => {
    expect(formatNumber('3.0')).toBe('3.0')
    expect(formatNumber('172.4')).toBe('172.4')
    expect(formatNumber('2')).toBe('2')
  })
  it('handles signs, units and non-numbers', () => {
    expect(formatValue('-310.56085978', 'tCO2eq')).toBe('-310.6 tCO2eq')
    expect(formatValue('12', '%')).toBe('12 %')
    expect(formatValue(null, 'kg')).toBe('—')
    expect(formatNumber('n/a')).toBe('n/a')
  })
})

describe('sseParser', () => {
  it('splits chunked SSE into JSON events', () => {
    const parse = sseParser()
    expect(parse('data: {"type":"te')).toEqual([])
    expect(parse('xt","text":"a"}\n\ndata: {"type":"done"}\n\n')).toEqual([{ type: 'text', text: 'a' }, { type: 'done' }])
    expect(parse('data: {"type":"x"}\r\n\r\n')).toEqual([{ type: 'x' }])
  })
})
