import { ArrowRight, Download, Search as SearchIcon } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { type SearchResult, api, chooseHospital, useData } from '../api'
import { useApp } from '../components/Shell'
import { PageHead } from '../components/ui'

/** E. Every classified passage, from every hospital, by word and by filter. */
export default function Search() {
  const { hospitals } = useApp()
  const book = useData(() => api.codebook())
  const [params, setParams] = useSearchParams()
  const go = useNavigate()
  const [text, setText] = useState(params.get('q') ?? '')
  const [found, setFound] = useState<SearchResult | null>(null)
  const f = { q: params.get('q') ?? '', domain: params.get('domain') ?? '', mechanism: params.get('mechanism') ?? '', hospital: params.get('hospital') ?? '', doc: params.get('doc') ?? '', status: params.get('status') ?? '' }
  const set = (k: string, v: string) => { const p = new URLSearchParams(params); v ? p.set(k, v) : p.delete(k); setParams(p, { replace: true }) }
  useEffect(() => { api.search(f).then(setFound, () => setFound(null)) }, [params])   // eslint-disable-line react-hooks/exhaustive-deps

  const mark = (quote: string) => {
    const words = f.q.trim().split(/\s+/).filter(Boolean).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    if (!words.length) return quote
    return quote.split(new RegExp(`(${words.join('|')})`, 'ig')).map((part, i) => (i % 2 ? <mark key={i}>{part}</mark> : part))
  }
  const open = (hospital: string) => { chooseHospital(hospital); go('/classification') }

  return (
    <>
      <PageHead tour="search-head" title="Search passages" lede="Every passage the AI classified, in every hospital. Search by a word, narrow by domain, mechanism, hospital or document, and find the quote you need for the report.">
        <a className="btn sm" href={api.exportUrl('passages')}><Download />All passages (CSV)</a>
      </PageHead>
      <section className="card card-pad" data-tour="search-box">
        <form className="ask-box" onSubmit={(e) => { e.preventDefault(); set('q', text.trim()) }}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="A word or a few words, for example: food pantry" aria-label="Words to search for" />
          <button className="btn primary" style={{ height: 44 }}><SearchIcon />Search</button>
        </form>
        <div className="filters mt">
          <select value={f.domain} onChange={(e) => set('domain', e.target.value)} aria-label="Domain"><option value="">Every domain</option>{book.data?.domains.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
          <select value={f.mechanism} onChange={(e) => set('mechanism', e.target.value)} aria-label="Mechanism"><option value="">Every mechanism</option>{book.data?.mechanisms.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
          <select value={f.hospital} onChange={(e) => set('hospital', e.target.value)} aria-label="Hospital"><option value="">Every hospital</option>{hospitals.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</select>
          <select value={f.doc} onChange={(e) => set('doc', e.target.value)} aria-label="Document"><option value="">Both documents</option><option value="CHNA">Needs assessment</option><option value="IS">Implementation strategy</option></select>
          <select value={f.status} onChange={(e) => set('status', e.target.value)} aria-label="Outcome"><option value="">Any outcome</option><option value="accepted">Accepted</option><option value="pending">Waiting for a person</option><option value="rejected">Rejected</option></select>
          {Object.values(f).some(Boolean) && <button className="btn sm" onClick={() => { setText(''); setParams({}, { replace: true }) }}>Clear</button>}
        </div>
      </section>
      <section className="card mt-l" data-tour="search-results">
        <div className="card-pad"><h2>{found ? `${found.total} passage${found.total === 1 ? '' : 's'}` : 'Searching…'}</h2>{found && found.total > found.shown && <p className="sub">Showing the first {found.shown}. Narrow the search to see the rest.</p>}</div>
        <div className="scroll-x"><table className="tbl">
          <thead><tr><th>Passage</th><th>Domain</th><th>Mechanism</th><th>Hospital</th><th>Where</th><th>Outcome</th><th /></tr></thead>
          <tbody>{found?.results.map((r) => (
            <tr key={r.hospital_id + r.key}>
              <td style={{ minWidth: 320 }}>{mark(r.quote)}</td><td><b>{r.domain}</b></td><td>{r.mechanism}</td><td>{r.hospital}</td>
              <td style={{ whiteSpace: 'nowrap' }}>{r.doc_type} p. {r.page}</td>
              <td><span className={`badge ${r.final === 'accepted' ? 'good' : r.final === 'rejected' ? 'bad' : 'warn'}`}>{r.final === 'pending' ? 'waiting' : r.final}</span></td>
              <td><button className="btn sm" onClick={() => open(r.hospital_id)} aria-label={`Open ${r.hospital}`}>Open <ArrowRight /></button></td>
            </tr>
          ))}
          {found && !found.results.length && <tr><td colSpan={7}><div className="empty"><b>No passage matches</b>Try fewer words or clear a filter.</div></td></tr>}</tbody>
        </table></div>
      </section>
    </>
  )
}
