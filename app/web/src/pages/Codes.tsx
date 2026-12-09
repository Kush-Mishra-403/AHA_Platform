import { Download, FileSpreadsheet, Info, Printer, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, useData } from '../api'
import { useApp } from '../components/Shell'
import { Loading, NoRun, PageHead, fmt } from '../components/ui'

const GAPS_COLUMNS = ['Theme in source text', 'Evidence', 'Why no current code fits', 'Suggested addition']
const RESULT: Record<string, { text: string; tone: string }> = {
  'same domain and mechanism': { text: 'Same domain and mechanism', tone: 'good' },
  'same domain': { text: 'Same domain, different mechanism', tone: 'info' },
  missed: { text: 'Not found by the tool', tone: 'bad' },
  'unknown domain': { text: 'Domain not in the codebook', tone: 'warn' },
}

/** B. Compare the tool's lines with a sheet a person coded by hand. Optional: nothing depends on it. */
function Human({ hospitalId }: { hospitalId: string }) {
  const sheet = useData(() => api.sheet(hospitalId), [hospitalId])
  const input = useRef<HTMLInputElement>(null)
  const [error, setError] = useState('')
  const s = sheet.data
  const send = (file?: File) => file && api.uploadSheet(hospitalId, file).then(() => { setError(''); sheet.reload() }, (e) => setError(e.message))
  return (
    <section className="card mt-l" data-tour="codes-human">
      <div className="card-pad row between">
        <div>
          <h2><FileSpreadsheet size={18} /> Compare with human coding <span className="badge">optional</span></h2>
          <p className="sub">Upload a sheet a person coded by hand for this hospital (CSV or Excel, with columns Document, Domain and Mechanism, like the pilot sheet). The tool shows, line by line, where it agrees.</p>
        </div>
        <div className="row">
          <button className="btn" onClick={() => input.current?.click()}>{s ? 'Replace the sheet' : 'Upload a hand-coded sheet'}</button>
          {s && <button className="btn bad" aria-label="Remove the sheet" onClick={() => api.dropSheet(hospitalId).then(sheet.reload)}><Trash2 /></button>}
          <input ref={input} type="file" hidden accept=".csv,.xlsx,.xlsm" onChange={(e) => { send(e.target.files?.[0]); e.target.value = '' }} />
        </div>
      </div>
      {error && <div className="card-pad" style={{ paddingTop: 0 }}><div className="note warn">{error}</div></div>}
      {s && (
        <>
          <div className="facts">
            <div className="fact"><div className="stat-n">{s.human_lines}</div><div className="stat-l">lines the person coded, in {s.filename}</div></div>
            <div className="fact"><div className="stat-n">{s.found_share === null ? '–' : fmt.pct(s.found_share)}</div><div className="stat-l">of them the tool also has, in the same document and domain</div></div>
            <div className="fact"><div className="stat-n">{s.exact_share === null ? '–' : fmt.pct(s.exact_share)}</div><div className="stat-l">with the same mechanism as well</div></div>
            <div className="fact"><div className="stat-n">{s.only_tool.length}</div><div className="stat-l">lines only the tool has, of its {s.tool_lines}</div></div>
          </div>
          <div className="scroll-x"><table className="tbl">
            <thead><tr><th>The person coded</th><th>Mechanism</th><th>Where</th><th>Their confidence</th><th>The tool</th><th>Tool's location</th></tr></thead>
            <tbody>{s.lines.map((l, i) => (
              <tr key={i}><td><b>{l.domain}</b><small className="src-line">{l.doc}</small></td><td>{l.mechanism}</td><td className="small">{l.location}</td><td className="small">{l.confidence}</td>
                <td><span className={`badge ${RESULT[l.result].tone}`}>{RESULT[l.result].text}</span></td><td className="small">{l.tool_location}</td></tr>
            ))}</tbody>
          </table></div>
          {s.only_tool.length > 0 && (
            <div className="card-pad">
              <h3>Lines only the tool has</h3>
              <p className="sub">These are not errors by themselves: a person coding by hand may have stopped at the main examples. Each is worth a look.</p>
              <p className="small" style={{ marginTop: 8 }}>{s.only_tool.map((l) => `${l.domain} / ${l.mechanism} (${l.location})`).join(' · ')}</p>
            </div>
          )}
          <div className="card-pad" style={{ paddingTop: 0 }}><div className="note"><Info />Agreement is counted by line: the same document and domain. It does not compare quote with quote, so it measures coverage, not the correctness of every passage.</div></div>
        </>
      )}
    </section>
  )
}

