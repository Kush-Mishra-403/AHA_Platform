import { BarChart3, BookOpen, Building2, FileClock, FileText, ListChecks, Repeat2, Search as SearchIcon, Settings as SettingsIcon, Tags, Upload as UploadIcon, UserCheck } from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'
import { HashRouter, Navigate, Route, Routes } from 'react-router-dom'
import { type Me, api, boot, needsBoot } from './api'
import Hub, { type HubTab } from './components/Hub'
import Shell, { type AppDef, Logo } from './components/Shell'
import { Loading } from './components/ui'
import Across from './pages/Across'
import Agreement from './pages/Agreement'
import Ask from './pages/Ask'
import Classification from './pages/Classification'
import Codebook from './pages/Codebook'
import Codes from './pages/Codes'
import Contents from './pages/Contents'
import Costs from './pages/Costs'
import Discuss from './pages/Discuss'
import Feedback from './pages/Feedback'
import History from './pages/History'
import Home from './pages/Home'
import Hospital from './pages/Hospital'
import Models from './pages/Models'
import Report from './pages/Report'
import ReportBuilder from './pages/ReportBuilder'
import Review from './pages/Review'
import Search from './pages/Search'
import SecondReview from './pages/SecondReview'
import Settings from './pages/Settings'
import Summary from './pages/Summary'
import Upload from './pages/Upload'
import { TOUR } from './tour'

// The tabs of each menu item. The first tab has the menu item's own address.
const TABS: Record<string, HubTab[]> = {
  review: [{ to: '/review', label: 'Review' }, { to: '/review/agreement', label: 'Reviewer agreement', admin: true }, { to: '/review/discuss', label: 'To discuss' }],
  feedback: [{ to: '/feedback', label: 'How the loop works' }, { to: '/feedback/changes', label: 'Change log' }, { to: '/feedback/checks', label: 'Checks on the method' }],
  codebook: [{ to: '/codebook', label: 'Current codebook' }, { to: '/codebook/original', label: 'Original codebook' }, { to: '/codebook/suggestions', label: 'AI suggestions', admin: true },
    { to: '/codebook/versions', label: 'Versions', admin: true }, { to: '/codebook/policy', label: 'Coding policy' }],
  hospital: [{ to: '/hospital', label: 'Needs and plans' }, { to: '/hospital/since', label: 'Since the last assessment' }, { to: '/hospital/spend', label: 'Reported spending' },
    { to: '/hospital/more', label: 'Community voice and shared text' }, { to: '/hospital/contents', label: 'Document contents' }, { to: '/hospital/codes', label: 'Codes applied' }],
  across: [{ to: '/across', label: 'Domains and hospitals' }, { to: '/across/measures', label: 'Other measures' }, { to: '/across/figures', label: 'Report figures' }],
  search: [{ to: '/search', label: 'Search passages' }, { to: '/search/ask', label: 'Ask the data', admin: true }],
  audit: [{ to: '/audit', label: 'History' }, { to: '/audit/costs', label: 'Costs' }, { to: '/audit/models', label: 'Compare models' }],
  settings: [{ to: '/settings', label: 'Runs' }, { to: '/settings/review', label: 'Review' }, { to: '/settings/cost', label: 'Cost saving' }, { to: '/settings/alerts', label: 'Alerts' },
    { to: '/settings/people', label: 'People', admin: true }],
}

// Addresses of pages that became tabs, so old links still arrive.
const MOVED: Record<string, string> = {
  agreement: '/review/agreement', discuss: '/review/discuss', contents: '/hospital/contents', codes: '/hospital/codes',
  ask: '/search/ask', history: '/audit', costs: '/audit/costs', models: '/audit/models',
}

// The live version. The menu follows the work, then the results, then the team, then running it.
const APP: AppDef = {
  tag: 'Live', home: '/',
  nav: [
    { title: 'The work', items: [
      { to: '/upload', label: 'Upload and runs', icon: UploadIcon },
      { to: '/classification', label: 'Classification', icon: Tags },
      { to: '/review', label: 'Review', icon: ListChecks },
      { to: '/feedback', label: 'Human feedback loop', icon: Repeat2 },
      { to: '/codebook', label: 'Codebook', icon: BookOpen },
    ] },
    { title: 'The results', items: [
      { to: '/hospital', label: 'Hospital profile', icon: Building2 },
      { to: '/across', label: 'Across hospitals', icon: BarChart3 },
      { to: '/report', label: 'Report', icon: FileText },
      { to: '/search', label: 'Search', icon: SearchIcon },
    ] },
    { title: 'Running it', items: [
      { to: '/audit', label: 'Document audit', icon: FileClock },
      { to: '/settings', label: 'Settings', icon: SettingsIcon },
    ] },
  ],
  tour: TOUR.filter((c) => c.route !== '/second'),
}

