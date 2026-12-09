// The report as a list of blocks. The page draws them, print turns them into a PDF, and the Word export writes the
// same blocks, so the three always match. Every number comes from the server's report data; the text comes from
// the AI's narrative, written from those numbers only. The structure and depth follow the sample AHA report:
// a cover with key findings, an executive summary, numbered sections in which each part states what it measures,
// the data behind it and the result, tables with subtotal bands, figures, limitations, discussion and appendices.

export interface ReportScope { kind: 'all' | 'hospital'; hospital_id?: string; state?: string; setting?: string; title: string }
interface Domain { name: string; named: number; planned: number; gap: number; named_share: number; planned_share: number; mechanisms: Record<string, number> }
interface Thread { rank: number; need: string; status: string; named: { page: number | null; quote: string }; planned: { page: number | null; actions: string[]; partners: string[] } | null
  resourced: { page: number | null; amount: string; quote: string } | null; declined: string }
interface Line7 { line: string; label: string; total_expense: number | null; offsetting_revenue: number | null; net_expense: number | null; percent: number | null }
export interface ReportData {
  scope: ReportScope; empty?: boolean; made: number
  sample: { hospitals: number; states: Record<string, number>; settings: Record<string, number>; documents: Record<string, number>; pages: number; pages_read: number
    list: { id: string; name: string; state: string; setting: string; documents: string[] }[] }
  domains: Domain[]; status: Record<string, number>; needs: number; connected: number
  counts?: { domains_found: number; domains_named: number; domains_planned: number; named_not_planned: { count: number; domains: string[] }; planned_not_named: { count: number; domains: string[] } }
  mechanisms: Record<string, number>; activities: Record<string, number>
  declined: { total: number; kinds: { label: string; count: number; share: number }[] }
  prior: { reporting: number; actions: number; measured: number }
  voiced: { domain: string; hospitals: number }[]
  gaps: { confirmed: number; found: number; no_document: number }
  spending: { line: string; category: string; hospitals: number; total: number; median: number }[]
  line7?: { line: string; label: string; filings: number; total: number; offset: number; net: number; share_median: number | null }[]
  community_building?: { category: string; hospitals: number; total: number }[]
  bad_debt_medicare?: { item: string; hospitals: number; total: number; median: number }[]
  examples?: Record<string, { quote: string; hospital: string; document: string; page: number | null; mechanism: string }[]>
  reliability: { passages: number; automatic: number; to_a_person: number; reviewed: number; waiting: number; quote_not_found: number; accepted: number
    blind: { accepted: { n: number; same: number; other_code: number; not_a_finding: number }; rejected: { n: number; found: number; confirmed: number } }
    agreement: { both: number; agree_share: number | null; kappa: number | null } }
  limits: { missing: { hospital: string; missing: string[] }[]; scanned_pages: number; waiting: number; hospitals: number }
  codebook: { version: number; domains: { name: string; definition: string }[]; mechanisms: { name: string; definition: string }[] }
  hospital?: { name: string; state: string; setting: string; beds: number; threads: Thread[]; prior_actions: { action: string; page: number | null; measured: boolean }[]
    voiced: { domain: string; quote: string; page: number | null }[]; schedule_h: Line7[]; schedule_h_reconciles?: boolean
    passages: { document: string; page: number | null; domain: string; mechanism: string; quote: string; checked_by: string }[]
    compare: { domain: string; here: boolean; share_of_hospitals: number }[]
    codes?: { document: string; domain: string; mechanism: string; location: string; confidence: string; passages: number; activities: string; evidence: string }[]
    domain_table?: { domain: string; chna: number; is: number; mechanisms: string }[]
    partners?: string[]; documents?: { document: string; pages: number; read: number }[]
    part2?: { line: string; label: string; net_expense: number | null }[]; part3?: { line: string; label: string; amount: number }[] }
}
export interface ReportText { key_findings: string[]; executive_summary: string; sections: Record<string, string>; at: number; usd: number; by: string; model: string }