export default function Codes() {
  const { hospital } = useApp()
  const run = useData(() => api.run(), [hospital?.summary?.at])
  const book = useData(() => api.codebook())
  if (run.error) return <NoRun status={run.status} error={run.error} />
  if (!run.data || !book.data) return <Loading />
  const r = run.data, codebook = book.data
  const name = (id: string) => codebook.domains.find((d) => d.id === id)?.name ?? id
  const mech = (id: string) => (id === 'voiced' ? 'Voiced by the community' : codebook.mechanisms.find((m) => m.id === id)?.name ?? id)
  const kinds = (ids?: string[]) => (ids ?? []).map((a) => codebook.activities?.find((x) => x.id === a)?.name ?? a).join(', ')
  const lines = r.codes_applied, gaps = r.gaps_observed
  const accepted = r.findings.filter((f) => f.final === 'accepted').length
  const waiting = r.findings.filter((f) => f.final === 'pending').length
  const tone = { High: 'good', Medium: 'info', Low: 'warn' } as const

  return (
    <>
      <PageHead tour="codes-head" title="Codes applied" lede={`${r.hospital.name} as a coding sheet: one line for each document, domain and mechanism, with the evidence, where it is, and how sure the tool is.`}>
        <Link className="btn sm" to="/summary" target="_blank"><Printer />One-page summary</Link>
      </PageHead>

      <section className="card" data-tour="codes-table">
        <div className="card-pad row between">
          <div>
            <h2>{lines.length} codes applied</h2>
            <p className="sub">Merged from {accepted} accepted passages. The needs assessment and the strategy are kept apart, so what was named as a need can be compared with what is planned.{waiting > 0 && <> {waiting} passages still waiting in <Link to="/review">Review</Link> are not counted.</>}</p>
          </div>
          <div className="row" data-tour="codes-export">
            <a className="btn primary" href={api.exportUrl('codes', r.hospital.id)}><Download />This hospital (CSV)</a>
            <a className="btn" href={api.exportUrl('codes')}><Download />Every hospital</a>
          </div>
        </div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr><th>Document</th><th>Domain</th><th>Mechanism</th><th>Evidence</th><th>Location</th><th>Confidence</th><th>Notes</th><th>Activity type</th></tr></thead>
          <tbody>{lines.map((l) => (
            <tr key={l.doc_type + l.domain + l.mechanism}>
              <td>{l.doc_type}</td><td style={{ minWidth: 170 }}><b>{name(l.domain)}</b></td><td style={{ whiteSpace: 'nowrap' }}>{mech(l.mechanism)}</td>
              <td className="small">{l.evidence.slice(0, 2).map((q) => <span key={q} className="ev">"{q}"</span>)}{l.evidence.length > 2 && <span className="muted">and {l.evidence.length - 2} more</span>}</td>
              <td style={{ whiteSpace: 'nowrap' }}>{l.location}</td>
              <td><span className={`badge ${tone[l.confidence]}`}>{l.confidence}</span></td>
              <td className="small muted">{l.notes}</td>
              <td className="small">{kinds(l.activities)}</td>
            </tr>
          ))}
          {!lines.length && <tr><td colSpan={8}><div className="empty">No passage has been accepted for this hospital yet.</div></td></tr>}</tbody>
        </table></div>
        <div className="card-pad"><div className="note"><Info /><span>The export has the nine columns of the team's pilot sheet, and a tenth for the activity type of the revised codebook: education, screening, treatment, financial assistance, grants or advocacy. Confidence is the weakest passage on the line: High when every passage scored 0.85 or more, Medium from 0.70, otherwise Low.</span></div></div>
      </section>

      <section className="card mt-l" data-tour="codes-gaps">
        <div className="card-pad">
          <h2>{gaps.length} gaps observed</h2>
          <p className="sub">Subjects the documents raise that no domain covers, as the AI grouped them. They become domains only if a person adds them in the <Link to="/codebook">Codebook</Link>.</p>
        </div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr>{GAPS_COLUMNS.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>{gaps.map((g) => (
            <tr key={g.theme}>
              <td style={{ minWidth: 160 }}><b>{g.theme}</b></td>
              <td className="small">{g.evidence.slice(0, 2).map((q) => <span key={q} className="ev">{q}</span>)}{g.evidence.length > 2 && <span className="muted">and {g.evidence.length - 2} more</span>}</td>
              <td className="small">{g.why}</td><td className="small">{g.suggestion}</td>
            </tr>
          ))}</tbody>
        </table></div>
      </section>

      <Human hospitalId={r.hospital.id} />
    </>
  )
}
