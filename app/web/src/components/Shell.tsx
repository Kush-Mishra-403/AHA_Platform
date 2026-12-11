import { Home, Loader2, LogOut, type LucideIcon, Menu } from 'lucide-react'
import { createContext, useContext, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { type AppSettings, type HospitalRow, type Me, type RunRow, api, chooseHospital, currentHospital, roleName, usePoll } from '../api'
import { gsap, reducedMotion, useGSAP } from '../lib/motion'
import Tour, { type TourChapter, TourButton } from './Tour'
import { TipLayer, fmt, hideTip } from './ui'

export interface AppDef {
  tag: string
  /** Where this person's menu starts. */
  home: string
  nav: { title: string; items: { to: string; label: string; icon: LucideIcon }[] }[]
  tour: TourChapter[]
}

interface Ctx {
  me: Me; hospitals: HospitalRow[]; hospital: HospitalRow | null; runs: RunRow[]; spent: number; cap: number | null
  /** Ask the server again for the hospitals, runs and spend. */
  refresh: () => void
}
const AppContext = createContext<Ctx | null>(null)
export const useApp = () => useContext(AppContext)!

export function Logo() {
  return (
    <svg width="34" height="18" viewBox="0 0 34 18" aria-hidden="true">
      <path d="M5 9H29" stroke="#fff" strokeWidth="2" />
      <circle cx="5" cy="9" r="4.5" fill="#F47230" /><circle cx="17" cy="9" r="4.5" fill="#257DE0" /><circle cx="29" cy="9" r="4.5" fill="#00B894" />
    </svg>
  )
}

export default function Shell({ app, me, onSignOut }: { app: AppDef; me: Me; onSignOut: () => void }) {
  const [open, setOpen] = useState(false)
  const [hospitals, setHospitals] = useState<HospitalRow[]>([])
  const [runs, setRuns] = useState<RunRow[]>([])
  const [money, setMoney] = useState<Pick<AppSettings, 'spent_usd' | 'cap_usd'>>({ spent_usd: 0, cap_usd: null })
  const [picked, setPicked] = useState(currentHospital())
  const wasActive = useRef<Set<number>>(new Set())
  const { pathname } = useLocation()
  const page = useRef<HTMLDivElement>(null)
  const current = app.nav.flatMap((g) => g.items.map((i) => ({ ...i, group: g.title }))).find((i) => pathname.startsWith(i.to))

  const role = me.user!.role, admin = role !== 'second'     // reviewers see the overview, runs and spending too
  const refresh = () => {
    if (role === 'second') return                  // the second reviewer's page asks for its own list, across hospitals
    api.hospitals().then((rows) => {
      setHospitals(rows)
      if (rows.length && !rows.some((h) => h.id === currentHospital())) { chooseHospital(rows[0].id); setPicked(rows[0].id) }
    }).catch(() => {})
    api.runs().then((r) => {
      setRuns(r.runs)
      const active = new Set(r.runs.filter((x) => x.status === 'queued' || x.status === 'running' || x.status === 'waiting').map((x) => x.id))
      const ended = [...wasActive.current].filter((id) => !active.has(id))
      wasActive.current = active
      if (ended.length) {                              // a run just ended: pages showing that hospital should load its new record
        api.hospitals().then(setHospitals).catch(() => {})
        window.dispatchEvent(new Event('hospital-changed'))
      }
    }).catch(() => {})
    if (admin) api.settings().then((s) => setMoney({ spent_usd: s.spent_usd, cap_usd: s.cap_usd })).catch(() => {})
  }
  useEffect(refresh, [])
  const active = runs.filter((r) => r.status === 'queued' || r.status === 'running' || r.status === 'waiting')
  usePoll(refresh, active.length > 0, active.every((r) => r.status === 'waiting') && !me.mock ? 20000 : 2000)       // a batch is out: look less often
  useEffect(() => {
    const on = () => setPicked(currentHospital())
    window.addEventListener('hospital-changed', on)
    return () => window.removeEventListener('hospital-changed', on)
  }, [])

  // A short settle on every page change: state feedback, not a show.
  useGSAP(() => {
    setOpen(false)
    hideTip()
    window.scrollTo(0, 0)
    if (!reducedMotion() && page.current) gsap.fromTo(page.current, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.35, clearProps: 'all' })
  }, { dependencies: [pathname] })

  const hospital = hospitals.find((h) => h.id === picked) ?? null
  const running = active.find((r) => r.status === 'running') ?? active.find((r) => r.status === 'queued') ?? active[0]

  return (
    <AppContext.Provider value={{ me, hospitals, hospital, runs, spent: money.spent_usd, cap: money.cap_usd, refresh }}>
      <div className="shell">
        <nav className={`nav ${open ? 'open' : ''}`} aria-label="Main" data-tour="nav">
          <NavLink to={app.home} className="brand"><Logo /><span>Common Thread<small>{app.tag}</small></span></NavLink>
          <div className="nav-scroll">
            {admin && <div className="nav-group">
              <NavLink to="/" end className={({ isActive }) => `item ${isActive ? 'active' : ''}`}><Home />Overview</NavLink>
            </div>}
            {app.nav.map((g) => (
              <div className="nav-group" key={g.title}>
                <div className="nav-title">{g.title}</div>
                {g.items.map((i) => (
                  <NavLink key={i.to} to={i.to} className={({ isActive }) => `item ${isActive ? 'active' : ''}`}><i.icon />{i.label}</NavLink>
                ))}
              </div>
            ))}
          </div>
          <div className="nav-foot">
            <strong>{me.user!.name}</strong> · {roleName(role)}
            {me.mock
              ? <label className="who" data-tour="who">Work as
                <select value={me.user!.id} onChange={(e) => api.switchTo(Number(e.target.value)).then(() => { onSignOut(); window.dispatchEvent(new Event('hospital-changed')) })}>
                  {(me.people ?? []).map((p) => <option key={p.id} value={p.id}>{p.name} ({roleName(p.role)})</option>)}
                </select></label>
              : <button className="link-btn" onClick={() => api.logout().then(onSignOut)}><LogOut size={13} />Sign out</button>}
          </div>
        </nav>
        <div className="main">
          <div className="topbar" data-tour="topbar">
            <button className="btn sm menu-btn" onClick={() => setOpen(!open)} aria-label="Menu"><Menu /></button>
            <span className="crumb">{current ? <>{current.group} / <b>{current.label}</b></> : <b>Overview</b>}</span>
            <span className="spacer" />
            {admin && running && (
              <Link to="/upload" className="badge info run-pill" title={`${running.hospital}: ${running.stage}`}>
                <Loader2 className="spin" />{active.length > 1 ? `${active.length} runs` : running.hospital}
                {running.total > 0 && <> · {running.done} of {running.total}</>}
              </Link>
            )}
            {role !== 'second' && hospitals.length > 0 && (
              <label className="field inline" data-tour="hospital-pick">Hospital
                <select value={picked ?? ''} onChange={(e) => { chooseHospital(e.target.value); setPicked(e.target.value) }}>
                  {hospitals.map((h) => <option key={h.id} value={h.id}>{h.name}{h.summary ? '' : ' (not run yet)'}</option>)}
                </select>
              </label>
            )}
            {admin && <Link to="/audit/costs" className="badge" title={me.mock ? 'What the model calls so far would have cost at the live prices. Nothing is spent in the mock.' : 'Spent on model calls so far'} data-tour="spend">{fmt.usd(money.spent_usd)} {me.mock ? 'estimated' : 'spent'}{money.cap_usd ? ` of ${fmt.usd(money.cap_usd)}` : ''}</Link>}
            <TourButton />
          </div>
          {me.mock && <div className="banner mock" data-tour="mock-banner"><b>Mock version.</b> The first three hospitals are real: their public documents, with the results of a real run of Claude. The others are invented. Any run started here uses a stand-in in place of the AI model: it matches signal words, so its results show how the tool works, not how well an AI reads. Nothing is sent anywhere.{me.standalone && ' Changes last until this page is reloaded.'}</div>}
          {!me.has_key && <div className="banner">No model key is set on the server, so documents can be uploaded but not run. Set <code>ANTHROPIC_API_KEY</code> and restart the server.</div>}
          <div className="page" ref={page}><Outlet /></div>
        </div>
        <TipLayer />
        <Tour chapters={app.tour} />
      </div>
    </AppContext.Provider>
  )
}
