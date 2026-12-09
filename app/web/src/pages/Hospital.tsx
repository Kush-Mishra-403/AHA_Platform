import { AlertTriangle, Check, Download, FileText, Info, Printer, SearchCheck } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { type SharedText, api, useData } from '../api'
import type { Codebook, Run, Thread, ThreadStatus } from '../api/types'
import { useApp } from '../components/Shell'
import { Loading, NoRun, PageHead, type Station, ThreadDots, fmt } from '../components/ui'
import { useView } from '../components/Hub'

export const REASON_KIND: Record<string, string> = { resources: 'Lack of resources', others: 'Another organisation already addresses it', mission: "Outside the hospital's mission or expertise",
  lower_priority: 'Lower priority than other needs', other: 'Another reason', none: 'No reason given' }

/** How a need with no plan was checked before the profile says so. */
function GapCheck({ thread }: { thread: Thread }) {
  const g = thread.gap_check
  if (!g) return null
  const pages = g.pages?.length ? `page${g.pages.length > 1 ? 's' : ''} ${g.pages.join(', ')}` : ''
  const text = g.result === 'no_document' ? 'There is no implementation strategy for this hospital, so there was nothing to search for a plan.'
    : g.result === 'found' ? `The first reading found no plan. When the strategy was searched for this need, the plan was there (${pages}).`
      : g.result === 'declined_found' ? `The first reading found nothing. When the strategy was searched for this need, it says the hospital will not address it (${pages}).`
        : g.how === 'script' ? `Checked: none of the strategy's ${g.searched} pages uses the words of this need.`
          : `Checked: the strategy was searched for this need (${pages}, the only pages that use its words). They do not say what the hospital will do about it.`
  return <div className={`note mt ${g.result === 'confirmed' ? 'warn' : ''}`}><SearchCheck /><span>{text}</span></div>
}

export const STATUS: Record<ThreadStatus, { text: string; tone: string }> = {
  connected: { text: 'Connected', tone: 'good' },
  no_resources: { text: 'No resources stated', tone: 'warn' },
  not_addressed_reason: { text: 'Not addressed: reason given', tone: '' },
  not_addressed_no_reason: { text: 'Not addressed: no reason given', tone: 'bad' },
  no_strategy: { text: 'No strategy found', tone: 'bad' },
}

function Evidence({ thread, station }: { thread: Thread; station: Station }) {
  const src = (doc: string, page: number) => (
    <div className="src"><FileText size={14} />{doc}, page {page}<Link to="/upload">Open document</Link></div>
  )
  return (
    <div className="evidence">
      <h2>{thread.label}</h2>
      <p className="sub">Ranked {thread.rank} of the needs this community named</p>
      {station === 'need' && (<>
        <h3 className="mt">Named as a priority</h3>
        <blockquote>{thread.named.quote}</blockquote>
        {src('Needs assessment', thread.named.page)}
      </>)}
      {station === 'plan' && thread.planned && (<>
        <h3 className="mt">What the hospital plans to do</h3>
        {thread.planned.actions.map((a) => <blockquote key={a}>{a}</blockquote>)}
        {src('Implementation strategy', thread.planned.page)}
        <h3 className="mt">Working with</h3>
        <p className="sub">{thread.planned.partners.length ? thread.planned.partners.join(', ') : 'No partner is named for this need.'}</p>
      </>)}
      {station === 'res' && thread.resourced && (<>
        <h3 className="mt">Resources the hospital states: {thread.resourced.amount}</h3>
        <blockquote>{thread.resourced.quote}</blockquote>
        {src('Implementation strategy', thread.resourced.page)}
      </>)}
      {thread.status === 'no_resources' && (
        <div className="note warn mt"><AlertTriangle />The strategy describes actions for this need but does not say what resources the hospital will commit.</div>
      )}
      {thread.declined && (
        <div className={`note mt ${thread.declined.reason ? '' : 'warn'}`}>
          <Info />
          <span>{thread.declined.reason
            ? <>The hospital says it will not address this need. Its reason: "{thread.declined.reason}" (strategy, page {thread.declined.page}){thread.declined.reason_type && <> Kind of reason: <b>{REASON_KIND[thread.declined.reason_type] ?? thread.declined.reason_type}</b>.</>}</>
            : <>The hospital says it will not address this need and gives no reason (strategy, page {thread.declined.page}).</>}</span>
        </div>
      )}
      <GapCheck thread={thread} />
    </div>
  )
}

