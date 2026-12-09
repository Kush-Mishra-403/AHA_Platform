import { Check, Info, Pencil, RotateCcw, ShieldCheck, Trash2, Undo2, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { type Effect, type FeedbackPage, type Verdict, api, useData } from '../api'
import type { Codebook } from '../api/types'
import { useApp } from '../components/Shell'
import { Bar, Loading, NoRun, PageHead, Seg, fmt } from '../components/ui'
import { useView } from '../components/Hub'
import { gsap, reducedMotion, useGSAP } from '../lib/motion'

const NODES = [
  { x: 150, y: 60, t: 'The AI classifies', s: 'passages, with quotes', c: 'var(--plan)' },
  { x: 450, y: 60, t: 'Scripts check', s: 'every quote, every total', c: 'var(--ink-2)' },
  { x: 450, y: 210, t: 'Person decides', s: 'what the checks flag', c: 'var(--need)' },
  { x: 150, y: 210, t: 'The tool learns', s: 'examples, bars, wording', c: 'var(--res)' },
]

/** The loop, with one token travelling it. */
function LoopDiagram() {
  const root = useRef<SVGSVGElement>(null)
  useGSAP(() => {
    if (reducedMotion()) return
    gsap.to('.runner', { motionPath: { path: '#loop-path', align: '#loop-path', alignOrigin: [0.5, 0.5] }, duration: 7, ease: 'none', repeat: -1 })
  }, { scope: root })
  return (
    <svg ref={root} className="loop-svg" viewBox="0 0 600 270" role="img" aria-label="The loop: the AI classifies, scripts check, a person decides, and the tool learns for the next run" style={{ width: '100%', height: 'auto' }}>
      <defs><marker id="la" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#9fb0cb" /></marker></defs>
      <path id="loop-path" d="M150,60 L450,60 L450,210 L150,210 Z" fill="none" stroke="#c9d2e0" strokeWidth="2" />
      {[[262, 60, 338, 60], [450, 100, 450, 170], [338, 210, 262, 210], [150, 170, 150, 100]].map(([a, b, c, d], i) => (
        <line key={i} x1={a} y1={b} x2={c} y2={d} stroke="#9fb0cb" strokeWidth="2" markerEnd="url(#la)" />
      ))}
      <circle className="runner" r="7" fill="#1f63c6" cx="150" cy="60" />
      {NODES.map((n) => (
        <g key={n.t}>
          <rect x={n.x - 108} y={n.y - 34} width="216" height="68" rx="10" fill="#fff" stroke="#c9d2e0" />
          <circle cx={n.x - 84} cy={n.y} r="7" fill={n.c} />
          <text x={n.x - 66} y={n.y - 4} fontSize="15" fontWeight="650" fill="#0f1b2d">{n.t}</text>
          <text x={n.x - 66} y={n.y + 16} fontSize="12.5" fill="#5f6d86">{n.s}</text>
        </g>
      ))}
    </svg>
  )
}

const when = (t: number) => new Date(t * 1000).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
const KIND: Record<Effect['kind'], string> = { decision: 'Review decision', wording: 'Definition changed', code_added: 'New code', code_removed: 'Code removed', codebook: 'Codebook replaced', restore: 'Restore' }
type View = 'loop' | 'changes' | 'checks'

/** The change log: every change feedback has made to what the AI is given, newest first, with where it acts.
 *  Edit and Delete touch only that one change. Restore original puts the team's codebook back. */
function Changes({ page, codebook, reload }: { page: FeedbackPage; codebook: Codebook; reload: () => void }) {
  const { refresh } = useApp()
  const [kind, setKind] = useState<'all' | 'decision' | 'codebook'>('all')
  const [message, setMessage] = useState('')
  const [open, setOpen] = useState<string | null>(null)          // the change being edited
  const [sure, setSure] = useState<string | null>(null)          // the change, or 'restore', waiting for a second click
  const t = page.changes.totals, point = page.changes.restore_point
  const rows = page.changes.effects.filter((e) => kind === 'all' || (kind === 'decision' ? e.kind === 'decision' : e.kind !== 'decision'))
  const id = (e: Effect, i: number) => `${e.kind}${e.at}${e.key ?? e.domain ?? ''}${e.field ?? ''}${i}`
  const done = (text: string) => { setMessage(text); setOpen(null); setSure(null); reload(); refresh() }
  const fail = (x: Error) => setMessage(x.message)
  const remove = (e: Effect) => (e.kind === 'decision'
    ? api.feedbackLesson(e.hospital_id!, e.key!, false).then(() => done('Deleted from what the AI is given. The decision stays in the results.'), fail)
    : api.removeEffect(e).then((r) => done(r.version ? `Deleted. The codebook is now at version ${r.version}.` : 'Deleted.'), fail))
  const restore = (undo: boolean) => api.feedbackRestore(undo).then((r) => done(undo ? `The restore was undone. The codebook is at version ${r.version}.` : `The original codebook is back, as version ${r.version}. Lessons from review made before now are no longer given to the AI.`), fail)
  return (
    <>
      <Checker page={page} onDone={done} onFail={fail} />
      <section className="card card-pad" data-tour="learn-restore" style={{ marginBottom: 20 }}>
        <div className="row between">
          <div>
            <h2>{point ? 'The original instructions were restored' : 'Restore original'}</h2>
            <p className="sub">{point
              ? <>On {when(point.at)} by {point.by}: the codebook as the team wrote it (version {point.original}) was put back, and the lessons from review made before then are no longer given to the AI. Nothing was deleted.</>
              : <>Puts back the codebook as the team wrote it (version {page.changes.original_version}) and stops giving the AI the lessons from review made so far. Every decision stays in the results and every version stays on record. It can be undone.</>}</p>
          </div>
          {point
            ? <button className="btn" onClick={() => restore(true)}><Undo2 />Undo the restore</button>
            : sure === 'restore'
              ? <div className="row"><button className="btn bad" onClick={() => restore(false)}><RotateCcw />Yes, restore the original</button><button className="btn" onClick={() => setSure(null)}>Cancel</button></div>
              : <button className="btn" onClick={() => setSure('restore')}><RotateCcw />Restore original</button>}
        </div>
      </section>
      <section className="card facts" data-tour="learn-totals">
        <div className="fact"><div className="stat-n">{t.decisions}</div><div className="stat-l">decisions by people: {t.confirmed} confirmed, {t.corrected} corrected, {t.rejected} rejected{t.thumbs > 0 && `; ${t.thumbs} given with a thumb on the Classification page`}</div></div>
        <div className="fact"><div className="stat-n">{t.examples}</div><div className="stat-l">worked examples now in the AI's instructions{t.bars_moved > 0 && `; the bar has moved in ${t.bars_moved} domain${t.bars_moved === 1 ? '' : 's'}`}</div></div>
        <div className="fact"><div className="stat-n">{t.wording + t.codes_added}</div><div className="stat-l">changes to the codebook: {t.wording} to wording, {t.codes_added} new code{t.codes_added === 1 ? '' : 's'}</div></div>
        <div className="fact"><div className="stat-n">{t.copied}</div><div className="stat-l">passages decided by a decision made on the same words elsewhere</div></div>
      </section>
      {message && <div className="note mt"><Info />{message}</div>}
      <section className="card mt-l" data-tour="learn-changes">
        <div className="card-pad filters">
          <div><h2>The change log</h2><p className="sub">Newest first. "Where it acts" is the one part of the AI's instructions the change touches. Edit or delete changes only that part.</p></div>
          <span className="spacer" />
          <Seg value={kind} onChange={setKind} options={[{ value: 'all', label: 'All' }, { value: 'decision', label: 'Review decisions' }, { value: 'codebook', label: 'Codebook' }]} />
        </div>
        {rows.length === 0
          ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty"><b>Nothing yet</b>Decide a passage in <Link to="/review">Review</Link>, give a thumb on the <Link to="/classification">Classification</Link> page, or change a definition in the <Link to="/codebook">Codebook</Link>.</div></div>
          : <div className="scroll-x"><table className="tbl">
            <thead><tr><th>When</th><th>What changed</th><th>Where it acts</th><th>By</th><th /></tr></thead>
            <tbody>{rows.map((e, i) => (
              <tr key={id(e, i)} className={e.kind === 'decision' && !e.used ? 'muted-row' : ''}>
                <td style={{ whiteSpace: 'nowrap' }} className="small">{when(e.at)}</td>
                <td><span className="badge">{KIND[e.kind]}</span> <b>{e.text}</b>
                  {e.quote && <span className="clip2 small muted">"{e.quote}"{e.hospital && ` (${e.hospital})`}</span>}
                  {e.note && e.kind === 'decision' && <small className="src-line">Reason given: {e.note}</small>}
                  {e.kind === 'wording' && <div className="diff small"><del>{e.before || 'empty'}</del><ins>{e.after || 'empty'}</ins></div>}
                  {open === id(e, i) && <EditChange e={e} codebook={codebook} onDone={done} onFail={fail} onCancel={() => setOpen(null)} />}</td>
                <td className="small">{e.where ?? e.origin_text}
                  {e.kind === 'decision' && <div><span className={`badge ${e.used ? 'good' : e.waiting ? 'warn' : ''}`}>{e.used ? 'Given to the AI' : e.waiting ? 'Waiting for the check' : 'Not given to the AI'}</span></div>}</td>
                <td className="small">{e.who}<small className="src-line">{e.origin_text}</small></td>
                <td style={{ whiteSpace: 'nowrap' }}>
                  {(e.kind === 'decision' || ((e.kind === 'wording' || e.kind === 'code_added') && e.can_delete)) &&
                    <button className="btn sm" onClick={() => setOpen(open === id(e, i) ? null : id(e, i))} aria-label={`Edit: ${e.text}`}><Pencil />Edit</button>}
                  {e.kind === 'decision' && !e.used
                    ? <button className="btn sm" onClick={() => api.feedbackLesson(e.hospital_id!, e.key!, true).then(() => done('Given to the AI again.'), fail)}><Undo2 />Give it again</button>
                    : e.can_delete && (sure === id(e, i)
                      ? <button className="btn sm bad" onClick={() => remove(e)}><Trash2 />Yes, delete</button>
                      : <button className="btn sm bad" onClick={() => setSure(id(e, i))} aria-label={`Delete: ${e.text}`}><Trash2 />Delete</button>)}
                  {!e.can_delete && e.kind !== 'decision' && <span className="muted small">{e.kind === 'codebook' || e.kind === 'restore' ? 'See Codebook, Versions' : 'Changed again since'}</span>}
                </td>
              </tr>
            ))}</tbody>
          </table></div>}
      </section>
    </>
  )
}

const VERDICT: Record<string, string> = { merged: 'Passed: merged', held_back: 'Did worse: held back', too_few: 'Too few to judge: merged', used_anyway: 'Used without a passing check', nothing: 'Nothing waiting' }

/** The feedback checker: new feedback waits until a test on held-out passages shows it does not make the AI worse. */
function Checker({ page, onDone, onFail }: { page: FeedbackPage; onDone: (t: string) => void; onFail: (x: Error) => void }) {
  const c = page.checker
  const [busy, setBusy] = useState(false)
  const last = c.last
  const pct = (x: number | null) => (x === null ? '–' : fmt.pct(x))
  const check = () => { setBusy(true); api.feedbackCheck().then((r) => { setBusy(false); onDone(r.verdict === 'held_back' ? 'The new feedback did worse on the held-out passages, so it is held back. Use it anyway, or delete the change that caused it below.' : r.verdict === 'nothing' ? 'No feedback was waiting.' : 'The new feedback passed and is now given to the AI.') }, (e) => { setBusy(false); onFail(e) }) }
  return (
    <section className="card card-pad" data-tour="learn-checker" style={{ marginBottom: 20 }}>
      <div className="row between">
        <div>
          <h2>Feedback checker</h2>
          <p className="sub">{!c.on ? 'Switched off in Settings, Review: new feedback is given to the AI at once.'
            : c.pending ? `${c.pending} new review decision${c.pending === 1 ? ' is' : 's are'} waiting. Before the AI is given them, they are tested on passages people decided but the AI never learns from. This runs by itself at the start of the next run, or now.`
            : 'Nothing is waiting. New review decisions wait here until a test shows they do not make the AI worse.'}</p>
        </div>
        <div className="row">
          {c.on && c.pending > 0 && <button className="btn primary" disabled={busy} onClick={check}><ShieldCheck />{busy ? 'Testing…' : 'Test it now'}</button>}
          {c.on && last?.verdict === 'held_back' && c.pending > 0 && <button className="btn" onClick={() => api.feedbackUse().then(() => onDone('The waiting feedback is now given to the AI.'), onFail)}>Use it anyway</button>}
        </div>
      </div>
      {last && <p className="small mt"><span className={`badge ${last.verdict === 'held_back' ? 'bad' : last.verdict === 'merged' ? 'good' : 'warn'}`}>{VERDICT[last.verdict] ?? last.verdict}</span>{' '}
        Last test {when(last.at)}{last.reason === 'before a run' ? ', at the start of a run' : ''}: {last.pending} decision{last.pending === 1 ? '' : 's'}{last.tested ? `, ${last.tested} held-out passages, right ${pct(last.trusted_score)} with the trusted feedback and ${pct(last.candidate_score)} with the new` : ''}{last.usd ? `, ${fmt.usd(last.usd)}` : ''}. {last.note}</p>}
    </section>
  )
}

/** Edit one change in place: a decision gets a new verdict, a codebook change gets new wording for that field only. */
function EditChange({ e, codebook, onDone, onFail, onCancel }: { e: Effect; codebook: Codebook; onDone: (t: string) => void; onFail: (x: Error) => void; onCancel: () => void }) {
  const [text, setText] = useState(e.after ?? '')
  const [code, setCode] = useState({ domain: e.now?.domain || e.was?.domain || '', mechanism: e.now?.mechanism || e.was?.mechanism || '' })
  const [note, setNote] = useState(e.note ?? '')
  const blind = e.text === 'Passage classified by a person'
  if (e.kind !== 'decision') return (
    <div className="editor mt">
      <textarea rows={3} value={text} onChange={(x) => setText(x.target.value)} aria-label="The new wording" />
      <div className="row mt-s">
        <button className="btn sm primary" disabled={!text.trim()} onClick={() => api.feedbackEdit(e.domain!, e.field ?? 'definition', text).then((r) => onDone(`Saved. Only this part changed, as codebook version ${r.version}.`), onFail)}><Check />Save this wording</button>
        <button className="btn sm" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  )
  const send = (v: Verdict) => api.decide(e.hospital_id!, e.key!, { ...v, note: note.trim() || undefined }).then(() => onDone('The decision was changed. Its lesson changes with it.'), onFail)
  const changed = code.domain !== e.was?.domain || code.mechanism !== e.was?.mechanism
  return (
    <div className="editor mt">
      <div className="row">
        <label className="field inline">Domain<select value={code.domain} onChange={(x) => setCode({ ...code, domain: x.target.value })}>{codebook.domains.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
        <label className="field inline">Mechanism<select value={code.mechanism} onChange={(x) => setCode({ ...code, mechanism: x.target.value })}>{codebook.mechanisms.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
      </div>
      <input className="grow-input mt-s" type="text" value={note} onChange={(x) => setNote(x.target.value)} placeholder="The reason, in a few words" aria-label="Reason" />
      <div className="row mt-s">
        <button className="btn sm primary" onClick={() => send(blind ? { domain: code.domain, mechanism: code.mechanism } : changed
          ? { decision: 'edit', domain: code.domain !== e.was?.domain ? code.domain : undefined, mechanism: code.mechanism !== e.was?.mechanism ? code.mechanism : undefined }
          : { decision: 'accept' })}><Check />{blind || changed ? 'Keep it with this code' : 'Keep it as the AI coded it'}</button>
        <button className="btn sm bad" onClick={() => send({ decision: 'reject' })}><X />Not a finding</button>
        <button className="btn sm" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  )
}

/** What the stored runs and decisions show about the method itself. */
function Checks({ page }: { page: FeedbackPage }) {
  const u = page.unsure, h = page.blind, a = page.audit
  const share = (same: number, n: number) => (n ? `${same} of ${n} (${fmt.pct(same / n)})` : 'none yet')
  const top = Math.max(1, ...u.reasons.map((r) => r.count))
  return (
    <div className="stack">
      <section className="card card-pad" data-tour="learn-unsure">
        <h2>Why passages are sent to a person</h2>
        <p className="sub">{u.sent} of {u.passages} passages, across every hospital that has been run. A passage can have more than one reason. The reason at the top is the one a general rule would save the most review on.</p>
        <div className="mt bars-wide">{u.reasons.map((r) => <Bar key={r.reason} label={r.reason} value={r.count} max={top} text={`${r.count} in ${r.hospitals} hospital${r.hospitals === 1 ? '' : 's'}`} tone={r.reason.includes('not in the document') ? 'bad' : ''} />)}</div>
        {!u.reasons.length && <div className="empty mt"><b>No passage has been sent to a person yet</b></div>}
      </section>

      <div className="grid cols-2">
        <section className="card" data-tour="learn-agree">
          <div className="card-pad"><h2>Where two models agree, and where they do not</h2><p className="sub">What reviewers decided, by whether the second model agreed with the first. If people keep the first model's code even where the second disagreed, the second reader is too strict. If they often overturn a code both models agreed on, agreement cannot be trusted.</p></div>
          <table className="tbl">
            <thead><tr><th>Passages reviewed</th><th className="num">Reviewed</th><th className="num">Kept as coded</th><th className="num">Corrected</th><th className="num">Rejected</th></tr></thead>
            <tbody>{a.groups.map((g) => <tr key={g.group}><td><b>{g.label}</b></td><td className="num">{g.reviewed}</td><td className="num">{g.reviewed ? `${g.kept} (${fmt.pct(g.kept_share ?? 0)})` : ''}</td><td className="num">{g.corrected || ''}</td><td className="num">{g.rejected || ''}</td></tr>)}</tbody>
          </table>
          <div className="card-pad"><p className="sub">At least one passage both models agreed on is always shown to a person in each hospital, so this first row keeps filling in.</p></div>
        </section>

        <section className="card card-pad" data-tour="learn-hidden">
          <h2>The blind check</h2>
          <p className="sub">A random share of the passages the AI accepted, and of those it rejected, is mixed into Review without the AI's label. The reviewer classifies each one and is not told which kind it is.</p>
          {h.on || h.accepted.n + h.rejected.n > 0 ? (
            <dl className="dl mt">
              <dt>The AI accepted it</dt><dd>{h.accepted.n ? <>the reviewer chose the same code in <b>{share(h.accepted.same, h.accepted.n)}</b>; another code in {h.accepted.other_code}; not a finding in {h.accepted.not_a_finding}</> : 'none classified yet'}</dd>
              <dt>The AI rejected it</dt><dd>{h.rejected.n ? <>the reviewer found a finding in <b>{share(h.rejected.found, h.rejected.n)}</b>: passages the AI missed</> : 'none classified yet'}</dd>
            </dl>
          ) : <div className="note mt"><Info />This check is switched off in <Link to="/settings/review">Settings, Review</Link>.</div>}
          {!h.enough && h.accepted.n + h.rejected.n > 0 && <div className="note mt"><Info />{h.accepted.n + h.rejected.n} passage{h.accepted.n + h.rejected.n === 1 ? ' has' : 's have'} been classified blind so far. Treat these shares as a first look until there are at least 20.</div>}

          <h2 className="mt-l">The audit share, by domain</h2>
          <p className="sub">{fmt.pct(a.audit.base)} of automatically accepted passages are shown to a person. {a.audit.on ? 'The share follows what the audits of each domain found.' : 'The share is the same for every domain: following the audits is switched off in Settings.'}</p>
          {a.audit.by_domain.length ? <table className="tbl mt"><tbody>{a.audit.by_domain.map((d) => (
            <tr key={d.domain}><td>{d.domain}</td><td className="num">{fmt.pct(d.share)}</td><td>{d.moved === 'up' ? <span className="badge warn">Raised: an audit found an error</span> : <span className="badge good">Lowered: audits came back clean</span>}</td></tr>
          ))}</tbody></table> : <p className="sub">No domain has moved from the usual share yet. A share moves after five clean audits in a domain, or one error.</p>}
        </section>
      </div>
    </div>
  )
}

export default function Feedback() {
  const { hospital } = useApp()
  const run = useData(() => api.run(), [hospital?.summary?.at])
  const book = useData(() => api.codebook())
  const prompt = useData(() => api.prompt(), [hospital?.summary?.at])
  const page = useData(() => api.feedback(), [hospital?.summary?.at])
  const view = useView<View>('loop', ['loop', 'changes', 'checks'])
  if (run.error) return <NoRun status={run.status} error={run.error} />
  if (!run.data || !book.data || !prompt.data || !page.data) return <Loading />
  const L = run.data.learning, m = L.metrics
  const name = (id: string) => book.data!.domains.find((d) => d.id === id)?.name ?? id
  const base = run.data.findings.find((f) => !f.blind)?.threshold ?? 0.6
  const rows = Object.entries(m.by_domain).sort((a, b) => b[1].reviewed - a[1].reviewed)
  const lines = prompt.data.lines
  const count = (from: string) => lines.filter((l) => l.from === from).length
  const head = (
    <PageHead tour="learn-head" title={view === 'changes' ? 'Change log' : view === 'checks' ? 'Checks on the method' : 'Human feedback loop'}
      lede={view === 'changes' ? 'Every change that feedback has made to what the AI is given, and where it acts. Edit or delete one change, and only that part changes. Restore original puts the codebook back as the team wrote it.' : view === 'checks' ? 'What the review decisions show about the method itself.' : 'What reviewers decide, and what people write into the codebook, is given to the AI on the next run.'} />
  )
  if (view === 'changes') return <>{head}<Changes page={page.data} codebook={book.data} reload={() => { page.reload(); prompt.reload(); run.reload(); book.reload() }} /></>
  if (view === 'checks') return <>{head}<Checks page={page.data} /></>

  return (
    <>
      {head}
      <div className="grid cols-2">
        <section className="card card-pad" data-tour="learn-loop" style={{ display: 'grid', alignItems: 'center' }}><LoopDiagram /></section>
        <section data-tour="learn-three" className="card card-pad">
          <h2>Three things improve the next run</h2>
          <dl className="dl mt">
            <dt><b>Examples</b></dt><dd>Every passage a reviewer accepted, corrected or rejected becomes a worked example the AI is shown for that domain, from every hospital. Rejected ones are kept: a clear wrong example teaches as much as a right one.</dd>
            <dt><b>Bars</b></dt><dd>Once a domain has enough decisions, its bar for automatic acceptance moves until accepted passages are right 95% of the time. A domain the AI gets wrong gets a higher bar.</dd>
            <dt><b>Wording</b></dt><dd>A person edits a definition in the <Link to="/codebook">Codebook</Link>, or accepts a sentence the AI drafted from rejected passages. The new wording goes straight into the instructions below.</dd>
          </dl>
          <div className="note mt"><Info />The AI model itself is not retrained: what it is shown and how it is judged change. One in five reviewed passages is held out and never used, so accuracy can be measured on passages the loop has not seen.</div>
        </section>
      </div>

      <section data-tour="learn-prompt" className="card mt-l">
        <div className="card-pad">
          <h2>What the AI is given on the next run</h2>
          <p className="sub">The full instructions for codebook version {prompt.data.version}, built from three sources. Decide a passage in Review or change a definition, and this text changes. The AI reads it before every page.</p>
          <div className="legend mt">
            <span><i className="sq" style={{ background: 'var(--line-2)' }} />Fixed rules: {count('rules')} lines</span>
            <span><i className="sq" style={{ background: 'var(--plan)' }} />Definitions from the starting codebook: {count('definition')}</span>
            <span><i className="sq" style={{ background: 'var(--need)' }} />Definitions people changed or added: {count('hand')}</span>
            <span><i className="sq" style={{ background: 'var(--res)' }} />Examples from review: {count('review')}</span>
          </div>
        </div>
        <div className="prompt" role="region" aria-label="The instructions the AI is given" tabIndex={0}>
          {lines.map((l, i) => <div key={i} className={`pl ${l.from}`}>{l.text || ' '}</div>)}
        </div>
      </section>

      <div className="grid cols-main mt-l">
        <section data-tour="learn-thresholds" className="card">
          <div className="card-pad"><h2>What review has shown for {run.data.hospital.name}</h2><p className="sub">Starting bar {base.toFixed(2)} for every domain. A bar moves once a domain has enough decisions outside the held-out share.</p></div>
          {rows.length === 0
            ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty"><b>No passage has been reviewed for this hospital yet</b>Decide a few in <Link to="/review">Review</Link> and they appear here, and in the instructions above.</div></div>
            : <table className="tbl">
              <thead><tr><th>Domain</th><th className="num">Reviewed</th><th className="num">Kept</th><th className="num">Bar</th><th>What happened</th></tr></thead>
              <tbody>{rows.map(([id, d]) => {
                const t = L.thresholds[id] ?? base
                return (
                  <tr key={id}><td><b>{name(id)}</b></td><td className="num">{d.reviewed}</td><td className="num">{d.accepted}</td><td className="num">{t.toFixed(2)}</td>
                    <td>{t > base ? <span className="badge warn">Raised: too many were wrong</span> : t < base ? <span className="badge good">Lowered: record is clean</span> : <span className="muted">Unchanged so far</span>}</td></tr>
                )
              })}</tbody>
            </table>}
        </section>
        <aside data-tour="learn-side" className="stack">
          <section className="card card-pad">
            <h2>This hospital</h2>
            <dl className="dl mt">
              <dt>Passages classified</dt><dd><b>{m.findings}</b></dd>
              <dt>Sent to a person</dt><dd><b>{m.sent_to_review}</b> ({Math.round(m.review_rate * 100)}%)</dd>
              <dt>Reviewed so far</dt><dd><b>{m.reviewed}</b></dd>
              <dt>Held out</dt><dd><b>{m.held_out}</b></dd>
              <dt>With the new bars</dt><dd><b>{L.review_after}</b> would go to a person</dd>
            </dl>
          </section>
          <section className="card card-pad">
            <h2>Examples from this hospital</h2>
            {Object.keys(L.examples).length === 0 && <p className="sub">None yet.</p>}
            {Object.entries(L.examples).slice(0, 4).map(([id, list]) => (
              <div key={id} className="mt">
                <h3>{name(id)}</h3>
                {list.slice(0, 2).map((e) => (
                  <p key={e.quote} className="small" style={{ marginTop: 6 }}>
                    <span className={`badge ${e.accepted ? 'good' : 'bad'}`}>{e.accepted ? 'Correct' : 'Wrong'}</span> "{e.quote.length > 110 ? e.quote.slice(0, 110) + '…' : e.quote}"
                    {e.note && <span className="muted"> {e.note}</span>}
                  </p>
                ))}
              </div>
            ))}
          </section>
        </aside>
      </div>
    </>
  )
}
