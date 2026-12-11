// The one place every page gets data from: the server in app/server.
// The live version reaches it over the network. The shareable mock (`npm run build:standalone`) carries the same
// server inside the page, with the stand-in in place of the AI model. Pages cannot tell the difference.
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Codebook, Run } from './types'
import type { ReportData, ReportText } from '../report/model'

export const isLive = true

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message) }
}

const STANDALONE = import.meta.env.MODE === 'standalone'
let inPage: typeof import('./standalone') | null = null
/** Call once before anything else. In the shareable mock it starts the server inside the page; otherwise it does nothing. */
export async function boot(step: (text: string) => void): Promise<void> {
  if (!STANDALONE) return
  const engine = await import('./standalone')
  await engine.start(step)
  inPage = engine
}
export const needsBoot = STANDALONE

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (inPage) {
    const out = await inPage.request(method, path, body)
    if (!out.ok) throw new ApiError(out.data?.error ?? `The server answered ${out.status}.`, out.status)
    return out.data as T
  }
  const form = body instanceof FormData
  const res = await fetch(`/api${path}`, {
    method, credentials: 'same-origin',
    headers: body && !form ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? (form ? (body as FormData) : JSON.stringify(body)) : undefined,
  })
  const data = res.headers.get('content-type')?.includes('json') ? await res.json() : null
  if (!res.ok) {
    if (res.status === 401 && path !== '/me' && path !== '/login') window.dispatchEvent(new Event('signed-out'))
    throw new ApiError(data?.error ?? `The server answered ${res.status}.`, res.status)
  }
  return data as T
}
const get = <T,>(path: string) => call<T>('GET', path)
const qs = (o: Record<string, string | number | undefined>) => {
  const p = new URLSearchParams()
  Object.entries(o).forEach(([k, v]) => { if (v !== undefined && v !== '') p.set(k, String(v)) })
  const s = p.toString()
  return s ? `?${s}` : ''
}

/* ---------- which hospital is open ---------- */
const PICK = 'common-thread-live-hospital'
export const currentHospital = () => { try { return localStorage.getItem(PICK) } catch { return null } }
export function chooseHospital(id: string) {
  try { localStorage.setItem(PICK, id) } catch { /* private window */ }
  window.dispatchEvent(new Event('hospital-changed'))
}

/* ---------- shapes the server sends ---------- */
/** A passage chosen for a second review, as the second reviewer sees it: no AI answer and no first decision. */
export interface SecondItem {
  hospital_id: string; hospital: string; key: string; doc_type: string; page: number | null; quote: string; boxes?: number[][]; check: string
  doc: { file_id: number; has_images: boolean; doc_type: 'CHNA' | 'IS' | '990'; original: string; kind: string }; text: string; part?: string
  mine: { decision: string; domain?: string; mechanism?: string } | null
}
export const roleName = (role: string) => (role === 'admin' ? 'administrator' : role === 'second' ? 'second reviewer' : 'reviewer')
export interface User { id: number; name: string; email: string; role: 'admin' | 'reviewer' | 'second' }
export interface Me { user: User | null; setup_needed: boolean; has_key: boolean; resumed: number; models: Record<string, string>
  /** The mock version: the stand-in answers in place of the AI model, on invented hospitals. */
  mock?: boolean; /** The mock is running inside the page. */ standalone?: boolean; people?: { id: number; name: string; role: string }[] }
export interface SampleSet { id: string; title: string; description: string; added: boolean; hospitals: { id: string; name: string; state: string }[]
  files: { name: string; note: string; as: { hospital: string; doc_type: string }[]; url?: string }[] }
