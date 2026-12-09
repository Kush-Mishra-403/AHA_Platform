import { Info } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, useData } from '../api'
import { useApp } from '../components/Shell'
import { Bar, Failed, Loading, PageHead, fmt } from '../components/ui'

const TASK: Record<string, string> = {
  coding: 'Classifying pages', document_facts: 'Reading each document for its priorities', meaning_check: 'Second reading of doubtful passages',
  concept_induction: 'Suggesting new domains', page_read: 'Reading page pictures (scans and infographics)', wording: 'Drafting wording from review', ask: 'Answering questions', testing: 'Feature tests on a copy of the data (1 Dec 2026)',
}

/** W. What has been spent, on what, and what the whole sample would cost at this rate. */
export default function Costs() {
  const [size, setSize] = useState(460)
  const { me } = useApp()
  const { data, error } = useData(() => api.costs(size), [size])
  if (error) return <Failed error={error} />
  if (!data) return <Loading />
  const maxTask = Math.max(0.0001, ...data.by_task.map((t) => t.usd))
  const maxHospital = Math.max(0.0001, ...data.by_hospital.map((t) => t.usd))
  const maxDay = Math.max(0.0001, ...data.by_day.map((t) => t.usd))
  return (
    <>
      <PageHead tour="costs-head" title="Costs" lede="Every model call is priced as it happens. This page shows what has been spent, on which task, hospital and day, and what running the whole sample would cost at the rate measured so far." />
      <section className="card facts" data-tour="costs-numbers">
        <div className="fact"><div className="stat-n">{fmt.usd(data.total_usd)}</div><div className="stat-l">{me.mock ? 'estimated so far, for' : 'spent so far, in'} {fmt.int(data.calls)} {me.mock ? 'stand-in calls' : 'paid calls'}{data.cap_usd ? `. Cap: ${fmt.usd(data.cap_usd)}` : '. No cap is set'}</div></div>
        <div className="fact"><div className="stat-n">{data.per_hospital_usd === null ? '–' : fmt.usd(data.per_hospital_usd)}</div><div className="stat-l">for a hospital's first full run, on average over {data.hospitals_measured}</div></div>
        <div className="fact"><div className="stat-n">{data.per_page_usd === null ? '–' : '$' + data.per_page_usd.toFixed(4)}</div><div className="stat-l">to classify one page</div></div>
        <div className="fact"><div className="stat-n">{data.projection.usd === null ? '–' : fmt.usd0(data.projection.usd)}</div><div className="stat-l">for {fmt.int(size)} hospitals at this rate{data.projection.batch_usd !== null && `, or about ${fmt.usd0(data.projection.batch_usd)} at the half-price batch service`}</div></div>
      </section>
      {me.mock && <div className="note mt"><Info /><span><b>Real costs and estimates together.</b> The three real hospitals show what their real runs cost. The mock itself spends nothing: each stand-in call is priced as the live model for that task would be, from the words sent and returned. The invented documents are much shorter than real ones (about 20 pages a hospital, against 60 to 150). Measured on 38 real hospitals: $0.09 to $0.72 each for a first run, $0.27 on average.</span></div>}
      <div className="note mt"><Info /><span>A spending cap is optional and is set in <Link to="/settings/cost">Settings, Cost saving</Link>. With a cap, the tool adds each call's worst case to the total before sending it and refuses the call if the cap would be passed. Answers are saved, so a run that is stopped or repeated pays only for what is new.</span></div>

      <div className="grid cols-2 mt-l">
        <section className="card card-pad" data-tour="costs-task">
          <h2>By task</h2><p className="sub">What the money went on.</p>
          <div className="mt">{data.by_task.map((t) => <Bar key={t.task + t.model} label={<>{TASK[t.task] ?? t.task}<small className="src-line">{t.model} · {fmt.int(t.calls)} calls</small></>} value={t.usd} max={maxTask} text={fmt.usd(t.usd)} />)}</div>
          {!data.by_task.length && <div className="empty">Nothing has been spent yet.</div>}
        </section>
        <section className="card card-pad" data-tour="costs-hospital">
          <h2>By hospital</h2><p className="sub">Every run of the hospital, including re-coding and model comparisons.</p>
          <div className="mt">{data.by_hospital.map((t) => <Bar key={t.hospital_id} label={t.hospital} value={t.usd} max={maxHospital} text={fmt.usd(t.usd)} tone="res" />)}</div>
          {!data.by_hospital.length && <div className="empty">No hospital has been run yet.</div>}
        </section>
      </div>

      <div className="grid cols-2 mt-l">
        <section className="card card-pad" data-tour="costs-day">
          <h2>By day</h2>
          <div className="mt">{data.by_day.map((t) => <Bar key={t.day} label={t.day} value={t.usd} max={maxDay} text={fmt.usd(t.usd)} tone="mute" />)}</div>
          {!data.by_day.length && <div className="empty">Nothing has been spent yet.</div>}
        </section>
        <section className="card card-pad" data-tour="costs-project">
          <h2>The whole sample</h2>
          <p className="sub">Multiply the measured cost of a first full run by a number of hospitals.</p>
          <label className="field mt">Hospitals<input type="number" min={1} value={size} onChange={(e) => setSize(Math.max(1, Number(e.target.value) || 1))} /></label>
          <dl className="dl mt">
            <dt>At the direct price</dt><dd><b>{data.projection.usd === null ? 'Run a hospital first' : fmt.usd0(data.projection.usd)}</b></dd>
            <dt>At the batch price</dt><dd><b>{data.projection.batch_usd === null ? '–' : fmt.usd0(data.projection.batch_usd)}</b> (results within a day, half price; not built into this version yet)</dd>
          </dl>
          <p className="sub">Review, re-coding after codebook changes, and questions add to this. Scanned documents cost more, because each page picture is read by the model.</p>
        </section>
      </div>
    </>
  )
}