/** What the needs assessment says the hospital did since the last one. */
function Since({ run }: { run: Run }) {
  const acts = run.prior_actions
  const page = run.checklist.chna.find((c) => c.id === 'evaluation')
  return (
    <section className="card" data-tour="hosp-since">
      <div className="card-pad row between">
        <div><h2>What the hospital says it did since the last assessment</h2>
          <p className="sub">Every needs assessment must include an evaluation of the impact of the actions taken since the previous one. These are the actions this document reports, each checked word for word on its page. They are the hospital's own account, not a measurement.</p></div>
        <a className="btn sm" href={api.exportUrl('prior')}><Download />Every hospital (CSV)</a>
      </div>
      {acts === undefined ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty"><b>Not read yet</b>This hospital was run before the tool read this section. Run it again to fill this in.</div></div>
        : acts.length === 0 ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty"><b>No reported action was found</b>{page?.found ? `The evaluation section starts on page ${page.page}, and no action in it could be confirmed on the page.` : 'The needs assessment has no section that evaluates the actions taken since the previous one.'}</div></div>
          : <div className="scroll-x"><table className="tbl">
            <thead><tr><th>Earlier need</th><th>What the hospital says it did</th><th>Result it reports</th><th>Page</th><th>A priority again now?</th></tr></thead>
            <tbody>{acts.map((a) => (
              <tr key={a.action}><td style={{ minWidth: 140 }}><b>{a.need || 'Not stated'}</b></td><td>"{a.action}"</td>
                <td className="small">{a.result ? <>"{a.result}" {a.measured && <span className="badge good">has a figure</span>}</> : <span className="muted">None reported</span>}</td>
                <td className="num">{a.page}</td><td className="small">{a.still_priority ? <>Yes: {a.still_priority}</> : <span className="muted">Not among this cycle's priorities</span>}</td></tr>
            ))}</tbody>
          </table></div>}
    </section>
  )
}

/** Needs only the community voiced, and how much of the documents is shared with sister hospitals. */
function More({ run, codebook, shared }: { run: Run; codebook: Codebook; shared: SharedText[] }) {
  const voiced = run.community_voiced
  const kept = run.findings.some((f) => f.voiced)
  const name = (id: string) => codebook.domains.find((d) => d.id === id)?.name ?? id
  return (
    <div className="stack">
      <section className="card" data-tour="hosp-voiced">
        <div className="card-pad"><h2>Needs the community voiced that the hospital did not adopt</h2>
          <p className="sub">What survey respondents, focus groups or key informants raised, where the hospital's own priority list does not include it. {kept ? 'These are kept in the codes as "Voiced by the community".' : 'They are left out of the codes; Settings can keep them in a category of their own, or count them as priorities.'}</p></div>
        {voiced === undefined ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty"><b>Not read yet</b>Run this hospital again to fill this in.</div></div>
          : voiced.length === 0 ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty"><b>None found</b>{run.manifest.features?.community_needs === 'leave_out' ? 'With the setting on "leave out", the AI is told not to report what the community said unless the hospital adopted it, so this list shows only what it reported anyway.' : 'Every need the community voiced is among the hospital\'s own priorities, or none was voiced.'}</div></div>
            : <div className="scroll-x"><table className="tbl">
              <thead><tr><th>Domain</th><th>What was said</th><th>Where</th></tr></thead>
              <tbody>{voiced.map((v, i) => <tr key={i}><td style={{ minWidth: 170 }}><b>{name(v.domain)}</b></td><td>"{v.quote}"</td><td className="small" style={{ whiteSpace: 'nowrap' }}>{v.doc_type === 'IS' ? 'Strategy' : 'Needs assessment'}, page {v.page}</td></tr>)}</tbody>
            </table></div>}
      </section>

      <section className="card" data-tour="hosp-shared">
        <div className="card-pad"><h2>Text shared with sister hospitals</h2>
          <p className="sub">The share of this hospital's sentences that appear word for word in the same kind of document of another hospital in its health system, after each hospital's own name, town and figures are taken out. A high share means the document follows a system template more than local planning. Counted by a script; no AI is used.</p></div>
        {shared.length === 0 ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty"><b>Nothing to compare with</b>This needs another hospital of the same health system to have been run. Set the health system under Details on <Link to="/upload">Upload and runs</Link>.</div></div>
          : <>{shared.map((s) => (
            <div className="card-pad" key={s.doc_type} style={{ paddingTop: 0 }}>
              <h3>{s.doc_type === 'IS' ? 'Implementation strategy' : 'Needs assessment'}: {s.share === null ? 'too little text to say' : `${fmt.pct(s.share)} shared`}</h3>
              <p className="sub">{s.shared} of {s.sentences} sentences, compared with {s.with.join(', ')}.{s.one_file && ' These hospitals filed one report between them, so the shared pages are counted as shared.'}</p>
              {s.share !== null && <div className="progress mt"><i style={{ width: `${s.share * 100}%` }} /></div>}
              {s.examples_shared.length > 0 && <><h3 className="mt">Shared</h3>{s.examples_shared.slice(0, 2).map((q) => <blockquote key={q} className="quote sm">{q}</blockquote>)}</>}
              {s.examples_own.length > 0 && <><h3 className="mt">Its own</h3>{s.examples_own.slice(0, 2).map((q) => <blockquote key={q} className="quote sm">{q}</blockquote>)}</>}
            </div>
          ))}</>}
      </section>
    </div>
  )
}

function Dollars({ run }: { run: Run }) {
  const h = run.schedule_h
  if (!h) return (
    <section data-tour="hosp-dollars" className="card card-pad">
      <h2>What the hospital reported spending</h2>
      <div className="empty mt"><b>No Form 990 in this run</b>Only the needs assessment and the strategy were uploaded. Add the Form 990 and its Schedule H, Part I, line 7 table appears here.</div>
    </section>
  )
  const money = (n: number | null) => (n === null ? '' : fmt.usd0(n))
  return (
    <>
    <section data-tour="hosp-dollars" className="card">
      <div className="card-pad row between">
        <div>
          <h2>What the hospital reported spending</h2>
          <p className="sub">Form 990, Schedule H, Part I, line 7. Read by script from page {h.page} of the filing.</p>
        </div>
        <span className={`badge ${h.reconciles ? 'good' : 'bad'}`}>{h.reconciles ? <Check /> : <AlertTriangle />}{h.reconciles ? 'Totals reconcile' : 'Totals do not reconcile'}</span>
      </div>
      <div className="scroll-x">
        <table className="tbl">
          <thead><tr><th>Line</th><th>Category</th><th className="num">Total expense</th><th className="num">Offsetting revenue</th><th className="num">Net expense</th><th className="num">Share of total expense</th></tr></thead>
          <tbody>
            {h.rows.map((r) => (
              <tr key={r.line} className={'djk'.includes(r.line[1]) ? 'total' : ''}>
                <td>{r.line}</td>
                <td>{r.label}{!r.certain && <span className="badge warn" style={{ marginLeft: 8 }} title="The page text does not say whether the leading count is activities or persons served.">1 cell to confirm</span>}</td>
                <td className="num">{money(r.total_expense)}</td>
                <td className="num">{money(r.offsetting_revenue)}</td>
                <td className="num">{money(r.net_expense)}</td>
                <td className="num">{r.percent === null ? (r.blank ? <span className="muted">blank on form</span> : '') : r.percent.toFixed(2) + '%'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card-pad">
        <div className="note"><Info />These dollars are reported for the whole filing organisation, by IRS category. The form does not report spending by community need, so they are shown beside the threads and never divided among them.</div>
      </div>
    </section>
    <MoreScheduleH h={h} />
    </>
  )
}

/** Schedule H, Parts II and III: community building activities, and bad debt and Medicare. Read by script. */
function MoreScheduleH({ h }: { h: NonNullable<Run['schedule_h']> }) {
  const money = (n: number | null) => (n === null ? '' : fmt.usd0(n))
  const p2 = h.part2, p3 = h.part3
  const filled = (p2?.rows ?? []).filter((r) => !r.blank)
  return (
    <div className="grid cols-2 mt-l">
      <section className="card" data-tour="hosp-building">
        <div className="card-pad row between">
          <div><h2>Community building</h2><p className="sub">Schedule H, Part II: housing, economic development, coalition building and similar work{p2?.page ? `, page ${p2.page}` : ''}.</p></div>
          {p2?.found && <span className={`badge ${p2.reconciles ? 'good' : 'bad'}`}>{p2.reconciles ? 'Rows add up to the total' : 'Rows do not add up'}</span>}
        </div>
        {!p2?.found ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty">Part II was not found in this filing.</div></div>
          : !filled.length ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty">Part II is left empty: no community building activity reported.</div></div>
          : <table className="tbl"><thead><tr><th>Line</th><th>Activity</th><th className="num">Net expense</th></tr></thead>
            <tbody>{filled.map((r) => <tr key={r.line} className={r.line === '10' ? 'total' : ''}><td>{r.line}</td><td>{r.label}</td><td className="num">{money(r.net_expense)}</td></tr>)}</tbody></table>}
      </section>
      <section className="card" data-tour="hosp-baddebt">
        <div className="card-pad row between">
          <div><h2>Bad debt and Medicare</h2><p className="sub">Schedule H, Part III{p3?.page ? `, page ${p3.page}` : ''}. A Medicare shortfall is shown as a negative number.</p></div>
          {p3?.found && p3.checks.medicare !== null && p3.checks.medicare !== undefined && <span className={`badge ${p3.checks.medicare ? 'good' : 'bad'}`}>{p3.checks.medicare ? 'Line 7 = line 5 less line 6' : 'Medicare lines do not agree'}</span>}
        </div>
        {!p3?.found ? <div className="card-pad" style={{ paddingTop: 0 }}><div className="empty">Part III was not found in this filing.</div></div>
          : <table className="tbl"><thead><tr><th>Line</th><th>Item</th><th className="num">Amount</th></tr></thead>
            <tbody>{p3.lines.map((x) => <tr key={x.line}><td>{x.line}</td><td>{x.label}</td><td className="num">{money(x.amount)}</td></tr>)}</tbody></table>}
      </section>
    </div>
  )
}

function ByDomain({ run, codebook }: { run: Run; codebook: Codebook }) {
  const kept = run.findings.filter((f) => f.final === 'accepted')
  const rows = codebook.domains.map((d) => {
    const f = kept.filter((x) => x.domain === d.id)
    return { d, chna: f.filter((x) => x.doc_type === 'CHNA').length, is: f.filter((x) => x.doc_type === 'IS').length,
      mech: [...new Set(f.filter((x) => x.mechanism !== 'priority').map((x) => codebook.mechanisms.find((m) => m.id === x.mechanism)?.name ?? x.mechanism))],
      kinds: [...new Set(f.map((x) => codebook.activities?.find((a) => a.id === x.activity)?.name).filter(Boolean))] as string[] }
  }).filter((r) => r.chna + r.is > 0)
  return (
    <section data-tour="hosp-domains" className="card">
      <div className="card-pad"><h2>What the documents say, by domain</h2><p className="sub">Accepted passages only. {run.findings.filter((f) => f.final !== 'accepted').length} more were rejected or are waiting in <Link to="/review">Review</Link>. Every passage is listed in <Link to="/classification">Classification</Link>.</p></div>
      <div className="scroll-x"><table className="tbl">
        <thead><tr><th>Domain</th><th className="num">In the needs assessment</th><th className="num">In the strategy</th><th>How the hospital is involved</th><th>Kind of activity</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.d.id}><td>{r.d.name}</td><td className="num">{r.chna || ''}</td><td className="num">{r.is || ''}</td><td>{r.mech.join(', ') || <span className="muted">named as a need only</span>}</td><td className="small">{r.kinds.join(', ')}</td></tr>
        ))}</tbody>
      </table></div>
    </section>
  )
}

export default function Hospital() {
  const { hospital } = useApp()
  const { data: run, error, status } = useData(() => api.run(), [hospital?.summary?.at])
  const { data: codebook } = useData(() => api.codebook())
  const [pick, setPick] = useState<{ rank: number; station: Station }>({ rank: 1, station: 'need' })
  const view = useView<'needs' | 'since' | 'spend' | 'more'>('needs', ['needs', 'since', 'spend', 'more'])
  const measures = useData(() => api.measures(), [hospital?.summary?.at])
  if (error) return <NoRun status={status} error={error} />
  if (!run || !codebook) return <Loading />
  const h = run.hospital
  if (!run.threads.length) return (<><PageHead title={h.name} lede="The result for one hospital, built from its accepted passages." /><div className="empty"><b>No prioritised needs were found in the needs assessment</b>The profile follows each need the hospital prioritised. See the <Link to="/hospital/contents">Document contents</Link> tab for what was found, and <Link to="/hospital/codes">Codes applied</Link> for the passages.</div></>)
  const thread = run.threads.find((t) => t.rank === pick.rank) ?? run.threads[0]
  const s = run.thread_summary
  return (
    <>
      <PageHead tour="hosp-head" title={h.name} lede={<>The result for one hospital, built from its accepted passages. Each need the community named is followed through the implementation strategy. Select a dot to read the words behind it.</>}>
        {h.stratum && <span className="chip">{h.stratum}</span>}{h.city && <span className="chip">{h.city}, {h.state}</span>}
        <span className="chip">{run.documents.length} documents</span><Link className="btn sm" to="/summary" target="_blank"><Printer />One-page summary</Link>
      </PageHead>
      {view === 'since' && <Since run={run} />}
      {view === 'spend' && <Dollars run={run} />}
      {view === 'more' && <More run={run} codebook={codebook} shared={(measures.data?.shared.rows ?? []).filter((x) => x.hospital_id === h.id)} />}
      {view === 'needs' && <><div className="grid cols-main">
        <section data-tour="hosp-threads" className="card card-pad">
          <div className="row between">
            <h2>Do the dots connect?</h2>
            <span className="muted small">{s.connected} of {s.needs} needs connected end to end</span>
          </div>
          <div className="t-head mt"><span>Community need</span><span className="st"><span>Named</span><span>Planned</span><span>Resourced</span></span><span>Status</span></div>
          {run.threads.map((t) => (
            <div className="t-row" key={t.rank}>
              <div className="nm"><b>{t.label}</b><small>Ranked {t.rank} · needs assessment p. {t.named.page}</small></div>
              <ThreadDots on={[true, !!t.planned, !!t.resourced]} selected={pick.rank === t.rank ? pick.station : null} onPick={(station) => setPick({ rank: t.rank, station })} />
              <div><span className={`badge ${STATUS[t.status].tone}`}>{STATUS[t.status].text}</span>{t.gap_check && t.gap_check.result !== 'no_document' && <span className="badge info" style={{ marginLeft: 6 }} title="The strategy was searched for this need before the profile said so."><SearchCheck />checked</span>}
                {!t.planned && <button className="btn sm" style={{ marginLeft: 6 }} onClick={() => setPick({ rank: t.rank, station: 'need' })}>Why</button>}</div>
            </div>
          ))}
          <div className="legend mt">
            <span><i style={{ background: 'var(--need)' }} />Named in the needs assessment</span>
            <span><i style={{ background: 'var(--plan)' }} />Planned in the strategy</span>
            <span><i style={{ background: 'var(--res)' }} />Resources stated</span>
            <span><i style={{ border: '2px dashed var(--line-2)' }} />Not found</span>
          </div>
        </section>
        <aside className="card card-pad side-stick" data-tour="hosp-evidence" aria-live="polite">
          <Evidence thread={thread} station={pick.station} />
        </aside>
      </div>
      <div className="stack mt-l">
        <ByDomain run={run} codebook={codebook} />
      </div></>}
    </>
  )
}
