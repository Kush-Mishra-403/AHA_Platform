import { CircleStop, FileUp, FolderUp, Globe, Info, Pencil, Play, RotateCw, Shuffle, Trash2 } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { type DocRow, type HospitalRow, type SampleSet, api, chooseHospital, useData } from '../api'
import type { Doc, Page } from '../api/types'
import { useApp } from '../components/Shell'
import { PageHead, Seg, fmt, tipProps } from '../components/ui'
import { Flip, reducedMotion } from '../lib/motion'

const NAMES: Record<string, string> = { CHNA: 'Community health needs assessment', IS: 'Implementation strategy', '990': 'Form 990' }
const KIND: Record<string, string> = { pdf: 'PDF', word: 'Word', powerpoint: 'PowerPoint', text: 'Text', web: 'Web page' }
const size = (n: number) => (n > 1_000_000 ? (n / 1_000_000).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1000)) + ' KB')
type Picked = { file: File; path: string }

/** Every file in what was dropped, with its path, going down into folders. */
async function dropped(items: DataTransferItemList): Promise<Picked[]> {
  const out: Picked[] = []
  const walk = (entry: any, prefix: string): Promise<void> => new Promise((done) => {
    if (entry.isFile) entry.file((file: File) => { out.push({ file, path: prefix + file.name }); done() }, () => done())
    else if (entry.isDirectory) {
      const reader = entry.createReader()
      const batch = () => reader.readEntries(async (list: any[]) => {
        if (!list.length) return done()
        await Promise.all(list.map((e) => walk(e, `${prefix}${entry.name}/`)))
        batch()                                         // a folder is read in batches
      }, () => done())
      batch()
    } else done()
  })
  const entries = [...items].map((i) => (i as any).webkitGetAsEntry?.()).filter(Boolean)
  await Promise.all(entries.map((e) => walk(e, '')))
  return out
}

function DropZone({ onFiles, busy }: { onFiles: (f: Picked[]) => void; busy: boolean }) {
  const [over, setOver] = useState(false)
  const files = useRef<HTMLInputElement>(null), folder = useRef<HTMLInputElement>(null)
  const take = (list: FileList | null) => { if (list?.length) onFiles([...list].map((f) => ({ file: f, path: (f as any).webkitRelativePath || f.name }))) }
  return (
    <div className={`drop ${over ? 'over' : ''}`} data-tour="up-drop"
      onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
      onDrop={async (e) => { e.preventDefault(); setOver(false); onFiles(await dropped(e.dataTransfer.items)) }}>
      <FileUp />
      <div>
        <b>{busy ? 'Uploading…' : 'Drop a folder or files here. The run starts by itself.'}</b>
        <span>PDF, Word, PowerPoint, text or a saved web page. A name like <code>3_17_CHNA.pdf</code> files it under hospital 3_17 as its needs assessment. Other names work too: the tool reads the first pages to tell what it is.</span>
      </div>
      <div className="row">
        <button className="btn primary" disabled={busy} onClick={() => folder.current?.click()}><FolderUp />Choose a folder</button>
        <button className="btn" disabled={busy} onClick={() => files.current?.click()}>Choose files</button>
      </div>
      <input ref={files} type="file" multiple hidden accept=".pdf,.docx,.pptx,.txt,.htm,.html" onChange={(e) => { take(e.target.files); e.target.value = '' }} />
      <input ref={folder} type="file" multiple hidden {...({ webkitdirectory: '', directory: '' } as object)} onChange={(e) => { take(e.target.files); e.target.value = '' }} />
    </div>
  )
}

