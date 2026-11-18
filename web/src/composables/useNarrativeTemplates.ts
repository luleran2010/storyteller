// Narrative templates from the company profile (GET /api/narrative-templates, plan 3.5 step 1).
import { useQuery } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { NarrativeTemplate } from '@/api/types'

export const LENGTHS = [
  { key: 'short', label: 'Short · about 150 words' },
  { key: 'medium', label: 'Medium · about 300' },
  { key: 'long', label: 'Long · about 600' },
] as const
export type Length = (typeof LENGTHS)[number]['key']
export const LANGUAGES: Record<string, string> = { en: 'English' }

export function lengthLabel(key: string | null | undefined): string {
  return LENGTHS.find(l => l.key === key)?.label ?? '—'
}

export function useNarrativeTemplates() {
  const q = useQuery({
    queryKey: ['narrative-templates'], staleTime: 300_000,
    queryFn: () => get<NarrativeTemplate[]>('/narrative-templates'),
  })
  /** The template's name, or its id when the profile no longer has it. */
  function templateName(id: string | null | undefined): string | null {
    if (!id) return null
    return q.data.value?.find(t => t.id === id)?.name ?? id
  }
  return { templates: q, templateName }
}
