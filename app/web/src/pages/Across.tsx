import { Download, Info } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { type Across as Data, type Measures as M, api, chooseHospital, useData } from '../api'
import { Bar, Failed, Loading, PageHead, Seg, fmt, tipProps } from '../components/ui'
import { useView } from '../components/Hub'

/** The measures beyond the codes: why needs are declined, what hospitals report they did, unadopted community needs, shared text. */
function Measures({ m }: { m: M }) {
  const top = Math.max(1, ...m.declined.kinds.map((k) => k.count))
  const systems = [...new Set(m.shared.rows.map((r) => r.system))]
  return (
    <div className="stack">
      <div className="grid cols-2">
        <section className="card card-pad" data-tour="across-declined">
          <h2>Why hospitals say they will not address a need</h2>
          <p className="sub">{m.declined.total} needs were declined across the hospitals run so far. The reason each strategy gives, sorted into kinds.</p>
          <div className="mt">{m.declined.kinds.map((k) => <Bar key={k.kind} label={k.label} value={k.count} max={top} text={`${k.count} · ${fmt.pct(k.share)}`} tone={k.kind === 'none' ? 'bad' : ''} />)}</div>
          {m.declined.kinds.filter((k) => k.kind !== 'none' && k.examples.length).slice(0, 2).map((k) => (
            <p key={k.kind} className="small" style={{ marginTop: 10 }}><b>{k.label}.</b> {k.examples[0].hospital}, on {k.examples[0].need.toLowerCase()}: "{k.examples[0].reason}"</p>
          ))}
          {!m.declined.total && <div className="empty mt"><b>No declined need yet</b></div>}
        </section>
        <section className="card card-pad" data-tour="across-gaps">
          <h2>Gaps, checked before they are reported</h2>
          <p className="sub">A need the hospital prioritised with no plan in its strategy. Before a gap is reported, the strategy is searched for that one need.</p>
          <dl className="dl mt">
            <dt>Gaps confirmed by the search</dt><dd><b>{m.gaps.confirmed}</b></dd>
            <dt>Plans the search found after all</dt><dd><b>{m.gaps.found}</b></dd>
            <dt>Needs with no strategy document to search</dt><dd><b>{m.gaps.no_document}</b></dd>
          </dl>
          <h2 className="mt-l">Needs only the community voiced</h2>
          <p className="sub">Domains where residents raised a need that the hospital neither named as a priority nor planned for.</p>
          {m.voiced.length ? <p className="small mt">{m.voiced.map((v) => `${v.domain} (${v.hospitals} hospital${v.hospitals === 1 ? '' : 's'})`).join(' · ')}</p> : <p className="sub">None found so far.</p>}
        </section>
      </div>

      <section className="card" data-tour="across-since">
        <div className="card-pad row between">
          <div><h2>What hospitals say they did since the last assessment</h2>
            <p className="sub">{m.prior.reporting} of {m.prior.hospitals.length} hospitals report at least one action. Of {m.prior.actions} actions reported, {m.prior.measured} come with a figure.</p></div>
          <a className="btn sm" href={api.exportUrl('prior')}><Download />Reported actions (CSV)</a>
        </div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr><th>Hospital</th><th className="num">Actions reported</th><th className="num">With a figure</th><th className="num">For a need that is a priority again</th></tr></thead>
          <tbody>{m.prior.hospitals.map((p) => <tr key={p.hospital_id}><td><b>{p.hospital}</b></td><td className="num">{p.actions || <span className="muted">none</span>}</td><td className="num">{p.measured || ''}</td><td className="num">{p.still_priority || ''}</td></tr>)}</tbody>
        </table></div>
      </section>

      <section className="card" data-tour="across-shared">
        <div className="card-pad"><h2>Text shared within a health system</h2>
          <p className="sub">For each hospital with a sister hospital here: the share of its sentences found word for word in the sister's document of the same kind, once each hospital's own name, town and figures are taken out. Counted by a script.</p></div>
        {systems.length === 0 ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty"><b>No two hospitals of one health system have been run yet</b>Set each hospital's health system under Details on <Link to="/upload">Upload and runs</Link>.</div></div>
          : <div className="scroll-x"><table className="tbl">
            <thead><tr><th>Health system</th><th>Hospital</th><th>Document</th><th className="num">Sentences</th><th className="num">Shared</th><th>Note</th></tr></thead>
            <tbody>{m.shared.rows.map((r) => (
              <tr key={r.hospital_id + r.doc_type}><td>{r.system}</td><td><b>{r.hospital}</b></td><td>{r.doc_type === 'IS' ? 'Strategy' : 'Needs assessment'}</td><td className="num">{r.sentences}</td>
                <td className="num">{r.share === null ? <span className="muted">too little text</span> : <b>{fmt.pct(r.share)}</b>}</td><td className="small muted">{r.one_file ? 'One report filed for both' : ''}</td></tr>
            ))}</tbody>
          </table></div>}
        <div className="card-pad"><div className="note"><Info />A sentence counts as shared only when every word matches. A town or county name the tool does not know is left in, so the figure can be a little low and never high.</div></div>
      </section>
    </div>
  )
}