export interface DocRow { document_id: number; file_id: number; doc_type: string; filename: string; kind: string; bytes: number; pages: number; status: string; source: string; source_url: string; read_from_image: number; tables: number; used_by: number }
export interface RunRow { id: number; hospital_id: string; hospital?: string; kind: string; status: 'queued' | 'running' | 'waiting' | 'done' | 'failed' | 'stopped'; stage: string; done: number; total: number; spent: number; error: string; queued: number; started: number | null; finished: number | null; codebook_version: number | null }
export interface HospitalRow {
  id: string; name: string; state: string; setting: string; beds: number; system_name: string; created: number
  documents: DocRow[]; run: RunRow | null
  summary: { findings: number; automatic: number; waiting: number; reviewed: number; needs: number; connected: number; codebook_version: number; behind: boolean; at: number } | null
}
export interface Note { id: number; hospital_id: string; finding_key: string; text: string; discuss: number; resolved: number; by_name: string; at: number; hospital?: string; passage?: { quote: string; domain: string; mechanism: string; doc_type: string; page: number } | null }
export interface FieldChange { field: string; before: string; after: string }
export interface Diff { from: number; to: number; added: { id: string; name: string }[]; removed: { id: string; name: string }[]; changed: { id: string; name: string; fields: FieldChange[] }[]; mechanisms: { id: string; name: string; fields: FieldChange[] }[] }
export interface Version { version: number; note: string; at: number; by: string | null; hospitals: number; domains: number; changes: Diff | null }
export interface Impact { current: number; per_page_usd: number; hospitals: { hospital_id: string; hospital: string; coded_under: number; domains: string[]; pages: Record<string, number[]>; page_count: number; all_pages: number; estimate_usd: number }[] }
export interface Suggestion { id: number; domain: string; field: 'exclude' | 'include' | 'definition'; draft: string; reason: string; origin?: 'review' | 'disagreement'; based_on: { id: string; quote: string; decision: string; moved_to: string; hospital: string }[] }
export interface Trial { pages: { hospital_id: string; hospital: string; doc_type: string; page: number; before: string[]; after: string[]; gained: string[]; lost: string[] }[]; usd: number; gained: number; lost: number }
export interface SheetResult { filename: string; human_lines: number; tool_lines: number; counts: Record<string, number>; found_share: number | null; exact_share: number | null
  lines: { doc: string; domain: string; mechanism: string; evidence: string; location: string; confidence: string; result: string; tool_location: string }[]
  only_tool: { doc: string; domain: string; mechanism: string; location: string; confidence: string }[] }
export interface Agreement { both: number; agree_share: number | null; kappa: number | null; by_domain: { domain: string; both: number; agree: number; kappa: number | null }[]
  differences: { hospital_id: string; hospital: string; key: string; quote: string; domain: string; first_code: string; second_code: string }[]
  /** Passages chosen for a second review, and how many of them the second reviewer has still to decide. */
  chosen: number; waiting: number }
export interface Across {
  hospitals: { id: string; name: string; state: string; setting: string; beds: number; needs: number; connected: number; findings: number; accepted: number; waiting: number; automatic: number; statuses: Record<string, number>; codebook_version: number }[]
  domains: { id: string; name: string; named: number; planned: number; acting: number; any: number; gap: number; mechanisms: Record<string, number>; named_share: number; planned_share: number }[]
  cells: Record<string, { named: boolean; planned: boolean; acting: boolean; mechanisms: string[]; passages: number }>
  states: Record<string, number>; settings: Record<string, number>; thread_status: Record<string, number>; mechanisms: { id: string; name: string }[]
}
export interface SearchResult { total: number; shown: number; results: { hospital_id: string; hospital: string; key: string; quote: string; domain: string; mechanism: string; doc_type: string; page: number; score: number; final: string; route: string }[] }
export interface Answer { answer: string; cannot_answer: boolean; table: { head: string[]; rows: string[][] }; quotes: { hospital: string; document: string; page: string; quote: string }[]; usd: number }
export interface Costs { total_usd: number; calls: number; cap_usd: number | null; per_hospital_usd: number | null; hospitals_measured: number; per_page_usd: number | null
  by_task: { task: string; model: string; usd: number; calls: number }[]; by_hospital: { hospital_id: string; hospital: string; usd: number; calls: number }[]
  by_day: { day: string; usd: number; calls: number }[]; projection: { hospitals: number; usd: number | null; batch_usd: number | null } }
