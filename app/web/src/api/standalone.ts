// The shareable mock: one HTML file with no server behind it. The server itself runs inside the page:
// the same Python code as the live version, compiled to WebAssembly by Pyodide, with the stand-in in place
// of the AI model and a small database of invented hospitals. Every page of the app talks to it through
// `request`, exactly as it would talk to a server over the network.
import BOOT from './standalone_boot.py?raw'

const PYODIDE = 'https://cdn.jsdelivr.net/pyodide/v0.28.3/full/'
type Step = { run: number; stage: string; done: number; total: number }
type Row = Record<string, any>

let py: any
let handle: (method: string, path: string, body: string, form: string) => string
let pumpAll: () => string
const pictures = new Map<string, string>()
/** Runs that have finished inside the page and are being shown step by step, so a person can watch them. */
const playing = new Map<number, { steps: Step[]; from: number; ms: number; spent: number; before: Row | null }>()
let pumpDue = false

const script = (src: string) => new Promise<void>((done, fail) => {
  const s = document.createElement('script')
  s.src = src
  s.onload = () => done()
  s.onerror = () => fail(new Error('The Python runtime could not be fetched. This file needs an internet connection when it opens.'))
  document.head.appendChild(s)
})

export async function start(step: (text: string) => void) {
  step('Fetching the Python runtime')
  await script(PYODIDE + 'pyodide.js')
  py = await (window as any).loadPyodide({ indexURL: PYODIDE })
  await py.loadPackage('sqlite3')
  step('Unpacking the server and the hospitals')
  const packed = atob(document.getElementById('ct-bundle')?.textContent?.trim() ?? '')
  if (!packed) throw new Error('This file has no data in it. Build it with mock/build/build_demo.py.')
  const bytes = new Uint8Array(packed.length)
  for (let i = 0; i < packed.length; i++) bytes[i] = packed.charCodeAt(i)
  py.unpackArchive(bytes, 'zip', { extractDir: '/srv' })
  step('Starting the server inside this page')
  await new Promise((r) => setTimeout(r, 30))
  py.runPython(BOOT)
  handle = py.globals.get('handle')
  pumpAll = py.globals.get('pump')
  document.addEventListener('click', download, true)
  ;(window as any).commonThreadMock = { ask, pump }      // for looking inside from the browser console
}

const b64 = (file: File) => new Promise<string>((done) => {
  const reader = new FileReader()
  reader.onload = () => done(String(reader.result).split(',')[1] ?? '')
  reader.readAsDataURL(file)
})

function ask(method: string, path: string, body = '', form = '') {
  const out = JSON.parse(handle(method, path, body, form)) as { status: number; type: string; text: string }
  return { ...out, data: out.type.includes('json') ? JSON.parse(out.text) : null }
}

/** Queued hospitals are run here, to the end, a moment after the request that queued them has been answered. */
function pump() {
  pumpDue = false
  const listed = ask('GET', '/api/hospitals').data
  if (!Array.isArray(listed)) return                   // a second reviewer is signed in: only an administrator starts runs
  const before = new Map<string, Row>((listed as Row[]).map((h) => [h.id, h]))
  const { runs, steps } = JSON.parse(pumpAll()) as { runs: number[]; steps: Step[] }
  const rows = new Map<number, Row>((ask('GET', '/api/runs').data.runs as Row[]).map((r) => [r.id, r]))
  let from = performance.now()
  for (const id of runs) {
    const mine = steps.filter((s) => s.run === id)
    const ms = Math.min(9000, Math.max(2600, mine.length * 70))
    const row = rows.get(id)
    playing.set(id, { steps: mine, from, ms, spent: row?.spent ?? 0, before: row ? before.get(row.hospital_id) ?? null : null })
    from += ms
  }
}

/** While a finished run is being played back, show it as running. */
function shown(row: Row): Row {
  const p = playing.get(row.id)
  if (!p) return row
  const at = (performance.now() - p.from) / p.ms
  if (at >= 1) { playing.delete(row.id); return row }
  if (at < 0 || !p.steps.length) return { ...row, status: 'queued', stage: 'Waiting', done: 0, total: 0, spent: 0, finished: null }
  const s = p.steps[Math.min(p.steps.length - 1, Math.floor(at * p.steps.length))]
  return { ...row, status: 'running', stage: s.stage, done: s.done, total: s.total, spent: p.spent * at, finished: null }
}

function dress(path: string, data: any) {
  if (!playing.size || !data) return data
  if (path.startsWith('/runs')) {
    const runs = (data.runs as Row[]).map(shown)
    return { runs, active: runs.filter((r) => r.status === 'queued' || r.status === 'running').length }
  }
  if (path === '/hospitals') {
    return (data as Row[]).map((h) => {
      if (!h.run || !playing.has(h.run.id)) return h
      const before = playing.get(h.run.id)!.before
      const run = shown(h.run)
      return run === h.run ? h : { ...h, run, summary: before?.summary ?? null }
    })
  }
  return data
}

export async function request(method: string, path: string, body?: unknown): Promise<{ ok: boolean; status: number; data: any }> {
  let json = '', form = ''
  if (body instanceof FormData) {
    const fields: [string, string][] = [], files: { field: string; name: string; b64: string }[] = []
    for (const [key, value] of body.entries()) {
      if (typeof value === 'string') fields.push([key, value])
      else files.push({ field: key, name: value.name, b64: await b64(value) })
    }
    form = JSON.stringify({ fields, files })
  } else if (body !== undefined) json = JSON.stringify(body)
  const out = ask(method, '/api' + path, json, form)
  if (method !== 'GET' && !pumpDue) { pumpDue = true; setTimeout(pump, 60) }
  if (method === 'POST' && /^\/runs\/\d+\/stop$/.test(path)) playing.delete(Number(path.split('/')[2]))
  return { ok: out.status < 400, status: out.status, data: method === 'GET' ? dress(path, out.data) : out.data }
}

/** A page picture, read from the files inside the page. */
export function pageUrl(fileId: number, page: number): string {
  const key = `${fileId}/p${page}.png`
  if (!pictures.has(key)) {
    try {
      pictures.set(key, URL.createObjectURL(new Blob([py.FS.readFile(`/srv/data/pages/${key}`)], { type: 'image/png' })))
    } catch { pictures.set(key, '') }
  }
  return pictures.get(key)!
}

/** A link to an export would go to the server. Here the file is made inside the page and handed over. */
function download(e: MouseEvent) {
  const link = (e.target as Element | null)?.closest?.('a[href*="/api/export/"]') as HTMLAnchorElement | null
  if (!link) return
  e.preventDefault()
  const path = link.href.slice(link.href.indexOf('/api/export/'))
  const out = ask('GET', path)
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([out.text], { type: 'text/csv' }))
  a.download = path.split('/').pop()!.split('?')[0]
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
