import type { Chart, Stack } from './model'

/** A colour written as var(--name) is resolved now, so the picture keeps it when exported to Word. */
const paint = (c: string) => {
  const m = /^var\((--[a-z0-9-]+)\)$/i.exec(c)
  return m ? getComputedStyle(document.documentElement).getPropertyValue(m[1]).trim() || '#5f6d86' : c
}
const INK = '#0f1b2d', MUTED = '#5f6d86', LINE = '#dfe5ee'

/** Horizontal bars, one row per label, one bar per series; thin marks, the value at the end of each bar. */
function Bars({ id, c }: { id: string; c: Chart }) {
  const label = 230, width = 720, gap = 4, bar = 12
  const rowH = c.series.length * (bar + gap) + 14
  const height = c.rows.length * rowH + 34
  const scale = (v: number) => (c.max ? (v / c.max) * (width - label - 60) : 0)
  return (
    <svg id={id} viewBox={`0 0 ${width} ${height}`} width="100%" role="img" aria-label={c.rows.map((r) => `${r.label}: ${r.values.join(', ')}`).join('; ')} style={{ maxWidth: width }}>
      <rect width={width} height={height} fill="#ffffff" />
      {c.series.length > 1 && c.series.map((s, i) => (
        <g key={s.name} transform={`translate(${label + i * 170}, 6)`}><rect width="12" height="12" rx="3" fill={paint(s.color)} /><text x="18" y="11" fontSize="12" fill={MUTED}>{s.name}</text></g>
      ))}
      {c.rows.map((r, i) => {
        const y = 30 + i * rowH
        return (
          <g key={r.label}>
            <text x={label - 10} y={y + rowH / 2} fontSize="12.5" fill={INK} textAnchor="end" dominantBaseline="middle">{r.label.length > 34 ? r.label.slice(0, 33) + '…' : r.label}</text>
            {r.values.map((v, j) => (
              <g key={j}>
                <rect x={label} y={y + j * (bar + gap)} width={Math.max(2, scale(v))} height={bar} rx="3" fill={paint(c.series[j].color)} />
                <text x={label + Math.max(2, scale(v)) + 6} y={y + j * (bar + gap) + bar / 2} fontSize="11.5" fill={MUTED} dominantBaseline="middle">{v}</text>
              </g>
            ))}
            <line x1={label} x2={width - 20} y1={y + rowH - 4} y2={y + rowH - 4} stroke={LINE} />
          </g>
        )
      })}
    </svg>
  )
}

/** One bar split into parts, with a legend that names each part and its count. */
function Stacked({ id, c }: { id: string; c: Stack }) {
  const width = 720, total = c.parts.reduce((a, p) => a + p.value, 0) || 1
  const legendRows = Math.ceil(c.parts.length / 2)
  const height = 70 + legendRows * 22
  let x = 0
  return (
    <svg id={id} viewBox={`0 0 ${width} ${height}`} width="100%" role="img" aria-label={c.parts.map((p) => `${p.label}: ${p.value}`).join('; ')} style={{ maxWidth: width }}>
      <rect width={width} height={height} fill="#ffffff" />
      {c.parts.map((p) => {
        const w = (p.value / total) * (width - 40)
        const at = 20 + x
        x += w
        return <rect key={p.label} x={at} y={14} width={Math.max(0, w - 2)} height={28} rx="4" fill={paint(p.color)} />
      })}
      {c.parts.map((p, i) => (
        <g key={p.label} transform={`translate(${20 + (i % 2) * 350}, ${62 + Math.floor(i / 2) * 22})`}>
          <rect width="12" height="12" rx="3" fill={paint(p.color)} /><text x="18" y="10.5" fontSize="12.5" fill={INK}>{p.label}: {p.value} ({Math.round((p.value / total) * 100)}%)</text>
        </g>
      ))}
    </svg>
  )
}

export default function ChartView({ n, chart }: { n: number; chart: Chart | Stack }) {
  return chart.kind === 'bars' ? <Bars id={`report-fig-${n}`} c={chart} /> : <Stacked id={`report-fig-${n}`} c={chart} />
}
