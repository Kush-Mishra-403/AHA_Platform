import { CornerDownLeft, Info } from 'lucide-react'
import { useRef, useState } from 'react'
import { type Answer, api, useData } from '../api'
import { useApp } from '../components/Shell'
import { PageHead, fmt } from '../components/ui'
import { gsap, reducedMotion, useGSAP } from '../lib/motion'

const SAMPLES = [
  'Which needs have no plan or no resources, and at which hospitals?',
  'Which domains do hospitals name as a need but leave out of their strategy?',
  'How do hospitals address food insecurity? Give examples with quotes.',
  'Which hospitals fund outside organisations, and for what?',
  'What do rural and urban hospitals do differently?',
]

function Result({ a }: { a: Answer }) {
  const ref = useRef<HTMLDivElement>(null)
  useGSAP(() => { if (!reducedMotion()) gsap.from(ref.current!.children, { opacity: 0, y: 8, stagger: 0.08, duration: 0.4 }) }, { scope: ref, dependencies: [a], revertOnUpdate: true })
  return (
    <div className="answer" ref={ref} aria-live="polite">
      {a.cannot_answer && <span className="badge warn">The data cannot answer this</span>}
      <p style={{ fontSize: 16.5 }}>{a.answer}</p>
      {a.table.rows.length > 0 && (
        <div className="scroll-x mt"><table className="tbl">
          <thead><tr>{a.table.head.map((h, i) => <th key={i}>{h}</th>)}</tr></thead>
          <tbody>{a.table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
        </table></div>
      )}
      {a.quotes.map((q, i) => <blockquote key={i} className="quote sm">"{q.quote}" <span className="muted">({q.hospital}, {q.document} p. {q.page})</span></blockquote>)}
      <p className="sub">Answered by the AI from the stored results only. Cost {fmt.usd(a.usd)}. Check a number against the table or a quote against its page before using it.</p>
    </div>
  )
}

/** V. Questions answered by a model, from the stored results of every hospital. */
export default function Ask() {
  const { hospitals } = useApp()
  const past = useData(() => api.questions())
  const [text, setText] = useState('')
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const ready = hospitals.filter((h) => h.summary).length
  const ask = (q: string) => {
    setText(q); setBusy(true); setError(''); setAnswer(null)
    api.ask(q).then((a) => { setAnswer(a); setBusy(false); past.reload() }, (e) => { setError(e.message); setBusy(false) })
  }
  return (
    <>
      <PageHead tour="ask-head" title="Ask the data" lede={`Ask a question in plain words. The AI answers from the stored results of the ${ready} hospital${ready === 1 ? '' : 's'} run so far, shows the table it used and the quotes behind it, and says so when the data cannot answer.`} />
      <section data-tour="ask-box" className="card card-pad">
        <form className="ask-box" onSubmit={(e) => { e.preventDefault(); if (text.trim() && !busy) ask(text.trim()) }}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about needs, plans, domains, mechanisms or hospitals" aria-label="Your question" />
          <button className="btn primary" style={{ height: 44 }} disabled={busy || !ready}>{busy ? 'Thinking…' : <>Ask <CornerDownLeft /></>}</button>
        </form>
        <div className="row mt" data-tour="ask-samples">{SAMPLES.map((q) => <button key={q} className="btn sm" disabled={busy || !ready} onClick={() => ask(q)}>{q}</button>)}</div>
        {!ready && <div className="note mt"><Info />No hospital has been run yet, so there is nothing to answer from.</div>}
        {error && <div className="note warn mt">{error}</div>}
        {answer && <Result a={answer} />}
      </section>
      <div className="note mt-l" data-tour="ask-note"><Info /><span>Each question is one call to the model and costs a few cents. The model sees the needs, the codes applied with one quote each, and the Schedule H table of every hospital. It does not see the full documents, so for the exact wording of a passage use Search.</span></div>
      {(past.data?.length ?? 0) > 0 && (
        <section className="card mt-l" data-tour="ask-past">
          <div className="card-pad"><h2>Asked before</h2></div>
          <table className="tbl"><tbody>{past.data!.map((q) => (
            <tr key={q.id} className="click" onClick={() => { setText(q.question); setAnswer(q.answer) }}>
              <td><b>{q.question}</b><small className="src-line">{q.by_name} · {new Date(q.at * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })} · {fmt.usd(q.usd)}</small></td>
              <td className="small muted">{q.answer.answer.slice(0, 160)}{q.answer.answer.length > 160 ? '…' : ''}</td>
            </tr>
          ))}</tbody></table>
        </section>
      )}
    </>
  )
}
