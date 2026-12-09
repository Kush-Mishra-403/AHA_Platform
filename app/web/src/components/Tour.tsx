// The walkthrough: a guided tour that stops at every section of every page and says what it is.
//
// The app passes its chapters (see src/tour.ts). A stop points at
// the elements marked data-tour="<id>" on a page. To explain a new section, mark it and add a stop.
import { ChevronLeft, ChevronRight, Compass, Play, X } from 'lucide-react'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { gsap, reducedMotion } from '../lib/motion'
import { hideTip } from './ui'

export interface TourStop {
  /** The data-tour id to highlight. null shows the card in the middle of the screen. */
  target: string | null
  title: string
  body: string[]
  /** Term and meaning pairs, shown as a list. */
  points?: [string, string][]
  /** A button that presses something on the page, so the stop can show the thing working. */
  demo?: { label: string; click: string; reset?: string }
  /** The target does not scroll with the page (the menu, the top bar). */
  fixed?: boolean
}
export interface TourChapter { name: string; route: string | null; stops: TourStop[] }

type Rect = { x: number; y: number; w: number; h: number }
type Side = 'bottom' | 'top' | 'right' | 'left' | 'inside'
const PAD = 8, TOP = 70, GAP = 14, EDGE = 12

/** Open the walkthrough. 'here' starts at the page that is open; otherwise it starts at the beginning. */
export const startTour = (where?: 'here') => window.dispatchEvent(new CustomEvent('tour:start', { detail: where }))

const centre = (): Rect => ({ x: window.innerWidth / 2, y: window.innerHeight / 2, w: 0, h: 0 })
const mix = (a: Rect, b: Rect, p: number): Rect => ({ x: a.x + (b.x - a.x) * p, y: a.y + (b.y - a.y) * p, w: a.w + (b.w - a.w) * p, h: a.h + (b.h - a.h) * p })
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))

/** The box around every element carrying this id. Null when none is on screen (for example the menu on a phone). */
function find(id: string): Rect | null {
  let l = Infinity, t = Infinity, r = -Infinity, b = -Infinity
  document.querySelectorAll<HTMLElement>(`[data-tour~="${id}"]`).forEach((el) => {
    const q = el.getBoundingClientRect()
    if (!q.width || !q.height) return
    l = Math.min(l, q.left); t = Math.min(t, q.top); r = Math.max(r, q.right); b = Math.max(b, q.bottom)
  })
  if (l === Infinity || r <= 0 || l >= window.innerWidth) return null
  return { x: l, y: t, w: r - l, h: b - t }
}

function wasSeen() { try { return localStorage.getItem('ct-tour-seen') === '1' } catch { return true } }

export function TourButton() {
  const [fresh, setFresh] = useState(() => !wasSeen())
  useEffect(() => {
    const on = () => setFresh(false)
    window.addEventListener('tour:start', on)
    return () => window.removeEventListener('tour:start', on)
  }, [])
  return <button className={`btn sm primary tour-btn ${fresh ? 'fresh' : ''}`} onClick={() => startTour()}><Compass /><span>Walkthrough</span></button>
}

