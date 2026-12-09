import { Check, Undo2 } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api, chooseHospital, useData } from '../api'
import { Failed, Loading, PageHead } from '../components/ui'

/** J. Passages someone flagged for the team, with what they wrote. */
export default function Discuss() {
  const { data, error, reload } = useData(() => api.discuss())
  const book = useData(() => api.codebook())
  const go = useNavigate()
  if (error) return <Failed error={error} />
  if (!data) return <Loading />
  const name = (id: string) => book.data?.domains.find((d) => d.id === id)?.name ?? id
  const open = data.filter((n) => !n.resolved)
  return (
    <>
      <PageHead tour="discuss-head" title="To discuss" lede="Passages a reviewer flagged for the team, with their note. Bring this list to the meeting, settle each one, and mark it discussed." />
      {!data.length
        ? <div className="empty"><b>Nothing is flagged</b>In <Link to="/review">Review</Link>, write a note on a passage and press "Flag for the team to discuss".</div>
        : (
          <section className="card" data-tour="discuss-list">
            <div className="card-pad"><h2>{open.length} to discuss{data.length > open.length && `, ${data.length - open.length} discussed`}</h2></div>
            <table className="tbl">
              <thead><tr><th>Note</th><th>Passage</th><th>Classified as</th><th /></tr></thead>
              <tbody>{data.map((n) => (
                <tr key={n.id} style={{ opacity: n.resolved ? 0.55 : 1 }}>
                  <td style={{ minWidth: 260 }}><b>{n.text}</b><small className="src-line">{n.by_name} · {new Date(n.at * 1000).toLocaleDateString(undefined, { dateStyle: 'medium' })} · {n.hospital}</small></td>
                  <td className="small">{n.passage ? <>"{n.passage.quote}"<small className="src-line">{n.passage.doc_type} p. {n.passage.page}</small></> : <span className="muted">The passage is no longer in this hospital's results.</span>}</td>
                  <td>{n.passage && name(n.passage.domain)}</td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    <button className="btn sm" onClick={() => { chooseHospital(n.hospital_id); go('/review') }}>Open</button>{' '}
                    <button className="btn sm" onClick={() => api.resolveNote(n.id, !n.resolved).then(reload)}>{n.resolved ? <><Undo2 />Reopen</> : <><Check />Discussed</>}</button>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </section>
        )}
    </>
  )
}