// The mock: the same app and the same walkthrough, with an opening that says what is simulated.
const MOCK_APP: AppDef = {
  ...APP, tag: 'Mock',
  tour: APP.tour.map((chapter, n) => n ? chapter : {
    ...chapter, stops: [{
      target: null, title: 'A walkthrough of the mock',
      body: ['This is the mock version: the complete tool, with every page and feature of the live version. The first three hospitals are real, with their public documents and the results of a real run of Claude. The others are invented. Any run started here uses a stand-in in place of the AI model. It matches signal words, so it shows how the tool works, not how well an AI reads.',
        'Nothing is sent anywhere and nothing is spent. Use Next and Back, or the arrow keys. Jump to any page with the list at the bottom. Press Esc to leave.'],
    }, ...chapter.stops.slice(1)],
  }),
}

// A reviewer and a second reviewer see only their own work. The walkthrough keeps the chapters for their pages.
const REVIEWER_APP: AppDef = {
  tag: 'Live', home: '/review',
  nav: [{ title: 'Your work', items: [
    { to: '/review', label: 'Review', icon: ListChecks },
    { to: '/codebook', label: 'Codebook', icon: BookOpen },
    { to: '/search', label: 'Search', icon: SearchIcon },
  ] }],
  tour: TOUR,
}
const SECOND_APP: AppDef = {
  tag: 'Live', home: '/second',
  nav: [{ title: 'Your work', items: [
    { to: '/second', label: 'Second review', icon: UserCheck },
    { to: '/codebook', label: 'Codebook', icon: BookOpen },
  ] }],
  tour: TOUR,
}
const ADMIN_ONLY = ['/review/agreement', '/codebook/suggestions', '/codebook/versions', '/search/ask']
function forRole(app: AppDef, mock?: boolean): AppDef {
  const open = app.nav.flatMap((g) => g.items.map((i) => i.to))
  const tour = TOUR.filter((c) => c.route === null || (open.some((to) => c.route!.startsWith(to)) && !ADMIN_ONLY.includes(c.route!)))
  return { ...app, tag: mock ? 'Mock' : app.tag, tour: tour.map((c) => (c.route === null && c.name === 'Start' ? { ...c, stops: [{ target: null, title: `Your part of the tool`, body: [app.home === '/second'
    ? 'You are the second reviewer. You see only the passages chosen for a second review, without the first decision or the AI\'s answer, and the codebook to classify them by.'
    : 'You are a reviewer. You review what the AI was unsure of, read the codebook and search the passages. Running the tool and its settings are for the administrator.'] }] } : c)) }
}

/** The first screen: make the first account, or sign in. */
function Door({ me, onIn }: { me: Me; onIn: () => void }) {
  const first = me.setup_needed
  const [form, setForm] = useState({ name: '', email: '', password: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    ;(first ? api.setup(form) : api.login(form)).then(onIn, (x) => { setError(x.message); setBusy(false) })
  }
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value })
  return (
    <div className="door">
      <form className="card card-pad door-card" onSubmit={submit}>
        <div className="door-brand"><Logo /><b>Common Thread</b><span>Live</span></div>
        <h1>{first ? 'Create the first account' : 'Sign in'}</h1>
        <p className="sub">{first ? 'This account is the administrator. It can add other people later, in Settings.' : 'Use the email address and password your administrator gave you.'}</p>
        {first && <label className="field">Your name<input type="text" value={form.name} onChange={set('name')} autoFocus required /></label>}
        <label className="field">Email address<input type="email" value={form.email} onChange={set('email')} autoFocus={!first} required /></label>
        <label className="field">Password{first && <small className="muted"> at least 8 characters</small>}<input type="password" value={form.password} onChange={set('password')} minLength={first ? 8 : 1} required /></label>
        {error && <div className="note warn">{error}</div>}
        <button className="btn primary" disabled={busy}>{first ? 'Create account' : 'Sign in'}</button>
      </form>
    </div>
  )
}

