import { CircleHelp, Database, FlaskConical } from 'lucide-react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { gsap, reducedMotion, useCountUp, useGSAP, useGrow } from '../lib/motion'
import { startTour } from './Tour'

export const fmt = {
  int: (n: number) => Math.round(n).toLocaleString('en-US'),
  usd: (n: number) => '$' + n.toLocaleString('en-US', { minimumFractionDigits: n < 100 ? 2 : 0, maximumFractionDigits: n < 100 ? 2 : 0 }),
  usd0: (n: number) => '$' + Math.round(n).toLocaleString('en-US'),
  k: (n: number) => (n >= 1000 ? (n / 1000).toFixed(n >= 100_000 ? 0 : 1) + 'k' : String(Math.round(n))),
  pct: (n: number) => Math.round(n * 100) + '%',
}

/** `tour` is the page's walkthrough id. It also adds the "Explain this page" button. */
export function PageHead({ title, lede, children, tour }: { title: string; lede?: ReactNode; children?: ReactNode; tour?: string }) {
  return (
    <header className="page-head" data-tour={tour}>
      <div>
        <h1>{title}</h1>
        {lede && <p className="lede">{lede}</p>}
      </div>
      {(children || tour) && (
        <div className="head-actions">
          {children}
          {tour && <button className="btn sm explain" onClick={() => startTour('here')}><CircleHelp />Explain this page</button>}
        </div>
      )}
    </header>
  )
}

/** Marks a panel as synthetic demonstration data. */
export const Demo = ({ children = 'Demo data' }: { children?: ReactNode }) => (
  <span className="badge demo"><FlaskConical />{children}</span>
)
/** Marks a panel as measured from the real research corpus. */
export const Real = ({ children = 'Measured' }: { children?: ReactNode }) => (
  <span className="badge real" title="Measured from the project's real document corpus."><Database />{children}</span>
)

export function CountUp({ value, format = fmt.int }: { value: number; format?: (n: number) => string }) {
  const ref = useCountUp(value, format)
  return <span ref={ref}>{format(0)}</span>
}