export default function Tour({ chapters }: { chapters: TourChapter[] }) {
  const stops = useMemo(() => chapters.flatMap((c, ci) => c.stops.map((s) => ({ ...s, ci, route: c.route }))), [chapters])
  const firstOf = useMemo(() => chapters.map((_, ci) => stops.findIndex((s) => s.ci === ci)), [chapters, stops])

  const [i, setI] = useState<number | null>(null)
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const spot = useRef<HTMLDivElement>(null)
  const card = useRef<HTMLDivElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const next = useRef<HTMLButtonElement>(null)
  const opener = useRef<HTMLElement | null>(null)
  const live = useRef({ pathname, navigate }); live.current = { pathname, navigate }
  // Everything the animation loop needs, kept out of React state so a frame never waits on a render.
  const s = useRef({ i: 0, from: centre(), cur: centre(), p: 1, found: false, shown: false, t0: 0, side: '' as Side | '', destY: null as number | null })

  useEffect(() => {
    const on = (e: Event) => {
      opener.current = document.activeElement as HTMLElement | null
      try { localStorage.setItem('ct-tour-seen', '1') } catch { /* private window: the tour still works */ }
      hideTip()
      s.current.from = s.current.cur = centre()
      const here = (e as CustomEvent).detail === 'here' ? chapters.findIndex((c) => c.route === live.current.pathname) : -1
      setI(here >= 0 ? firstOf[here] : 0)
    }
    window.addEventListener('tour:start', on)
    return () => window.removeEventListener('tour:start', on)
  }, [chapters, firstOf])

  // A new stop: go to its page if needed, and let the loop below find the target and move to it.
  useLayoutEffect(() => {
    if (i === null) return
    const st = s.current, step = stops[i]
    gsap.killTweensOf(st)
    const moving = !!step.route && live.current.pathname !== step.route
    if (moving) live.current.navigate(step.route!)
    Object.assign(st, { i, from: moving ? centre() : { ...st.cur }, p: 0, found: false, shown: false, t0: performance.now(), side: '', destY: null })
    if (card.current) gsap.set(card.current, { opacity: 0 })
    if (body.current) body.current.scrollTop = 0
  }, [i, stops])

  useEffect(() => {
    if (i === null) return
    const st = s.current
    const scroller = { y: 0 }
    let alive = true

    const scrollTo = (raw: Rect, quick: boolean) => {
      const vh = window.innerHeight, ch = card.current?.offsetHeight ?? 0, phone = window.innerWidth < 700
      // Already in view with room for the card: leave the page where it is.
      if (!phone && raw.y >= TOP && (raw.y + raw.h + GAP + ch <= vh - EDGE || (raw.y - GAP - ch >= EDGE && raw.y + raw.h <= vh - EDGE))) return
      const max = document.documentElement.scrollHeight - vh
      const y = clamp(window.scrollY + raw.y - TOP - PAD, 0, Math.max(0, max))
      if (Math.abs(y - window.scrollY) < 4) return
      gsap.killTweensOf(scroller)
      if (quick) { window.scrollTo(0, y); return }
      st.destY = y
      scroller.y = window.scrollY
      gsap.to(scroller, { y, duration: 0.6, ease: 'power3.inOut', onUpdate: () => window.scrollTo(0, scroller.y), onComplete: () => { st.destY = null } })
    }

    const show = () => {
      if (st.shown || !card.current) return
      st.shown = true
      place(target())
      if (reducedMotion()) gsap.set(card.current, { opacity: 1, y: 0 })
      else gsap.fromTo(card.current, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.28, ease: 'power2.out' })
      next.current?.focus({ preventScroll: true })
    }

    const begin = (raw: Rect | null) => {
      const step = stops[st.i], quick = reducedMotion(), at = st.i
      st.found = true
      if (raw && !step.fixed) scrollTo(raw, quick)
      if (quick) { st.p = 1; show(); return }
      gsap.to(st, { p: 1, duration: 0.6, ease: 'power3.inOut' })
      gsap.delayedCall(0.24, () => { if (alive && st.i === at) show() })
      // Pages can still be settling (data arriving, sections growing). Check once more.
      gsap.delayedCall(0.95, () => {
        const again = stops[st.i].target ? find(stops[st.i].target!) : null
        if (alive && st.i === at && again && !stops[st.i].fixed) scrollTo(again, false)
      })
    }

    const target = (): Rect | null => {
      const id = stops[st.i].target
      const raw = id ? find(id) : null
      if (!raw) return null
      const x = Math.max(4, raw.x - PAD), r = Math.min(window.innerWidth - 4, raw.x + raw.w + PAD)
      return { x, y: raw.y - PAD, w: r - x, h: raw.h + PAD * 2 }
    }

    const place = (goal: Rect | null) => {
      const cd = card.current
      if (!cd) return
      const vw = window.innerWidth, vh = window.innerHeight
      if (vw < 700) { cd.style.left = cd.style.top = ''; return }   // on a phone the card is docked by CSS
      const cw = cd.offsetWidth, ch = cd.offsetHeight
      let x = (vw - cw) / 2, y = Math.max(EDGE, (vh - ch) * 0.42)
      if (goal) {
        // While the page is still scrolling, place the card for where the target will end up.
        const g = st.destY === null ? goal : { ...goal, y: goal.y - (st.destY - window.scrollY) }
        const fits: Record<Side, boolean> = {
          bottom: g.y + g.h + GAP + ch <= vh - EDGE, top: g.y - GAP - ch >= EDGE,
          right: g.x + g.w + GAP + cw <= vw - EDGE, left: g.x - GAP - cw >= EDGE, inside: true,
        }
        if (!st.side || !fits[st.side]) st.side = (['bottom', 'top', 'right', 'left', 'inside'] as Side[]).find((k) => fits[k])!
        if (st.side === 'bottom' || st.side === 'top') { x = clamp(g.x, EDGE, vw - cw - EDGE); y = st.side === 'bottom' ? g.y + g.h + GAP : g.y - GAP - ch }
        else if (st.side === 'inside') { x = vw - cw - 24; y = vh - ch - 24 }
        else { x = st.side === 'right' ? g.x + g.w + GAP : g.x - GAP - cw; y = clamp(g.y, EDGE, vh - ch - EDGE) }
      }
      cd.style.left = `${Math.round(x)}px`
      cd.style.top = `${Math.round(y)}px`
    }

    const tick = () => {
      const sp = spot.current, step = stops[st.i]
      if (!sp || !step) return
      const goal = target()
      if (!st.found && (goal || !step.target || performance.now() - st.t0 > 1500)) begin(step.target ? find(step.target) : null)
      const c = st.found ? mix(st.from, goal ?? centre(), st.p) : st.from
      st.cur = c
      sp.style.transform = `translate(${c.x}px, ${c.y}px)`
      sp.style.width = `${c.w}px`
      sp.style.height = `${c.h}px`
      sp.classList.toggle('none', c.w < 2)
      if (st.shown) place(goal)
    }

    gsap.ticker.add(tick)
    return () => {
      alive = false
      gsap.ticker.remove(tick)
      gsap.killTweensOf(st)
      gsap.killTweensOf(scroller)
    }
  }, [i === null, stops])   // eslint-disable-line react-hooks/exhaustive-deps

  const undoDemo = () => {
    const d = i !== null ? stops[i].demo : undefined
    if (d?.reset) document.querySelector<HTMLElement>(d.reset)?.click()
  }
  const go = (n: number) => {
    if (i === null || n < 0 || n >= stops.length || n === i) return
    undoDemo()
    s.current.shown = false
    if (reducedMotion() || !card.current) { setI(n); return }
    gsap.killTweensOf(card.current)
    gsap.to(card.current, { opacity: 0, duration: 0.12, onComplete: () => setI(n) })
  }
  const close = () => {
    undoDemo()
    if (card.current) gsap.killTweensOf(card.current)
    setI(null)
    opener.current?.focus?.()
  }

  useEffect(() => {
    if (i === null) return
    const on = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close()
      else if ((e.target as HTMLElement)?.tagName === 'SELECT') return
      else if (e.key === 'ArrowRight') go(i + 1)
      else if (e.key === 'ArrowLeft') go(i - 1)
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  })

  if (i === null) return null
  const step = stops[i], last = i === stops.length - 1
  const here = i === 0 ? chapters.findIndex((c) => c.route === pathname && c.route !== '/') : -1

  return (
    <div className="tour" role="dialog" aria-label="Walkthrough">
      <div className="tour-spot none" ref={spot} />
      {/* Letter keys stop here, so page shortcuts do not fire while the tour has the keyboard. */}
      <div className="tour-card" ref={card} onKeyDown={(e) => { if (e.key.length === 1) e.stopPropagation() }}>
        <div className="tour-bar"><i style={{ width: `${((i + 1) / stops.length) * 100}%` }} /></div>
        <div className="tour-body" ref={body} aria-live="polite">
          <div className="tour-meta">
            <span><b>{chapters[step.ci].name}</b> · Stop {i + 1} of {stops.length}</span>
            <button className="tour-x" onClick={close} aria-label="Close the walkthrough"><X size={17} /></button>
          </div>
          <h2>{step.title}</h2>
          {step.body.map((p) => <p key={p}>{p}</p>)}
          {step.points && <ul className="tour-points">{step.points.map(([t, d]) => <li key={t}><span><b>{t}.</b> {d}</span></li>)}</ul>}
          {step.demo && (
            <button className="btn sm tour-demo" onClick={() => document.querySelector<HTMLElement>(step.demo!.click)?.click()}><Play />{step.demo.label}</button>
          )}
          {here >= 0 && <button className="btn sm tour-demo" onClick={() => go(firstOf[here])}>Start with this page: {chapters[here].name}</button>}
        </div>
        <div className="tour-foot">
          <select aria-label="Jump to a page" value={step.ci} onChange={(e) => go(firstOf[+e.target.value])}>
            {chapters.map((c, ci) => <option key={c.name} value={ci}>{c.name}</option>)}
          </select>
          <span className="spacer" />
          <button className="btn sm" onClick={() => go(i - 1)} disabled={i === 0}><ChevronLeft />Back</button>
          {last
            ? <button ref={next} className="btn sm primary" onClick={close}>Finish</button>
            : <button ref={next} className="btn sm primary" onClick={() => go(i + 1)}>Next<ChevronRight /></button>}
        </div>
      </div>
    </div>
  )
}
