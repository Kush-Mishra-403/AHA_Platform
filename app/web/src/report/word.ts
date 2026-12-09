// The report as a Word file, from the same blocks the page shows. Figures are the page's own charts, turned into
// pictures. US Letter, one-inch margins, numbered headings, table titles above each table.
import { AlignmentType, BorderStyle, Document, Footer, HeadingLevel, ImageRun, LevelFormat, Packer, PageBreak, PageNumber, Paragraph, ShadingType,
  Table, TableCell, TableRow, TextRun, WidthType } from 'docx'
import type { Block } from './model'

const FULL = 9360                       // the text width in twentieths of a point: 8.5 inches less two one-inch margins
const ACCENT = '1F63C6', SOFT = 'EAF1FB', INK = '0F1B2D', MUTED = '5F6D86'

/** The chart drawn on the page, as a PNG at twice its size. */
async function picture(n: number): Promise<{ data: ArrayBuffer; width: number; height: number } | null> {
  const svg = document.getElementById(`report-fig-${n}`) as SVGSVGElement | null
  if (!svg) return null
  const box = svg.viewBox.baseVal
  const xml = new XMLSerializer().serializeToString(svg)
  const img = new Image()
  img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(xml)
  await img.decode()
  const canvas = document.createElement('canvas')
  canvas.width = box.width * 2; canvas.height = box.height * 2
  const g = canvas.getContext('2d')!
  g.fillStyle = '#fff'; g.fillRect(0, 0, canvas.width, canvas.height)
  g.drawImage(img, 0, 0, canvas.width, canvas.height)
  const blob: Blob = await new Promise((ok) => canvas.toBlob((b) => ok(b!), 'image/png'))
  return { data: await blob.arrayBuffer(), width: box.width, height: box.height }
}

const cell = (text: string | number, width: number, head = false, band = false) => new TableCell({
  width: { size: width, type: WidthType.DXA },
  shading: head || band ? { type: ShadingType.CLEAR, color: 'auto', fill: head ? SOFT : 'EEF2F8' } : undefined,
  margins: { top: 60, bottom: 60, left: 100, right: 100 },
  children: [new Paragraph({ children: [new TextRun({ text: String(text), bold: head || band, size: 19, color: INK })] })],
})

function table(head: string[], rows: (string | number)[][], bands: number[] = []): Table {
  const widths = head.map((_, i) => (i === 0 ? 0.34 : 0.66 / Math.max(1, head.length - 1)))
  const cols = widths.map((w) => Math.floor(FULL * w))
  cols[cols.length - 1] += FULL - cols.reduce((a, b) => a + b, 0)
  return new Table({
    width: { size: FULL, type: WidthType.DXA }, columnWidths: cols,
    rows: [new TableRow({ tableHeader: true, children: head.map((h, i) => cell(h, cols[i], true)) }), ...rows.map((r, k) => new TableRow({ children: r.map((v, i) => cell(v, cols[i], false, bands.includes(k))) }))],
  })
}