export function Bar({ label, value, max, text, tone = '', cap }: { label: ReactNode; value: number; max: number; text: string; tone?: string; cap?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  useGrow(ref, (value / max) * 100)
  return (
    <div className="bar-row" {...tipProps(`${typeof label === 'string' ? label : ''} ${text}`.trim())}>
      <span>{label}</span>
      <div className="bar-track">
        <div ref={ref} className={`bar-fill ${tone}`} style={{ width: 0 }} />
        {cap !== undefined && <i className="cap-line" style={{ left: `${(cap / max) * 100}%` }} />}
      </div>
      <span className="bar-val">{text}</span>
    </div>
  )
}

export function Seg<T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: { value: T; label: string }[] }) {
  return (
    <div className="seg" role="group">
      {options.map((o) => (
        <button key={o.value} aria-pressed={value === o.value} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  )
}

/* ---------- tooltip: one floating layer for the whole app ---------- */
let setTip: (t: { text: string; x: number; y: number } | null) => void = () => {}
export const hideTip = () => setTip(null)
export function tipProps(text: string) {
  return {
    onMouseEnter: (e: React.MouseEvent) => setTip({ text, x: e.clientX, y: e.clientY }),
    onMouseMove: (e: React.MouseEvent) => setTip({ text, x: e.clientX, y: e.clientY }),
    onMouseLeave: () => setTip(null),
    onFocus: (e: React.FocusEvent) => { const r = (e.target as HTMLElement).getBoundingClientRect(); setTip({ text, x: r.left + r.width / 2, y: r.bottom }) },
    onBlur: () => setTip(null),
  }
}
export function TipLayer() {
  const [tip, set] = useState<{ text: string; x: number; y: number } | null>(null)
  useEffect(() => { setTip = set; return () => { setTip = () => {} } }, [])
  if (!tip) return null
  const left = Math.min(tip.x + 14, window.innerWidth - 300)
  const top = tip.y + 18 > window.innerHeight - 80 ? tip.y - 46 : tip.y + 18
  return <div className="tip" role="tooltip" style={{ left, top }}>{tip.text}</div>
}

/* ---------- the thread: need -> plan -> resources ---------- */
export type Station = 'need' | 'plan' | 'res'
export function ThreadDots({ on, selected, onPick, animate = true, labels }: {
  on: [boolean, boolean, boolean]; selected?: Station | null; onPick?: (s: Station) => void; animate?: boolean; labels?: [string, string, string]
}) {
  const root = useRef<HTMLDivElement>(null)
  useGSAP(() => {
    if (!animate || reducedMotion()) return
    const tl = gsap.timeline({ defaults: { duration: 0.35 } })
    tl.fromTo('.dot', { scale: 0 }, { scale: 1, stagger: 0.16, ease: 'back.out(2.2)', clearProps: 'transform' })
      .fromTo('.seg-line', { scaleX: 0 }, { scaleX: 1, stagger: 0.16, duration: 0.3, ease: 'power2.out' }, 0.12)
  }, { scope: root })
  const kinds: Station[] = ['need', 'plan', 'res']
  const names = labels ?? ['Named in the CHNA', 'Planned in the strategy', 'Resources stated']
  return (
    <div className="thread" ref={root}>
      <i className={`seg-line l1 ${on[1] ? '' : 'off'}`} />
      <i className={`seg-line l2 ${on[2] ? '' : 'off'}`} />
      {kinds.map((k, i) => {
        const cls = `dot ${on[i] ? k : 'off'} ${selected === k ? 'sel' : ''}`
        const label = `${names[i]}: ${on[i] ? 'yes' : 'not found'}`
        return on[i] && onPick
          ? <button key={k} className={cls} aria-label={label} {...tipProps(label)} onClick={() => onPick(k)} />
          : <span key={k} className={cls} role="img" aria-label={label} {...tipProps(label)} />
      })}
    </div>
  )
}

export function Loading() { return <div className="skeleton" aria-busy="true" aria-label="Loading" /> }
export function Failed({ error }: { error: string }) {
  return <div className="empty"><b>The data could not be loaded</b>{error} Check that the server is running.</div>
}

/** A page that shows one hospital, when that hospital has no record yet. */
export function NoRun({ status, error }: { status?: number; error: string }) {
  if (status === 404) return <div className="empty"><b>Nothing to show yet</b>This page shows the hospital that is open, once it has been run. Upload its documents and the run starts by itself. <Link to="/upload">Go to Upload and runs</Link></div>
  return <Failed error={error} />
}

/** The AI's reason for its score: what the passage means, how well it fits the code, the strongest doubt, and how the
 *  score was reached against the bar. Shown for every AI finding, accepted or sent to a person; never in blind review. */
export function ScoreWhy({ f }: { f: { meaning?: string; fit?: string; against?: string; score_why?: string; note?: string } }) {
  if (!f.meaning && !f.score_why && !f.note) return null
  const doubt = f.against && !/^none\.?$/i.test(f.against.trim()) ? f.against : 'None given'
  return (
    <div className="score-why mt">
      <h3>Why this score</h3>
      {f.meaning ? (
        <dl className="dl" style={{ marginTop: 8 }}>
          <dt>What it means</dt><dd>{f.meaning}</dd>
          {f.fit && <><dt>Fit to the code</dt><dd>{f.fit}</dd></>}
          <dt>Doubt</dt><dd>{doubt}</dd>
          {f.note && <><dt>AI's note</dt><dd>{f.note}</dd></>}
        </dl>
      ) : f.note ? <p className="sub">The AI's note: {f.note} <span className="muted">(classified before reasons were given)</span></p> : null}
      {f.score_why && <p className="small muted" style={{ marginTop: 8 }}>{f.score_why}</p>}
    </div>
  )
}
