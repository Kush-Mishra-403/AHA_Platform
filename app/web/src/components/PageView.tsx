import { FileText, Image as ImageIcon } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { Doc } from '../api/types'
import { Seg } from './ui'

const letters = (s: string) => s.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]/g, '')

/**
 * Where the quote sits in the text, matched on letters and digits alone. That is how the tool itself checks a
 * quote, so a quote that crosses a line break, a hyphen or a table cell is found here too.
 */
function find(text: string, quote: string): [number, number] | null {
  const target = letters(quote)
  if (!target) return null
  let bare = ''
  const at: number[] = []                      // for each kept letter, its place in the text
  for (let i = 0; i < text.length; i++) {
    const kept = letters(text[i])
    bare += kept
    for (let k = 0; k < kept.length; k++) at.push(i)
  }
  const start = bare.indexOf(target)
  return start < 0 ? null : [at[start], at[start + target.length - 1] + 1]
}

/** The page text with the quote highlighted, if the quote is really there. */
export function PageText({ text, quote }: { text: string; quote: string }) {
  const m = find(text, quote)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const mark = ref.current?.querySelector('mark')
    if (mark && ref.current) ref.current.scrollTop = Math.max(0, (mark as HTMLElement).offsetTop - ref.current.offsetTop - ref.current.clientHeight / 3)
  }, [text, quote])
  return (
    <div className="paper" ref={ref}>
      {m ? <>{text.slice(0, m[0])}<mark>{text.slice(m[0], m[1])}</mark>{text.slice(m[1])}</> : text}
    </div>
  )
}

/**
 * One page of a document, the way the hospital published it: the page picture with the quoted lines
 * marked on it. "Text" shows the words the tool read from the page instead.
 */
export default function PageView({ doc, page, text, quote, boxes, part }: { doc?: Pick<Doc, 'file_id' | 'has_images' | 'kind'> & Partial<Doc>; page: number | null; text: string; quote: string; boxes?: number[][]; part?: string }) {
  const picture = !!doc?.has_images && !!page
  const [view, setView] = useState<'page' | 'text'>(picture ? 'page' : 'text')
  const frame = useRef<HTMLDivElement>(null)
  const [loaded, setLoaded] = useState(false)
  useEffect(() => { setView(picture ? 'page' : 'text'); setLoaded(false) }, [picture, doc?.file_id, page])

  // Bring the first marked line into view once the picture has its size.
  useEffect(() => {
    if (view !== 'page' || !loaded || !boxes?.length || !frame.current) return
    const top = Math.min(...boxes.map((b) => b[1])) * frame.current.scrollHeight
    frame.current.scrollTo({ top: Math.max(0, top - frame.current.clientHeight / 3), behavior: 'smooth' })
  }, [view, loaded, boxes, page])

  const info = doc?.page_info?.[String(page)]
  return (
    <div className="pageview">
      <div className="row between" style={{ marginBottom: 8 }}>
        <span className="small muted">
          {info?.ocr ? 'Words on this page were read from its picture, so the marks may be a little off. ' : ''}
          {view === 'page' && picture && quote && !boxes?.length ? 'The quote could not be placed on the picture; see Text as read.' : ''}
        </span>
        {picture && <Seg value={view} onChange={setView} options={[{ value: 'page', label: 'Original page' }, { value: 'text', label: 'Text as read' }]} />}
      </div>
      {view === 'page' && picture ? (
        <div className="page-frame" ref={frame}>
          <div className="page-sheet">
            <img src={api.pageUrl(doc!.file_id, page!)} alt={`Page ${page} of the original document`} onLoad={() => setLoaded(true)} />
            {loaded && boxes?.map((b, i) => (
              <i key={i} className="hl" style={{ left: `${b[0] * 100}%`, top: `${b[1] * 100}%`, width: `${(b[2] - b[0]) * 100}%`, height: `${(b[3] - b[1]) * 100}%` }} />
            ))}
          </div>
        </div>
      ) : text ? <PageText text={text} quote={quote} /> : <div className="empty">No page was given.</div>}
      {!picture && doc && <p className="sub"><FileText size={13} /> This document has no page pictures ({doc.kind} file), so its text is shown.</p>}
      {picture && view === 'text' && <p className="sub"><ImageIcon size={13} /> This is what the tool read. Switch to Original page to see it as published.</p>}
      {part && <p className="sub">The strategy begins part-way down this page. For this document the tool read {part}.</p>}
    </div>
  )
}
