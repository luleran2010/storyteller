// Chat helpers (plan 3.6): tool activity summary and suggestion questions.

const TOOL_GROUPS: Record<string, [string, string]> = {   // tool -> [singular, plural] of what it looked at
  list_traces: ['calculation list', 'calculation lists'],
  get_summary: ['calculation', 'calculations'],
  search_steps: ['calculation search', 'calculation searches'],
  get_step: ['calculation step', 'calculation steps'],
  explain_step: ['explanation', 'explanations'],
  compare_traces: ['comparison', 'comparisons'],
  search_documents: ['document search', 'document searches'],
  read_document: ['document', 'documents'],
  get_fact: ['fact', 'facts'],
  run_calc: ['new calculation', 'new calculations'],
  completeness: ['coverage check', 'coverage checks'],
  claim_status: ['claim check', 'claim checks'],
  list_project: ['project', 'projects'],
}
const VERB: Record<string, string> = { read_document: 'read', run_calc: 'ran', completeness: 'ran', claim_status: 'ran' }

export function activitySummary(tools: { name: string }[]): string {
  if (!tools.length) return ''
  const counts = new Map<string, number>()
  for (const t of tools) counts.set(t.name, (counts.get(t.name) ?? 0) + 1)
  const looked: string[] = []
  const other: string[] = []
  for (const [name, n] of counts) {
    const [one, many] = TOOL_GROUPS[name] ?? [name.replace(/_/g, ' '), name.replace(/_/g, ' ')]
    const phrase = `${n} ${n === 1 ? one : many}`
    if (VERB[name]) other.push(`${VERB[name]} ${phrase}`)
    else looked.push(phrase)
  }
  const parts = [looked.length ? `Looked up ${looked.join(', ')}` : '', ...other].filter(Boolean)
  const s = parts.join(', ')
  return s.charAt(0).toUpperCase() + s.slice(1)
}

/** Generic starter questions. The profile does not provide starter questions yet (see README). */
export const STARTERS = [
  'Where does the reported Scope 1 and Scope 2 total come from?',
  'Which data issues affect the headline figures?',
  'Which sources are expired or superseded but still in use?',
  'What changed between the last two methodology versions?',
]

export function focusSuggestions(kind: string | null): string[] {
  switch (kind) {
    case 'trace': return ['Where does this number come from?', 'Which inputs are assumptions?', 'What changes with the previous methodology version?']
    case 'document': return ['Which values does this document provide?', 'Is this document current?', 'Which calculations use it?']
    case 'project': return ['Which assumptions differ in this project?', 'What are the project-scope headline figures?', 'Which documents belong to this project?']
    case 'entity': return ['What do we know about this entity?', 'Which calculations use it?']
    case 'narrative': return ['Which sources does this narrative use?', 'Which sentences are flagged and why?']
    default: return STARTERS
  }
}
