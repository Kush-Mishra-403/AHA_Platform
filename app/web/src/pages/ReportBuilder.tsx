import { FileDown, Info, PenLine, Printer } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api, useData } from '../api'
import { useApp } from '../components/Shell'
import { Failed, Loading, PageHead, fmt } from '../components/ui'
import ChartView from '../report/Charts'
import { type Block, blocks } from '../report/model'
import { downloadWord } from '../report/word'

/** One block of the report, as it is printed. */
function Draw({ b }: { b: Block }) {
  if (b.t === 'cover') return (
    <header className="r-cover">
      <div className="r-eyebrow">Research report</div>
      <h1>{b.title}</h1>
      <p className="r-sub">{b.subtitle}</p>
      <p className="r-date">{b.date}</p>
      <div className="r-key">
        <b>Key findings</b>
        {b.findings.length ? <ul>{b.findings.map((f) => <li key={f}>{f}</li>)}</ul> : <p className="muted">Write the text with the AI to fill the key findings.</p>}
      </div>
    </header>
  )
  if (b.t === 'h1') return <h2 className="r-h1">{b.text}</h2>
  if (b.t === 'h2') return <h3 className="r-h2">{b.text}</h3>
  if (b.t === 'p') return <p className={b.muted ? 'r-p muted' : 'r-p'}>{b.strong ? <b>{b.text}</b> : b.text}</p>
  if (b.t === 'quote') return <blockquote className="r-quote">“{b.text}”<cite>{b.source}</cite></blockquote>
  if (b.t === 'list') return <ul className="r-list">{b.items.map((i) => <li key={i}>{i}</li>)}</ul>
  if (b.t === 'break') return <div className="r-break" />
  if (b.t === 'table') return (
    <figure className="r-table">
      <figcaption>Table {b.n}. {b.title}</figcaption>
      <table><thead><tr>{b.head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{b.rows.map((r, i) => <tr key={i} className={b.bands?.includes(i) ? 'band' : ''}>{r.map((v, j) => <td key={j}>{v}</td>)}</tr>)}</tbody></table>
      {b.note && <p className="r-note">{b.note}</p>}
    </figure>
  )
  return (
    <figure className="r-figure">
      <figcaption>Figure {b.n}. {b.title}</figcaption>
      <p className="r-note">{b.reading}</p>
      <ChartView n={b.n} chart={b.chart} />
    </figure>
  )
}

/** The report: one hospital, or all of them, as a document to read, print or download in Word. */
export default function ReportBuilder() {
  const { hospitals, me } = useApp()
  const [scope, setScope] = useState({ hospital_id: '', state: '', setting: '' })
  const q = useData(() => api.report(scope), [scope.hospital_id, scope.state, scope.setting])
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState('')
  const run = hospitals.filter((h) => h.summary)
  const states = [...new Set(run.map((h) => h.state).filter(Boolean))].sort()
  const list = useMemo(() => (q.data && !q.data.data.empty ? blocks(q.data.data, q.data.text) : []), [q.data])
  if (q.error) return <Failed error={q.error} />
  const text = q.data?.text
  const write = () => { setBusy('write'); setMessage(''); api.writeReport(scope).then(() => { setBusy(''); q.reload() }, (e) => { setBusy(''); setMessage(e.message) }) }
  const word = () => { setBusy('word'); const name = (q.data!.data.scope.kind === 'hospital' ? q.data!.data.hospital!.name : 'Community benefit report').replace(/[^A-Za-z0-9 ]+/g, '').trim()
    downloadWord(list, `${name}.docx`).then(() => setBusy(''), (e) => { setBusy(''); setMessage(e.message) }) }

  return (
    <>
      <div className="no-print">
        <PageHead tour="report-builder" title="Report" lede="The findings as a document: for one hospital, or for all of them. It follows the structure of the sample AHA report, with every figure and table drawn from the accepted passages, and text the AI writes from those numbers only." />
        <section className="card card-pad r-controls" data-tour="report-scope">
          <label className="field inline">Report on
            <select value={scope.hospital_id} onChange={(e) => setScope({ hospital_id: e.target.value, state: '', setting: '' })}>
              <option value="">All hospitals together</option>
              {run.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
            </select></label>
          {!scope.hospital_id && <>
            <label className="field inline">State<select value={scope.state} onChange={(e) => setScope({ ...scope, state: e.target.value })}><option value="">Every state</option>{states.map((s) => <option key={s} value={s}>{s}</option>)}</select></label>
            <label className="field inline">Setting<select value={scope.setting} onChange={(e) => setScope({ ...scope, setting: e.target.value })}><option value="">Rural and urban</option><option value="Rural">Rural</option><option value="Urban">Urban</option></select></label>
          </>}
          <span className="spacer" />
          <button className="btn primary" disabled={!!busy || !list.length} onClick={write} data-tour="report-write"><PenLine />{busy === 'write' ? 'Writing…' : text ? 'Write the text again' : 'Write the text with the AI'}</button>
          <button className="btn" disabled={!!busy || !list.length} onClick={word}><FileDown />{busy === 'word' ? 'Making the file…' : 'Download Word'}</button>
          <button className="btn" disabled={!list.length} onClick={() => window.print()}><Printer />Print or save as PDF</button>
        </section>
        <div className="note mt" style={{ marginBottom: 20 }}><Info /><span>{text
          ? <>Text written by {text.model === 'claude' ? 'Claude' : 'the offline stand-in'} on {new Date(text.at * 1000).toLocaleString('en-US')}{text.usd ? `, ${me.mock ? 'estimated at' : 'for'} ${fmt.usd(text.usd)}` : ''}. Write it again after new runs or reviews. Tables and figures always show the current results.</>
          : <>Tables and figures are ready. The text is written by the AI from this report's numbers when you ask{me.mock ? ' (in the mock, by the stand-in, which fills sentences with the numbers)' : ', for a few cents'}.</>}</span></div>
        {message && <div className="note warn" style={{ marginBottom: 20 }}>{message}</div>}
      </div>
      {!q.data ? <Loading /> : q.data.data.empty
        ? <div className="empty"><b>No hospital in this report has been run yet</b>Choose another scope, or run a hospital first.</div>
        : <article className="report-doc" data-tour="report-doc">{list.map((b, i) => <Draw key={i} b={b} />)}</article>}
    </>
  )
}
