import { Info, Shuffle } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, chooseHospital, useData } from '../api'
import { useApp } from '../components/Shell'
import { Failed, Loading, PageHead, fmt } from '../components/ui'

const reading = (k: number | null) => (k === null ? 'Not enough to say' : k >= 0.8 ? 'Strong' : k >= 0.6 ? 'Good' : k >= 0.4 ? 'Moderate' : 'Weak')

/** H. How far two reviewers agree, on the passages both have decided. */
export default function Agreement() {
  const { data, error, reload } = useData(() => api.agreement())
  const { me } = useApp()
  const go = useNavigate()
  const [share, setShare] = useState(0.1)
  const [said, setSaid] = useState('')
  const pick = () => api.secondRandom(share).then((r) => { setSaid(`${r.chosen} passage${r.chosen === 1 ? '' : 's'} sent to the second reviewer.`); reload() }, (e) => setSaid(e.message))
  if (error) return <Failed error={error} />
  if (!data) return <Loading />
  return (
    <>
      <PageHead tour="agree-head" title="Reviewer agreement" lede="A second reviewer classifies passages a first reviewer has decided, without seeing that decision or the AI's answer. This page shows how often the two chose the same code. It is the ceiling for the AI: a tool cannot be more reliable than the people it is checked against." />
      <section className="card card-pad" data-tour="agree-choose" style={{ marginBottom: 20 }}>
        <div className="row between">
          <div><h2>Passages for the second reviewer</h2>
            <p className="sub">{data.chosen} chosen so far, {data.waiting} still to classify. A first reviewer sends a passage from <Link to="/review">Review</Link> after deciding it.{me.user!.role !== 'second' && ' You can also send a random share of every decided passage.'}</p></div>
          {me.user!.role !== 'second' && <div className="row">
            <label className="field inline">Share<select value={share} onChange={(e) => setShare(Number(e.target.value))}>{[0.05, 0.1, 0.2, 0.5].map((s) => <option key={s} value={s}>{fmt.pct(s)}</option>)}</select></label>
            <button className="btn" onClick={pick}><Shuffle />Send a random share</button></div>}
        </div>
        {said && <div className="note mt"><Info />{said}</div>}
      </section>
      {!data.both ? (
        <div className="empty"><b>No passage has been classified by two people yet</b>Agreement appears here once the second reviewer has classified some of the chosen passages.</div>
      ) : (
        <>
          <section className="card facts three" data-tour="agree-numbers">
            <div className="fact"><div className="stat-n">{data.both}</div><div className="stat-l">passages decided by two people</div></div>
            <div className="fact"><div className="stat-n">{data.agree_share === null ? '–' : fmt.pct(data.agree_share)}</div><div className="stat-l">where both chose the same code, or both said it is not a finding</div></div>
            <div className="fact"><div className="stat-n">{data.kappa === null ? '–' : data.kappa.toFixed(2)}</div><div className="stat-l">Cohen's kappa: agreement beyond chance. {reading(data.kappa)}.</div></div>
          </section>
          <div className="note mt"><Info /><span>A code is a domain with a mechanism. Kappa runs from 0 (no better than chance) to 1 (always agree); it is the figure a methods paper reports. With few passages it moves a lot.</span></div>
          <section className="card mt-l" data-tour="agree-domains">
            <div className="card-pad"><h2>By domain</h2><p className="sub">A domain with low agreement has a definition two people read differently. That is a reason to sharpen its wording in the <Link to="/codebook">Codebook</Link>.</p></div>
            <table className="tbl">
              <thead><tr><th>Domain</th><th className="num">Decided by both</th><th className="num">Agreed</th><th className="num">Kappa</th></tr></thead>
              <tbody>{data.by_domain.map((d) => <tr key={d.domain}><td><b>{d.domain}</b></td><td className="num">{d.both}</td><td className="num">{d.agree} ({fmt.pct(d.agree / d.both)})</td><td className="num">{d.kappa === null ? '–' : d.kappa.toFixed(2)}</td></tr>)}</tbody>
            </table>
          </section>
          <section className="card mt-l" data-tour="agree-differ">
            <div className="card-pad"><h2>{data.differences.length} passages where they differ</h2><p className="sub">Each is worth settling together. Open one to see it on its page.</p></div>
            <table className="tbl">
              <thead><tr><th>Passage</th><th>First reviewer</th><th>Second reviewer</th><th /></tr></thead>
              <tbody>{data.differences.map((d) => (
                <tr key={d.hospital_id + d.key}><td style={{ minWidth: 300 }}>{d.quote}<small className="src-line">{d.hospital}</small></td>
                  <td>{d.first_code}</td><td>{d.second_code}</td>
                  <td><button className="btn sm" onClick={() => { chooseHospital(d.hospital_id); go('/review') }}>Open</button></td></tr>
              ))}
              {!data.differences.length && <tr><td colSpan={4}><div className="empty">They agreed on every passage.</div></td></tr>}</tbody>
            </table>
          </section>
        </>
      )}
    </>
  )
}