export interface Shown { doc_type: string; page: number; domain: string; mechanism: string; quote: string; score: number; check: string }
export interface Comparison { model: string; main_model: string; at: number; pages: number; usd: number; both: Shown[]; only_main: Shown[]; only_other: Shown[]; not_found: { main: number; other: number } }
export interface Alerts { slack_webhook: string; smtp_host: string; smtp_port: string; smtp_user: string; email_from: string; email_to: string; on_finish: boolean
  /** Who is emailed when a run fails or stops at the spending cap, and when a run finishes: people by id, and other addresses. */
  problem_people: number[]; problem_extra: string; finish_people: number[]; finish_extra: string
  /** Optional, off by default: things for administrators to do after a run. */
  on_admin: boolean; admin_people: number[]; admin_extra: string }
export interface Features { page_gate: boolean; argue_against: boolean; neighbour_pages: boolean; stronger_pass: boolean; verify_gaps: boolean
  community_needs: 'leave_out' | 'own_category' | 'priority'; batch: boolean; repeat_decisions: boolean; blind_check: boolean; feedback_check: boolean; adaptive_audit: boolean }
export interface AppSettings { cap_usd: number | null; vision_mode: 'needed' | 'all' | 'off'; auto_start: boolean; alerts: Partial<Alerts>; smtp_password_set: boolean; has_key: boolean; spent_usd: number
  features: Features; coding_model: string; coding_models: Record<string, string>; strongest: string }
/** One change that came from a person's feedback. */
export interface Effect { kind: 'decision' | 'wording' | 'code_added' | 'code_removed' | 'codebook' | 'restore'; at: number; who: string; text: string; origin: string; origin_text: string; can_delete: boolean
  hospital_id?: string; hospital?: string; key?: string; decision?: string; quote?: string; note?: string; domain?: string; field?: string; before?: string; after?: string; version?: number
  /** Where the change acts: a field of one code, or the worked examples and bar of one domain. */
  where?: string
  /** A review decision: whether the AI is still given it as a lesson. */
  used?: boolean; waiting?: boolean; was?: { domain?: string; mechanism?: string }; now?: { domain?: string | null; mechanism?: string | null } }
/** One test of waiting feedback: held-out passages classified with the trusted feedback and with the new feedback. */
export interface FeedbackCheck { at: number; reason: string; pending: number; tested: number; trusted_score: number | null; candidate_score: number | null
  verdict: 'merged' | 'held_back' | 'too_few' | 'used_anyway' | 'nothing'; usd: number; note?: string; who?: string }
export interface FeedbackPage {
  changes: { effects: Effect[]; totals: Record<string, number>; bars: { domain: string; bar: number }[]; original_version: number
    restore_point: { at: number; version_before: number; version: number; original: number; by: string } | null }
  unsure: { passages: number; sent: number; reasons: { reason: string; count: number; share: number; hospitals: number }[] }
  audit: { groups: { group: string; label: string; reviewed: number; kept: number; corrected: number; rejected: number; kept_share: number | null }[]
    audit: { on: boolean; base: number; by_domain: { domain: string; share: number; moved: 'up' | 'down' }[] } }
  checker: { on: boolean; pending: number; last: FeedbackCheck | null; history: FeedbackCheck[] }
  blind: { on: boolean; accepted: { n: number; same: number; other_code: number; not_a_finding: number }; rejected: { n: number; found: number; confirmed: number }; enough: boolean }
}
export interface Stability { runs: number; pages: number; findings: number; stable: number; stable_share: number | null; unstable_accepted: number; usd: number; model: string
  confidence: { stable: number | null; unstable: number | null }
  unstable: { doc_type: string; page: number; domain: string; mechanism: string; quote: string; in_runs: number; of: number; confidence: number; accepted: boolean }[] }
export interface Pilot { by: string; picked: number; to_run: number; estimate_usd: number | null; per_group: number; seed: number
  groups: { group: string; hospitals: number; run: number; picked: { id: string; name: string; run: boolean }[] }[] }