// HashRouter keeps every route working whatever path the server is mounted under.
export default function App() {
  const [me, setMe] = useState<Me | null>(null)
  const [starting, setStarting] = useState(needsBoot ? 'Starting' : '')
  const [failed, setFailed] = useState('')
  const load = () => { api.me().then(setMe) }
  useEffect(() => {
    boot(setStarting).then(() => { setStarting(''); load() }, (e) => setFailed(e instanceof Error ? e.message : String(e)))
    window.addEventListener('signed-out', load)
    return () => window.removeEventListener('signed-out', load)
  }, [])
  if (starting || failed) return (
    <div className="door">
      <div className="card card-pad door-card">
        <div className="door-brand"><Logo /><b>Common Thread</b><span>Mock</span></div>
        <h1>{failed ? 'The mock could not start' : 'Starting the mock'}</h1>
        {failed ? <div className="note warn">{failed}</div>
          : <><p className="sub">The whole tool runs inside this page: three real hospitals with the results of a real run, then invented ones. Any new run uses a stand-in in place of the AI model. Nothing is sent anywhere.</p>
            <div className="row"><Loading /><b>{starting}…</b></div>
            <p className="muted small">About ten seconds. An internet connection is needed once, to fetch the Python runtime the tool runs on.</p></>}
      </div>
    </div>
  )
  if (!me) return <div className="door"><Loading /></div>
  if (!me.user) return <Door me={me} onIn={load} />
  return (
    <HashRouter>
      <Routes>
        <Route path="summary" element={<Summary />} />
        {me.user.role === 'admin' ? <Route element={<Shell key={me.user.id} app={me.mock ? MOCK_APP : APP} me={me} onSignOut={load} />}>
          <Route index element={<Home />} />
          <Route path="upload" element={<Upload />} />
          <Route path="classification" element={<Classification />} />
          <Route path="review" element={<Hub tabs={TABS.review} />}>
            <Route index element={<Review />} />
            <Route path="agreement" element={<Agreement />} />
            <Route path="discuss" element={<Discuss />} />
          </Route>
          <Route path="feedback" element={<Hub tabs={TABS.feedback} />}><Route path=":view?" element={<Feedback />} /></Route>
          <Route path="codebook" element={<Hub tabs={TABS.codebook} />}><Route path=":view?" element={<Codebook />} /></Route>
          <Route path="hospital" element={<Hub tabs={TABS.hospital} />}>
            <Route path="contents" element={<Contents />} />
            <Route path="codes" element={<Codes />} />
            <Route path=":view?" element={<Hospital />} />
          </Route>
          <Route path="across" element={<Hub tabs={TABS.across} />}>
            <Route path="figures" element={<Report />} />
            <Route path=":view?" element={<Across />} />
          </Route>
          <Route path="report" element={<ReportBuilder />} />
          <Route path="search" element={<Hub tabs={TABS.search} />}>
            <Route index element={<Search />} />
            <Route path="ask" element={<Ask />} />
          </Route>
          <Route path="audit" element={<Hub tabs={TABS.audit} />}>
            <Route index element={<History />} />
            <Route path="costs" element={<Costs />} />
            <Route path="models" element={<Models />} />
          </Route>
          <Route path="settings" element={<Hub tabs={TABS.settings} />}><Route path=":view?" element={<Settings />} /></Route>
          {Object.entries(MOVED).map(([from, to]) => <Route key={from} path={from} element={<Navigate to={to} replace />} />)}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
        : me.user.role === 'second' ? <Route element={<Shell key={me.user.id} app={forRole(SECOND_APP, me.mock)} me={me} onSignOut={load} />}>
          <Route path="second" element={<SecondReview />} />
          <Route path="codebook" element={<Hub tabs={TABS.codebook} />}><Route path=":view?" element={<Codebook />} /></Route>
          <Route path="*" element={<Navigate to="/second" replace />} />
        </Route>
        : <Route element={<Shell key={me.user.id} app={forRole(REVIEWER_APP, me.mock)} me={me} onSignOut={load} />}>
          <Route path="review" element={<Hub tabs={TABS.review} />}>
            <Route index element={<Review />} />
            <Route path="discuss" element={<Discuss />} />
          </Route>
          <Route path="codebook" element={<Hub tabs={TABS.codebook} />}><Route path=":view?" element={<Codebook />} /></Route>
          <Route path="search" element={<Hub tabs={TABS.search} />}><Route index element={<Search />} /></Route>
          <Route path="*" element={<Navigate to="/review" replace />} />
        </Route>}
      </Routes>
    </HashRouter>
  )
}
