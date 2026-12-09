import { GitCompare, Info, Repeat } from 'lucide-react'
import { useState } from 'react'
import { type Shown, api, useData } from '../api'
import { useApp } from '../components/Shell'
import { Loading, NoRun, PageHead, Seg, fmt } from '../components/ui'

/** The same pages classified again by the same model: what comes out every time, and what comes and goes. */
function Again({ model, rate }: { model: string; rate: number }) {
  const { hospital, runs, refresh } = useApp()
  const done = runs.filter((r) => r.kind.startsWith('repeat:') && r.status === 'done').length
  const result = useData(() => (hospital ? api.stability(hospital.id) : Promise.resolve(null)), [hospital?.id, done])
  const [pages, setPages] = useState(8)
  const [repeats, setRepeats] = useState(2)
  const [message, setMessage] = useState('')
  const active = runs.find((r) => r.hospital_id === hospital?.id && r.kind.startsWith('repeat:') && (r.status === 'queued' || r.status === 'running'))
  const start = () => api.startStability(hospital!.id, pages, repeats).then(() => { setMessage('The repeat runs have started. The result appears below when they finish.'); refresh() }, (e) => setMessage(e.message))
  const s = result.data
  return (
    <>
      <section className="card card-pad" data-tour="models-again">
        <h2><Repeat size={18} /> Classify the same pages again</h2>
        <p className="sub">A model does not give exactly the same answer every time. Here a sample of this hospital's pages is classified again by {model}, with the same instructions. A finding that appears in every run is stable. One that comes and goes is uncertain, whatever confidence the model stated. This hospital's results are not altered.</p>
        <div className="row mt">
          <label className="field inline">Pages<select value={pages} onChange={(e) => setPages(Number(e.target.value))}>{[5, 8, 15, 30].map((n) => <option key={n}>{n}</option>)}</select></label>
          <label className="field inline">Extra runs<select value={repeats} onChange={(e) => setRepeats(Number(e.target.value))}>{[2, 3, 4].map((n) => <option key={n}>{n}</option>)}</select></label>
          <button className="btn primary" disabled={!!active} onClick={start}>{active ? `${active.stage}…` : `Run, about ${fmt.usd(pages * repeats * rate + 0.01)}`}</button>
        </div>
        {message && <div className="note mt"><Info />{message}</div>}
      </section>
      {!s && <div className="empty mt-l"><b>No repeat runs yet for this hospital</b>Nothing here runs by itself. Start it above when you want to see how steady the answers are.</div>}
      {s && (
        <section className="card mt-l" data-tour="models-stable">
          <div className="card-pad"><h2>{s.runs} runs of the same {s.pages} pages</h2><p className="sub">The first run is the hospital's own. A finding is the same domain and mechanism on the same page. Cost of the extra runs: {fmt.usd(s.usd)}.</p></div>
          <div className="facts">
            <div className="fact"><div className="stat-n">{s.stable_share === null ? '–' : fmt.pct(s.stable_share)}</div><div className="stat-l">of {s.findings} findings appeared in every run</div></div>
            <div className="fact"><div className="stat-n">{s.unstable.length}</div><div className="stat-l">came and went between runs</div></div>
            <div className="fact"><div className="stat-n">{s.unstable_accepted}</div><div className="stat-l">of those had been accepted automatically in the hospital's own run</div></div>
            <div className="fact"><div className="stat-n">{s.confidence.stable?.toFixed(2) ?? '–'} / {s.confidence.unstable?.toFixed(2) ?? '–'}</div><div className="stat-l">the model's average stated confidence: stable findings / unstable ones</div></div>
          </div>
          {s.unstable.length > 0 && <div className="scroll-x"><table className="tbl">
            <thead><tr><th>Finding that came and went</th><th>Domain</th><th>Mechanism</th><th className="num">In runs</th><th className="num">Stated confidence</th><th>In the hospital's own run</th></tr></thead>
            <tbody>{s.unstable.map((u, i) => (
              <tr key={i}><td><span className="clip2">{u.quote}</span><span className="small muted">{u.doc_type} p. {u.page}</span></td><td><b>{u.domain}</b></td><td>{u.mechanism}</td>
                <td className="num">{u.in_runs} of {u.of}</td><td className="num">{u.confidence.toFixed(2)}</td>
                <td>{u.accepted ? <span className="badge warn">Accepted automatically</span> : <span className="muted">Sent to a person, or not found</span>}</td></tr>
            ))}</tbody>
          </table></div>}
          <div className="card-pad"><div className="note"><Info />If the unstable findings have about the same stated confidence as the stable ones, stated confidence is a poor guide for this model, and the bar should lean more on the checks. Unstable findings that were accepted automatically are the ones worth a look in Review.</div></div>
        </section>
      )}
    </>
  )
}

function List({ title, rows, tone }: { title: string; rows: Shown[]; tone: string }) {
  return (
    <div>
      <h3>{title} <span className={`badge ${tone}`}>{rows.length}</span></h3>
      {rows.slice(0, 12).map((r, i) => (
        <p key={i} className="small" style={{ marginTop: 8 }}><b>{r.domain}</b> · {r.mechanism} <span className="muted">({r.doc_type} p. {r.page}, score {r.score.toFixed(2)}{r.check === 'not_found' ? ', quote not found' : ''})</span><br />"{r.quote}"</p>
      ))}
      {rows.length > 12 && <p className="sub">and {rows.length - 12} more.</p>}
      {!rows.length && <p className="sub">None.</p>}
    </div>
  )
}