// The states laid out as a grid of squares, roughly where they sit on a map: [column, row].
export const GRID: Record<string, [number, number]> = {
  AK: [0, 0], ME: [11, 0], VT: [10, 1], NH: [11, 1], WA: [1, 2], ID: [2, 2], MT: [3, 2], ND: [4, 2], MN: [5, 2], IL: [6, 2], WI: [7, 2], MI: [8, 2], NY: [9, 2], RI: [10, 2], MA: [11, 2],
  OR: [1, 3], NV: [2, 3], WY: [3, 3], SD: [4, 3], IA: [5, 3], IN: [6, 3], OH: [7, 3], PA: [8, 3], NJ: [9, 3], CT: [10, 3],
  CA: [1, 4], UT: [2, 4], CO: [3, 4], NE: [4, 4], MO: [5, 4], KY: [6, 4], WV: [7, 4], VA: [8, 4], MD: [9, 4], DE: [10, 4],
  AZ: [2, 5], NM: [3, 5], KS: [4, 5], AR: [5, 5], TN: [6, 5], NC: [7, 5], SC: [8, 5], DC: [9, 5],
  OK: [4, 6], LA: [5, 6], MS: [6, 6], AL: [7, 6], GA: [8, 6], HI: [0, 7], TX: [4, 7], FL: [9, 7],
}

/** U. Hospitals by state, as a tile map. A darker square has more hospitals. */
export function StateMap({ data, pick, picked }: { data: Data; pick?: (s: string) => void; picked?: string }) {
  const max = Math.max(1, ...Object.values(data.states))
  const size = 44, gap = 4
  return (
    <svg className="tilemap" viewBox={`0 0 ${12 * (size + gap)} ${8 * (size + gap)}`} role="img" aria-label="Hospitals by state">
      {Object.entries(GRID).map(([st, [c, r]]) => {
        const n = data.states[st] ?? 0
        const names = data.hospitals.filter((h) => h.state === st).map((h) => h.name).join(', ')
        return (
          <g key={st} transform={`translate(${c * (size + gap)}, ${r * (size + gap)})`} className={n ? 'has' : ''} onClick={() => n && pick?.(st === picked ? '' : st)}
            {...tipProps(n ? `${st}: ${n} hospital${n > 1 ? 's' : ''} (${names})` : `${st}: none yet`)}>
            <rect width={size} height={size} rx="6" fill={n ? `color-mix(in srgb, var(--plan) ${35 + (65 * n) / max}%, white)` : 'var(--sunken)'} stroke={st === picked ? 'var(--ink)' : 'var(--line-2)'} strokeWidth={st === picked ? 2.5 : 1} />
            <text x={size / 2} y={n ? 20 : 26} textAnchor="middle" fontSize="12" fontWeight="650" fill={n ? '#fff' : 'var(--ink-3)'}>{st}</text>
            {n > 0 && <text x={size / 2} y={36} textAnchor="middle" fontSize="13" fontWeight="750" fill="#fff">{n}</text>}
          </g>
        )
      })}
    </svg>
  )
}

