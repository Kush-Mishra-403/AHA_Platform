import { ArrowRight, Compass, Loader2 } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { chooseHospital } from '../api'
import { useApp } from '../components/Shell'
import { startTour } from '../components/Tour'
import { fmt } from '../components/ui'

const WORK = [
  { to: '/upload', name: 'Upload and runs', text: 'Drop a folder. Each file is filed under its hospital and the run starts by itself. Scans and infographics are read from the page picture.' },
  { to: '/classification', name: 'Classification', text: 'Every passage the AI classified, with its domain, mechanism, exact quote and score, shown on the original page.' },
  { to: '/review', name: 'Review', text: 'A person decides the passages the AI was unsure of. A second reviewer can check a sample without seeing the first decision.' },
  { to: '/feedback', name: 'Human feedback loop', text: 'Each decision becomes an example the AI is shown next time, and moves the bar for its domain.' },
  { to: '/codebook', name: 'Codebook', text: 'Every domain and definition in one place. Edit one, add one, try it on real pages, and save a new version.' },
]

export default function Home() {
  const { hospitals, runs, spent, cap, me } = useApp()
  const go = useNavigate()
  const done = hospitals.filter((h) => h.summary)
  const sum = (k: 'findings' | 'automatic' | 'waiting' | 'reviewed') => done.reduce((n, h) => n + h.summary![k], 0)
  const active = runs.filter((r) => r.status === 'queued' || r.status === 'running')
  const glance: [string, string][] = [
    ['Hospitals', `${hospitals.length}`],
    ['Run and ready', `${done.length}`],
    ['Passages classified', fmt.int(sum('findings'))],
    ['Accepted automatically', fmt.int(sum('automatic'))],
    ['Waiting for a person', fmt.int(sum('waiting'))],
    [me.mock ? 'Estimated cost of model calls' : 'Spent on model calls', fmt.usd(spent) + (cap ? ` of ${fmt.usd(cap)}` : '')],
  ]
  return (
    <>
      <section className="hero">
        <div data-tour="home-hero">
          <h1>From a hospital's documents to checked, classified findings.</h1>
          <p className="lede">Upload a hospital's needs assessment, implementation strategy and Form 990. The AI classifies what they say against the codebook, a person reviews what it is unsure of, and every decision makes the next run better.</p>
          <div className="row mt-l">
            <Link to="/upload" className="btn primary">Upload documents <ArrowRight /></Link>
            <button className="btn" onClick={() => startTour()}><Compass />Take the walkthrough</button>
          </div>
        </div>
        <div className="hero-art" data-tour="home-glance" aria-label="Everything so far">
          <div className="row between" style={{ marginBottom: 14 }}><b>Everything so far</b>{active.length > 0 && <span className="badge info"><Loader2 className="spin" />{active.length} running</span>}</div>
          {glance.map(([k, v]) => <div className="hero-row glance" key={k}><span>{k}</span><span>{v}</span></div>)}
        </div>
      </section>

      <section className="card mt-l" data-tour="home-hospitals">
        <div className="card-pad" style={{ borderBottom: '1px solid var(--line)' }}>
          <h2>Hospitals</h2>
          <p className="sub">Open one to see its passages, codes and profile. The hospital that is open is shown at the top of every page.</p>
        </div>
        {hospitals.length === 0
          ? <div className="card-pad"><div className="empty"><b>Nothing has been uploaded yet</b>{me.has_key ? 'Drop a folder of documents on the Upload page and the first run starts.' : 'The server has no model key yet, so documents can be stored but not run.'} <Link to="/upload">Go to Upload and runs</Link></div></div>
          : (
            <div className="scroll-x"><table className="tbl">
              <thead><tr><th>Hospital</th><th>Documents</th><th>Status</th><th className="num">Passages</th><th className="num">Automatic</th><th className="num">Waiting</th><th className="num">Needs linked</th><th /></tr></thead>
              <tbody>{hospitals.map((h) => {
                const r = h.run, s = h.summary
                const live = r && (r.status === 'queued' || r.status === 'running')
                return (
                  <tr key={h.id}>
                    <td><b>{h.name}</b><small className="src-line">{[h.id, h.state, h.setting].filter(Boolean).join(' · ')}</small></td>
                    <td>{h.documents.map((d) => d.doc_type.startsWith('UNSORTED') ? 'to sort' : d.doc_type).join(', ')}</td>
                    <td>{live ? <span className="badge info"><Loader2 className="spin" />{r!.stage}{r!.total ? ` ${r!.done}/${r!.total}` : ''}</span>
                      : r?.status === 'failed' ? <span className="badge bad" title={r.error}>Run failed</span>
                        : s ? <span className="badge good">Ready</span> : <span className="badge">Not run yet</span>}
                      {s?.behind && <> <span className="badge warn">older codebook</span></>}</td>
                    <td className="num">{s?.findings ?? ''}</td>
                    <td className="num">{s ? `${s.automatic} (${fmt.pct(s.automatic / (s.findings || 1))})` : ''}</td>
                    <td className="num">{s?.waiting ?? ''}</td>
                    <td className="num">{s ? `${s.connected} of ${s.needs}` : ''}</td>
                    <td>{s && <button className="btn sm" onClick={() => { chooseHospital(h.id); go('/hospital') }}>Open <ArrowRight /></button>}</td>
                  </tr>
                )
              })}</tbody>
            </table></div>
          )}
      </section>

      <section className="card mt-l" data-tour="home-work">
        <div className="card-pad" style={{ borderBottom: '1px solid var(--line)' }}>
          <h2>The work, in five steps</h2>
          <p className="sub">The menu on the left follows the same order, then the results, the team's pages, and the running costs.</p>
        </div>
        <div className="areas">
          {WORK.map((t, i) => (
            <Link className="area" to={t.to} key={t.to}><b><span className="fnum">{i + 1}</span>{t.name}</b><span>{t.text}</span><ArrowRight size={18} /></Link>
          ))}
        </div>
      </section>
    </>
  )
}