export interface SharedText { hospital_id: string; hospital: string; system: string; doc_type: string; sentences: number; shared: number; share: number | null; with: string[]; one_file: boolean; examples_shared: string[]; examples_own: string[] }
export interface Measures {
  declined: { total: number; kinds: { kind: string; label: string; count: number; share: number; examples: { hospital: string; need: string; reason: string }[] }[] }
  prior: { hospitals: { hospital_id: string; hospital: string; actions: number; measured: number; still_priority: number }[]; reporting: number; actions: number; measured: number }
  voiced: { domain: string; hospitals: number }[]
  gaps: { confirmed: number; found: number; no_document: number }
  community_setting: string
  shared: { rows: SharedText[]; systems: number }
}
export interface Flag { domain: string; name: string; checked: number; disagreed: number; share: number; drafted: boolean; examples: { quote: string; reason: string; hospital: string }[] }
export interface AuditRow { id: number; at: number; who: string; action: string; hospital_id: string; detail: string }
export interface PromptLine { text: string; from: 'rules' | 'definition' | 'hand' | 'review' | 'head' }
export type Verdict = { decision?: 'accept' | 'reject' | 'edit'; domain?: string; mechanism?: string; note?: string; pass?: 1 | 2; via?: 'thumb' }

export const api = {
  kind: 'http' as const,
  me: () => get<Me>('/me'),
  setup: (b: { name: string; email: string; password: string }) => call<{ user: User }>('POST', '/setup', b),
  login: (b: { email: string; password: string }) => call<{ user: User }>('POST', '/login', b),
  logout: () => call('POST', '/logout'),
  /** The mock has no passwords: work as another person. */
  switchTo: (userId: number) => call<{ user: User }>('POST', '/login', { user_id: userId }),
  samples: () => get<SampleSet[]>('/samples'),
  addSample: (id: string) => call<{ files: { filename: string; hospital_id?: string; doc_type?: string; duplicate?: boolean; note?: string; error?: string }[]; runs: number[]; auto_start: boolean; has_key: boolean }>('POST', `/samples/${id}`),
  users: () => get<(User & { created: number })[]>('/users'),
  addUser: (b: { name: string; email: string; password: string; role: string }) => call('POST', '/users', b),
  changeUser: (id: number, b: { role?: string; password?: string }) => call('PATCH', `/users/${id}`, b),
  deleteUser: (id: number) => call('DELETE', `/users/${id}`),

  hospitals: () => get<HospitalRow[]>('/hospitals'),
  changeHospital: (id: string, b: Partial<Pick<HospitalRow, 'name' | 'state' | 'setting' | 'beds' | 'system_name'>>) => call('PATCH', `/hospitals/${id}`, b),
  deleteHospital: (id: string) => call('DELETE', `/hospitals/${id}`),
  upload: (files: { file: File; path: string }[], hospitalId = '') => {
    const form = new FormData()
    files.forEach((f) => { form.append('files', f.file, f.file.name); form.append('paths', f.path) })
    if (hospitalId) form.append('hospital_id', hospitalId)
    return call<{ files: { filename: string; hospital_id?: string; doc_type?: string; duplicate?: boolean; note?: string; error?: string }[]; runs: number[]; auto_start: boolean; has_key: boolean }>('POST', '/upload', form)
  },
  fetchUrl: (b: { url: string; hospital_id?: string; doc_type?: string }) => call<{ links?: { url: string; label: string }[]; file?: { filename: string; hospital_id: string; doc_type: string }; runs?: number[] }>('POST', '/fetch', b),
  changeDocument: (id: number, b: { doc_type?: string; hospital_id?: string }) => call('PATCH', `/documents/${id}`, b),
  deleteDocument: (id: number) => call('DELETE', `/documents/${id}`),

  runs: () => get<{ runs: RunRow[]; active: number }>('/runs'),
  start: (id: string) => call<{ run: number }>('POST', `/hospitals/${id}/run`),
  stop: (runId: number) => call('POST', `/runs/${runId}/stop`),
  /** The record of the hospital that is open. Rejects with status 404 when there is none yet. */
  run: (id?: string) => {
    const which = id ?? currentHospital()
    return which ? get<Run>(`/run/${which}`) : Promise.reject(new ApiError('No hospital is open.', 404))
  },
  pageUrl: (fileId: number, page: number) => (inPage ? inPage.pageUrl(fileId, page) : `/api/page/${fileId}/${page}`),

  decide: (hospital: string, key: string, v: Verdict) => call('PUT', `/hospitals/${hospital}/decisions/${key}`, v),
  undecide: (hospital: string, key: string, second = false) => call('DELETE', `/hospitals/${hospital}/decisions/${key}${second ? '?pass=2' : ''}`),
  second: (hospital: string) => get<{ chosen: string[]; decided: string[] }>(`/hospitals/${hospital}/second`),
  sendSecond: (hospital: string, key: string) => call('POST', `/hospitals/${hospital}/second/${key}`),
  unsendSecond: (hospital: string, key: string) => call('DELETE', `/hospitals/${hospital}/second/${key}`),
  secondQueue: () => get<{ items: SecondItem[] }>('/second'),
  secondRandom: (share: number, hospital?: string) => call<{ chosen: number }>('POST', '/second/random', { share, hospital_id: hospital }),
  agreement: () => get<Agreement>('/agreement'),
  report: (s: { hospital_id: string; state: string; setting: string }) => get<{ data: ReportData; text: ReportText | null }>(`/report?hospital_id=${encodeURIComponent(s.hospital_id)}&state=${encodeURIComponent(s.state)}&setting=${encodeURIComponent(s.setting)}`),
  writeReport: (s: { hospital_id: string; state: string; setting: string }) => call<ReportText>('POST', '/report/write', s),
  codebookOriginal: () => get<{ version: number; codebook: Codebook }>('/codebook/original'),
  addNote: (hospital: string, b: { key: string; text: string; discuss: boolean }) => call('POST', `/hospitals/${hospital}/notes`, b),
  resolveNote: (id: number, resolved: boolean) => call('PATCH', `/notes/${id}`, { resolved }),
  discuss: () => get<Note[]>('/discuss'),
  audit: (limit = 300) => get<AuditRow[]>(`/audit?limit=${limit}`),

  codebook: (version?: number) => get<Codebook>(`/codebook${qs({ version })}`),
  versions: () => get<Version[]>('/codebook/versions'),
  saveCodebook: (codebook: Codebook, note: string) => call<{ version: number; changes: Diff }>('PUT', '/codebook', { codebook, note }),
  impact: () => get<Impact>('/codebook/impact'),
  recode: (hospital_ids: string[]) => call<{ runs: number[] }>('POST', '/codebook/recode', { hospital_ids }),
  suggestions: () => get<{ open: Suggestion[]; by_domain: Record<string, { decided: number; rejected: number }>; flags: Flag[] }>('/codebook/suggestions'),
  suggest: (domain: string, origin: 'review' | 'disagreement' = 'review') => call<{ id?: number; error?: string; usd?: number }>('POST', '/codebook/suggest', { domain, origin }),
  feedback: () => get<FeedbackPage>('/feedback'),
  removeEffect: (e: Effect) => call<{ ok: boolean; version?: number }>('POST', '/feedback/remove', e),
  feedbackLesson: (hospital: string, key: string, used: boolean) => call('POST', '/feedback/lesson', { hospital_id: hospital, key, used }),
  feedbackEdit: (domain: string, field: string, text: string) => call<{ ok: boolean; version: number }>('POST', '/feedback/edit', { domain, field, text }),
  feedbackCheck: () => call<FeedbackCheck>('POST', '/feedback/check'),
  feedbackUse: () => call('POST', '/feedback/check/use'),
  feedbackRestore: (undo = false) => call<{ ok: boolean; version: number }>('POST', '/feedback/restore', { undo }),
  stability: (hospital: string) => get<Stability | null>(`/hospitals/${hospital}/stability`),
  startStability: (hospital: string, pages: number, repeats: number) => call<{ runs: number[] }>('POST', `/hospitals/${hospital}/stability`, { pages, repeats }),
  pilot: (perGroup: number, seed: number) => get<Pilot>(`/pilot?per_group=${perGroup}&seed=${seed}`),
  startPilot: (hospital_ids: string[]) => call<{ runs: number[] }>('POST', '/pilot', { hospital_ids }),
  measures: () => get<Measures>('/measures'),
  settle: (id: number, action: 'accept' | 'dismiss', draft?: string) => call<{ version?: number }>('POST', `/codebook/suggestions/${id}`, { action, draft }),
  tryPreview: (domain: object, pages: number) => call<{ pages: { hospital_id: string; doc_type: string; page: number }[]; estimate_usd: number }>('POST', '/codebook/try', { domain, pages, preview: true }),
  tryDefinition: (domain: object, pages: number) => call<Trial>('POST', '/codebook/try', { domain, pages }),
  prompt: () => get<{ lines: PromptLine[]; version: number; examples: number }>('/prompt'),

  uploadSheet: (hospital: string, file: File) => { const f = new FormData(); f.append('file', file, file.name); return call<{ lines: number }>('POST', `/hospitals/${hospital}/human`, f) },
  sheet: (hospital: string) => get<SheetResult | null>(`/hospitals/${hospital}/human`),
  dropSheet: (hospital: string) => call('DELETE', `/hospitals/${hospital}/human`),

  across: () => get<Across>('/across'),
  search: (o: { q?: string; domain?: string; mechanism?: string; hospital?: string; doc?: string; status?: string }) => get<SearchResult>(`/search${qs(o)}`),
  exportUrl: (name: 'codes' | 'passages' | 'needs' | 'history' | 'prior', hospital?: string) => `/api/export/${name}.csv${qs({ hospital })}`,
  ask: (question: string) => call<Answer>('POST', '/ask', { question }),
  questions: () => get<{ id: number; at: number; question: string; answer: Answer; by_name: string; usd: number }[]>('/questions'),

  costs: (hospitals = 460) => get<Costs>(`/costs?hospitals=${hospitals}`),
  compare: (hospital: string, model: string, pages: number) => call<{ run: number }>('POST', `/hospitals/${hospital}/compare`, { model, pages }),
  compared: (hospital: string) => get<Comparison[]>(`/hospitals/${hospital}/compare`),
  settings: () => get<AppSettings>('/settings'),
  saveSettings: (b: Partial<AppSettings>) => call('PUT', '/settings', b),
  testAlert: () => call<Record<string, string>>('POST', '/settings/test-alert'),
}

