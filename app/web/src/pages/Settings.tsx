import { Bell, Info, KeyRound, Trash2, UserPlus } from 'lucide-react'
import { useEffect, useState } from 'react'
import { type Alerts, type AppSettings, type Features, type User, api, useData } from '../api'
import { useApp } from '../components/Shell'
import { Failed, Loading, PageHead, fmt } from '../components/ui'
import { useView } from '../components/Hub'

function People() {
  const { me } = useApp()
  const admin = me.user!.role === 'admin'
  const users = useData(() => api.users())
  const [form, setForm] = useState({ name: '', email: '', password: '', role: 'reviewer' })
  const [error, setError] = useState('')
  const act = (p: Promise<unknown>) => p.then(() => { setError(''); users.reload() }, (e) => setError(e.message))
  if (!users.data) return null
  return (
    <section className="card" data-tour="set-people">
      <div className="card-pad"><h2>People</h2><p className="sub">A reviewer can upload, run, review, edit the codebook and see every result, and can read the settings. An administrator can also add people, change the settings, delete hospitals and keeps the history log. A second reviewer sees only the passages chosen for a second review.</p></div>
      <table className="tbl">
        <thead><tr><th>Name</th><th>Email address</th><th>Role</th><th /></tr></thead>
        <tbody>{users.data.map((u) => (
          <tr key={u.id}><td><b>{u.name}</b>{u.id === me.user!.id && <span className="muted"> (you)</span>}</td><td>{u.email}</td>
            <td><select value={u.role} disabled={!admin} onChange={(e) => act(api.changeUser(u.id, { role: e.target.value }))} aria-label={`Role of ${u.name}`}><option value="reviewer">Reviewer</option><option value="second">Second reviewer</option><option value="admin">Administrator</option></select></td>
            <td style={{ whiteSpace: 'nowrap' }}>{admin && <>
              <button className="btn sm" onClick={() => { const p = window.prompt(`A new password for ${u.name} (at least 8 characters)`); if (p) act(api.changeUser(u.id, { password: p })) }}><KeyRound />New password</button>{' '}
              {u.id !== me.user!.id && <button className="btn sm bad" aria-label={`Remove ${u.name}`} onClick={() => { if (window.confirm(`Remove ${u.name}? Their decisions stay in the history.`)) act(api.deleteUser(u.id)) }}><Trash2 /></button>}</>}
            </td></tr>
        ))}</tbody>
      </table>
      {admin && <form className="card-pad editor-row" onSubmit={(e) => { e.preventDefault(); act(api.addUser(form)).then(() => setForm({ name: '', email: '', password: '', role: 'reviewer' })) }}>
        <label className="field">Name<input type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
        <label className="field">Email address<input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required /></label>
        <label className="field">Password<input type="text" minLength={8} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required /></label>
        <label className="field">Role<select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option value="reviewer">Reviewer</option><option value="second">Second reviewer</option><option value="admin">Administrator</option></select></label>
        <button className="btn primary"><UserPlus />Add</button>
      </form>}
      {error && <div className="card-pad" style={{ paddingTop: 0 }}><div className="note warn">{error}</div></div>}
    </section>
  )
}

type Tab = 'runs' | 'review' | 'cost' | 'alerts' | 'people'

