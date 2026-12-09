// All animation goes through GSAP. Everything here respects the reduced-motion setting.
import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import { Flip } from 'gsap/Flip'
import { MotionPathPlugin } from 'gsap/MotionPathPlugin'
import { type RefObject, useEffect, useRef, useState } from 'react'

gsap.registerPlugin(useGSAP, Flip, MotionPathPlugin)
gsap.defaults({ ease: 'expo.out', duration: 0.5 })

export { Flip, gsap, useGSAP }

export const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Count a number up to its value when it first appears, and tween when it changes. */
export function useCountUp(value: number, format: (n: number) => string, duration = 0.9) {
  const ref = useRef<HTMLSpanElement>(null)
  const shown = useRef({ v: 0 })
  useGSAP(() => {
    const el = ref.current
    if (!el) return
    if (reducedMotion()) { el.textContent = format(value); shown.current.v = value; return }
    gsap.to(shown.current, { v: value, duration, onUpdate: () => { el.textContent = format(shown.current.v) } })
  }, { dependencies: [value] })
  return ref
}

/** Bars and columns: tween width or height to a percentage whenever it changes. */
export function useGrow(ref: RefObject<HTMLElement>, pct: number, axis: 'width' | 'height' = 'width') {
  useGSAP(() => {
    if (!ref.current) return
    const to = `${Math.max(0, Math.min(100, pct))}%`
    if (reducedMotion()) gsap.set(ref.current, { [axis]: to })
    else gsap.to(ref.current, { [axis]: to, duration: 0.7 })
  }, { dependencies: [pct] })
}

/** True once the element has scrolled into view. */
export function useInView<T extends HTMLElement>(margin = '-10% 0px') {
  const ref = useRef<T>(null)
  const [seen, setSeen] = useState(false)
  useEffect(() => {
    if (!ref.current || seen) return
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setSeen(true), { rootMargin: margin })
    io.observe(ref.current)
    return () => io.disconnect()
  }, [seen, margin])
  return { ref, seen }
}
