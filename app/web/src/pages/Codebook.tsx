import { Check, FlaskConical, Info, Pencil, Plus, RotateCw, Sparkles, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { type Suggestion, type Trial, type Version, api, useData } from '../api'
import type { Candidate, Codebook as Book } from '../api/types'
import { useApp } from '../components/Shell'
import { Failed, Loading, PageHead, fmt } from '../components/ui'
import { useView } from '../components/Hub'

type Domain = Book['domains'][number]
interface Fields { name: string; definition: string; include: string; exclude: string; cues: string }
const slug = (name: string) => name.toLowerCase().replace(/[^a-z]+/g, '_').replace(/^_|_$/g, '')
const when = (t: number) => new Date(t * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

/** The four boxes for one domain, with a way to try the wording on real pages before saving it. */
function Editor({ start, isNew, onSave, onCancel, onTry }: { start: Fields; isNew?: boolean; onSave: (f: Fields) => void; onCancel: () => void; onTry: (f: Fields) => void }) {
  const [f, setF] = useState(start)
  const box = (key: keyof Fields, label: string, hint: string, rows = 3) => (
    <label className="field">{label}
      <textarea rows={rows} value={f[key]} placeholder={hint} onChange={(e) => setF({ ...f, [key]: e.target.value })} />
    </label>
  )
  const ok = f.definition.trim() && (!isNew || f.name.trim())
  return (
    <div className="editor">
      {isNew && <label className="field">Name<input type="text" value={f.name} placeholder="For example: Dental care" onChange={(e) => setF({ ...f, name: e.target.value })} autoFocus /></label>}
      {box('definition', 'Definition', 'One or two sentences, written so a person and the AI would apply it the same way', 2)}
      <div className="grid cols-2">
        {box('include', 'Counts', 'What should be classified here')}
        {box('exclude', 'Does not count', 'What looks similar but belongs elsewhere, or nowhere')}
      </div>
      {box('cues', 'Words that usually signal it (separated by commas)', 'dental, dentist, oral health', 1)}
      <div className="row">
        <button className="btn sm primary" disabled={!ok} onClick={() => onSave(f)}><Check />Keep this change</button>
        <button className="btn sm" disabled={!ok} onClick={() => onTry(f)}><FlaskConical />Try it on real pages first</button>
        <button className="btn sm" onClick={onCancel}>Cancel</button>
        <span className="muted small">Kept changes are saved together as one new version.</span>
      </div>
    </div>
  )
}

function TrialPanel({ domain, onClose }: { domain: Domain; onClose: () => void }) {
  const [pages, setPages] = useState(6)
  const preview = useData(() => api.tryPreview(domain, pages), [pages, domain.definition, domain.include, domain.exclude])
  const [result, setResult] = useState<Trial | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const go = () => { setBusy(true); setError(''); api.tryDefinition(domain, pages).then((r) => { setResult(r); setBusy(false) }, (e) => { setError(e.message); setBusy(false) }) }
  return (
    <div className="trial">
      <div className="row between"><h3><FlaskConical size={16} /> Try "{domain.name}" on real pages</h3><button className="btn sm" onClick={onClose}><X />Close</button></div>
      <p className="sub">The AI classifies a few pages with your draft in place of the saved wording. Nothing is saved, and no hospital's results change.</p>
      {!result && (
        <div className="row mt">
          <label className="field inline">Pages<select value={pages} onChange={(e) => setPages(Number(e.target.value))}>{[3, 6, 10, 15].map((n) => <option key={n}>{n}</option>)}</select></label>
          <span className="muted">{preview.data ? `${preview.data.pages.length} pages that mention it were found. About ${fmt.usd(preview.data.estimate_usd)}.` : 'Finding pages…'}</span>
          <button className="btn primary sm" disabled={busy || !preview.data?.pages.length} onClick={go}>{busy ? 'Trying…' : 'Run the trial'}</button>
        </div>
      )}
      {preview.data && !preview.data.pages.length && <div className="note mt"><Info />No page that has been read mentions this domain's signal words, so there is nothing to try it on. Add signal words, or run more hospitals.</div>}
      {error && <div className="note warn mt">{error}</div>}
      {result && (
        <>
          <div className="row mt"><span className="badge good">{result.gained} passages gained</span><span className="badge warn">{result.lost} lost</span><span className="muted small">Cost {fmt.usd(result.usd)}</span></div>
          <table className="tbl mt">
            <thead><tr><th>Page</th><th>With the saved wording</th><th>With your draft</th></tr></thead>
            <tbody>{result.pages.map((p) => (
              <tr key={p.hospital_id + p.doc_type + p.page}>
                <td style={{ whiteSpace: 'nowrap' }}>{p.hospital}<small className="src-line">{p.doc_type} p. {p.page}</small></td>
                <td className="small">{p.before.length ? p.before.map((q) => <span key={q} className={`ev ${p.lost.includes(q) ? 'lost' : ''}`}>"{q}"</span>) : <span className="muted">Nothing in this domain</span>}</td>
                <td className="small">{p.after.length ? p.after.map((q) => <span key={q} className={`ev ${p.gained.includes(q) ? 'gained' : ''}`}>"{q}"</span>) : <span className="muted">Nothing in this domain</span>}</td>
              </tr>
            ))}</tbody>
          </table>
        </>
      )}
    </div>
  )
}

function Changes({ v }: { v: Version }) {
  const c = v.changes
  if (!c) return <p className="sub">The starting codebook.</p>
  return (
    <div className="changes">
      {c.added.map((d) => <p key={d.id}><span className="badge good">Added</span> {d.name}</p>)}
      {c.removed.map((d) => <p key={d.id}><span className="badge bad">Removed</span> {d.name}</p>)}
      {[...c.changed, ...c.mechanisms].map((d) => (
        <div key={d.id}><p><span className="badge info">Changed</span> <b>{d.name}</b></p>
          {d.fields.map((f) => <div className="diff" key={f.field}><small>{f.field === 'exclude' ? 'Does not count' : f.field === 'include' ? 'Counts' : f.field}</small><del>{f.before || '(empty)'}</del><ins>{f.after || '(empty)'}</ins></div>)}
        </div>
      ))}
    </div>
  )
}

export default function Codebook() {
  const view = useView<'codebook' | 'original' | 'suggestions' | 'versions' | 'policy'>('codebook', ['codebook', 'original', 'suggestions', 'versions', 'policy'])
  const { hospital, refresh, me } = useApp()
  const admin = me.user?.role !== 'second'          // reviewers and administrators change the codebook
  const book = useData(() => api.codebook())
  const versions = useData(() => api.versions())
  const impact = useData(() => api.impact())
  const sugg = useData(() => api.suggestions())
  const original = useData(() => api.codebookOriginal(), [book.data?.version])
  const [dismissed, setDismissed] = useState<Set<string>>(new Set())
  const run = useData(() => api.run(), [hospital?.summary?.at])
  const [draft, setDraft] = useState<Book | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [trying, setTrying] = useState<Domain | null>(null)
  const [note, setNote] = useState('')
  const [message, setMessage] = useState<{ text: string; bad?: boolean } | null>(null)
  const [asking, setAsking] = useState('')
  const [picked, setPicked] = useState<Set<string>>(new Set())
  if (book.error) return <Failed error={book.error} />
  if (!book.data) return <Loading />

  const saved = book.data
  const now = draft ?? saved
  const changed = draft ? now.domains.filter((d) => { const o = saved.domains.find((x) => x.id === d.id); return !o || JSON.stringify(o) !== JSON.stringify(d) }) : []
  const removed = draft ? saved.domains.filter((d) => !now.domains.some((x) => x.id === d.id)) : []
  const dirty = changed.length + removed.length > 0
  const reloadAll = () => { book.reload(); versions.reload(); impact.reload(); sugg.reload(); refresh() }
  const say = (text: string, bad = false) => setMessage({ text, bad })

  const toDomain = (f: Fields, base?: Domain): Domain => ({
    ...(base ?? { id: slug(f.name), source: 'Written by hand' }), name: (base?.name ?? f.name).trim(), definition: f.definition.trim(),
    include: f.include.trim(), exclude: f.exclude.trim(), cues: f.cues.split(',').map((c) => c.trim().toLowerCase()).filter(Boolean),
  } as Domain)
  const keep = (d: Domain) => {
    const exists = now.domains.some((x) => x.id === d.id)
    setDraft({ ...now, domains: exists ? now.domains.map((x) => (x.id === d.id ? d : x)) : [...now.domains, d] })
    setEditing(null)
  }
  const save = () => api.saveCodebook(now, note).then((r) => {
    setDraft(null); setNote(''); reloadAll()
    say(`Saved as version ${r.version}. The AI is given the new wording from the next run on. Hospitals already run keep their results until you re-code them below.`)
  }, (e) => say(e.message, true))
  const addCandidate = (c: Candidate) => keep({ id: slug(c.name), name: c.name, definition: c.definition, include: '', exclude: '', cues: c.name.toLowerCase().split(/[^a-z]+/).filter((w) => w.length > 3), source: 'Suggested by the AI' } as Domain)
  const suggest = (id: string, origin: 'review' | 'disagreement' = 'review') => { setAsking(id); api.suggest(id, origin).then((r) => { setAsking(''); r.error ? say(r.error, true) : (sugg.reload(), say('A suggestion is ready below the list of domains.')) }, (e) => { setAsking(''); say(e.message, true) }) }
  const settle = (s: Suggestion, action: 'accept' | 'dismiss', text?: string) => api.settle(s.id, action, text).then((r) => {
    reloadAll(); if (r.version) say(`The sentence was added and saved as version ${r.version}.`)
  }, (e) => say(e.message, true))
  const recode = () => api.recode([...picked]).then((r) => { setPicked(new Set()); refresh(); say(`${r.runs.length} re-coding run${r.runs.length === 1 ? '' : 's'} started. Progress is on the Upload and runs page.`) }, (e) => say(e.message, true))

  const all = (run.data?.codebook.candidates ?? []).filter((c) => !dismissed.has(c.name))
  const candidates = all.filter((c) => c.kind !== 'change' && !now.domains.some((d) => d.name.toLowerCase() === c.name.toLowerCase()))
  const changes = all.filter((c) => c.kind === 'change' && now.domains.some((d) => d.id === c.existing_domain))
  const first = original.data?.codebook
  const since = (d: Domain) => { const o = first?.domains.find((x) => x.id === d.id); return !first ? '' : !o ? 'New since the original' : (['name', 'definition', 'include', 'exclude'] as const).some((k) => (o[k] ?? '') !== (d[k] ?? '')) ? 'Changed since the original' : '' }
  const fold = (c: Candidate, text: string) => {
    const target = saved.domains.find((d) => d.id === c.existing_domain)!
    const next = { ...saved, domains: saved.domains.map((d) => d.id === target.id ? { ...d, include: [d.include, text.trim()].filter(Boolean).join(' ') } : d) }
    api.saveCodebook(next, `Suggested domain ${c.name} added to what counts in ${target.name}`).then((r) => { reloadAll(); say(`Added to what counts in ${target.name}, as version ${r.version}. No new code was made.`) }, (e) => say(e.message, true))
  }
  const fieldsOf = (d: Domain): Fields => ({ name: d.name, definition: d.definition, include: d.include, exclude: d.exclude, cues: (d.cues ?? []).join(', ') })
  const behind = impact.data?.hospitals ?? []
  const total = behind.filter((h) => picked.has(h.hospital_id)).reduce((n, h) => n + h.estimate_usd, 0)

  return (
    <>
      <PageHead tour="code-head" title={HEAD[view].title} lede={HEAD[view].lede}>
        <span className="badge">Version {saved.version}</span>
      </PageHead>

      {message && <div className={`note ${message.bad ? 'warn' : ''}`} style={{ marginBottom: 20 }}><Info /><span>{message.text}</span></div>}

      {dirty && (
        <div className="draft-bar" data-tour="code-draft">
          <b>Unsaved changes</b>
          <span>{changed.length} domain{changed.length === 1 ? '' : 's'} changed or added{removed.length ? `, ${removed.length} removed` : ''}.</span>
          <input className="grow-input" type="text" value={note} onChange={(e) => setNote(e.target.value)} placeholder="What changed, in a few words (optional)" aria-label="Note for this version" />
          <button className="btn sm primary" onClick={save}><Check />Save as version {saved.version + 1}</button>
          <button className="btn sm bad" onClick={() => { setDraft(null); setEditing(null) }}><Trash2 />Discard</button>
        </div>
      )}

      {view === 'versions' && versions.data && (
        <section className="card" data-tour="code-history">
          <div className="card-pad"><h2>Version history</h2><p className="sub">What changed in each version, who saved it, and how many hospitals were coded under it.</p></div>
          <table className="tbl">
            <thead><tr><th>Version</th><th>Saved</th><th>What changed</th><th className="num">Hospitals coded under it</th></tr></thead>
            <tbody>{versions.data.map((v) => (
              <tr key={v.version}><td><b>v{v.version}</b>{v.version === saved.version && <> <span className="badge good">current</span></>}<small className="src-line">{v.domains} domains</small></td>
                <td style={{ whiteSpace: 'nowrap' }}>{when(v.at)}<small className="src-line">{v.by ?? 'installation'}{v.note && ` · ${v.note}`}</small></td>
                <td><Changes v={v} /></td><td className="num">{v.hospitals}</td></tr>
            ))}</tbody>
          </table>
        </section>
      )}

      {view === 'codebook' && trying && <section className="card card-pad" style={{ marginBottom: 20 }}><TrialPanel domain={trying} onClose={() => setTrying(null)} /></section>}

      {view === 'codebook' && <section data-tour="code-domains" className="card">
        <div className="card-pad row between">
          <div><h2>Domains</h2><p className="sub">What a passage is about. {now.domains.length} domains. One passage can belong to several. "From review" counts the passages reviewers have decided in each domain.</p></div>
          {admin && <button className="btn primary" onClick={() => setEditing('new')} data-tour="code-new"><Plus />Add a domain</button>}
        </div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr><th>Domain</th><th>Definition</th><th>Counts</th><th>Does not count</th><th>From review</th><th /></tr></thead>
          <tbody>
            {now.domains.map((d) => {
              const was = saved.domains.find((x) => x.id === d.id)
              const state = !was ? 'new' : JSON.stringify(was) !== JSON.stringify(d) ? 'edited' : ''
              const fb = sugg.data?.by_domain[d.id]
              if (editing === d.id) return (
                <tr key={d.id} className="draft"><td><b>{d.name}</b></td><td colSpan={5}>
                  <Editor start={fieldsOf(d)} onCancel={() => setEditing(null)} onSave={(f) => keep(toDomain(f, d))} onTry={(f) => setTrying(toDomain(f, d))} />
                </td></tr>
              )
              return (
                <tr key={d.id} className={state ? 'draft' : ''}>
                  <td style={{ minWidth: 170 }}><b>{d.name}</b>{state && <> <span className="badge info">{state === 'new' ? 'New' : 'Edited'}</span></>}{!state && since(d) && <> <span className="badge warn">{since(d)}</span></>}<small className="src-line">{d.source}</small>
                    {d.mechanisms && <small className="src-line">Only as: {d.mechanisms.map((m) => now.mechanisms.find((x) => x.id === m)?.name ?? m).join(', ')}</small>}</td>
                  <td>{d.definition}
                    {d.by_mechanism && <details className="by-mech"><summary>Definition in each mechanism, and search terms</summary>
                      <dl className="dl">{Object.entries(d.by_mechanism).flatMap(([m, text]) => [<dt key={m}>{now.mechanisms.find((x) => x.id === m)?.pilot_name ?? m}</dt>, <dd key={m + 'd'}>{text}</dd>])}
                        {d.search_terms && d.search_terms.length > 0 && <><dt>Search terms</dt><dd>{d.search_terms.join(', ')}</dd></>}</dl></details>}</td><td className="small">{d.include || <span className="muted">Not written yet</span>}</td><td className="small muted">{d.exclude || 'Not written yet'}</td>
                  <td className="small" style={{ whiteSpace: 'nowrap' }}>{fb ? <>{fb.decided} decided<br />{fb.rejected} rejected or moved</> : <span className="muted">None yet</span>}
                    {admin && fb && fb.rejected >= 2 && <button className="btn sm mt-s" disabled={asking === d.id} onClick={() => suggest(d.id)} title="The AI reads the rejected passages and drafts one sentence that would have prevented them. About one cent."><Sparkles />{asking === d.id ? 'Drafting…' : 'Suggest wording'}</button>}</td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    {admin && <button className="btn sm" aria-label={`Edit ${d.name}`} onClick={() => setEditing(d.id)}><Pencil />Edit</button>}
                    {state === 'new' && <button className="btn sm" aria-label={`Remove ${d.name}`} onClick={() => setDraft({ ...now, domains: now.domains.filter((x) => x.id !== d.id) })}><X /></button>}
                  </td>
                </tr>
              )
            })}
            {editing === 'new' && (
              <tr className="draft"><td><b>New domain</b></td><td colSpan={5}>
                <Editor isNew start={{ name: '', definition: '', include: '', exclude: '', cues: '' }} onCancel={() => setEditing(null)}
                  onSave={(f) => now.domains.some((d) => d.id === slug(f.name)) ? say(`There is already a domain called "${f.name}".`, true) : keep(toDomain(f))} onTry={(f) => setTrying(toDomain(f))} />
              </td></tr>
            )}
          </tbody>
        </table></div>
      </section>}

      {view === 'original' && (first ? <OriginalBook book={first} version={original.data!.version} current={saved} /> : <Loading />)}

      {view === 'suggestions' && <div className="split-head" data-tour="code-changes"><h2>Changes to existing codes</h2>
        <p className="sub">The AI is given the complete codebook. Where a subject is already covered, or nearly, it suggests a change to that code, never a second code for the same thing.</p></div>}

      {view === 'suggestions' && changes.length > 0 && (
        <section className="card mt" data-tour="code-folds">
          <div className="card-pad"><h2><Sparkles size={18} /> Subjects an existing code already covers</h2><p className="sub">Passages no code caught, on a subject an existing code covers. Accepting adds the sentence to what counts for that code and saves a new version. No new code is made.</p></div>
          <div className="card-pad cand-grid" style={{ paddingTop: 0 }}>
            {changes.map((c, i) => <FoldCard key={`${c.existing_domain}-${i}`} c={c} target={saved.domains.find((d) => d.id === c.existing_domain)!} onAccept={(text) => fold(c, text)} onDismiss={() => setDismissed(new Set([...dismissed, c.name]))} />)}
          </div>
        </section>
      )}

      {view === 'suggestions' && (sugg.data?.open.length ?? 0) > 0 && (
        <section className="card mt" data-tour="code-wording">
          <div className="card-pad"><h2><Sparkles size={18} /> Wording the AI suggests</h2><p className="sub">Changes to the wording of existing codes, drafted by the AI from passages reviewers rejected or moved, or from passages two models read differently. Accepting adds the sentence and saves a new version.</p></div>
          <div className="card-pad cand-grid" style={{ paddingTop: 0 }}>
            {sugg.data!.open.map((s) => <SuggestionCard key={s.id} s={s} name={saved.domains.find((d) => d.id === s.domain)?.name ?? s.domain} onSettle={settle} />)}
          </div>
        </section>
      )}

      {view === 'suggestions' && (sugg.data?.flags.length ?? 0) > 0 && (
        <section className="card mt" data-tour="code-flags">
          <div className="card-pad"><h2><Info size={18} /> Definitions two models read differently</h2>
            <p className="sub">In these domains the second model disagreed with the first on a large share of the passages it checked. That usually means the definition can be read two ways. The AI can draft one sentence to settle it, for you to accept, change or dismiss.</p></div>
          <div className="scroll-x"><table className="tbl">
            <thead><tr><th>Domain</th><th className="num">Checked by both</th><th className="num">Disputed</th><th>A disputed passage, and the second model's objection</th><th /></tr></thead>
            <tbody>{sugg.data!.flags.map((fl) => (
              <tr key={fl.domain}><td style={{ minWidth: 170 }}><b>{fl.name}</b></td><td className="num">{fl.checked}</td><td className="num">{fl.disagreed} ({fmt.pct(fl.share)})</td>
                <td className="small">{fl.examples[0] && <>"{fl.examples[0].quote}" <span className="muted">{fl.examples[0].reason}</span></>}</td>
                <td style={{ whiteSpace: 'nowrap' }}>{fl.drafted ? <span className="badge good">A draft is waiting above</span>
                  : <button className="btn sm" disabled={asking === fl.domain} onClick={() => suggest(fl.domain, 'disagreement')}><Sparkles />{asking === fl.domain ? 'Drafting…' : 'Draft a clearer sentence'}</button>}</td></tr>
            ))}</tbody>
          </table></div>
        </section>
      )}

      {view === 'suggestions' && !changes.length && !(sugg.data?.open.length) && !(sugg.data?.flags.length) && <div className="empty mt">No change to an existing code is suggested right now.</div>}

      {view === 'suggestions' && <div className="split-head mt-l"><h2>New codes</h2>
        <p className="sub">Only for subjects no existing code covers. Each says why the close codes do not fit.</p></div>}
      {view === 'suggestions' && <section className="card mt" data-tour="code-suggest">
        <div className="card-pad">
          <h2>New codes the AI suggests{hospital ? `, from ${hospital.name}` : ''}</h2>
          <p className="sub">While classifying, the AI sets aside passages no domain covers, groups them, and names each group. This is the concept-induction method of LLooM. Nothing joins the codebook unless you add it.</p>
        </div>
        {candidates.length === 0
          ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty">{run.data ? 'No new code is suggested for this hospital: every subject found is already covered by a code.' : 'Open a hospital that has been run to see its suggestions.'}</div></div>
          : <div className="card-pad cand-grid" style={{ paddingTop: 0 }}>
            {candidates.map((c) => (
              <article key={c.name} className="cand">
                <div className="row between"><h3>{c.name}</h3><span className="badge">{c.support} passage{c.support > 1 ? 's' : ''}</span></div>
                <p className="sub">{c.definition}</p>
                <p className="small muted" style={{ marginTop: 6 }}>Why no domain fits: {c.why_no_code_fits}</p>
                {c.passages.slice(0, 2).map((p) => <blockquote key={p.id} className="quote sm">{p.text} <span className="muted">({p.doc_type} p. {p.page})</span></blockquote>)}
                <div className="row" style={{ marginTop: 12 }}><button className="btn sm primary" onClick={() => addCandidate(c)}><Plus />Add as a domain</button></div>
              </article>
            ))}
          </div>}
      </section>}

      {view === 'codebook' && <section data-tour="code-mech" className="card mt-l">
        <div className="card-pad"><h2>Mechanisms</h2><p className="sub">How the hospital is involved. Every classified passage has one domain and one mechanism.</p></div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr><th>Mechanism</th><th>Rule</th><th>Typical wording</th><th>Does not count</th></tr></thead>
          <tbody>{now.mechanisms.map((m) => <tr key={m.id}><td style={{ minWidth: 150 }}><b>{m.name}</b><small className="src-line">Pilot sheet: {m.pilot_name}</small></td><td>{m.definition}</td><td className="small">{m.evidence}</td><td className="small muted">{m.not}</td></tr>)}</tbody>
        </table></div>
      </section>}

      {view === 'codebook' && now.activities && now.activities.length > 0 && (
        <section data-tour="code-activities" className="card mt-l">
          <div className="card-pad"><h2>Activity types</h2><p className="sub">What kind of activity a passage describes. Every passage in which the hospital runs, funds or partners on something gets one. A passage that only names a priority gets none.</p></div>
          <div className="scroll-x"><table className="tbl">
            <thead><tr><th>Activity type</th><th>Definition</th><th>Examples</th></tr></thead>
            <tbody>{now.activities.map((a) => <tr key={a.id}><td style={{ minWidth: 150 }}><b>{a.name}</b></td><td>{a.definition}</td><td className="small">{a.examples.slice(0, 3).join('. ')}.</td></tr>)}</tbody>
          </table></div>
        </section>
      )}

      {view === 'versions' && <section className="card mt-l" data-tour="code-recode">
        <div className="card-pad"><h2><RotateCw size={18} /> Hospitals coded under an older version</h2>
          <p className="sub">A new version does not change results already produced. Choose which hospitals to bring up to version {saved.version}: only the pages that mention a changed domain are read again. A review decision follows its passage when the passage is found again.</p></div>
        {behind.length === 0
          ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty">Every hospital that has been run was coded under the current version.</div></div>
          : <>
            <table className="tbl">
              <thead><tr><th style={{ width: 40 }} /><th>Hospital</th><th>Coded under</th><th>Domains that changed since</th><th className="num">Pages to read again</th><th className="num">Estimate</th></tr></thead>
              <tbody>{behind.map((h) => (
                <tr key={h.hospital_id}>
                  <td><input type="checkbox" aria-label={`Re-code ${h.hospital}`} disabled={!h.page_count} checked={picked.has(h.hospital_id)} onChange={(e) => { const n = new Set(picked); e.target.checked ? n.add(h.hospital_id) : n.delete(h.hospital_id); setPicked(n) }} /></td>
                  <td><b>{h.hospital}</b></td><td>v{h.coded_under}</td><td className="small">{h.domains.join(', ')}</td>
                  <td className="num">{h.page_count} of {h.all_pages}</td><td className="num">{h.page_count ? fmt.usd(h.estimate_usd) : <span className="muted">nothing to do</span>}</td>
                </tr>
              ))}</tbody>
            </table>
            <div className="card-pad row"><button className="btn primary" disabled={!picked.size} onClick={recode}><RotateCw />Re-code {picked.size || ''} selected{picked.size ? `, about ${fmt.usd(total)}` : ''}</button>
              <span className="muted small">Nothing is re-coded unless you select it. See what the AI is given on the <Link to="/feedback">Human feedback loop</Link> page.</span></div>
          </>}
      </section>}

      {view === 'policy' && <section data-tour="code-policy" className="card card-pad">
        <h2>Coding policy</h2>
        <p className="sub">Six decisions about hard cases. The AI is given them with every page, so they apply everywhere in the same way.</p>
        <ul className="list">{now.policy.map((p) => <li key={p}>{p}</li>)}</ul>
      </section>}
    </>
  )
}

function SuggestionCard({ s, name, onSettle }: { s: Suggestion; name: string; onSettle: (s: Suggestion, a: 'accept' | 'dismiss', text?: string) => void }) {
  const [text, setText] = useState(s.draft)
  const label = s.field === 'exclude' ? 'Does not count' : s.field === 'include' ? 'Counts' : 'Definition'
  return (
    <article className="cand">
      <div className="row between"><h3>{name}</h3><span className="badge info">Add to "{label}"</span></div>
      <textarea className="mt" rows={3} value={text} onChange={(e) => setText(e.target.value)} aria-label="The suggested sentence" />
      <p className="small muted" style={{ marginTop: 6 }}>{s.reason}</p>
      {s.based_on.slice(0, 3).map((b) => <blockquote key={b.id} className="quote sm">{b.quote} <span className="muted">({b.hospital}; {b.decision === 'reject' ? 'rejected' : b.moved_to ? `moved to ${b.moved_to}` : 'accepted'})</span></blockquote>)}
      <div className="row" style={{ marginTop: 12 }}>
        <button className="btn sm primary" disabled={!text.trim()} onClick={() => onSettle(s, 'accept', text)}><Check />Accept and save</button>
        <button className="btn sm" onClick={() => onSettle(s, 'dismiss')}><X />Dismiss</button>
      </div>
    </article>
  )
}

const HEAD: Record<string, { title: string; lede: string }> = {
  codebook: { title: 'Current codebook', lede: 'The codebook the AI is given now. Change a domain, add one, try the wording on real pages, then save. Each save is a new version. A mark shows what differs from the original.' },
  original: { title: 'Original codebook', lede: 'The codebook as the team wrote it, before any change from feedback. It is kept as it was, to compare against and to restore.' },
  suggestions: { title: 'AI suggestions', lede: 'What the AI suggests, in two groups kept apart: changes to codes that already exist, and new codes for subjects no code covers. Nothing changes until a person accepts it.' },
  versions: { title: 'Versions', lede: 'Every saved version, what changed in it and who saved it, and the hospitals coded under an older version.' },
  policy: { title: 'Coding policy', lede: 'Decisions about hard cases, given to the AI with every page.' },
}

/** The codebook as the team wrote it, read-only, with each domain marked where the current one differs. */
function OriginalBook({ book, version, current }: { book: Book; version: number; current: Book }) {
  const differs = (d: Domain) => { const c = current.domains.find((x) => x.id === d.id); return !c ? 'Removed since' : (['name', 'definition', 'include', 'exclude'] as const).some((k) => (c[k] ?? '') !== (d[k] ?? '')) ? 'Changed since' : '' }
  return (
    <>
      <section className="card" data-tour="code-original">
        <div className="card-pad"><h2>Domains, as written (version {version})</h2><p className="sub">{book.domains.length} domains. Read-only. Where the current codebook differs, the domain is marked.</p></div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr><th>Domain</th><th>Definition</th><th>Counts</th><th>Does not count</th></tr></thead>
          <tbody>{book.domains.map((d) => (
            <tr key={d.id}><td style={{ minWidth: 170 }}><b>{d.name}</b>{differs(d) && <> <span className="badge warn">{differs(d)}</span></>}</td>
              <td>{d.definition}</td><td className="small">{d.include || <span className="muted">Not written</span>}</td><td className="small muted">{d.exclude || 'Not written'}</td></tr>
          ))}</tbody>
        </table></div>
      </section>
      <section className="card mt-l">
        <div className="card-pad"><h2>Mechanisms</h2></div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr><th>Mechanism</th><th>Rule</th></tr></thead>
          <tbody>{book.mechanisms.map((m) => <tr key={m.id}><td style={{ minWidth: 150 }}><b>{m.name}</b></td><td>{m.definition}</td></tr>)}</tbody>
        </table></div>
      </section>
    </>
  )
}

/** A subject an existing code already covers: the sentence to add to what counts there, and the passages behind it. */
function FoldCard({ c, target, onAccept, onDismiss }: { c: Candidate; target: Domain; onAccept: (text: string) => void; onDismiss: () => void }) {
  const [text, setText] = useState(c.addition ?? '')
  return (
    <article className="cand">
      <div className="row between"><h3>{c.name || `Wider ${target.name}`}</h3><span className="badge info">Change to {target.name}</span></div>
      <p className="small muted" style={{ marginTop: 6 }}>{c.why_no_code_fits}</p>
      <label className="field mt-s">Add to what counts in {target.name}<textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} /></label>
      {c.passages.slice(0, 2).map((p) => <blockquote key={p.id} className="quote sm">{p.text} <span className="muted">({p.doc_type} p. {p.page})</span></blockquote>)}
      <div className="row" style={{ marginTop: 12 }}>
        <button className="btn sm primary" disabled={!text.trim()} onClick={() => onAccept(text)}><Check />Accept and save</button>
        <button className="btn sm" onClick={onDismiss}><X />Dismiss</button>
      </div>
    </article>
  )
}