/** Load data for a page. `reload()` asks again; the page also reloads when another hospital is opened. */
export function useData<T>(load: () => Promise<T>, deps: unknown[] = []): { data?: T; error?: string; status?: number; reload: () => void } {
  const [state, set] = useState<{ data?: T; error?: string; status?: number }>({})
  const [tick, setTick] = useState(0)
  const loader = useRef(load)
  loader.current = load
  useEffect(() => {
    let live = true
    loader.current().then(
      (data) => live && set({ data }),
      (e) => live && set({ error: e instanceof Error ? e.message : String(e), status: e instanceof ApiError ? e.status : 0 }),
    )
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tick, ...deps])
  useEffect(() => {
    const again = () => { set({}); setTick((t) => t + 1) }
    window.addEventListener('hospital-changed', again)
    return () => window.removeEventListener('hospital-changed', again)
  }, [])
  const reload = useCallback(() => setTick((t) => t + 1), [])
  return { ...state, reload }
}

/** Ask again every few seconds while `on` is true. Used for runs in progress. */
export function usePoll(fn: () => void, on: boolean, ms = 1500) {
  const f = useRef(fn)
  f.current = fn
  useEffect(() => {
    if (!on) return
    const t = setInterval(() => f.current(), ms)
    return () => clearInterval(t)
  }, [on, ms])
}