export async function downloadWord(list: Block[], filename: string): Promise<void> {
  const body: (Paragraph | Table)[] = []
  for (const b of list) {
    if (b.t === 'cover') {
      body.push(new Paragraph({ children: [new TextRun({ text: 'RESEARCH REPORT', bold: true, size: 18, color: ACCENT })] }),
        new Paragraph({ heading: HeadingLevel.TITLE, spacing: { before: 600, after: 200 }, children: [new TextRun({ text: b.title })] }),
        new Paragraph({ spacing: { after: 400 }, children: [new TextRun({ text: b.subtitle, size: 26, color: MUTED })] }),
        new Paragraph({ spacing: { after: 300 }, children: [new TextRun({ text: b.date, color: MUTED })] }))
      if (b.findings.length) {
        body.push(new Paragraph({ shading: { type: ShadingType.CLEAR, color: 'auto', fill: SOFT }, spacing: { before: 200, after: 120 },
          border: { left: { style: BorderStyle.SINGLE, size: 18, color: ACCENT, space: 8 } }, children: [new TextRun({ text: 'KEY FINDINGS', bold: true, color: ACCENT })] }))
        for (const f of b.findings) body.push(new Paragraph({ numbering: { reference: 'bullets', level: 0 }, shading: { type: ShadingType.CLEAR, color: 'auto', fill: SOFT }, children: [new TextRun({ text: f })] }))
      }
      body.push(new Paragraph({ children: [new PageBreak()] }))
    } else if (b.t === 'h1') body.push(new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text: b.text })] }))
    else if (b.t === 'h2') body.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text: b.text })] }))
    else if (b.t === 'p') body.push(new Paragraph({ spacing: { after: 160 }, children: [new TextRun({ text: b.text, italics: b.muted, bold: b.strong, color: b.muted ? MUTED : INK })] }))
    else if (b.t === 'quote') body.push(new Paragraph({ indent: { left: 540 }, spacing: { after: 60 }, children: [new TextRun({ text: `“${b.text}”`, italics: true })] }),
      new Paragraph({ indent: { left: 540 }, spacing: { after: 160 }, children: [new TextRun({ text: b.source, size: 17, color: MUTED })] }))
    else if (b.t === 'list') for (const i of b.items) body.push(new Paragraph({ numbering: { reference: 'bullets', level: 0 }, children: [new TextRun({ text: i })] }))
    else if (b.t === 'break') body.push(new Paragraph({ children: [new PageBreak()] }))
    else if (b.t === 'table') {
      body.push(new Paragraph({ keepNext: true, spacing: { before: 200, after: 80 }, children: [new TextRun({ text: `Table ${b.n}. ${b.title}`, bold: true, color: ACCENT })] }), table(b.head, b.rows, b.bands ?? []))
      if (b.note) body.push(new Paragraph({ spacing: { before: 60, after: 200 }, children: [new TextRun({ text: b.note, size: 17, color: MUTED })] }))
      else body.push(new Paragraph({ spacing: { after: 120 }, children: [] }))
    } else if (b.t === 'figure') {
      body.push(new Paragraph({ keepNext: true, spacing: { before: 200, after: 60 }, children: [new TextRun({ text: `Figure ${b.n}. ${b.title}`, bold: true, color: ACCENT })] }),
        new Paragraph({ keepNext: true, spacing: { after: 80 }, children: [new TextRun({ text: b.reading, size: 18, color: MUTED })] }))
      const png = await picture(b.n)
      if (png) {
        const w = 620, h = Math.round((png.height / png.width) * w)
        body.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 200 }, children: [new ImageRun({ type: 'png', data: png.data, transformation: { width: w, height: h } })] }))
      }
    }
  }
  const doc = new Document({
    creator: 'Common Thread', title: filename,
    styles: {
      default: { document: { run: { font: 'Arial', size: 21, color: INK } } },
      paragraphStyles: [
        { id: 'Title', name: 'Title', basedOn: 'Normal', run: { font: 'Arial', size: 52, bold: true, color: INK }, paragraph: { spacing: { before: 600, after: 200 }, keepNext: true } },
        { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: 'Arial', size: 30, bold: true, color: ACCENT }, paragraph: { spacing: { before: 360, after: 140 }, keepNext: true, outlineLevel: 0 } },
        { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: 'Arial', size: 24, bold: true, color: INK }, paragraph: { spacing: { before: 240, after: 100 }, keepNext: true, outlineLevel: 1 } },
      ],
    },
    numbering: { config: [{ reference: 'bullets', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] }] },
    sections: [{
      properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } } },
      footers: { default: new Footer({ children: [new Paragraph({ children: [new TextRun({ children: [PageNumber.CURRENT], color: ACCENT, bold: true }), new TextRun({ text: '  |  Research report', color: MUTED })] })] }) },
      children: body,
    }],
  })
  const blob = await Packer.toBlob(doc)
  const url = URL.createObjectURL(blob)
  const a = Object.assign(document.createElement('a'), { href: url, download: filename })
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}