export interface Bar { label: string; values: number[] }
export interface Chart { kind: 'bars'; series: { name: string; color: string }[]; rows: Bar[]; max: number; unit?: string }
export interface Stack { kind: 'stack'; parts: { label: string; value: number; color: string }[] }
export type Block =
  | { t: 'cover'; title: string; subtitle: string; date: string; findings: string[] }
  | { t: 'h1'; text: string } | { t: 'h2'; text: string } | { t: 'p'; text: string; muted?: boolean; strong?: boolean }
  | { t: 'list'; items: string[] }
  | { t: 'quote'; text: string; source: string }
  | { t: 'table'; n: number; title: string; head: string[]; rows: (string | number)[][]; note?: string; bands?: number[] }
  | { t: 'figure'; n: number; title: string; reading: string; chart: Chart | Stack }
  | { t: 'break' }

const pct = (a: number, b: number) => (b ? `${Math.round((100 * a) / b)}%` : '0%')
const usd = (n: number | null | undefined) => (n === null || n === undefined ? '' : (n < 0 ? '-$' : '$') + Math.abs(Math.round(n)).toLocaleString('en-US'))
const TONE = ['var(--res)', 'var(--plan)', '#9aa7bd', 'var(--bad)', 'var(--need)']
const SPEND = ['var(--plan)', 'var(--res)', 'var(--need)', '#7a5bd0', '#9aa7bd', '#2e9fb8', '#c4892a', '#d05b8a']
const SUBTOTAL = ['7d', '7j', '7k']