function FromWeb({ hospitals, onDone }: { hospitals: HospitalRow[]; onDone: (msg: string) => void }) {
  const [url, setUrl] = useState('')
  const [hospital, setHospital] = useState('')
  const [kind, setKind] = useState('')
  const [links, setLinks] = useState<{ url: string; label: string }[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const go = (address: string) => {
    setBusy(true); setError('')
    api.fetchUrl({ url: address, hospital_id: hospital, doc_type: kind }).then((r) => {
      setBusy(false)
      if (r.links) return setLinks(r.links)
      setLinks(null); setUrl('')
      onDone(`${r.file!.filename} was fetched and filed under hospital ${r.file!.hospital_id} as ${NAMES[r.file!.doc_type] ?? 'a document to sort'}.`)
    }, (e) => { setBusy(false); setError(e.message) })
  }
  return (
    <section className="card card-pad" data-tour="up-web">
      <h2><Globe size={18} /> Or fetch from a web address</h2>
      <p className="sub">Paste the address of a report, or of the hospital page that links to it. A page is searched for PDF links to pick from.</p>
      <form className="row mt" onSubmit={(e) => { e.preventDefault(); if (url.trim()) go(url.trim()) }}>
        <input className="grow-input" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://hospital.org/community-benefit" aria-label="Web address" />
        <select value={hospital} onChange={(e) => setHospital(e.target.value)} aria-label="Hospital">
          <option value="">New hospital</option>{hospitals.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
        </select>
        <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Kind of document">
          <option value="">Tell from the file</option>{Object.entries(NAMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <button className="btn primary" disabled={busy || !url.trim()}>{busy ? 'Fetching…' : 'Fetch'}</button>
      </form>
      {error && <div className="note warn mt">{error}</div>}
      {links && (
        <div className="mt">
          <b>{links.length} PDF links on that page. Pick the one to fetch:</b>
          <ul className="link-list">{links.map((l) => <li key={l.url}><button className="link-btn" onClick={() => go(l.url)}>{l.label}</button><span className="muted small"> {l.url}</span></li>)}</ul>
        </div>
      )}
    </section>
  )
}

const kindOf = (p: Page) => (p.decision === 'KEEP' && !p.gated ? 'keep' : p.reason === 'appendix' ? 'appendix' : 'skip')

function PageMap({ doc }: { doc: Doc }) {
  const [order, setOrder] = useState<'page' | 'decision'>('page')
  const [open, setOpen] = useState<number | null>(null)
  const strip = useRef<HTMLDivElement>(null)
  const flip = useRef<ReturnType<typeof Flip.getState> | null>(null)
  const rank = { keep: 0, skip: 1, appendix: 2 }
  const pages = order === 'page' ? doc.pages : [...doc.pages].sort((a, b) => rank[kindOf(a)] - rank[kindOf(b)] || a.no - b.no)
  const kept = doc.pages.filter((p) => p.decision === 'KEEP' && !p.gated).length
  const seen = (p: Page) => doc.page_info?.[String(p.no)]
  const why = (p: Page) => (p.gated ? 'Set aside: the cheap first reading found nothing to classify' : p.decision === 'KEEP' ? 'Read by the AI' : p.reason === 'appendix' ? 'Appendix: left out' : `Skipped: ${p.reason}`) + (seen(p)?.ocr ? ' · words read from the page picture' : '') + (seen(p)?.tables ? ` · ${seen(p)!.tables} table${seen(p)!.tables > 1 ? 's' : ''} written out` : '')
  const page = doc.pages.find((p) => p.no === open)
  const fromImage = doc.pages.filter((p) => seen(p)?.ocr).length
  const change = (v: 'page' | 'decision') => { if (strip.current && !reducedMotion()) flip.current = Flip.getState(strip.current.children); setOrder(v) }
  useLayoutEffect(() => { if (flip.current) { Flip.from(flip.current, { duration: 0.6, ease: 'power3.inOut', stagger: 0.012 }); flip.current = null } }, [order])
  return (
    <section className="card card-pad" data-tour={`up-map-${doc.doc_type}`}>
      <div className="row between">
        <div>
          <h2>{NAMES[doc.doc_type]}</h2>
          <p className="sub"><code>{doc.original}</code> · {doc.pages.length} pages · {kept} read by the AI · {doc.pages.length - kept} left out
            {doc.anatomy.appendix.start && <> · appendices start on page {doc.anatomy.appendix.start}</>}
            {fromImage > 0 && <> · {fromImage} read from the page picture</>}</p>
        </div>
        <Seg value={order} onChange={change} options={[{ value: 'page', label: 'Page order' }, { value: 'decision', label: 'Grouped' }]} />
      </div>
      <div className="strip mt" ref={strip}>
        {pages.map((p) => (
          <button key={p.no} data-flip-id={`${doc.doc_type}-${p.no}`} className={`pg ${kindOf(p)} ${seen(p)?.ocr ? 'img' : ''} ${open === p.no ? 'sel' : ''}`}
            aria-label={`Page ${p.no}. ${why(p)}`} {...tipProps(`Page ${p.no} · ${p.words} words · ${why(p)}`)} onClick={() => setOpen(open === p.no ? null : p.no)}>{p.no}</button>
        ))}
      </div>
      {page && (
        <div className="grid cols-2 mt">
          <div>
            <div className="row" style={{ marginBottom: 8 }}><b>Page {page.no}: what the tool read</b><span className={`badge ${page.decision === 'KEEP' ? 'info' : ''}`}>{why(page)}</span></div>
            <div className="paper">{page.text || '(nothing readable)'}</div>
          </div>
          {doc.has_images && <div><div className="row" style={{ marginBottom: 8 }}><b>The page as published</b></div><div className="page-frame"><div className="page-sheet"><img src={api.pageUrl(doc.file_id, page.no)} alt={`Page ${page.no}`} /></div></div></div>}
        </div>
      )}
    </section>
  )
}

function HospitalCard({ h, open, refresh }: { h: HospitalRow; open: boolean; refresh: () => void }) {
  const { me } = useApp()
  const [edit, setEdit] = useState(false)
  const [form, setForm] = useState({ name: h.name, state: h.state, setting: h.setting, beds: h.beds, system_name: h.system_name ?? '' })
  const [error, setError] = useState('')
  const run = h.run
  const active = run && (run.status === 'queued' || run.status === 'running' || run.status === 'waiting')
  const act = (p: Promise<unknown>) => p.then(refresh, (e) => setError(e.message))
  const ready = h.documents.some((d) => d.doc_type === 'CHNA' || d.doc_type === 'IS')
  const unsorted = (d: DocRow) => d.doc_type.startsWith('UNSORTED')
  return (
    <section className={`card hcard ${open ? 'open' : ''}`}>
      <div className="card-pad row between">
        <div>
          <h2>{h.name} <span className="muted small">{h.id}</span></h2>
          <p className="sub">{[h.state, h.setting, h.beds ? `${h.beds} beds` : '', h.system_name].filter(Boolean).join(' · ') || 'State, setting and beds not set yet'}
            {h.summary && <> · {h.summary.findings} passages, {h.summary.waiting} waiting for a person{h.summary.behind && <> · <span className="badge warn">coded under codebook v{h.summary.codebook_version}</span></>}</>}</p>
        </div>
        <div className="row">
          {!open && h.summary && <button className="btn sm" onClick={() => chooseHospital(h.id)}>Open</button>}
          <button className="btn sm" onClick={() => setEdit(!edit)}><Pencil />Details</button>
          {active
            ? <button className="btn sm bad" onClick={() => act(api.stop(run!.id))}><CircleStop />Stop</button>
            : <button className="btn sm primary" disabled={!ready || !me.has_key} onClick={() => act(api.start(h.id))}>{h.summary ? <><RotateCw />Run again</> : <><Play />Run</>}</button>}
          {me.user!.role === 'admin' && !active && <button className="btn sm bad" aria-label={`Delete ${h.name}`} onClick={() => { if (window.confirm(`Delete ${h.name}, its runs and its review decisions? The stored files stay.`)) act(api.deleteHospital(h.id)) }}><Trash2 /></button>}
        </div>
      </div>
      {edit && (
        <form className="card-pad editor-row" onSubmit={(e) => { e.preventDefault(); act(api.changeHospital(h.id, form)).then(() => setEdit(false)) }}>
          <label className="field">Name<input type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label className="field">State<input type="text" maxLength={2} value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value.toUpperCase() })} placeholder="MI" /></label>
          <label className="field">Setting<select value={form.setting} onChange={(e) => setForm({ ...form, setting: e.target.value })}><option value="">Not set</option><option>Rural</option><option>Urban</option></select></label>
          <label className="field">Beds<input type="number" min={0} value={form.beds} onChange={(e) => setForm({ ...form, beds: Number(e.target.value) })} /></label>
          <label className="field">Health system, if any<input type="text" value={form.system_name} onChange={(e) => setForm({ ...form, system_name: e.target.value })} placeholder="The same name for sister hospitals" /></label>
          <button className="btn primary">Save</button>
        </form>
      )}
      {run && (active || run.status === 'failed' || run.status === 'stopped') && (
        <div className="card-pad runline">
          <div className="row between"><b>{run.status === 'queued' ? (run.stage.startsWith('The batch') ? run.stage : 'Waiting for its turn') : run.stage}{run.total > 0 && run.status === 'running' ? `: ${run.done} of ${run.total}` : ''}</b>
            <span className="muted small">{fmt.usd(run.spent)} so far</span></div>
          {active && run.status !== 'waiting' && <div className="progress mt"><i style={{ width: run.total ? `${(run.done / run.total) * 100}%` : run.status === 'running' ? '8%' : '0%' }} /></div>}
          {run.status === 'waiting' && <div className="note mt"><Info />The pages were sent to the model provider as one batch, at half price. Answers usually come back within the hour and always within a day. The run finishes by itself; nothing needs to stay open.</div>}
          {run.status === 'failed' && <div className="note warn mt"><Info />{run.error} Answers already paid for are kept, so running again costs only what was not reached.</div>}
        </div>
      )}
      {error && <div className="card-pad"><div className="note warn">{error}</div></div>}
      <div className="scroll-x"><table className="tbl">
        <thead><tr><th>File</th><th>Kind of document</th><th>Format</th><th className="num">Pages</th><th className="num">Read from picture</th><th className="num">Tables</th><th /></tr></thead>
        <tbody>{h.documents.map((d) => (
          <tr key={d.document_id}>
            <td><code>{d.filename}</code> <span className="muted small">{size(d.bytes)}</span>{d.used_by > 1 && <> <span className="badge info" title="The same file is filed in more than one place. It is stored and read once.">shared ×{d.used_by}</span></>}
              {d.source_url && <small className="src-line">from {d.source_url}</small>}</td>
            <td>{unsorted(d)
              ? <select defaultValue="" onChange={(e) => e.target.value && act(api.changeDocument(d.document_id, { doc_type: e.target.value }))} aria-label="Choose the kind of document"><option value="">Choose…</option>{Object.entries(NAMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
              : NAMES[d.doc_type]}</td>
            <td>{KIND[d.kind]}</td>
            <td className="num">{d.pages || <span className="muted">not read yet</span>}</td>
            <td className="num">{d.read_from_image || ''}</td><td className="num">{d.tables || ''}</td>
            <td>{!active && <button className="btn sm" aria-label={`Remove ${d.filename}`} onClick={() => act(api.deleteDocument(d.document_id))}><Trash2 /></button>}</td>
          </tr>
        ))}</tbody>
      </table></div>
    </section>
  )
}

/** A few hospitals at random from every sample group, so a test is not skewed to one kind of hospital. */
function PilotCard({ refresh }: { refresh: () => void }) {
  const { hospitals, me } = useApp()
  const [open, setOpen] = useState(false)
  const [per, setPer] = useState(3)
  const [seed, setSeed] = useState(1)
  const [message, setMessage] = useState('')
  const pilot = useData(() => (open ? api.pilot(per, seed) : Promise.resolve(null)), [open, per, seed, hospitals.length, hospitals.filter((h) => h.summary).length])
  const p = pilot.data
  const todo = p ? p.groups.flatMap((g) => g.picked.filter((x) => !x.run).map((x) => x.id)) : []
  const start = () => api.startPilot(todo).then((r) => { setMessage(`${r.runs.length} run${r.runs.length === 1 ? '' : 's'} started.`); refresh() }, (e) => setMessage(e.message))
  return (
    <section className="card card-pad" data-tour="up-pilot">
      <div className="row between">
        <div><h2><Shuffle size={18} /> A pilot across the sample groups</h2>
          <p className="sub">Pick a few hospitals at random from every group, and run only those. A test on a pilot like this is not skewed to one kind of hospital.</p></div>
        <button className="btn sm" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? 'Hide' : 'Choose a pilot'}</button>
      </div>
      {open && p && (<>
        <div className="row mt">
          <label className="field inline">From each group<select value={per} onChange={(e) => setPer(Number(e.target.value))}>{[1, 2, 3, 5].map((n) => <option key={n}>{n}</option>)}</select></label>
          <button className="btn sm" onClick={() => setSeed(seed + 1)}><Shuffle />Draw again</button>
          <span className="muted small">Grouped by {p.by}. Draw {p.seed}: the same draw always picks the same hospitals.</span>
        </div>
        <div className="pilot mt">{p.groups.map((g) => (
          <div key={g.group}><b>{g.group}</b> <span className="muted small">{g.hospitals} hospital{g.hospitals === 1 ? '' : 's'}, {g.run} run</span>
            <div className="chips" style={{ marginTop: 6 }}>{g.picked.map((x) => <span key={x.id} className={`chip ${x.run ? 'done' : ''}`} title={x.run ? 'Already run' : 'Not run yet'}>{x.name}{x.run ? ' ✓' : ''}</span>)}</div></div>
        ))}</div>
        <div className="row mt">
          <button className="btn primary" disabled={!todo.length || !me.has_key} onClick={start}><Play />Run the {todo.length} not yet run{p.estimate_usd ? `, about ${fmt.usd(p.estimate_usd)}` : ''}</button>
          {!todo.length && <span className="muted small">Every hospital in this draw has been run.</span>}
        </div>
        {message && <div className="note mt"><Info />{message}</div>}
      </>)}
    </section>
  )
}

/** The mock only: folders of invented documents, added with one press in place of an upload. */
function Samples({ sets, busy, onAdd }: { sets: SampleSet[]; busy: boolean; onAdd: (s: SampleSet) => void }) {
  return (
    <section className="card card-pad" data-tour="up-samples">
      <h2>Sample folders</h2>
      <p className="sub">Invented documents that stand in for an upload. Adding a folder files its documents and starts the run, exactly as dropping the folder would.</p>
      <div className="samples mt">
        {sets.map((s) => (
          <div className="sample" key={s.id}>
            <div><b>{s.title}</b><p className="sub">{s.description}</p>
              <ul className="plain small">{s.files.map((f) => <li key={f.name}><code>{f.name}</code> <span className="muted">{f.note}{f.url ? `, from ${f.url}` : ''}</span></li>)}</ul></div>
            {s.added ? <span className="badge ok">Added</span> : <button className="btn primary sm" disabled={busy} onClick={() => onAdd(s)}><FolderUp />Add this folder</button>}
          </div>
        ))}
      </div>
    </section>
  )
}

export default function Upload() {
  const { hospitals, hospital, refresh, me } = useApp()
  const { data: sets, reload: reloadSets } = useData(() => (me.mock ? api.samples() : Promise.resolve([] as SampleSet[])), [hospitals.length])
  const addSample = (s: SampleSet) => {
    setBusy(true); setMessage(''); setResults(null)
    api.addSample(s.id).then((r) => { setBusy(false); setResults(r); reloadSets(); refresh(); if (s.hospitals[0]) chooseHospital(s.hospitals[0].id) }, (e) => { setBusy(false); setMessage(e.message) })
  }
  const { data: run } = useData(() => api.run(), [hospital?.summary?.at])
  const [busy, setBusy] = useState(false)
  const [results, setResults] = useState<Awaited<ReturnType<typeof api.upload>> | null>(null)
  const [message, setMessage] = useState('')

  const send = (files: Picked[]) => {
    const wanted = files.filter((f) => /\.(pdf|docx|pptx|txt|html?)$/i.test(f.file.name))
    if (!wanted.length) return setMessage('None of those files is a kind the tool reads.')
    setBusy(true); setMessage(''); setResults(null)
    api.upload(wanted).then((r) => { setBusy(false); setResults(r); refresh() }, (e) => { setBusy(false); setMessage(e.message) })
  }

  return (
    <>
      <PageHead tour="up-head" title="Upload and runs" lede="Add a hospital's documents and the run starts by itself: each file is filed, read page by page, classified, checked, and scored. Progress shows here as it happens." />
      <div className="stack">
        <DropZone onFiles={send} busy={busy} />
        <FromWeb hospitals={hospitals} onDone={(m) => { setMessage(m); refresh() }} />
        {message && <div className="note warn"><Info />{message}</div>}
        {results && (
          <div className="note" data-tour="up-result"><Info />
            <span>
              {results.files.filter((f) => !f.error).length} file{results.files.filter((f) => !f.error).length === 1 ? '' : 's'} filed.{' '}
              {results.runs.length > 0 ? `${results.runs.length} run${results.runs.length > 1 ? 's' : ''} started.` : results.has_key ? (results.auto_start ? '' : 'Runs are set to start by hand: press Run.') : 'No run started: the server has no model key.'}
              {results.files.some((f) => f.duplicate) && <> {results.files.filter((f) => f.duplicate).length} had been uploaded before and were not stored twice.</>}
              {results.files.filter((f) => f.error || f.note).map((f) => <span key={f.filename} className="block"><b>{f.filename}:</b> {f.error ?? f.note}</span>)}
            </span>
          </div>
        )}
        {me.mock && sets && sets.length > 0 && <Samples sets={sets} busy={busy} onAdd={addSample} />}
        {hospitals.length > 1 && <PilotCard refresh={refresh} />}

        <div data-tour="up-hospitals" className="stack">
          {hospitals.length === 0 && <div className="empty"><b>No hospitals yet</b>Drop a folder above to begin.{!me.has_key && ' The server has no model key, so files will be stored but not run.'}</div>}
          {hospitals.map((h) => <HospitalCard key={h.id} h={h} open={h.id === hospital?.id} refresh={refresh} />)}
        </div>

        {run && hospital && (
          <>
            <div className="legend" data-tour="up-legend">
              <b>{hospital.name}: every page</b>
              <span><i className="sq" style={{ background: 'var(--plan)' }} />Read by the AI</span>
              <span><i className="sq img-key" />Words read from the page picture</span>
              <span><i className="sq" style={{ border: '1px solid var(--line-2)' }} />Skipped (cover, contents, almost no text{run.gated_pages ? ', or set aside by the first reading' : ''})</span>
              <span><i className="sq" style={{ background: 'var(--sunken)', border: '1px solid var(--line-2)' }} />Appendix, or the other half of a combined file</span>
            </div>
            {run.combined_file !== 'none' && <div className="note"><Info />The needs assessment and the strategy are the same file. {run.combined_file === 'split' ? 'It was read once and split where the strategy chapter begins.' : 'No separate strategy chapter was found, so its pages were classified once and its plans were read from the whole file.'}</div>}
            {run.documents.filter((d) => d.doc_type !== '990').map((d) => <PageMap key={d.doc_type} doc={d} />)}
          </>
        )}
      </div>
    </>
  )
}
