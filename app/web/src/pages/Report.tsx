import { Download, Printer } from 'lucide-react'
import { type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, useData } from '../api'
import { Failed, Loading, PageHead, fmt, tipProps } from '../components/ui'
import { StateMap } from './Across'

const STATUS: Record<string, [string, string]> = {
  connected: ['Named, planned and resourced', 'var(--res)'],
  no_resources: ['Planned, no resources stated', 'var(--plan)'],
  not_addressed_reason: ['Not addressed, reason given', '#9aa7bd'],
  not_addressed_no_reason: ['Not addressed, no reason', 'var(--bad)'],
  no_strategy: ['No plan found', 'var(--need)'],
}

function save(name: string, head: string[], rows: (string | number)[][]) {
  const cell = (v: string | number) => `"${String(v).replace(/"/g, '""')}"`
  const csv = '﻿' + [head, ...rows].map((r) => r.map(cell).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function Figure({ n, title, reading, data, children }: { n: number; title: string; reading: string; data: () => void; children: ReactNode }) {
  return (
    <section className="card card-pad figure" data-tour={`fig-${n}`}>
      <div className="row between">
        <div><small className="muted">Figure {n}</small><h2>{title}</h2></div>
        <button className="btn sm no-print" onClick={data}><Download />Data (CSV)</button>
      </div>
      <p className="sub">{reading}</p>
      <div className="mt">{children}</div>
    </section>
  )
}

/** S. Figures for the report, drawn from accepted passages. Every bar opens the passages behind it. */
export default function Report() {
  const { data, error } = useData(() => api.across())
  const go = useNavigate()
  if (error) return <Failed error={error} />
  if (!data) return <Loading />
  const n = data.hospitals.length
  if (!n) return (<><PageHead title="Report figures" lede="Charts and tables for the report, each number linked to the passages behind it." /><div className="empty"><b>No hospital has been run yet</b>Figures appear as hospitals are run. <Link to="/upload">Go to Upload and runs</Link></div></>)

  const domains = [...data.domains].filter((d) => d.any).sort((a, b) => b.named + b.planned - (a.named + a.planned))
  const mechs = data.mechanisms.filter((m) => m.id !== 'priority')
  const tone: Record<string, string> = { internal: 'var(--plan)', partnership: 'var(--res)', grant: 'var(--need)' }
  const totalStatus = Object.values(data.thread_status).reduce((a, b) => a + b, 0) || 1
  const totals = data.hospitals.reduce((a, h) => ({ f: a.f + h.findings, auto: a.auto + h.automatic, wait: a.wait + h.waiting }), { f: 0, auto: 0, wait: 0 })
  const pct = (x: number) => `${Math.round((x / n) * 100)}%`

  return (
    <>
      <PageHead tour="report-head" title="Report figures" lede={`Five figures from the ${n} hospital${n === 1 ? '' : 's'} run so far, built only from accepted passages. Select a bar to read the passages behind it. Print the page, or take the numbers as CSV.`}>
        <button className="btn sm" onClick={() => window.print()}><Printer />Print or save as PDF</button>
      </PageHead>
      {n < 10 && <div className="note warn no-print" style={{ marginBottom: 20 }}>With {n} hospital{n === 1 ? '' : 's'}, these figures show the shape of the report, not findings. Shares are of the hospitals run so far, with no sampling weights.</div>}
      <div className="stack">
        <Figure n={1} title="What hospitals name as a need, and what they plan for" data={() => save('figure1_need_and_plan.csv', ['Domain', 'Hospitals naming it as a need', 'Hospitals with it in the strategy', 'Named but not in the strategy', 'Hospitals run'], domains.map((d) => [d.name, d.named, d.planned, d.gap, n]))}
          reading="For each domain, the share of hospitals that name it in the needs assessment (orange) and that have it in the implementation strategy (blue). A long orange bar with a short blue one is a need without a plan.">
          {domains.map((d) => (
            <div className="pair" key={d.id}>
              <span className="pair-name">{d.name}</span>
              <div className="pair-bars" onClick={() => go(`/search?domain=${d.id}`)} {...tipProps(`${d.name}: named by ${d.named} of ${n}, planned by ${d.planned} of ${n}. Select to read the passages.`)}>
                <div className="bar-track"><div className="bar-fill need" style={{ width: `${(d.named / n) * 100}%` }} /></div>
                <div className="bar-track"><div className="bar-fill" style={{ width: `${(d.planned / n) * 100}%` }} /></div>
              </div>
              <span className="pair-val">{pct(d.named)}<br />{pct(d.planned)}</span>
            </div>
          ))}
          <div className="legend mt"><span><i style={{ background: 'var(--need)' }} />Named as a need</span><span><i style={{ background: 'var(--plan)' }} />In the strategy</span></div>
        </Figure>

        <Figure n={2} title="How hospitals are involved, by domain" data={() => save('figure2_mechanisms.csv', ['Domain', ...mechs.map((m) => m.name), 'Hospitals acting'], domains.map((d) => [d.name, ...mechs.map((m) => d.mechanisms[m.name] ?? 0), d.acting]))}
          reading="For each domain, how many hospitals run an activity themselves, work with a named partner, or fund another organisation. A hospital can do more than one.">
          {domains.filter((d) => d.acting).map((d) => {
            const sum = mechs.reduce((a, m) => a + (d.mechanisms[m.name] ?? 0), 0) || 1
            return (
              <div className="bar-row" key={d.id} onClick={() => go(`/search?domain=${d.id}`)} style={{ cursor: 'pointer' }} {...tipProps(`${d.name}: ` + mechs.map((m) => `${m.name} ${d.mechanisms[m.name] ?? 0}`).join(', '))}>
                <span>{d.name}</span>
                <div className="stackbar">{mechs.map((m) => <i key={m.id} style={{ width: `${((d.mechanisms[m.name] ?? 0) / sum) * 100}%`, background: tone[m.id] }} />)}</div>
                <span className="bar-val">{d.acting} of {n}</span>
              </div>
            )
          })}
          <div className="legend mt">{mechs.map((m) => <span key={m.id}><i style={{ background: tone[m.id] }} />{m.name}</span>)}</div>
        </Figure>

        <Figure n={3} title="Where a need stops" data={() => save('figure3_need_to_resources.csv', ['Status', 'Needs', 'Share'], Object.entries(data.thread_status).map(([k, v]) => [STATUS[k]?.[0] ?? k, v, (v / totalStatus).toFixed(3)]))}
          reading="Every need a hospital prioritised, followed from the needs assessment to a plan and to stated resources. The bar shows where the needs end up.">
          <div className="stackbar tall">{Object.entries(data.thread_status).map(([k, v]) => <i key={k} style={{ width: `${(v / totalStatus) * 100}%`, background: STATUS[k]?.[1] }} {...tipProps(`${STATUS[k]?.[0]}: ${v} needs`)} />)}</div>
          <div className="legend mt">{Object.entries(data.thread_status).map(([k, v]) => <span key={k}><i style={{ background: STATUS[k]?.[1] }} />{STATUS[k]?.[0]}: {v} ({Math.round((v / totalStatus) * 100)}%)</span>)}</div>
        </Figure>

        <Figure n={4} title="Hospitals by state" data={() => save('figure4_states.csv', ['State', 'Hospitals'], Object.entries(data.states))}
          reading="Where the hospitals run so far are. A darker square has more.">
          <div style={{ maxWidth: 620 }}><StateMap data={data} /></div>
        </Figure>

        <Figure n={5} title="How much needed a person" data={() => save('figure5_review.csv', ['Hospital', 'Passages', 'Accepted automatically', 'Waiting for a person'], data.hospitals.map((h) => [h.name, h.findings, h.automatic, h.waiting]))}
          reading="For the methods section: of every passage the AI classified, the share accepted automatically and the share sent to a person, by hospital.">
          {data.hospitals.map((h) => (
            <div className="bar-row" key={h.id} {...tipProps(`${h.name}: ${h.automatic} of ${h.findings} automatic, ${h.waiting} still waiting`)}>
              <span>{h.name}</span>
              <div className="bar-track"><div className="bar-fill res" style={{ width: `${h.findings ? (h.automatic / h.findings) * 100 : 0}%` }} /></div>
              <span className="bar-val">{h.findings ? fmt.pct(h.automatic / h.findings) : '–'} automatic</span>
            </div>
          ))}
          <p className="sub">All hospitals: {fmt.int(totals.auto)} of {fmt.int(totals.f)} passages accepted automatically ({fmt.pct(totals.auto / (totals.f || 1))}); {fmt.int(totals.wait)} waiting for a person.</p>
        </Figure>
      </div>
    </>
  )
}
