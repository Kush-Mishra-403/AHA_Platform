import { Download } from 'lucide-react'
import { useState } from 'react'
import { type AuditRow, api, useData } from '../api'
import { useApp } from '../components/Shell'
import { Failed, Loading, PageHead } from '../components/ui'

const when = (t: number) => new Date(t * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

/** The detail of an entry, in words. */
function tell(r: AuditRow): string {
  let d: Record<string, any> = {}
  try { d = JSON.parse(r.detail) } catch { /* keep empty */ }
  const parts: string[] = []
  if (d.decision) parts.push(d.decision === 'edit' ? `corrected to ${[d.domain, d.mechanism].filter(Boolean).join(' / ')}` : d.decision === 'reject' ? 'rejected' : 'accepted')
  if (d.was) parts.push(`was ${d.was}`)
  if (d.quote) parts.push(`"${d.quote}"`)
  if (d.file) parts.push(d.file)
  if (d.as_type) parts.push(`as ${d.as_type}`)
  if (d.version) parts.push(`version ${d.version}`)
  for (const k of ['added', 'changed', 'removed']) if (d[k]?.length) parts.push(`${k}: ${d[k].join(', ')}`)
  if (d.note) parts.push(d.note)
  if (d.sentence) parts.push(`"${d.sentence}"`)
  if (d.findings !== undefined) parts.push(`${d.findings} passages`)
  if (d.pages !== undefined) parts.push(`${typeof d.pages === 'number' ? d.pages : ''} pages`.trim())
  if (d.model) parts.push(d.model)
  if (d.error) parts.push(d.error)
  if (d.account) parts.push(String(d.account))
  if (d.fields) parts.push(d.fields.join(', '))
  return parts.join(' · ')
}

/** F. Everything a person or a run has done, newest first. */
export default function History() {
  const { hospitals } = useApp()
  const { data, error } = useData(() => api.audit(1000))
  const [who, setWho] = useState('')
  const [what, setWhat] = useState('')
  if (error) return <Failed error={error} />
  if (!data) return <Loading />
  const name = (id: string) => hospitals.find((h) => h.id === id)?.name ?? id
  const people = [...new Set(data.map((r) => r.who))].sort()
  const actions = [...new Set(data.map((r) => r.action))].sort()
  const rows = data.filter((r) => (!who || r.who === who) && (!what || r.action === what))
  return (
    <>
      <PageHead tour="history-head" title="History" lede="Who did what, and when: every upload, run, review decision, note and codebook change. This is the record that makes the method reproducible.">
        <a className="btn sm" href={api.exportUrl('history')}><Download />Whole history (CSV)</a>
      </PageHead>
      <section className="card" data-tour="history-list">
        <div className="card-pad filters">
          <h2>{rows.length} entries</h2><span className="spacer" />
          <select value={who} onChange={(e) => setWho(e.target.value)} aria-label="Who"><option value="">Everyone</option>{people.map((p) => <option key={p}>{p}</option>)}</select>
          <select value={what} onChange={(e) => setWhat(e.target.value)} aria-label="What"><option value="">Every action</option>{actions.map((a) => <option key={a}>{a}</option>)}</select>
        </div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr><th>When</th><th>Who</th><th>What</th><th>Hospital</th><th>Detail</th></tr></thead>
          <tbody>{rows.slice(0, 400).map((r) => (
            <tr key={r.id}><td style={{ whiteSpace: 'nowrap' }}>{when(r.at)}</td><td>{r.who}</td><td><b>{r.action}</b></td><td>{r.hospital_id && name(r.hospital_id)}</td><td className="small">{tell(r)}</td></tr>
          ))}</tbody>
        </table></div>
        {rows.length > 400 && <div className="card-pad"><p className="sub" style={{ margin: 0 }}>Showing the newest 400. The CSV has all of them.</p></div>}
      </section>
    </>
  )
}