/** One switch with what it does and what it costs. `facts` are short labelled lines under the explanation. */
function Option({ on, set, title, children, cost, disabled, why, facts }: { on: boolean; set: (v: boolean) => void; title: string; children: React.ReactNode; cost?: string; disabled?: boolean; why?: string; facts?: [string, React.ReactNode][] }) {
  return (
    <div className="option">
      <label className="switch"><input type="checkbox" checked={on} disabled={disabled} onChange={(e) => set(e.target.checked)} aria-label={title} /></label>
      <div>
        <b>{title}</b> <span className={`badge ${on ? 'good' : ''}`}>{on ? 'On' : 'Off'}</span>
        <p className="sub">{children}</p>
        {facts && <dl className="option-facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
        {(cost || why) && <p className="small muted">{cost}{why && <> <b>{why}</b></>}</p>}
      </div>
    </div>
  )
}

type TabProps = { s: AppSettings; setS: (s: AppSettings) => void; admin: boolean }
const useFeature = ({ s, setS }: TabProps) => (k: keyof Features) => (v: boolean) => setS({ ...s, features: { ...s.features, [k]: v } })

/** When runs start, which model classifies, how pages are read, and what counts as a finding. */
function RunsTab(props: TabProps) {
  const { s, setS, admin } = props
  const f = s.features
  const set = useFeature(props)
  return (
    <div className="stack">
      <section className="card card-pad" data-tour="set-runs">
        <h2>Starting a run</h2>
        <div className="grid cols-2 mt">
          <label className="field">When documents are uploaded
            <select value={s.auto_start ? 'yes' : 'no'} disabled={!admin} onChange={(e) => setS({ ...s, auto_start: e.target.value === 'yes' })}>
              <option value="yes">Start the run by itself</option><option value="no">Wait for someone to press Run</option>
            </select></label>
          <label className="field">The model that classifies every page
            <select value={s.coding_model} disabled={!admin} onChange={(e) => setS({ ...s, coding_model: e.target.value, features: { ...f, stronger_pass: e.target.value === s.strongest ? false : f.stronger_pass } })}>
              {Object.entries(s.coding_models).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select></label>
        </div>
        <p className="sub">Model key on the server: {s.has_key ? 'set' : 'missing'}.</p>
      </section>

      <section className="card card-pad" data-tour="set-model">
        <h2>How pages are read and classified</h2>
        <div className="grid cols-2 mt">
          <label className="field">Read a page from its picture
            <select value={s.vision_mode} disabled={!admin} onChange={(e) => setS({ ...s, vision_mode: e.target.value as AppSettings['vision_mode'] })}>
              <option value="needed">When needed: scans, and pages with little text beside charts or art</option>
              <option value="all">Also every page with a large chart or picture (costs more)</option>
              <option value="off">Never (scanned pages stay unread)</option>
            </select></label>
          <label className="field">A need the community voices and the hospital does not adopt
            <select value={f.community_needs} disabled={!admin} onChange={(e) => setS({ ...s, features: { ...f, community_needs: e.target.value as Features['community_needs'] } })}>
              <option value="leave_out">Leave it out of the codes (listed on the hospital's profile)</option>
              <option value="own_category">Keep it in a category of its own, "Voiced by the community"</option>
              <option value="priority">Count it as a priority</option>
            </select></label>
        </div>
        <div className="options mt">
          <Option on={f.verify_gaps} set={set('verify_gaps')} disabled={!admin} title="Check a gap before reporting it"
            cost="Free when a script finds no page that mentions the need. Otherwise one call on at most three pages.">
            Before the tool says a hospital named a need and has no plan for it, the strategy is searched for that one need. The hospital's profile says how each gap was checked.</Option>
        </div>
      </section>
      <div className="note"><Info />A change here applies from the next run. Changing the model or the setting for community needs changes what the AI is asked, so running a hospital again pays for its pages again.</div>
    </div>
  )
}

/** What happens to a doubtful passage before a person sees it, and how review itself works. */
function ReviewTab(props: TabProps) {
  const { s, admin } = props
  const f = s.features
  const set = useFeature(props)
  const strongest = s.coding_models[s.strongest] ?? s.strongest
  const isStrongest = s.coding_model === s.strongest
  return (
    <div className="stack">
      <section className="card card-pad" data-tour="set-readings">
        <h2>Before a passage reaches a person</h2>
        <p className="sub">These three run only on doubtful passages, so their cost follows how many there are, not how long the documents are.</p>
        <div className="options mt">
          <Option on={f.neighbour_pages} set={set('neighbour_pages')} disabled={!admin} title="Read it again with the neighbouring page"
            cost="One call by the cheapest model, only where the passage's section starts on an earlier page or runs on to the next.">
            A passage headed for a person is read once more with the part of the page before or after that its section needs. One page each way at most, unless the section itself runs over several pages.</Option>
          <Option on={f.stronger_pass && !isStrongest} set={set('stronger_pass')} disabled={!admin || isStrongest} title={`Read it with the strongest model (${strongest})`}
            cost="About one cent a passage." why={isStrongest ? `Not available: ${strongest} already classifies every page.` : undefined}>
            A passage headed for a person is first read by {strongest}. If its reading lifts the score over the bar, the passage is accepted. If not, it goes to the person, marked as also checked by a stronger model.</Option>
          <Option on={f.argue_against} set={set('argue_against')} disabled={!admin} title="A checker that argues against the code"
            cost="About one cent for each doubtful passage, and a second call where the checker objects. This replaces the ordinary second reading.">
            {strongest} makes the best case that a code is wrong and may propose another. The first model then answers: it changes the code, withdraws it, or keeps it. Only what they still disagree on reaches a person, with the checker's proposal shown.</Option>
        </div>
      </section>

      <section className="card card-pad" data-tour="set-review">
        <h2>Review</h2>
        <div className="options mt">
          <Option on={f.repeat_decisions} set={set('repeat_decisions')} disabled={!admin} title="One decision for identical passages"
            cost="Free.">
            A decision is applied to a passage with exactly the same words and the same code, in the same hospital or a sister hospital. Passages shorter than eight words are never copied to, and nothing is copied when people decided the same words differently.</Option>
          <Option on={f.adaptive_audit} set={set('adaptive_audit')} disabled={!admin} title="An audit share that follows the audits"
            cost="Free.">
            A small share of automatically accepted passages is always shown to a person. A domain whose audits keep coming back clean is sampled at half that share. A domain where an audit found an error is sampled at twice the share.</Option>
          <Option on={f.feedback_check} set={set('feedback_check')} disabled={!admin} title="Test new feedback before the AI uses it"
            cost="A few cents each time it tests, on held-out passages.">
            New review decisions wait until a test shows they do not make the AI worse. The test classifies a sample of passages people decided but the AI never learns from, once with the trusted feedback and once with the new, and merges the new only if it does at least as well. It runs by itself at the start of a run when feedback is waiting. Switched off, every decision is given to the AI at once.</Option>
          <Option on={f.blind_check} set={set('blind_check')} disabled={!admin} title="The blind check: AI-accepted and AI-rejected passages reviewed without the AI's label"
            cost="Free.">
            A random share of the passages the AI accepted (the audit share above), and the same share of those it turned down (at least one per hospital), are mixed into Review without the AI's label. The reviewer classifies each one and is not told which kind it is. A rejected passage the reviewer calls a finding joins the results. Human feedback loop, Checks on the method, shows what the check found. Switched off, the random share of accepted passages is shown with the AI's answer.</Option>
        </div>
      </section>
    </div>
  )
}

/** Switches that lower what a run costs, each with what it saves and what it risks, and the optional cap. */
function CostTab(props: TabProps) {
  const { s, setS, admin } = props
  const f = s.features
  const set = useFeature(props)
  return (
    <div className="stack">
      <section className="card card-pad" data-tour="set-cost">
        <h2>Ways to spend less</h2>
        <p className="sub">Classifying pages is about two thirds of what a hospital costs. Reading each document whole, for its needs and plans, is about a quarter. Both switches below work on the larger part. Both are off until someone turns them on, and a change applies from the next run.</p>
        <div className="options mt">
          <Option on={f.batch} set={set('batch')} disabled={!admin} title="Send runs as a batch"
            facts={[
              ['What it saves', 'Half the price of every classifying call. Over a whole run that is about a third of the cost.'],
              ['The catch', 'Answers are not instant. The provider promises them within a day. In testing they came back in about five minutes. While it waits, the run shows "Waiting for the batch" on the Upload and runs page.'],
              ['Use it for', 'Large runs and re-coding that nobody is waiting on. Leave it off when you want one hospital\'s results straight away.'],
              ['Results', 'The same as without a batch: the same model, the same instructions, the same checks.'],
            ]}>
            The pages of a run are sent to the model provider together instead of one at a time. The provider answers them all at half price. The run waits, picks up the answers, and finishes by itself. It applies to every run started while it is on, including re-coding after a codebook change.</Option>
          <Option on={f.page_gate} set={set('page_gate')} disabled={!admin} title="A cheap first reading of every page"
            facts={[
              ['What it saves', 'The full classifying call on every page it sets aside. In testing on real hospitals it set aside 10 to 14% of pages and lost no finding.'],
              ['What it costs', 'About half a cent a hospital, for one very short call per page by the cheapest model.'],
              ['The catch', 'A page it wrongly sets aside is never classified, so a passage on it would be missed. It lets a page through whenever it is unsure. Each hospital\'s run says how many pages it set aside.'],
              ['Use it for', 'A large run, after it has been tried on a few hospitals of your own.'],
            ]}>
            Before a page goes to the model that classifies, the cheapest model looks at it and answers one question: is there anything here to classify? Pages with nothing, such as a list of committee members or a page of county statistics with no comment, are set aside. Every other page is classified as usual.</Option>
        </div>
      </section>

      <section className="card card-pad" data-tour="set-cap">
        <h2>Spending cap</h2>
        <div className="grid cols-2 mt">
          <label className="field">Spending cap, in dollars (leave empty for none)
            <input type="number" min={0} step="0.5" value={s.cap_usd ?? ''} placeholder="No cap" disabled={!admin} onChange={(e) => setS({ ...s, cap_usd: e.target.value === '' ? null : Number(e.target.value) })} /></label>
          <div className="field">Spent so far<b style={{ fontSize: 22 }}>{fmt.usd(s.spent_usd)}</b></div>
        </div>
        <p className="sub">The cap does not make anything cheaper. It stops the tool spending past a total: a call is refused before it is sent if it could take the total past the cap, and the run stops with a message. Where the money has gone is on the Costs page.</p>
      </section>
    </div>
  )
}

/** One list of who is emailed for a kind of alert: people with an account, ticked, and other addresses typed in. */
function Recipients({ kind, title, hint, alerts, setAlert, people, admin, switchKey }: {
  kind: 'problem' | 'finish' | 'admin'; title: string; hint: string; alerts: Partial<Alerts>; people: User[]; admin: boolean
  setAlert: (k: keyof Alerts, v: Alerts[keyof Alerts]) => void
  /** An optional kind is switched on and off here; one with no switch is always sent. */
  switchKey?: 'on_finish' | 'on_admin'
}) {
  const before = kind === 'problem' || (kind === 'finish' && alerts.on_finish) ? alerts.email_to ?? '' : ''   // settings saved when one box served both
  const ids = alerts[`${kind}_people`] ?? []
  const extra = alerts[`${kind}_extra`] ?? (alerts.problem_people || alerts.problem_extra !== undefined ? '' : before)
  const toggle = (id: number, on: boolean) => setAlert(`${kind}_people`, on ? [...ids, id] : ids.filter((x) => x !== id))
  const on = switchKey ? !!alerts[switchKey] : true
  return (
    <fieldset className={`recipients ${on ? '' : 'off'}`}>
      <div className="recipients-head">
        <legend>{title}</legend>
        {switchKey ? <label className="switch"><input type="checkbox" checked={on} disabled={!admin} aria-label={`Send: ${title}`}
          onChange={(e) => setAlert(switchKey, e.target.checked)} /> {on ? 'On' : 'Off'}</label>
          : <span className="pill-always">Always sent</span>}
      </div>
      <p className="sub">{hint}</p>
      {!on ? <p className="muted small">Switched off. Turn it on to choose who receives it.</p> : <>
      {people.length > 0 && <div className="people-ticks">{people.map((u) => (
        <label key={u.id} className="switch"><input type="checkbox" checked={ids.includes(u.id)} disabled={!admin} onChange={(e) => toggle(u.id, e.target.checked)} />
          {u.name} <span className="muted">{u.email}</span></label>))}</div>}
      <label className="field">Other addresses (separate with commas)<input type="text" value={extra} placeholder="someone@umich.edu" disabled={!admin}
        onChange={(e) => setAlert(`${kind}_extra`, e.target.value)} /></label></>}
    </fieldset>
  )
}

/** Y, Z, and how the tool runs: runs, review, cost saving, alerts and people, each on its own tab. */
export default function Settings() {
  const { me, refresh } = useApp()
  const admin = me.user!.role === 'admin'
  const { data, error, reload } = useData(() => api.settings())
  const people = useData(() => (admin ? api.users() : Promise.resolve([])), [admin])
  const [s, setS] = useState<AppSettings | null>(null)
  const [message, setMessage] = useState('')
  const tab = useView<Tab>('runs', ['runs', 'review', 'cost', 'alerts', 'people'])
  useEffect(() => { if (data) setS(data) }, [data])
  if (error) return <Failed error={error} />
  if (!s) return <Loading />
  const alerts = s.alerts as Partial<Alerts>
  const setAlert = (k: keyof Alerts, v: Alerts[keyof Alerts]) => setS({ ...s, alerts: { ...alerts, [k]: v } })
  const save = () => api.saveSettings({ cap_usd: s.cap_usd, vision_mode: s.vision_mode, auto_start: s.auto_start, alerts: s.alerts, features: s.features, coding_model: s.coding_model })
    .then(() => { setMessage('Saved.'); reload(); refresh() }, (e) => setMessage(e.message))
  const test = () => api.testAlert().then((r) => setMessage(Object.keys(r).length ? Object.entries(r).map(([k, v]) => `${k}: ${v}`).join(' · ') : 'Nothing is set up to send to yet. Save a Slack link or the email settings first.'), (e) => setMessage(e.message))
  const text = (k: keyof Alerts, label: string, hint = '', type = 'text') => (
    <label className="field">{label}<input type={type} value={String(alerts[k] ?? '')} placeholder={hint} disabled={!admin} onChange={(e) => setAlert(k, e.target.value)} /></label>
  )
  const props = { s, setS, admin }

  return (
    <>
      <PageHead tour="set-head" title="Settings" lede="How runs behave, what happens before a person reviews, ways to spend less, where alerts go, and who can sign in.">
        {admin && tab !== 'people' && <button className="btn primary sm" onClick={save}>Save settings</button>}
      </PageHead>
      {!admin && <div className="note" style={{ marginBottom: 20 }}><Info />You are signed in as a reviewer. Only an administrator can change these.</div>}
      {message && <div className="note" style={{ marginBottom: 20 }}><Info />{message}</div>}
      {tab === 'runs' && <RunsTab {...props} />}
      {tab === 'review' && <ReviewTab {...props} />}
      {tab === 'cost' && <CostTab {...props} />}
      {tab === 'people' && <People />}
      {tab === 'alerts' && <div className="stack">
        <section className="card card-pad" data-tour="set-alerts">
          <h2><Bell size={18} /> Alerts</h2>
          <p className="sub">When a run fails, or stops at the spending cap, the tool posts to a Slack channel and emails the people chosen below. It can also say when a run finishes. Slack gets every alert; each kind of email has its own list.</p>
          <div className="grid cols-2 mt">
            <div>
              <h3>Slack</h3>
              {text('slack_webhook', 'Incoming webhook link for the channel', 'https://hooks.slack.com/services/…')}
              <p className="sub">In Slack: Apps, Incoming Webhooks, Add to a channel, then copy the link here.</p>
            </div>
            <div>
              <h3>Email</h3>
              <div className="grid cols-2">
                {text('smtp_host', 'Mail server', 'smtp.gmail.com')}
                {text('smtp_port', 'Port', '587')}
                {text('smtp_user', 'Account to sign in as', 'alerts@your-domain.org')}
                {text('email_from', 'From address', 'alerts@your-domain.org')}
              </div>
              <p className="sub">The mail account's password is never stored here. It is read from the server's <code>CT_SMTP_PASSWORD</code> setting, which is {s.smtp_password_set ? 'set' : 'not set yet'}.</p>
            </div>
          </div>
          <h3 className="mt">Who receives which email</h3>
          <div className="alert-lists">
            <Recipients kind="problem" title="When something goes wrong" hint="A run fails, or stops at the spending cap." alerts={alerts} setAlert={setAlert} people={people.data ?? []} admin={admin} />
            <Recipients kind="finish" switchKey="on_finish" title="When a run finishes" hint="Things for reviewers to do: finish the classification, give feedback, review the AI's codebook suggestions." alerts={alerts} setAlert={setAlert} people={people.data ?? []} admin={admin} />
            <Recipients kind="admin" switchKey="on_admin" title="Admin tasks after a run" hint="Codebook suggestions to decide, spending tables that do not add up, gaps, the federal checklist, feedback held back." alerts={alerts} setAlert={setAlert} people={(people.data ?? []).filter((u) => u.role === 'admin')} admin={admin} />
          </div>
          <p className="sub mt">Slack, if set up, gets every alert that is switched on.</p>
          {admin && <div className="row mt"><button className="btn" onClick={test}>Send a test alert</button></div>}
        </section>
      </div>}
    </>
  )
}
