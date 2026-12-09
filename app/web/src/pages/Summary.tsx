import { Printer } from 'lucide-react'
import { api, useData } from '../api'
import { Loading, fmt } from '../components/ui'

const STATUS: Record<string, string> = {
  connected: 'Named, planned and resourced', no_resources: 'Planned, no resources stated', not_addressed_reason: 'Not addressed, reason given',
  not_addressed_no_reason: 'Not addressed, no reason given', no_strategy: 'No plan found',
}

/** T. One hospital on one printable page. Opens in its own tab, without the menu. */
export default function Summary() {
  const run = useData(() => api.run())
  const book = useData(() => api.codebook())
  if (run.error) return <div className="sheet"><p>{run.error}</p></div>
  if (!run.data || !book.data) return <div className="sheet"><Loading /></div>
  const r = run.data
  const mech = (id: string) => book.data!.mechanisms.find((m) => m.id === id)?.name ?? id
  const kept = r.findings.filter((f) => f.final === 'accepted')
  const byDomain = book.data.domains.map((d) => {
    const mine = kept.filter((f) => f.domain === d.id)
    return { d, named: mine.some((f) => f.doc_type === 'CHNA'), planned: mine.some((f) => f.doc_type === 'IS'), how: [...new Set(mine.filter((f) => f.mechanism !== 'priority').map((f) => mech(f.mechanism)))] }
  }).filter((x) => x.named || x.planned)
  const h = r.schedule_h
  const total = h?.rows.find((x) => x.line === '7k')
  const docs = r.documents.map((d) => `${d.doc_type === 'IS' ? 'Implementation strategy' : d.doc_type === 'CHNA' ? 'Needs assessment' : 'Form 990'} (${d.pages.length} pages)`).join(', ')
  return (
    <div className="sheet">
      <div className="row between no-print" style={{ marginBottom: 18 }}>
        <span className="muted">A one-page summary. Use your browser's print dialog to print it or save it as a PDF.</span>
        <button className="btn primary" onClick={() => window.print()}><Printer />Print or save as PDF</button>
      </div>
      <header>
        <small>Community benefit summary</small>
        <h1>{r.hospital.name}</h1>
        <p>{[r.hospital.state, r.hospital.stratum, r.hospital.beds ? `${r.hospital.beds} beds` : ''].filter(Boolean).join(' · ')}</p>
        <p className="muted">From: {docs}. Codebook version {r.manifest.codebook_version}. {kept.length} accepted passages; {r.findings.filter((f) => f.final === 'pending').length} still waiting for a person.</p>
      </header>

      <h2>Needs the hospital prioritised, and what follows each</h2>
      <table>
        <thead><tr><th>Need</th><th>Where it ends up</th><th>Plan</th><th>Working with</th><th>Resources stated</th></tr></thead>
        <tbody>{r.threads.map((t) => (
          <tr key={t.rank}><td><b>{t.rank}. {t.label}</b><br /><span className="muted">needs assessment p. {t.named.page}</span></td><td>{STATUS[t.status]}</td>
            <td>{t.planned ? <>{t.planned.actions[0]}<br /><span className="muted">strategy p. {t.planned.page}</span></> : t.declined?.reason || '–'}</td>
            <td>{t.planned?.partners.slice(0, 4).join(', ') || '–'}</td><td>{t.resourced?.amount || '–'}</td></tr>
        ))}</tbody>
      </table>

      <h2>What the documents cover, by domain</h2>
      <table>
        <thead><tr><th>Domain</th><th>Named as a need</th><th>In the strategy</th><th>How the hospital is involved</th></tr></thead>
        <tbody>{byDomain.map((x) => <tr key={x.d.id}><td><b>{x.d.name}</b></td><td>{x.named ? 'Yes' : ''}</td><td>{x.planned ? 'Yes' : ''}</td><td>{x.how.join(', ') || 'Named only'}</td></tr>)}</tbody>
      </table>

      {h && total && (<>
        <h2>Community benefit reported on Form 990, Schedule H</h2>
        <p>Total community benefit expense {fmt.usd0(total.total_expense ?? 0)}; net {fmt.usd0(total.net_expense ?? 0)}{total.percent !== null && `, ${total.percent.toFixed(2)}% of total expense`}. {h.reconciles ? 'The form\'s totals add up.' : 'The form\'s totals do not add up as read; check the filing.'} These dollars are for the whole filing organisation and are not divided among the needs above.</p>
      </>)}

      <footer>Every line comes from a quote on a page of the hospital's own documents, checked by script. Passages a person has not yet reviewed are {r.findings.some((f) => f.reviewed) ? 'marked in the tool' : 'not included unless the tool accepted them automatically'}. Made {new Date().toLocaleDateString(undefined, { dateStyle: 'long' })}.</footer>
    </div>
  )
}
