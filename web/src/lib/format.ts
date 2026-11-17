// Number display (plan 4.3 ValueCell): the API sends decimals as strings, often with full calculation precision.
// For display we keep at most 4 significant digits (integers are never rounded) and never add digits the API did not
// send. The full value stays available in the tooltip and the evidence panel.

const grouping = new Intl.NumberFormat('en-US', { maximumFractionDigits: 20 })

export function decimalsFor(abs: number): number {
  if (abs >= 1000) return 0
  if (abs >= 100) return 1
  if (abs >= 1) return 2
  if (abs === 0) return 0
  return Math.min(6, 3 - Math.floor(Math.log10(abs)))   // 0.0123 -> 4 decimals (3 significant)
}

export function formatNumber(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—'
  const s = String(value).trim()
  const n = Number(s)
  if (!Number.isFinite(n)) return s
  const sent = s.includes('.') ? s.split('.')[1].replace(/[eE].*$/, '').length : 0
  const dec = Math.min(decimalsFor(Math.abs(n)), sent)
  const fixed = Number(n.toFixed(dec))
  return new Intl.NumberFormat('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec }).format(fixed)
}

export function formatValue(value: string | number | null | undefined, unit?: string | null): string {
  const v = formatNumber(value)
  if (!unit || unit === '-' || v === '—') return v
  return unit === '%' ? `${v} %` : `${v} ${unit}`
}

export function fullValue(value: string | number, unit?: string | null): string {
  const n = Number(value)
  const v = Number.isFinite(n) ? grouping.format(n) : String(value)
  return unit && unit !== '-' ? `${v} ${unit}` : v
}

export function formatDate(iso: string | null | undefined, withTime = false): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return new Intl.DateTimeFormat('en-GB', withTime
    ? { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }
    : { day: 'numeric', month: 'short', year: 'numeric' }).format(d)
}

export function relativeDay(iso: string): string {
  const d = new Date(iso)
  const today = new Date()
  const days = Math.floor((new Date(today.toDateString()).getTime() - new Date(d.toDateString()).getTime()) / 864e5)
  const time = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' }).format(d)
  if (days === 0) return `Today, ${time}`
  if (days === 1) return 'Yesterday'
  if (days < 7) return new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short' }).format(d)
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }).format(d)
}

export function basename(path: string): string {
  return path.split('/').pop() ?? path
}

export function humanize(id: string): string {
  return id.replace(/[_.]/g, ' ').replace(/\s+/g, ' ').trim().replace(/^./, c => c.toUpperCase())
}
