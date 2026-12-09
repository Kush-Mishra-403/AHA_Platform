import { Check, ChevronDown, ChevronUp, Undo2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { type SecondItem, api, useData } from '../api'
import PageView from '../components/PageView'
import { useApp } from '../components/Shell'
import { Failed, Loading, PageHead } from '../components/ui'

const id = (x: SecondItem) => `${x.hospital_id}|${x.key}`

/** The second reviewer's screen: only the passages chosen for a second review, each classified without the first
 *  reviewer's decision or the AI's answer. */
export default function SecondReview() {
  const { me } = useApp()
  const queue = useData(() => api.secondQueue())
  const book = useData(() => api.codebook())
  const [sel, setSel] = useState<string>()
  const [own, setOwn] = useState({ domain: '', mechanism: '' })
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const items = queue.data?.items ?? []
  useEffect(() => { if (!items.some((x) => id(x) === sel)) { const first = items.find((x) => !x.mine) ?? items[0]; setSel(first && id(first)) } }, [items, sel])
  useEffect(() => { setOwn({ domain: '', mechanism: '' }); setNote(''); setError('') }, [sel])
  if (queue.error) return <Failed error={queue.error} />
  if (!queue.data || !book.data) return <Loading />
  const codebook = book.data
  const name = (d: string) => codebook.domains.find((x) => x.id === d)?.name ?? d
  const mech = (m: string) => codebook.mechanisms.find((x) => x.id === m)?.name ?? m
  const f = items.find((x) => id(x) === sel)
  const done = items.filter((x) => x.mine).length
  const move = (step: number) => { const i = items.findIndex((x) => id(x) === sel); const n = items[i + step]; if (n) setSel(id(n)) }
  const next = () => items.find((x, i) => i > items.findIndex((y) => id(y) === sel) && !x.mine) ?? items.find((x) => id(x) !== sel && !x.mine)
  const decide = (v: { decision?: 'reject'; domain?: string; mechanism?: string }) => f && api.decide(f.hospital_id, f.key, { ...v, note: note.trim() || undefined, pass: 2 })
    .then(() => { const n = next(); queue.reload(); if (n) setSel(id(n)) }, (e) => setError(e.message))
  const undo = () => f && api.undecide(f.hospital_id, f.key, true).then(queue.reload, (e) => setError(e.message))

  return (
    <>
      <PageHead tour="second-head" title="Second review" lede={<>You are the second reviewer, {me.user!.name}. Each passage here was decided by a first reviewer and chosen for a second look. You do not see their decision or the AI's answer: read the passage on its page and classify it yourself. Your decisions do not change the results. They measure how far two people agree.</>} />
      <div className="row" style={{ marginBottom: 16 }} data-tour="second-progress">
        <div className="progress" style={{ flex: 1 }}><i style={{ width: `${items.length ? (done / items.length) * 100 : 0}%` }} /></div>
        <b>{done} of {items.length} classified</b>
      </div>
      {!items.length && <div className="empty"><b>Nothing to review yet</b>Passages appear here once a first reviewer or the administrator sends them for a second review.</div>}
      {items.length > 0 && (
        <div className="review">
          <div className="card queue" role="listbox" aria-label="Passages for a second review" data-tour="second-queue">
            {items.map((x) => (
              <button key={id(x)} role="option" aria-selected={id(x) === sel} className={`q-item ${id(x) === sel ? 'sel' : ''} ${x.mine ? 'done' : ''}`} onClick={() => setSel(id(x))}>
                <span className="q1"><span>{x.hospital}</span>
                  {x.mine ? <span className={`badge ${x.mine.decision === 'reject' ? 'bad' : 'good'}`}>{x.mine.decision === 'reject' ? 'Not a finding' : 'Classified'}</span>
                    : <span className="badge info">To classify</span>}</span>
                <span className="q2">{x.quote}</span>
              </button>
            ))}
          </div>
          {f && (
            <div className="card card-pad" data-tour="second-panel">
              <div className="row between">
                <div>
                  <h2>{!f.mine ? 'Classify this passage' : f.mine.decision === 'reject' ? 'Not a finding' : <>{name(f.mine.domain!)} <span className="muted" style={{ fontWeight: 500 }}>as</span> {mech(f.mine.mechanism!)}</>}</h2>
                  <p className="sub">{f.hospital} · {f.doc_type === 'IS' ? 'Implementation strategy' : 'Needs assessment'}, page {f.page ?? 'unknown'}</p>
                </div>
                <div className="row">
                  <button className="btn sm" onClick={() => move(-1)} aria-label="Previous passage"><ChevronUp /></button>
                  <button className="btn sm" onClick={() => move(1)} aria-label="Next passage"><ChevronDown /></button>
                </div>
              </div>
              <h3 className="mt">The passage</h3>
              <blockquote className="quote" style={{ marginTop: 8 }}>{f.quote}</blockquote>
              <p className="sub">Choose the domain it is about and how the hospital is involved. If it states no need and no activity of the hospital, it is not a finding.</p>
              <h3 className="mt">The page</h3>
              <div style={{ marginTop: 8 }}><PageView doc={f.doc} page={f.page} text={f.text} quote={f.check === 'not_found' ? '' : f.quote} boxes={f.boxes} part={f.part} /></div>
              <div className="decide" data-tour="second-decide">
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
                <button className="btn bad" onClick={() => decide({ decision: 'reject' })}><X />Not a finding</button>
                {f.mine && <button className="btn" onClick={undo}><Undo2 />Undo</button>}
              </div>
              <div className="notes"><textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="A note. It is saved with your decision." aria-label="Note" /></div>
              {error && <div className="note warn mt">{error}</div>}
            </div>
          )}
        </div>
      )}
    </>
  )
}
