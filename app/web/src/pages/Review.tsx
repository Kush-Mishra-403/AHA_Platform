import { Check, ChevronDown, ChevronUp, Flag, Info, MessageSquare, Send, Undo2, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { type Verdict, api, useData } from '../api'
import type { Codebook, Finding, Run } from '../api/types'
import PageView from '../components/PageView'
import { useApp } from '../components/Shell'
import { Loading, NoRun, PageHead, ScoreWhy } from '../components/ui'
import { gsap, reducedMotion, useGSAP } from '../lib/motion'

const WORST = { not_found: 0, wrong_page: 1, tolerant: 2, normalised: 3, exact: 4 }

function Desk({ run, codebook, reload }: { run: Run; codebook: Codebook; reload: () => void }) {
  const { hospital } = useApp()
  const hid = run.hospital.id
  const second = useData(() => api.second(hid), [hid])
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [own, setOwn] = useState({ domain: '', mechanism: '' })       // what the reviewer chooses for a passage they classify from scratch
  const panel = useRef<HTMLDivElement>(null)
  const { contextSafe } = useGSAP({ scope: panel })

  // One list: what the AI was unsure of, mixed with the blind check (a random share of what it accepted and of what it
  // rejected, without its label). Undecided passages come first, in an order that does not group the two kinds.
  const queue = useMemo(() => {
    const rejected = (run.blind_rejected ?? []).map((r) => ({
      ...r, id: r.key, route: 'review', audit: false, label_only: false, score: 0, threshold: 0, reasons: [], model: '', ocr: false,
      reviewed: r.blind === 'done', decision: r.blind === 'done' ? (r.domain ? 'edit' : 'reject') : undefined,
      final: r.blind === 'done' ? (r.domain ? 'accepted' : 'rejected') : 'pending',
    }) as unknown as Finding)
    const mix = (k: string) => { let h = 7; for (const c of k) h = (h * 31 + c.charCodeAt(0)) | 0; return h }
    return [...run.findings.filter((f) => !f.rescued && (f.route === 'review' || f.audit || f.blind || f.reviewed)), ...rejected]
      .sort((a, b) => Number(!!a.reviewed) - Number(!!b.reviewed) || (a.reviewed ? WORST[a.check] - WORST[b.check] : mix(a.key) - mix(b.key)))
  }, [run])
  const [sel, setSel] = useState<string | undefined>(queue[0]?.key)
  useEffect(() => { if (!queue.some((x) => x.key === sel)) setSel(queue[0]?.key) }, [queue, sel])
  useEffect(() => { setOwn({ domain: '', mechanism: '' }) }, [sel])

  const f = queue.find((x) => x.key === sel) as Finding | undefined
  const verdict = (x: Finding): Verdict | undefined => (x.reviewed ? { decision: x.decision as Verdict['decision'] } : undefined)
  const chosen = new Set(second.data?.chosen ?? []), seconded = new Set(second.data?.decided ?? [])
  const done = queue.filter((x) => verdict(x)).length
  const name = (id: string) => codebook.domains.find((d) => d.id === id)?.name ?? id
  const mech = (id: string) => codebook.mechanisms.find((m) => m.id === id)?.name ?? id
  const original = f && (run.findings_before_review.find((x) => x.key === f.key) ?? f)
  const doc = f && run.documents.find((d) => d.doc_type === f.doc_type)
  const pageNo = f ? f.found_page ?? f.page : null
  const page = doc?.pages.find((p) => p.no === pageNo)
  const notes = run.notes.filter((n) => f && n.finding_key === f.key)

  const move = (step: number) => { const i = queue.findIndex((x) => x.key === sel); const n = queue[i + step]; if (n) setSel(n.key) }
  const after = () => { reload(); second.reload() }
  const decide = contextSafe((v: Verdict) => {
    if (!f) return
    setError('')
    const next = queue.find((x, i) => i > queue.findIndex((q) => q.key === f.key) && !verdict(x)) ?? queue.find((x) => x.key !== f.key && !verdict(x))
    const send = () => api.decide(hid, f.key, { ...v, note: note.trim() || undefined }).then(() => { setNote(''); after(); if (next) setSel(next.key) }, (e) => setError(e.message))
    if (reducedMotion() || !panel.current) return send()
    gsap.timeline({ onComplete: send })                  // the card confirms, then the next one arrives
      .to(panel.current, { x: v.decision === 'reject' ? -18 : 18, opacity: 0, duration: 0.18, ease: 'power2.in' })
      .set(panel.current, { x: 0 }).to(panel.current, { opacity: 1, duration: 0.2 })
  })
  const undo = () => f && api.undecide(hid, f.key).then(after, (e) => setError(e.message))
  const sendOn = (on: boolean) => f && (on ? api.sendSecond(hid, f.key) : api.unsendSecond(hid, f.key)).then(() => second.reload(), (e) => setError(e.message))
  const addNote = (discuss: boolean) => f && note.trim() && api.addNote(hid, { key: f.key, text: note.trim(), discuss }).then(() => { setNote(''); reload() }, (e) => setError(e.message))

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest('input, select, textarea')) return
      const scratch = !!f?.blind           // there is no answer to accept: the reviewer chooses one
      if (e.key === 'a' && !scratch) decide({ decision: 'accept' })
      else if (e.key === 'r') decide({ decision: 'reject' })
      else if (e.key === 'j') move(1)
      else if (e.key === 'k') move(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const auto = run.findings.filter((x) => x.route === 'accept').length
  return (
    <>
      <PageHead tour="review-head" title="Review" lede="The passages the AI was not sure about, each on the page it came from, mixed with a few to classify yourself. Accept, correct or reject, or choose the code. Every decision is saved and teaches the next run. A decided passage can be sent to the second reviewer." />
      <div className="row" data-tour="review-progress" style={{ marginBottom: 16 }}>
        <div className="progress" style={{ flex: 1 }}><i style={{ width: `${queue.length ? (done / queue.length) * 100 : 0}%` }} /></div>
        <b>{done} of {queue.length} decided</b>
        <span className="muted small">{auto} others were accepted automatically{chosen.size > 0 && ` · ${chosen.size} sent to the second reviewer`}</span>
      </div>
      {!queue.length && <div className="empty"><b>Nothing to review</b>Every passage for {hospital?.name} passed its checks and its bar.</div>}
      {queue.length > 0 && (
        <div className="review">
          <div className="card queue" data-tour="review-queue" role="listbox" aria-label="Passages to review">
            {queue.map((x) => {
              const v = verdict(x)
              return (
                <button key={x.key} role="option" aria-selected={x.key === sel} className={`q-item ${x.key === sel ? 'sel' : ''} ${v ? 'done' : ''}`} onClick={() => setSel(x.key)}>
                  <span className="q1"><span>{x.blind ? (x.domain ? name(x.domain) : 'Classify this passage') : name((run.findings_before_review.find((o) => o.key === x.key) ?? x).domain)}</span>
                    {v ? <span className={`badge ${v.decision === 'reject' ? 'bad' : 'good'}`}>{x.blind ? (v.decision === 'reject' ? 'Not a finding' : 'Classified') : v.decision === 'reject' ? 'Rejected' : v.decision === 'edit' ? 'Corrected' : 'Accepted'}</span>
                      : x.blind ? <span className="badge info">To classify</span> : <span className={`badge ${x.check === 'not_found' ? 'bad' : 'warn'}`}>{x.check === 'not_found' ? 'Quote not found' : x.audit ? 'Random check' : x.label_only ? 'Label only' : x.ocr ? 'Read from picture' : 'Unsure'}</span>}</span>
                  <span className="q2">{x.quote}</span>
                </button>
              )
            })}
          </div>

          {f && original && f.blind && (
            <div className="card card-pad" data-tour="review-panel" ref={panel}>
              <div className="row between">
                <div>
                  <h2>{f.reviewed ? (f.final === 'rejected' ? 'Not a finding' : <>{name(f.domain)} <span className="muted" style={{ fontWeight: 500 }}>as</span> {mech(f.mechanism)}</>) : 'Classify this passage'}</h2>
                  <p className="sub">{f.doc_type === 'IS' ? 'Implementation strategy' : 'Needs assessment'}, page {pageNo ?? 'unknown'}{f.reviewed && <> · classified by {f.reviewer || 'a reviewer'}</>}</p>
                </div>
                <div className="row">
                  <button className="btn sm" onClick={() => move(-1)} aria-label="Previous passage"><ChevronUp /><kbd>K</kbd></button>
                  <button className="btn sm" onClick={() => move(1)} aria-label="Next passage"><ChevronDown /><kbd>J</kbd></button>
                </div>
              </div>
              <h3 className="mt">The passage</h3>
              <blockquote className="quote" style={{ marginTop: 8 }}>{f.quote}</blockquote>
              <p className="sub">Read the passage on its page and choose the domain it is about and how the hospital is involved. If it states no need and no activity of the hospital, it is not a finding.</p>
              <h3 className="mt">The page</h3>
              <div style={{ marginTop: 8 }}><PageView doc={doc} page={pageNo} text={page?.text ?? ''} quote={f.quote} boxes={f.boxes} part={page?.part} /></div>
              <div className="decide" data-tour="review-decide">
                <label className="field inline">Domain
                  <select value={own.domain} onChange={(e) => setOwn({ ...own, domain: e.target.value })}>
                    <option value="">Choose</option>
                    {codebook.domains.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select></label>
                <label className="field inline">How the hospital is involved
                  <select value={own.mechanism} onChange={(e) => setOwn({ ...own, mechanism: e.target.value })}>
                    <option value="">Choose</option>
                    {codebook.mechanisms.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                  </select></label>
                <button className="btn good" disabled={!own.domain || !own.mechanism} onClick={() => decide({ domain: own.domain, mechanism: own.mechanism })}><Check />Save</button>
                <button className="btn bad" onClick={() => decide({ decision: 'reject' })}><X />Not a finding <kbd>R</kbd></button>
                {f.reviewed && <button className="btn" onClick={undo}><Undo2 />Undo</button>}
              </div>
              {f.reviewed && <SendOn chosen={chosen.has(f.key)} decided={seconded.has(f.key)} onChange={sendOn} />}
              <div className="notes" data-tour="review-notes">
                <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="A note. It is saved with your decision." aria-label="Note" />
              </div>
              {error && <div className="note warn mt">{error}</div>}
            </div>
          )}
          {f && original && !f.blind && (
            <div className="card card-pad" data-tour="review-panel" ref={panel}>
              <div className="row between">
                <div>
                  <h2>{name(original.domain)} <span className="muted" style={{ fontWeight: 500 }}>as</span> {mech(original.mechanism)}</h2>
                  <p className="sub">{f.doc_type === 'IS' ? 'Implementation strategy' : 'Needs assessment'}, page {pageNo ?? 'unknown'} · classified by {f.model}
                    {f.reviewed && <> · decided by {f.reviewer || 'a reviewer'}{f.domain !== original.domain && <>, moved to <b>{name(f.domain)}</b></>}{f.mechanism !== original.mechanism && <>, mechanism changed to <b>{mech(f.mechanism)}</b></>}</>}</p>
                </div>
                <div className="row">
                  <button className="btn sm" onClick={() => move(-1)} aria-label="Previous passage"><ChevronUp /><kbd>K</kbd></button>
                  <button className="btn sm" onClick={() => move(1)} aria-label="Next passage"><ChevronDown /><kbd>J</kbd></button>
                </div>
              </div>

              <h3 className="mt">The quote the AI gave</h3>
              <blockquote className="quote" style={{ marginTop: 8 }}>{f.quote}</blockquote>
              {f.label_only && <p className="sub">This quote is a label, not a sentence.{f.above ? <> On the page it sits under: <b>{f.above}</b></> : ''}</p>}

              {(<>
                <h3 className="mt">Why it is here</h3>
                <div className="row" style={{ marginTop: 8 }}>{f.reasons.length ? f.reasons.map((r) => <span key={r} className={`badge ${r.includes('not in the document') ? 'bad' : 'warn'}`}>{r}</span>) : <span className="badge info">{f.audit ? 'A random check of a passage the AI accepted' : 'Score below the bar'}</span>}</div>
                <div className="row" style={{ marginTop: 12 }}>
                  <span className="small muted" style={{ width: 150 }}>Score {f.score.toFixed(2)} · bar {f.threshold.toFixed(2)}</span>
                  <div className="score-bar" style={{ flex: 1 }}><i style={{ width: `${f.score * 100}%` }} /><em style={{ left: `${f.threshold * 100}%` }} /></div>
                </div>
                <ScoreWhy f={f} />
                {f.meaning_supported === false && !f.argued && <p className="sub">Second reader: {f.meaning_reason}</p>}
                {f.second_look && <div className={`note mt ${f.second_look.supported ? '' : 'warn'}`}><Info /><span><b>{f.second_look.strong ? 'Also checked by a stronger model' : 'Read again with the neighbouring page'}.</b> It {f.second_look.supported ? 'supports the code' : 'does not support the code'}: {f.second_look.reason}
                  {(f.second_look.pages_before.length > 0 || f.second_look.page_after) && <> It was shown page {[...f.second_look.pages_before, f.second_look.page_after].filter(Boolean).join(' and ')} as well.</>}</span></div>}
                {f.argued && f.argued.verdict !== 'stands' && <div className="note warn mt"><Info /><span><b>A checker argued against this code.</b> {f.argued.argument}
                  {f.argued.was ? <> The first model changed its answer from {name(f.argued.was.domain)} as {mech(f.argued.was.mechanism)}.</> : <> The first model kept its code{f.argued.reply_reason ? `: ${f.argued.reply_reason}` : '.'}</>}
                  {f.argued.suggest && !f.argued.was && !f.reviewed && <> <button className="btn sm" onClick={() => decide({ decision: 'edit', domain: f.argued!.suggest!.domain !== original.domain ? f.argued!.suggest!.domain : undefined, mechanism: f.argued!.suggest!.mechanism !== original.mechanism ? f.argued!.suggest!.mechanism : undefined })}>Use the checker's proposal: {name(f.argued.suggest.domain)} as {mech(f.argued.suggest.mechanism)}</button></>}</span></div>}
                {f.copied && <div className="note mt"><Info /><span>This decision was made on the same words in {f.copied.hospital} ({f.copied.doc_type === 'IS' ? 'strategy' : 'needs assessment'}, page {f.copied.page ?? '?'}) and applied here. Decide it yourself to change it for this hospital only.</span></div>}
              </>)}

              <h3 className="mt">The page</h3>
              <div style={{ marginTop: 8 }}>
                <PageView doc={doc} page={pageNo} text={page?.text ?? ''} quote={f.check === 'not_found' ? '' : f.quote} boxes={f.boxes} part={page?.part} />
                {f.check === 'not_found' && <p className="sub">Nothing is marked because these exact words do not appear in the document. Compare the quote with the page.</p>}
              </div>

              <div className="decide" data-tour="review-decide">
                <button className="btn good" onClick={() => decide({ decision: 'accept' })}><Check />Accept <kbd>A</kbd></button>
                <button className="btn bad" onClick={() => decide({ decision: 'reject' })}><X />Reject <kbd>R</kbd></button>
                <label className="field inline">Correct the domain
                  <select value="" onChange={(e) => e.target.value && decide({ decision: 'edit', domain: e.target.value })}>
                    <option value="">Choose</option>
                    {codebook.domains.filter((d) => d.id !== original.domain).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select>
                </label>
                <label className="field inline">Correct the mechanism
                  <select value="" onChange={(e) => e.target.value && decide({ decision: 'edit', mechanism: e.target.value })}>
                    <option value="">Choose</option>
                    {codebook.mechanisms.filter((m) => m.id !== original.mechanism).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                  </select>
                </label>
                {verdict(f) && !f.copied && <button className="btn" onClick={undo}><Undo2 />Undo the decision</button>}
              </div>

              <div className="notes" data-tour="review-notes">
                <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="A note. It is saved with your decision, or on its own with the buttons on the right." aria-label="Note" />
                <div className="row">
                  <button className="btn sm" disabled={!note.trim()} onClick={() => addNote(false)}><MessageSquare />Save as a note</button>
                  <button className="btn sm" disabled={!note.trim()} onClick={() => addNote(true)}><Flag />Flag for the team to discuss</button>
                </div>
                {notes.map((n) => <p key={n.id} className="small"><b>{n.by_name}</b>{n.discuss ? <> <span className={`badge ${n.resolved ? '' : 'warn'}`}>{n.resolved ? 'discussed' : 'to discuss'}</span></> : null} {n.text}</p>)}
              </div>
              {error && <div className="note warn mt">{error}</div>}
              {f.reviewed && <p className="sub">Saved for everyone. It is now a worked example for {name(original.domain)} on the next run. See the <Link to="/feedback">human feedback loop</Link>.</p>}
              {f.reviewed && !f.copied && <SendOn chosen={chosen.has(f.key)} decided={seconded.has(f.key)} onChange={sendOn} />}
            </div>
          )}
        </div>
      )}
    </>
  )
}

/** After a passage is decided, it can go on to the second reviewer, who sees it without the decision. */
function SendOn({ chosen, decided, onChange }: { chosen: boolean; decided: boolean; onChange: (on: boolean) => void }) {
  return (
    <div className="row mt" data-tour="review-second">
      {chosen
        ? <><span className="badge info">{decided ? 'Decided by the second reviewer' : 'With the second reviewer'}</span>{!decided && <button className="btn sm" onClick={() => onChange(false)}>Take it back</button>}</>
        : <button className="btn sm" onClick={() => onChange(true)}><Send />Send to the second reviewer</button>}
    </div>
  )
}

export default function Review() {
  const { hospital } = useApp()
  const run = useData(() => api.run(), [hospital?.summary?.at])
  const codebook = useData(() => api.codebook())
  if (run.error) return <NoRun status={run.status} error={run.error} />
  if (!run.data || !codebook.data) return <Loading />
  return <Desk run={run.data} codebook={codebook.data} reload={run.reload} />
}