/** The report, as blocks, in the order of the sample AHA report: cover, summary, numbered sections, appendices. */
export function blocks(d: ReportData, text: ReportText | null): Block[] {
  const h = d.scope.kind === 'hospital' ? d.hospital : undefined
  const n = d.sample.hospitals
  const t = (k: string) => text?.sections[k] ?? ''
  const say = (k: string): Block[] => (t(k) ? t(k).split(/\n+/).filter(Boolean).map((x) => ({ t: 'p', text: x }) as Block) : [{ t: 'p', text: 'Write the text with the AI to fill this section.', muted: true }])
  let tables = 0, figures = 0
  const table = (title: string, head: string[], rows: (string | number)[][], note?: string, bands?: number[]): Block => ({ t: 'table', n: ++tables, title, head, rows, note, bands })
  const figure = (title: string, reading: string, chart: Chart | Stack): Block => ({ t: 'figure', n: ++figures, title, reading, chart })
  const date = new Date((text?.at ?? d.made) * 1000).toLocaleDateString('en-US', { month: 'long', year: 'numeric' })
  const out: Block[] = []
  const title = h ? `${h.name}: community benefit in its own documents` : 'Community benefit in nonprofit hospitals: what they name, plan and spend'

  // ---- cover, at a glance, executive summary
  out.push({ t: 'cover', title, date, findings: text?.key_findings ?? [],
    subtitle: h ? `What the hospital's community health needs assessment, implementation strategy and Form 990 say: each need it names, what it plans, what it reports spending, and how the evidence was checked.`
      : `An analysis of ${n} hospital${n === 1 ? "'s" : "s'"} community health needs assessments, implementation strategies and Form 990 Schedule H filings.${d.scope.state || d.scope.setting ? ` ${[d.scope.setting, d.scope.state].filter(Boolean).join(', ')} hospitals.` : ''}` })
  const k7 = h?.schedule_h.find((x) => x.line === '7k')
  if (h) out.push(table('At a glance', ['Measure', 'Value'], [
    ['Location and setting', [h.state, h.setting].filter(Boolean).join(', ') || 'Not recorded'], ['Beds', h.beds || 'Not recorded'],
    ['Documents read', (h.documents ?? []).map((x) => `${x.document} (${x.read} of ${x.pages} pages)`).join('; ')],
    ['Needs the hospital prioritised', d.needs], ['Followed to a plan with resources stated', `${d.connected} of ${d.needs}`],
    ['Domains found in its documents', d.counts?.domains_found ?? d.domains.length], ['Named as a need but not planned for', d.counts?.named_not_planned.count ?? ''],
    ['Accepted passages (the evidence)', d.reliability.accepted],
    ['Net community benefit expense (Schedule H, line 7k)', k7 ? `${usd(k7.net_expense)}${k7.percent !== null ? `, ${k7.percent}% of total expense` : ''}` : 'No Form 990'],
    ['Codebook version', d.codebook.version]]))
  else out.push(table('At a glance', ['Measure', 'Value'], [
    ['Hospitals', n], ['States', Object.keys(d.sample.states).length], ['Pages read', `${d.sample.pages_read.toLocaleString('en-US')} of ${d.sample.pages.toLocaleString('en-US')}`],
    ['Needs prioritised', d.needs], ['Followed to a plan with resources stated', `${d.connected} (${pct(d.connected, d.needs)})`],
    ['Accepted passages (the evidence)', d.reliability.accepted.toLocaleString('en-US')],
    ['Filings with Schedule H read', (d.line7 ?? []).find((x) => x.line === '7k')?.filings ?? 0],
    ['Net community benefit expense, all filings (line 7k)', usd((d.line7 ?? []).find((x) => x.line === '7k')?.net)],
    ['Codebook version', d.codebook.version]]))
  out.push({ t: 'h1', text: 'Executive summary' }, ...(text ? [{ t: 'p', text: text.executive_summary } as Block] : say('x')), { t: 'break' })

  // ---- 1 introduction
  out.push({ t: 'h1', text: '1. Introduction' }, { t: 'h2', text: '1.1 Background and aims' }, ...say('introduction'), { t: 'p', text: 'This report:' },
    { t: 'list', items: ['Describes which community health needs ' + (h ? 'the hospital names' : 'hospitals name') + ' as priorities, and in which domains of the codebook.',
      'Follows each prioritised need into the implementation strategy: whether it is planned for, how the hospital is involved, with whom, and whether resources are stated.',
      'Sets the plans beside what the Form 990, Schedule H reports as community benefit spending, community building, bad debt and Medicare shortfall.',
      'States how much of the evidence a person has checked, and what the checks found.'] })
  out.push({ t: 'h2', text: '1.2 Data' })
  if (h) out.push(table('The documents read', ['Document', 'Pages', 'Pages read'], (h.documents ?? []).map((x) => [x.document, x.pages, x.read]),
    'Pages left unread are contents pages, appendices of data tables and blank pages.'))
  else {
    out.push(table('The documents read', ['Document', 'Hospitals with it'], Object.entries(d.sample.documents).map(([k, v]) => [k, v]),
      `${d.sample.pages_read.toLocaleString('en-US')} of ${d.sample.pages.toLocaleString('en-US')} pages were read and classified.`))
    out.push(table('The hospitals, by setting and state', ['Group', 'Hospitals'], [...Object.entries(d.sample.settings).map(([k, v]) => [`Setting: ${k}`, v]), ...Object.entries(d.sample.states).sort((a, b) => b[1] - a[1]).map(([k, v]) => [`State: ${k}`, v])]))
  }
  out.push({ t: 'h2', text: '1.3 Method' }, { t: 'p', text: `Each page was read and classified against a codebook of ${d.codebook.domains.length} domains and ${d.codebook.mechanisms.length} mechanisms (version ${d.codebook.version}). Every classified passage carries the exact sentence it rests on and its page. A script checked that each sentence is on its page, a second model read each code again, and a passage the AI was unsure of, or that failed a check, went to a person. A random share of the passages the AI accepted, and of those it turned down, was reviewed without the AI's label, and a sample of decisions was reviewed again by a second person. Only accepted passages count in the results. Schedule H was read by script and checked against the form's own totals. Definitions of every measure are in Appendix C.` },
    figure('How a passage becomes a result', 'Pages read, passages classified, passages sent to a person, and passages accepted.', { kind: 'stack', parts: [
      { label: 'Pages read', value: d.sample.pages_read, color: '#9aa7bd' }, { label: 'Passages classified', value: d.reliability.passages, color: 'var(--plan)' },
      { label: 'Sent to a person', value: d.reliability.to_a_person, color: 'var(--need)' }, { label: 'Accepted', value: d.reliability.accepted, color: 'var(--res)' }] }))

  // ---- 2 headline results
  out.push({ t: 'break' }, { t: 'h1', text: '2. Headline results' })
  if (h) {
    const dt = h.domain_table ?? []
    out.push(table('Each domain in the hospital’s documents', ['Domain', 'Needs assessment passages', 'Strategy passages', 'How the hospital is involved'],
      dt.map((x) => [x.domain, x.chna, x.is, x.mechanisms || 'Names it only'])))
    if (dt.length) out.push(figure('Accepted passages by domain', 'Passages in the needs assessment (the need) and in the strategy (the plan), for each domain.',
      { kind: 'bars', series: [{ name: 'Needs assessment', color: 'var(--need)' }, { name: 'Strategy', color: 'var(--plan)' }], rows: dt.slice(0, 14).map((x) => ({ label: x.domain, values: [x.chna, x.is] })), max: Math.max(1, ...dt.map((x) => Math.max(x.chna, x.is))), unit: 'passages' }))
  } else {
    const top = d.domains.slice(0, 16)
    out.push(table('Each domain: hospitals that name it as a need, and that plan for it', ['Domain', 'Named as a need', 'Planned for', 'Named, not planned'],
      top.map((x) => [x.name, `${x.named} (${pct(x.named, n)})`, `${x.planned} (${pct(x.planned, n)})`, x.gap])))
    out.push(figure('What hospitals name as a need, and what they plan for', 'Hospitals per domain. A gap between the two bars is a need named and not planned for.',
      { kind: 'bars', series: [{ name: 'Named as a need', color: 'var(--need)' }, { name: 'Planned for', color: 'var(--plan)' }], rows: top.map((x) => ({ label: x.name, values: [x.named, x.planned] })), max: n, unit: 'hospitals' }))
  }
  out.push(figure('Where each prioritised need stops', `${d.needs} needs ${h ? 'the hospital' : 'the hospitals'} prioritised, by how far each is followed into the strategy.`,
    { kind: 'stack', parts: Object.entries(d.status).map(([k, v], i) => ({ label: k, value: v, color: TONE[i % TONE.length] })) }))

  // ---- 3 needs: one subsection per prioritised need (one hospital), or per leading domain (all hospitals)
  out.push({ t: 'h1', text: h ? '3. Each need the hospital prioritised, followed' : '3. The needs hospitals name' }, ...say('needs'))
  if (h) h.threads.forEach((th, i) => {
    out.push({ t: 'h2', text: `3.${i + 1} ${th.need} (ranked ${th.rank})` },
      { t: 'p', text: `Named as a priority in the needs assessment${th.named.page ? `, page ${th.named.page}` : ''}.` })
    if (th.planned) {
      out.push({ t: 'p', text: `Planned in the implementation strategy${th.planned.page ? `, page ${th.planned.page}` : ''}${th.planned.partners.length ? `, with ${th.planned.partners.join(', ')}` : ''}. Planned actions:` })
      if (th.planned.actions.length) out.push({ t: 'list', items: th.planned.actions })
    } else out.push({ t: 'p', text: th.declined ? `Not addressed in the strategy. The reason given: ${th.declined}` : 'No plan for this need was found in the strategy, after searching it for the need by name.' })
    if (th.resourced) out.push({ t: 'p', text: `Resources stated${th.resourced.page ? ` (page ${th.resourced.page})` : ''}: ${th.resourced.amount || 'stated without an amount'}.` })
    out.push({ t: 'p', strong: true, text: `Result: ${th.status}.` })
  })
  else d.domains.filter((x) => (d.examples ?? {})[x.name]?.length).slice(0, 6).map((x) => [x.name, d.examples![x.name]] as const).forEach(([name, ex], i) => {
    const dom = d.domains.find((x) => x.name === name)
    out.push({ t: 'h2', text: `3.${i + 1} ${name}` })
    if (dom) out.push({ t: 'p', text: `Named as a need by ${dom.named} of ${n} hospitals (${pct(dom.named, n)}) and planned for by ${dom.planned} (${pct(dom.planned, n)}). Hospitals are involved as follows: ${Object.entries(dom.mechanisms).map(([m, c]) => `${m.toLowerCase()} ${c}`).join(', ') || 'named only'}.` })
    ex.forEach((e) => out.push({ t: 'quote', text: e.quote, source: `${e.hospital}, ${e.document.toLowerCase()}, page ${e.page ?? '?'}` }))
  })
  if (d.voiced.length) out.push(table('Needs residents voiced that ' + (h ? 'the hospital' : 'hospitals') + ' did not adopt', ['Domain', h ? 'Passages' : 'Hospitals'], d.voiced.map((v) => [v.domain, v.hospitals])))

  // ---- 4 plans
  out.push({ t: 'h1', text: '4. What ' + (h ? 'the hospital plans' : 'hospitals plan') }, ...say('plans'))
  const mech = Object.entries(d.mechanisms)
  if (mech.length) out.push(figure('How ' + (h ? 'the hospital is' : 'hospitals are') + ' involved', 'Accepted passages in which the hospital acts, by mechanism.',
    { kind: 'bars', series: [{ name: 'Passages', color: 'var(--plan)' }], rows: mech.map(([k, v]) => ({ label: k, values: [v] })), max: Math.max(...mech.map(([, v]) => v)), unit: 'passages' }))
  if (!h) {
    const mechNames = [...new Set(d.domains.flatMap((x) => Object.keys(x.mechanisms)))]
    if (mechNames.length) out.push(table('How hospitals are involved, by domain', ['Domain', ...mechNames], d.domains.slice(0, 14).map((x) => [x.name, ...mechNames.map((m) => x.mechanisms[m] ?? 0)]),
      'Counts of hospitals with an accepted passage of each kind.'))
  }
  const acts = Object.entries(d.activities)
  if (acts.length) out.push(table('Kinds of activity', ['Activity type', 'Passages'], acts.map(([k, v]) => [k, v])))
  if (h?.partners?.length) out.push(table('Partners named in the strategy', ['Partner'], h.partners.map((p) => [p])))
  if (d.declined.total) out.push(table('Why a need is not addressed, as stated', ['Reason', 'Needs', 'Share'], d.declined.kinds.map((k) => [k.label, k.count, pct(k.count, d.declined.total)])))

  // ---- 5 actions since the last assessment
  out.push({ t: 'h1', text: '5. What ' + (h ? 'the hospital reports' : 'hospitals report') + ' having done' }, ...say('actions'),
    { t: 'p', text: `${d.prior.actions} action${d.prior.actions === 1 ? '' : 's'} reported since the previous assessment, ${d.prior.measured} of them with a figure.` })
  if (h?.prior_actions.length) out.push(table('Actions reported since the previous assessment', ['Action', 'Page', 'With a figure'], h.prior_actions.map((a) => [a.action, a.page ?? '', a.measured ? 'Yes' : 'No'])))

  // ---- 6 spending: Schedule H Parts I, II and III
  out.push({ t: 'break' }, { t: 'h1', text: '6. Community benefit spending (Form 990, Schedule H)' }, ...say('spending'))
  out.push({ t: 'h2', text: '6.1 Community benefit by category (Part I, line 7)' })
  if (h?.schedule_h.length) {
    const rows = h.schedule_h
    out.push(table('Schedule H, Part I, line 7', ['Line', 'Category', 'Total expense', 'Offsetting revenue', 'Net expense', 'Share of total expense'],
      rows.map((r) => [r.line, r.label, usd(r.total_expense), usd(r.offsetting_revenue), usd(r.net_expense), r.percent === null ? '' : `${r.percent}%`]),
      h.schedule_h_reconciles ? 'The rows add up to the form’s own subtotals (7d, 7j) and total (7k).' : 'The rows do not all add up to the form’s subtotals; read the filing before quoting a figure.',
      rows.map((r, i) => (SUBTOTAL.includes(r.line) ? i : -1)).filter((i) => i >= 0)))
    const parts = rows.filter((r) => !SUBTOTAL.includes(r.line) && (r.net_expense ?? 0) > 0)
    if (parts.length) out.push(figure('Where the net community benefit expense goes', 'Net expense by category, as a share of the total.', { kind: 'stack', parts: parts.map((r, i) => ({ label: r.label, value: Math.round(r.net_expense ?? 0), color: SPEND[i % SPEND.length] })) }))
  } else if (!h && d.line7?.length) {
    const rows = d.line7
    out.push(table('Schedule H, Part I, line 7, all filings', ['Line', 'Category', 'Filings', 'Total expense', 'Offsetting revenue', 'Net expense', 'Median share of expense'],
      rows.map((r) => [r.line, r.label, r.filings, usd(r.total), usd(r.offset), usd(r.net), r.share_median === null ? '' : `${r.share_median}%`]),
      'A filing covers the whole organisation that files it, which can be more than one hospital.', rows.map((r, i) => (SUBTOTAL.includes(r.line) ? i : -1)).filter((i) => i >= 0)))
    const parts = rows.filter((r) => !SUBTOTAL.includes(r.line) && r.net > 0)
    if (parts.length) out.push(figure('Where the net community benefit expense goes', 'Net expense by category across the filings, as a share of the total.', { kind: 'stack', parts: parts.map((r, i) => ({ label: r.label, value: r.net, color: SPEND[i % SPEND.length] })) }))
  } else out.push({ t: 'p', text: 'No Form 990 was available.', muted: true })
  out.push({ t: 'h2', text: '6.2 Community building (Part II)' })
  const p2 = h ? (h.part2 ?? []).filter((r) => r.line !== '10' && (r.net_expense ?? 0) !== 0).map((r) => [r.label, usd(r.net_expense)]) : (d.community_building ?? []).map((c) => [c.category, c.hospitals, usd(c.total)])
  out.push(p2.length ? table('Schedule H, Part II: community building activities', h ? ['Activity', 'Net expense'] : ['Activity', 'Filings', 'Net expense'], p2)
    : { t: 'p', text: 'No community building expense was reported in Part II.', muted: true })
  out.push({ t: 'h2', text: '6.3 Bad debt and Medicare (Part III)' })
  const p3 = h ? (h.part3 ?? []).map((x) => [x.label, usd(x.amount)]) : (d.bad_debt_medicare ?? []).map((c) => [c.item, c.hospitals, usd(c.total), usd(c.median)])
  out.push(p3.length ? table('Schedule H, Part III: bad debt and Medicare', h ? ['Item', 'Amount'] : ['Item', 'Filings', 'Total', 'Median'], p3, 'A Medicare shortfall is shown as a negative amount. The form asks whether it should count as community benefit; it is not added to line 7.')
    : { t: 'p', text: 'Part III was not found.', muted: true })

  // ---- 7 codes applied (one hospital) or variation (all)
  if (h) {
    out.push({ t: 'h1', text: '7. The codes applied' }, { t: 'p', text: 'The coding sheet: one line for each document, domain and mechanism, merged from the accepted passages, with where it was found and the first sentence of evidence.' })
    if (h.codes?.length) out.push(table('Codes applied', ['Document', 'Domain', 'Mechanism', 'Activity', 'Passages', 'Confidence', 'Where'],
      h.codes.map((c) => [c.document, c.domain, c.mechanism, c.activities, c.passages, c.confidence, c.location])))
    out.push({ t: 'h1', text: '8. Compared with the other hospitals' }, ...say('variation'),
      table('Domains in this hospital, beside the share of all hospitals run', ['Domain', 'In this hospital', 'Share of hospitals'], h.compare.slice(0, 24).map((c) => [c.domain, c.here ? 'Yes' : 'No', pct(c.share_of_hospitals, 1)])))
  } else out.push({ t: 'h1', text: '7. Variation between hospitals' }, ...say('variation'))

  // ---- reliability, limitations, discussion
  const s = h ? 9 : 8
  const r = d.reliability
  out.push({ t: 'h1', text: `${s}. How reliable the findings are` }, ...say('reliability'),
    table('The checks, and what people found', ['Measure', 'Value'], [
      ['Passages classified', r.passages], ['Accepted automatically, after the checks', r.automatic], ['Sent to a person', r.to_a_person], ['Decided by a person', r.reviewed],
      ['Waiting for a person', r.waiting], ['Quote not found on its page', r.quote_not_found],
      ['Blind check, AI-accepted: same code chosen', `${r.blind.accepted.same} of ${r.blind.accepted.n}`],
      ['Blind check, AI-rejected: a finding found', `${r.blind.rejected.found} of ${r.blind.rejected.n}`],
      ['Two reviewers: same code', r.agreement.both ? `${pct((r.agreement.agree_share ?? 0) * r.agreement.both, r.agreement.both)} of ${r.agreement.both} (kappa ${r.agreement.kappa ?? 'n/a'})` : 'None yet']]))
  out.push({ t: 'h1', text: `${s + 1}. Limitations` }, ...say('limitations'))
  if (d.limits.missing.length) out.push({ t: 'list', items: d.limits.missing.map((m) => `${m.hospital}: no ${m.missing.join(', no ').toLowerCase()}`) })
  out.push({ t: 'h1', text: `${s + 2}. Discussion` }, ...say('discussion'))

  // ---- appendices
  out.push({ t: 'break' }, { t: 'h1', text: 'Appendix A. The codebook' },
    table('Domains', ['Domain', 'Definition'], d.codebook.domains.map((x) => [x.name, x.definition])),
    table('Mechanisms', ['Mechanism', 'Definition'], d.codebook.mechanisms.map((x) => [x.name, x.definition])))
  if (h) out.push({ t: 'h1', text: 'Appendix B. Every accepted passage' },
    table('The evidence behind each result', ['Document, page', 'Domain', 'Mechanism', 'Passage', 'Checked by'], h.passages.map((p) => [`${p.document}, p. ${p.page ?? '?'}`, p.domain, p.mechanism, `"${p.quote}"`, p.checked_by])))
  else out.push({ t: 'h1', text: 'Appendix B. The hospitals and their documents' },
    table('Hospitals in this report', ['Hospital', 'State', 'Setting', 'Documents'], d.sample.list.map((x) => [x.name, x.state || '', x.setting || '', x.documents.join(', ')])))
  out.push({ t: 'h1', text: 'Appendix C. What each measure means' }, table('Definitions and sources', ['Measure', 'Definition', 'Source'], [
    ['Named as a need', 'A domain with an accepted passage in the needs assessment that the hospital names as a priority or need.', 'Needs assessment'],
    ['Planned for', 'A domain with an accepted passage in the implementation strategy in which the hospital acts.', 'Implementation strategy'],
    ['Resources stated', 'The strategy states money, staff, time or another resource for the plan.', 'Implementation strategy'],
    ['Connected', 'A prioritised need that is named, planned for and resourced.', 'Both documents'],
    ['Mechanism', 'How the hospital is involved: runs it itself, partners, funds it, or names it as a priority only.', 'The codebook'],
    ['Net community benefit expense', 'Total expense less direct offsetting revenue, by IRS category.', 'Form 990, Schedule H, Part I, line 7'],
    ['Community building', 'Spending on housing, economic development, coalitions and similar work.', 'Schedule H, Part II'],
    ['Medicare shortfall', 'Medicare allowable costs above Medicare revenue (line 7 of Part III).', 'Schedule H, Part III'],
    ['Blind check', 'A random share of AI-accepted and AI-rejected passages, reviewed without the AI’s label.', 'Review'],
    ['Cohen’s kappa', 'Agreement between two reviewers beyond what chance would give: 0 is chance, 1 is full agreement.', 'Second review']]))
  out.push({ t: 'h1', text: 'Suggested citation' }, { t: 'p', text: `The AHA community benefit project team. ${title}. Research report, ${date}.` })
  if (text) out.push({ t: 'p', muted: true, text: `The narrative was written by ${text.model === 'claude' ? 'Claude' : 'the offline stand-in'} from this report's numbers on ${new Date(text.at * 1000).toLocaleDateString('en-US')}. Every number in the tables comes from the stored results.` })
  return out
}
