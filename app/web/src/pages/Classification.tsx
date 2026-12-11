import { Check, ThumbsDown, ThumbsUp, Undo2, UserRound } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { type Verdict, api, useData } from '../api'
import type { Codebook, Finding } from '../api/types'
import PageView from '../components/PageView'
import { useApp } from '../components/Shell'
import { CountUp, Loading, NoRun, PageHead, ScoreWhy, Seg } from '../components/ui'

const CHECK: Record<Finding['check'], string> = {
  exact: 'Found on the page, word for word',
  normalised: 'Found after ignoring spacing and punctuation',
  tolerant: 'Found, allowing for small reading errors',
  wrong_page: 'Found on a different page from the one the AI gave',
  not_found: 'Not in the document',
}
const STEPS = [
  { tone: 'var(--plan)', title: 'The AI proposes', text: 'It first reads the whole document for the hospital\'s own priorities. Then, page by page, it picks out the passages about a need or an activity and gives each a domain, a mechanism, the exact quote and its confidence.' },
  { tone: 'var(--ink-2)', title: 'The quote is checked, twice', text: 'A script searches for every quote on its page; a quote that is not there cannot be accepted. Doubtful passages also get a second reading by another model.' },
  { tone: 'var(--res)', title: 'The score decides', text: 'Confidence and the checks give one score. At or above the bar for its domain, the passage is accepted automatically. Below it, the passage can be read once more with the neighbouring page or by a stronger model, and what is still unsure goes to a person.' },
]
type Status = 'all' | 'accept' | 'review'

