import { Check as Tick, Info, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, useData } from '../api'
import type { CheckItem } from '../api/types'
import { useApp } from '../components/Shell'
import { Loading, NoRun, PageHead } from '../components/ui'

// What the tool does with each part of a document once it has found it.
const USE: Record<string, string> = {
  community: 'Says who the needs belong to. Shown at the top of the hospital profile.',
  process: 'Not classified. It tells survey methods apart from what the hospital itself decided.',
  input: 'Tells the AI whose view a passage reports: the hospital, or residents who were asked.',
  needs: 'The list every hospital profile starts from. Without it no need can be followed.',
  resources: 'Lists of other organisations. They are not counted as hospital action.',
  evaluation: 'What the hospital says it did since the last assessment.',
  each_need: 'Fills the "Planned" dot for each need in the hospital profile.',
  reason: 'Separates "not addressed, reason given" from "not addressed, no reason".',
  'is.resources': 'Fills the "Resourced" dot for each need in the hospital profile.',
  collaboration: 'Supplies the partner names shown beside each plan.',
}

function Items({ items, doc, prefix = '' }: { items: CheckItem[]; doc: string; prefix?: string }) {
  return (
    <div className="scroll-x"><table className="tbl">
      <thead><tr><th style={{ width: 44 }} /><th>Part of the document</th><th>Where it was found</th><th>What the tool uses it for</th></tr></thead>
      <tbody>{items.map((c) => (
        <tr key={c.id}>
          <td>{c.found ? <span className="badge good"><Tick /></span> : <span className="badge warn"><X /></span>}</td>
          <td><b>{c.label}</b></td>
          <td>{c.detail ?? (c.found ? `${doc}, page ${c.page}` : 'Not found in the text')}</td>
          <td className="muted">{USE[prefix + c.id] ?? USE[c.id]}</td>
        </tr>
      ))}</tbody>
    </table></div>
  )
}

export default function Contents() {
  const { hospital } = useApp()
  const { data: run, error, status } = useData(() => api.run(), [hospital?.summary?.at])
  if (error) return <NoRun status={status} error={error} />
  if (!run) return <Loading />
  const chna = run.checklist.chna, is = run.checklist.is
  const gaps = [...chna, ...is].filter((c) => !c.found).length
  return (
    <>
      <PageHead tour="con-head" title="Document contents" lede="Which parts each document has, where they are, and what the tool does with each. A missing part explains a gap in the results before anyone blames the AI.">
      </PageHead>
      <div className="stack">
        <section data-tour="con-chna" className="card">
          <div className="card-pad row between">
            <div><h2>Needs assessment: six parts</h2><p className="sub">The parts a needs assessment report is expected to have.</p></div>
            <span className="stat-n">{chna.filter((c) => c.found).length} <span className="muted" style={{ fontSize: 16, fontWeight: 500 }}>of {chna.length} found</span></span>
          </div>
          <Items items={chna} doc="Needs assessment" />
        </section>
        <section data-tour="con-is" className="card">
          <div className="card-pad row between">
            <div><h2>Implementation strategy: four things for each need</h2><p className="sub">What a strategy is expected to say about every need the assessment named.</p></div>
            <span className="stat-n">{is.filter((c) => c.found).length} <span className="muted" style={{ fontSize: 16, fontWeight: 500 }}>of {is.length} found</span></span>
          </div>
          <Items items={is} doc="Implementation strategy" prefix="is." />
        </section>
        <div className="note" data-tour="con-note"><Info />
          <span>{gaps} part{gaps === 1 ? ' was' : 's were'} not found for this hospital. Each one shows up as a gap in its <Link to="/hospital">profile</Link>. The ten parts are the ones federal rule 26 CFR 1.501(r)-3 lists for these two documents. This page reports what was found in the text. It is not a judgement about compliance, and a part marked "not found" may be present in words the tool did not recognise.</span>
        </div>
      </div>
    </>
  )
}