export default function Across() {
  const { data, error } = useData(() => api.across())
  const measures = useData(() => api.measures())
  const view = useView<'codes' | 'measures'>('codes', ['codes', 'measures'])
  const [by, setBy] = useState<'all' | 'Rural' | 'Urban'>('all')
  const [state, setState] = useState('')
  const go = useNavigate()
  if (error) return <Failed error={error} />
  if (!data) return <Loading />
  if (!data.hospitals.length) return (<><PageHead title="Across hospitals" lede="What the hospitals that have been run have in common, and where they differ." /><div className="empty"><b>No hospital has been run yet</b>This page fills in as hospitals are run. <Link to="/upload">Go to Upload and runs</Link></div></>)

  const hospitals = data.hospitals.filter((h) => (by === 'all' || h.setting === by) && (!state || h.state === state))
  const domains = data.domains.filter((d) => hospitals.some((h) => data.cells[`${h.id}|${d.id}`]))
  const missing = data.hospitals.filter((h) => !h.state || !h.setting).length
  const open = (id: string) => { chooseHospital(id); go('/hospital') }

  return (
    <>
      <PageHead tour="across-head" title="Across hospitals" lede="Every hospital that has been run, side by side: which domains it names as a need, which it plans for, and how it is involved. Built only from accepted passages.">
        <a className="btn sm" href={api.exportUrl('codes')}><Download />Codes, every hospital</a>
        <a className="btn sm" href={api.exportUrl('needs')}><Download />Needs</a>
        <a className="btn sm" href={api.exportUrl('passages')}><Download />All passages</a>
      </PageHead>
      {view === 'measures' && (measures.data ? <Measures m={measures.data} /> : <Loading />)}
      {view === 'codes' && <>

      <div className="grid cols-2">
        <section className="card card-pad" data-tour="across-map">
          <div className="row between"><h2>Where the hospitals are</h2>{state && <button className="btn sm" onClick={() => setState('')}>Show every state</button>}</div>
          <p className="sub">Select a state to see only its hospitals below.{missing > 0 && <> {missing} hospital{missing > 1 ? 's have' : ' has'} no state or setting yet: add them under Details on <Link to="/upload">Upload and runs</Link>.</>}</p>
          <StateMap data={data} pick={setState} picked={state} />
        </section>
        <section className="card card-pad" data-tour="across-totals">
          <div className="row between"><h2>{hospitals.length} hospital{hospitals.length === 1 ? '' : 's'}{state && ` in ${state}`}</h2>
            <Seg value={by} onChange={setBy} options={[{ value: 'all', label: 'All' }, { value: 'Rural', label: 'Rural' }, { value: 'Urban', label: 'Urban' }]} /></div>
          <table className="tbl mt">
            <thead><tr><th>Hospital</th><th className="num">Needs linked</th><th className="num">Passages</th><th className="num">Automatic</th><th className="num">Waiting</th></tr></thead>
            <tbody>{hospitals.map((h) => (
              <tr key={h.id} className="click" onClick={() => open(h.id)}>
                <td><b>{h.name}</b><small className="src-line">{[h.state, h.setting, h.beds ? `${h.beds} beds` : ''].filter(Boolean).join(' · ') || 'details not set'}</small></td>
                <td className="num">{h.connected} of {h.needs}</td><td className="num">{h.findings}</td>
                <td className="num">{h.findings ? Math.round((h.automatic / h.findings) * 100) : 0}%</td><td className="num">{h.waiting}</td>
              </tr>
            ))}</tbody>
          </table>
        </section>
      </div>

      <section className="card mt-l" data-tour="across-matrix">
        <div className="card-pad">
          <h2>Domain by hospital</h2>
          <p className="sub">Each cell follows one domain in one hospital through the two documents. Hover for the mechanisms; select a cell to read its passages.</p>
          <div className="legend mt">
            <span><i style={{ background: 'var(--need)' }} />Named in the needs assessment</span>
            <span><i style={{ background: 'var(--plan)' }} />In the implementation strategy</span>
            <span><i style={{ background: 'var(--res)' }} />The hospital acts (runs, partners or funds)</span>
          </div>
        </div>
        <div className="scroll-x"><table className="tbl matrix">
          <thead><tr><th>Domain</th>{hospitals.map((h) => <th key={h.id} className="mh" title={h.name}><span>{h.name}</span></th>)}<th className="num">Named</th><th className="num">Planned</th><th className="num">Named, not planned</th></tr></thead>
          <tbody>{domains.map((d) => {
            const cells = hospitals.map((h) => data.cells[`${h.id}|${d.id}`])
            return (
              <tr key={d.id}>
                <td style={{ minWidth: 200 }}><b>{d.name}</b></td>
                {hospitals.map((h, i) => {
                  const c = cells[i]
                  return (
                    <td key={h.id} className="mc" onClick={() => c && go(`/search?domain=${d.id}&hospital=${h.id}`)}
                      {...tipProps(c ? `${h.name}: ${c.passages} passage${c.passages > 1 ? 's' : ''}. ${c.named ? 'Named as a need. ' : ''}${c.planned ? 'In the strategy. ' : ''}${c.mechanisms.length ? 'Mechanisms: ' + c.mechanisms.map((m) => data.mechanisms.find((x) => x.id === m)?.name).join(', ') : 'No activity stated.'}` : `${h.name}: not found`)}>
                      {c ? <span className="trio"><i className={c.named ? 'n' : ''} /><i className={c.planned ? 'p' : ''} /><i className={c.acting ? 'a' : ''} /></span> : <span className="muted">·</span>}
                    </td>
                  )
                })}
                <td className="num">{cells.filter((c) => c?.named).length}</td><td className="num">{cells.filter((c) => c?.planned).length}</td>
                <td className="num">{cells.filter((c) => c?.named && !c.planned).length || ''}</td>
              </tr>
            )
          })}</tbody>
        </table></div>
      </section>
      </>}
    </>
  )
}
