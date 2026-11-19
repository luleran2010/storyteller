// All UI strings in one place (plan 7: English only, kept in one file so a translation can be added later).
// Company-specific terms (company name, segments, project kinds) come from the profile, never from here.
export const t = {
  app: 'Storyteller',
  nav: {
    overview: 'Overview', projects: 'Projects', documents: 'Documents', facts: 'Facts', issues: 'Data issues',
    calcs: 'Calculations', requests: 'Requests', narratives: 'Narratives', chat: 'Chat', claims: 'Claims', settings: 'Settings',
  },
  roles: {
    analyst: 'Sustainability analyst', head: 'Head of sustainability', engineer: 'Engineer / R&D',
    sales: 'Sales / tender team', auditor: 'Auditor (read-only)', admin: 'Admin',
  } as Record<string, string>,
  scope: {
    all: 'All projects', company: 'company level', project: 'project scope', recent: 'Recent', active: 'All active projects',
    scopeIs: (name: string) => `Project scope: ${name}`,
  },
  status: {
    current: 'current', superseded: 'superseded', expired: 'expired', stale: 'stale', conflict: 'conflict',
    what_if: 'what-if', project_assumption: 'project assumption', company: 'company level', synthetic: 'synthetic',
    assumption: 'assumption', unverified: 'unverified', untraced: 'untraced', reported: 'reported',
    approved: 'approved', pending: 'pending', rejected: 'rejected', draft: 'draft', drafted: 'drafted',
    planned: 'planned', in_review: 'in review', changes_requested: 'changes requested', outdated: 'outdated', open: 'open', resolved: 'resolved',
    answered: 'answered', cancelled: 'cancelled',
    active: 'active', archived: 'archived', unknown: 'unknown', overridden: 'overridden', flagged: 'flagged',
  } as Record<string, string>,
  login: {
    title: 'Sign in', subtitle: 'Demo accounts, one per role. Click one to sign in.', password: 'Password',
    user: 'User', submit: 'Sign in', failed: 'Sign-in failed',
  },
  common: {
    signOut: 'Sign out', loading: 'Loading…', empty: 'Nothing here yet.', error: 'Something went wrong',
    close: 'Close', back: 'Back', cancel: 'Cancel', save: 'Save', reason: 'Reason', reasonRequired: 'A reason is required.',
    retry: 'Retry', theme: 'Theme', light: 'Light', dark: 'Dark', notAllowed: 'Your role may not do this.',
    filter: 'Filter', all: 'All', none: 'None', open: 'Open', search: 'Search', comingSoon: 'Not available yet',
  },
  evidence: {
    title: 'Evidence', value: 'Value', qualifiers: 'Qualifiers', formula: 'Formula and reference', evidence: 'Evidence',
    alternatives: 'Rejected alternatives', dependsOn: 'Depends on', usedBy: 'Used by', openGraph: 'Open graph',
    askInChat: 'Ask in chat', openDocument: 'Open document', competing: 'Competing values', rule: 'Applied rule',
    flag: 'Sentence flag', check: 'Check', override: 'Override', passage: 'Passage', notes: 'Notes',
    noPassage: 'No passage stored for this location.', sources: 'Sources', from: 'From',
  },
  qualifiers: {
    period: 'Period', method: 'Method', scope: 'Scope', basis: 'Basis', entity: 'Entity', project: 'Project',
  } as Record<string, string>,
  checks: {
    C1: 'Mixed methods', C2: 'Scope or project mismatch', C3: 'Direction word contradicts the number',
    C4: 'Change described as a level', C5: 'Unhedged claim on uncertain value', C6: 'Wording not supported',
    claim: 'Claim needs approval',
  } as Record<string, string>,
}