/** Thumbs up tells the AI it was right. Thumbs down asks what it should have been and why. Both become examples for the next run. */
function Thumbs({ f, hospital, codebook, reload }: { f: Finding; hospital: string; codebook: Codebook; reload: () => void }) {
  const [open, setOpen] = useState(false)
  const [domain, setDomain] = useState('')
  const [mechanism, setMechanism] = useState('')
  const [why, setWhy] = useState('')
  const [error, setError] = useState('')
  useEffect(() => { setOpen(false); setDomain(''); setMechanism(''); setWhy(''); setError('') }, [f.key])
  const send = (v: Verdict) => api.decide(hospital, f.key, { ...v, via: 'thumb' }).then(() => { setOpen(false); reload() }, (e) => setError(e.message))
  const down = () => {
    if (!why.trim()) return setError('Say in a few words what is wrong.')
    if (domain === 'none') return send({ decision: 'reject', note: why.trim() })
    if (!domain && !mechanism) return setError('Choose what it should have been: another domain, another mechanism, or not a finding.')
    send({ decision: 'edit', domain: domain || undefined, mechanism: mechanism || undefined, note: why.trim() })
  }
  if (f.reviewed) return (
    <div className="thumbs" data-tour="cls-thumbs">
      <span className={`badge ${f.final === 'rejected' ? 'bad' : 'good'}`}>{f.decision === 'accept' ? 'Confirmed' : f.decision === 'reject' ? 'Marked wrong' : 'Corrected'} by {f.reviewer || 'a reviewer'}</span>
      {!f.copied && <button className="btn sm" onClick={() => api.undecide(hospital, f.key).then(reload, (e) => setError(e.message))}><Undo2 />Undo</button>}
      {f.review_note && <p className="sub">{f.review_note}</p>}
      {f.copied && <p className="sub">Applied from the same words in {f.copied.hospital}, page {f.copied.page ?? '?'}.</p>}
    </div>
  )
  return (
    <div className="thumbs" data-tour="cls-thumbs">
      <b>Is this classification right?</b>
      <button className="btn sm good" onClick={() => send({ decision: 'accept' })} aria-label="Yes, it is right"><ThumbsUp />Yes</button>
      <button className={`btn sm ${open ? 'bad' : ''}`} onClick={() => setOpen(!open)} aria-expanded={open} aria-label="No, it is wrong"><ThumbsDown />No</button>
      {open && (
        <div className="thumbs-form">
          <label className="field">The right domain
            <select value={domain} onChange={(e) => setDomain(e.target.value)}>
              <option value="">{codebook.domains.find((d) => d.id === f.domain)?.name ?? f.domain} (unchanged)</option>
              <option value="none">Not a finding at all</option>
              {codebook.domains.filter((d) => d.id !== f.domain).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select></label>
          {domain !== 'none' && <label className="field">The right mechanism
            <select value={mechanism} onChange={(e) => setMechanism(e.target.value)}>
              <option value="">{codebook.mechanisms.find((m) => m.id === f.mechanism)?.name ?? f.mechanism} (unchanged)</option>
              {codebook.mechanisms.filter((m) => m.id !== f.mechanism).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </select></label>}
          <label className="field">What is wrong with it
            <textarea rows={2} value={why} onChange={(e) => setWhy(e.target.value)} placeholder="For example: this is a survey respondent speaking, not the hospital." /></label>
          <button className="btn sm primary" onClick={down}>Send the correction</button>
        </div>
      )}
      {error && <div className="note warn">{error}</div>}
      <p className="small muted">Your answer is saved as a decision and becomes a worked example the AI is shown on the next run.</p>
    </div>
  )
}

export default function Classification() {
  const { hospital } = useApp()
  const run = useData(() => api.run(), [hospital?.summary?.at])
  const book = useData(() => api.codebook())
  const [status, setStatus] = useState<Status>('all')
  const [domain, setDomain] = useState('')
  const [sel, setSel] = useState<string | null>(null)
  const all = run.data?.findings ?? []
  const rows = useMemo(() => all.filter((f) => (status === 'all' || f.route === status) && (!domain || f.domain === domain)), [all, status, domain])
  if (run.error) return <NoRun status={run.status} error={run.error} />
  if (!run.data || !book.data) return <Loading />
  const r = run.data, codebook = book.data

  const name = (id: string) => codebook.domains.find((d) => d.id === id)?.name ?? id
  const mech = (id: string) => codebook.mechanisms.find((m) => m.id === id)?.name ?? id
  const activity = (id?: string) => codebook.activities?.find((a) => a.id === id)?.name ?? ''
  const docName = (t: string) => (t === 'IS' ? 'Implementation strategy' : 'Needs assessment')
  const later = [r.gated_pages ? `${r.gated_pages} pages were set aside by the first reading` : '', r.withdrawn?.length ? `${r.withdrawn.length} findings were withdrawn after the checker argued against them` : '',
    r.community_voiced?.length && !all.some((x) => x.voiced) ? `${r.community_voiced.length} needs voiced only by the community were left out` : ''].filter(Boolean)
  const auto = all.filter((f) => f.route === 'accept').length
  const sent = all.filter((f) => f.route === 'review').length
  const missing = all.filter((f) => f.check === 'not_found').length
  const fromPicture = all.filter((f) => f.ocr).length
  const used = codebook.domains.filter((d) => all.some((f) => f.domain === d.id))
  const f = rows.find((x) => x.key === sel) ?? rows[0]
  const doc = f && r.documents.find((d) => d.doc_type === f.doc_type)
  const pageNo = f ? f.found_page ?? f.page : null
  const page = doc?.pages.find((p) => p.no === pageNo)
  const bar = all[0]?.threshold ?? 0.6

  return (
    <>
      <PageHead tour="cls-head" title="Classification" lede={`Every passage the AI classified for ${r.hospital.name}: the domain it chose, how the hospital is involved, the exact words, and whether it was accepted automatically or sent to a person.`} />

      <section className="card facts" data-tour="cls-numbers">
        <div className="fact"><div className="stat-n"><CountUp value={all.length} /></div><div className="stat-l">passages classified, from {r.documents.filter((d) => d.doc_type !== '990').length} documents{r.dropped_low_confidence > 0 && `; ${r.dropped_low_confidence} weak ones were left out`}{later.map((t) => `; ${t}`).join('')}</div></div>
        <div className="fact"><div className="stat-n"><CountUp value={auto} /></div><div className="stat-l">accepted automatically: score at or above {bar.toFixed(2)}</div></div>
        <div className="fact"><div className="stat-n"><CountUp value={sent} /></div><div className="stat-l">sent to a person to decide</div></div>
        <div className="fact"><div className="stat-n"><CountUp value={missing} /></div><div className="stat-l">quotes the AI gave that are not in the document{fromPicture > 0 && `; ${fromPicture} passages come from pages read from their picture`}</div></div>
      </section>

      <section className="steps mt-l" data-tour="cls-how" aria-label="How a passage is decided">
        {STEPS.map((s, i) => (
          <div className="step" key={s.title}><div className="ix" style={{ background: s.tone }}><b>{i + 1}</b></div><h3>{s.title}</h3><p>{s.text}</p></div>
        ))}
      </section>

      <div className="grid cols-main wide-side mt-l">
        <section className="card" data-tour="cls-table">
          <div className="card-pad filters">
            <h2>All classified passages</h2>
            <span className="spacer" />
            <Seg value={status} onChange={setStatus} options={[{ value: 'all', label: `All ${all.length}` }, { value: 'accept', label: `Automatic ${auto}` }, { value: 'review', label: `To a person ${sent}` }]} />
            <label className="field inline">Domain
              <select value={domain} onChange={(e) => setDomain(e.target.value)}>
                <option value="">All domains</option>
                {used.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </label>
          </div>
          <div className="scroll-x"><table className="tbl">
            <thead><tr><th>Passage</th><th>Domain</th><th>Mechanism</th><th className="num">Score</th><th>Outcome</th></tr></thead>
            <tbody>
              {rows.map((x) => (
                <tr key={x.key} className={`click ${f?.key === x.key ? 'on' : ''}`} onClick={() => setSel(x.key)}>
                  <td><span className="clip2">{x.quote}</span><span className="small muted">{docName(x.doc_type)}, page {x.page ?? '?'}{x.ocr ? ' · read from the page picture' : ''}</span></td>
                  <td>{x.blind === 'open' ? <span className="muted">To be classified by a person</span> : <b>{name(x.domain)}</b>}</td>
                  <td>{x.blind === 'open' ? '' : x.voiced ? 'Voiced by the community' : mech(x.mechanism)}{activity(x.activity) && <small className="src-line">{activity(x.activity)}</small>}</td>
                  <td className="num">{x.blind ? '' : x.score.toFixed(2)}</td>
                  <td>{x.route === 'accept'
                    ? <span className="badge good"><Check />Automatic</span>
                    : <span className={`badge ${x.final === 'accepted' ? 'good' : x.final === 'rejected' || x.check === 'not_found' ? 'bad' : 'warn'}`}><UserRound />{x.final === 'accepted' ? 'Accepted by a person' : x.final === 'rejected' ? 'Rejected by a person' : 'Waiting for a person'}</span>}</td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={5}><div className="empty"><b>No passages match</b>Change the filters above.</div></td></tr>}
            </tbody>
          </table></div>
        </section>

        {f && f.blind && (
          <aside className="card card-pad side-stick" data-tour="cls-detail" aria-live="polite">
            <h2>{f.blind === 'done' && f.domain ? name(f.domain) : 'A person classifies this passage'}</h2>
            <p className="sub">{f.blind === 'done' && f.mechanism ? `${mech(f.mechanism)} · ` : ''}{docName(f.doc_type)}, page {pageNo ?? 'unknown'}</p>
            <blockquote className="quote mt">{f.quote}</blockquote>
            <p className="sub">{f.reviewed ? <>Classified by {f.reviewer || 'a reviewer'}{f.final === 'rejected' ? ': not a finding' : ''}. <Link to="/review">Open Review</Link> to change it.</> : <>Waiting for a person. <Link to="/review">Open Review</Link> to classify it.</>}</p>
            <h3 className="mt">The page it came from</h3>
            <div style={{ marginTop: 8 }}><PageView doc={doc} page={pageNo} text={page?.text ?? ''} quote={f.quote} boxes={f.boxes} part={page?.part} /></div>
          </aside>
        )}
        {f && !f.blind && (
          <aside className="card card-pad side-stick" data-tour="cls-detail" aria-live="polite">
            <h2>{name(f.domain)}</h2>
            <p className="sub">{f.voiced ? 'Voiced by the community, not adopted by the hospital' : mech(f.mechanism)}{activity(f.activity) && ` · ${activity(f.activity)}`} · {docName(f.doc_type)}, page {pageNo ?? 'unknown'}</p>
            <blockquote className="quote mt">{f.quote}</blockquote>
            <Thumbs f={f} hospital={r.hospital.id} codebook={codebook} reload={run.reload} />
            {f.label_only && <p className="sub">This quote is a label, not a sentence.{f.above ? <> On the page it sits under: <b>{f.above}</b></> : ''} A label is accepted automatically only when it names one of the hospital's own priorities.</p>}
            <h3 className="mt">How it was decided</h3>
            <dl className="dl mt">
              <dt>Quote check</dt><dd>{f.check === 'not_found' ? <span className="badge bad">{CHECK[f.check]}</span> : CHECK[f.check]}</dd>
              <dt>AI's confidence</dt><dd>{f.confidence.toFixed(2)}</dd>
              {f.meaning_supported !== undefined && f.meaning_supported !== null && !f.argued && <><dt>Second reader</dt><dd>{f.meaning_supported ? 'Agrees' : <><span className="badge warn">Disagrees</span> {f.meaning_reason}</>}</dd></>}
              {f.argued && <><dt>Argued against</dt><dd>{f.argued.verdict === 'stands' ? 'The case against it was weak. The code stands.'
                : f.argued.was ? <>Changed from <b>{name(f.argued.was.domain)}</b> as {mech(f.argued.was.mechanism)} after the checker's argument: {f.argued.argument}</>
                  : <><span className="badge warn">Still disputed</span> {f.argued.argument}{f.argued.suggest && <> The checker proposes <b>{name(f.argued.suggest.domain)}</b> as {mech(f.argued.suggest.mechanism)}.</>}</>}</dd></>}
              {f.second_look && <><dt>{f.second_look.strong ? 'Stronger model' : 'Neighbouring page'}</dt><dd>{f.second_look.supported ? 'Supports the code' : <span className="badge warn">Does not support it</span>} ({f.second_look.confidence.toFixed(2)}). {f.second_look.reason}
                {(f.second_look.pages_before.length > 0 || f.second_look.page_after) && <span className="muted"> Read with page {[...f.second_look.pages_before, f.second_look.page_after].filter(Boolean).join(' and ')}.</span>}</dd></>}
              <dt>Score</dt><dd><b>{f.score.toFixed(2)}</b> against a bar of {f.threshold.toFixed(2)}</dd>
            </dl>
            <div className="score-bar mt"><i style={{ width: `${f.score * 100}%` }} /><em style={{ left: `${f.threshold * 100}%` }} /></div>
            <ScoreWhy f={f} />
            {f.reasons.length > 0 && <div className="row" style={{ marginTop: 12 }}>{f.reasons.map((x) => <span key={x} className={`badge ${x.includes('not in the document') ? 'bad' : 'warn'}`}>{x}</span>)}</div>}
            <p className="sub">{f.route === 'accept' && !f.reviewed ? `Accepted automatically${f.settled_by ? `, after it was read again by ${f.settled_by}` : ''}. It counts in the results unless a person overturns it.`
              : f.reviewed ? <>Decided by {f.reviewer || 'a reviewer'}: {f.final}. <Link to="/review">Open Review</Link> to change it.</>
                : <>Waiting for a person. <Link to="/review">Open Review</Link> to decide it.</>}</p>
            <h3 className="mt">The page it came from</h3>
            <div style={{ marginTop: 8 }}><PageView doc={doc} page={pageNo} text={page?.text ?? ''} quote={f.check === 'not_found' ? '' : f.quote} boxes={f.boxes} part={page?.part} /></div>
          </aside>
        )}
      </div>

      <section className="card mt-l" data-tour="cls-domains">
        <div className="card-pad"><h2>What was found, by domain</h2><p className="sub">How many passages were classified into each domain, in each document, and how they were decided. Select a row to filter the list above.</p></div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr><th>Domain</th><th className="num">Passages</th><th className="num">In the needs assessment</th><th className="num">In the strategy</th><th className="num">Automatic</th><th className="num">To a person</th><th>Mechanisms seen</th></tr></thead>
          <tbody>{used.map((d) => {
            const list = all.filter((x) => x.domain === d.id)
            return (
              <tr key={d.id} className="click" onClick={() => { setDomain(d.id); setStatus('all') }}>
                <td><b>{d.name}</b></td><td className="num">{list.length}</td>
                <td className="num">{list.filter((x) => x.doc_type === 'CHNA').length || ''}</td>
                <td className="num">{list.filter((x) => x.doc_type === 'IS').length || ''}</td>
                <td className="num">{list.filter((x) => x.route === 'accept').length || ''}</td>
                <td className="num">{list.filter((x) => x.route === 'review').length || ''}</td>
                <td>{[...new Set(list.map((x) => mech(x.mechanism)))].join(', ')}</td>
              </tr>
            )
          })}</tbody>
        </table></div>
      </section>
    </>
  )
}