/** X. The same pages classified by a second model, and where the two differ. */
export default function Models() {
  const { hospital, me, runs, refresh } = useApp()
  const run = useData(() => api.run(), [hospital?.summary?.at])
  const done = runs.filter((r) => r.kind.startsWith('compare:') && r.status === 'done').length
  const compared = useData(() => (hospital ? api.compared(hospital.id) : Promise.resolve([])), [hospital?.id, done])
  const [picked, setModel] = useState('claude-haiku-5-5')
  const [pages, setPages] = useState(8)
  const [message, setMessage] = useState('')
  const [view, setView] = useState<'two' | 'again'>('two')
  const costs = useData(() => api.costs())
  if (run.error) return <NoRun status={run.status} error={run.error} />
  if (!run.data || !compared.data) return <Loading />
  const used = run.data.manifest.routing.coding.model
  const label = (id: string) => me.models[id] ?? (id.startsWith('mock') ? 'the stand-in' : id)
  const choices = Object.entries(me.models).filter(([id]) => id !== used)
  const model = choices.some(([id]) => id === picked) ? picked : choices[0]?.[0] ?? ''      // the models on offer differ between the live version and the mock
  const active = runs.find((r) => r.hospital_id === hospital?.id && r.kind.startsWith('compare:') && (r.status === 'queued' || r.status === 'running'))
  const start = () => api.compare(hospital!.id, model, pages).then(() => { setMessage('The comparison has started. It appears below when it finishes.'); refresh() }, (e) => setMessage(e.message))
  const rate = costs.data?.per_page_usd ?? 0.006
  const factor = model.includes('haiku') ? 0.06 : model.includes('opus') ? 2 : 1

  const head = (
    <PageHead tour="models-head" title="Compare models" lede={`${run.data.hospital.name} was classified by ${label(used)}. Classify a sample of the same pages with another model, or with the same model again, and see where the answers agree and differ.`}>
      <span data-tour="models-tabs"><Seg value={view} onChange={setView} options={[{ value: 'two', label: 'Two models' }, { value: 'again', label: 'The same model again' }]} /></span>
    </PageHead>
  )
  if (view === 'again') return <>{head}<Again model={label(used)} rate={rate} /></>

  return (
    <>
      {head}
      <section className="card card-pad" data-tour="models-start">
        <h2><GitCompare size={18} /> Run a comparison</h2>
        <p className="sub">The same pages, the same codebook and the same checks; only the model that classifies changes. This hospital's results are not altered.</p>
        <div className="row mt">
          <label className="field inline">Second model<select value={choices.some(([id]) => id === model) ? model : choices[0]?.[0]} onChange={(e) => setModel(e.target.value)}>{choices.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label>
          <label className="field inline">Pages<select value={pages} onChange={(e) => setPages(Number(e.target.value))}>{[5, 8, 15, 30].map((n) => <option key={n}>{n}</option>)}</select></label>
          <button className="btn primary" disabled={!!active} onClick={start}>{active ? `${active.stage}…` : `Compare, about ${fmt.usd(pages * rate * factor + 0.02)}`}</button>
        </div>
        {message && <div className="note mt"><Info />{message}</div>}
      </section>

      {compared.data.length === 0 && <div className="empty mt-l"><b>No comparison yet for this hospital</b>Choose a model above. A sample of pages costs a few cents.</div>}
      {compared.data.map((c) => {
        const total = c.both.length + c.only_main.length + c.only_other.length || 1
        return (
          <section className="card mt-l" key={c.model} data-tour="models-result">
            <div className="card-pad">
              <h2>{label(c.main_model)} and {label(c.model)}, on {c.pages} pages</h2>
              <p className="sub">A "same" finding is the same domain and mechanism on the same page. Cost of this comparison: {fmt.usd(c.usd)}.</p>
            </div>
            <div className="facts">
              <div className="fact"><div className="stat-n">{fmt.pct(c.both.length / total)}</div><div className="stat-l">of all findings were made by both models</div></div>
              <div className="fact"><div className="stat-n">{c.only_main.length}</div><div className="stat-l">only by {label(c.main_model)}</div></div>
              <div className="fact"><div className="stat-n">{c.only_other.length}</div><div className="stat-l">only by {label(c.model)}</div></div>
              <div className="fact"><div className="stat-n">{c.not_found.main} / {c.not_found.other}</div><div className="stat-l">quotes not in the document, first model / second model</div></div>
            </div>
            <div className="card-pad grid cols-3">
              <List title="Both" rows={c.both} tone="good" />
              <List title={`Only ${label(c.main_model)}`} rows={c.only_main} tone="info" />
              <List title={`Only ${label(c.model)}`} rows={c.only_other} tone="warn" />
            </div>
            <div className="card-pad" style={{ paddingTop: 0 }}><div className="note"><Info />Agreement between two models is not accuracy: both can be wrong together. Read the passages only one model found, and compare each model with hand-coded hospitals before choosing.</div></div>
          </section>
        )
      })}
    </>
  )
}
