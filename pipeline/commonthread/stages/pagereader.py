"""Stage 2 for real PDFs: what is on each page, whatever the page is made of.

For every page this reads four things with PyMuPDF, all free:
  the text layer            exact words, when the PDF has them
  tables                    found by their ruling and alignment, written out row by row
  how visual the page is    the share of the page covered by pictures, and the number of drawn shapes
  a picture of the page     a PNG, for the reviewer and for the reading model

Then it decides whether the text layer is enough. It is not enough when
  the page is a scan         almost no text, mostly picture      -> the page image is read (OCR)
  the page is an infographic little text beside charts or art    -> the page image is read as well

"Reading the page image" is one call to a vision model through the gateway, so the spending cap,
saved answers and provider switch apply to it like any other call. Text that came from an image
is marked, because it is a transcription, not the PDF's own words: its quotes are matched with
tolerance, get a second reading, and score lower.
"""
from __future__ import annotations

from pathlib import Path

from .textlayer import normalise

READ_SYSTEM = """You are reading one page image from a U.S. nonprofit hospital's public report
(a community health needs assessment, an implementation strategy, or a tax form).
Transcribe everything a reader could read on the page, in reading order. Return JSON only.

Rules
1. Copy the words exactly as printed. Do not summarise, correct spelling, translate or add anything.
2. Tables: one line per row, cells separated by " | ". Keep the header row.
3. Charts, maps and diagrams: write "[Figure: " and its title and "]", then every label and value
   that is printed on it, one per line as "label: value". Never estimate a value that is not printed.
4. A photo or decoration with no words: write "[Photo]" and nothing else for it.
5. If part of the page cannot be read, write "[illegible]" in its place.
6. If the page has nothing to read, return an empty text."""

READ_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["text", "has_table", "has_figure", "legible"],
    "properties": {"text": {"type": "string"}, "has_table": {"type": "boolean"},
                   "has_figure": {"type": "boolean"}, "legible": {"type": "boolean"}},
}

FEW_WORDS, SOME_WORDS = 8, 60          # under FEW_WORDS a page has no usable text layer
PICTURE, SHAPES = 0.25, 40             # share of the page that is picture; drawn shapes that suggest a chart


def _tables(page) -> list[list[list[str]]]:
    """Tables as rows of cells. A table needs at least two rows and two columns to count."""
    out = []
    try:
        found = page.find_tables()
    except Exception:                    # older PyMuPDF, or a page it cannot analyse
        return out
    words = page.get_text("words")
    for t in found.tables:
        # Each cell is filled from the page's own words that sit inside it. The table finder's own text can lose
        # the spaces between words in small print, and the quote check needs the words as they are on the page.
        rows = []
        for row in t.rows:
            cells = []
            for box in row.cells:
                inside = [] if box is None else [w for w in words if box[0] <= (w[0] + w[2]) / 2 <= box[2] and box[1] <= (w[1] + w[3]) / 2 <= box[3]]
                cells.append(normalise(" ".join(w[4] for w in sorted(inside, key=lambda w: (w[5], w[6], w[7])))))
            rows.append(cells)
        rows = [r for r in rows if any(r)]
        if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
            out.append(rows)
    return out


def _picture_share(page) -> float:
    area = abs(page.rect) or 1.0
    covered = 0.0
    for info in page.get_image_info():
        x0, y0, x1, y1 = info["bbox"]
        covered += max(0.0, min(x1, page.rect.x1) - max(x0, page.rect.x0)) * max(0.0, min(y1, page.rect.y1) - max(y0, page.rect.y0))
    return min(1.0, covered / area)


def what_is_needed(words: int, picture: float, shapes: int, mode: str = "needed") -> str | None:
    """None: the text layer is enough. "ocr": read the image instead. "visual": read the image as well."""
    if mode == "off":
        return None
    if words < FEW_WORDS:
        return "ocr" if picture >= PICTURE or shapes >= SHAPES else None      # otherwise it is a blank page
    if mode == "all" and (picture >= PICTURE or shapes >= SHAPES):
        return "visual"
    if words < SOME_WORDS and (picture >= PICTURE or shapes >= SHAPES):
        return "visual"
    return None


def inspect_pdf(path: str | Path, image_dir: str | Path | None = None, dpi: int = 110, mode: str = "needed",
                tables: bool = True, seconds_for_tables: float = 45.0) -> list[dict]:
    """Everything that can be learned about each page without a model. Saves p<n>.png when image_dir is given.
    tables=False skips table finding (a tax form is all ruled boxes, and none of them is a table we use).
    Table finding also stops once it has used its time allowance, so one heavy file cannot hold up a run."""
    import time

    import pymupdf

    pages, clock = [], 0.0
    with pymupdf.open(str(path)) as doc:
        if doc.needs_pass:
            raise ValueError("The PDF is password-protected.")
        for i, page in enumerate(doc, start=1):
            text = normalise(page.get_text("text")).strip("\n")
            words = len(text.split())
            picture, shapes = _picture_share(page), len(page.get_cdrawings())
            found = []
            if tables and shapes >= 4 and words >= 20 and clock < seconds_for_tables:
                started = time.perf_counter()
                found = _tables(page)
                clock += time.perf_counter() - started
            entry = {"no": i, "text": text, "words": words, "tables": found, "picture": round(picture, 3),
                     "shapes": shapes, "needs": what_is_needed(words, picture, shapes, mode), "ocr": False,
                     "width": round(page.rect.width, 1), "height": round(page.rect.height, 1)}
            if image_dir is not None:
                Path(image_dir).mkdir(parents=True, exist_ok=True)
                page.get_pixmap(dpi=dpi).save(str(Path(image_dir) / f"p{i}.png"))
            pages.append(entry)
    return pages


def page_image(path: str | Path, page_no: int, dpi: int = 130) -> bytes:
    """One page as PNG bytes, at the size the reading model gets."""
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        return doc[page_no - 1].get_pixmap(dpi=dpi).tobytes("png")


def read_images(path: str | Path, pages: list[dict], gateway, limit: int = 60, progress=None) -> list[dict]:
    """Read the page image for the pages that need it. Returns the pages, changed in place."""
    todo = [p for p in pages if p["needs"]][:limit]
    for n, p in enumerate(todo, start=1):
        if progress:
            progress("Reading page images", n - 1, len(todo))
        answer = gateway.call("page_read", READ_SYSTEM, f"Page {p['no']}. Transcribe it.", READ_SCHEMA,
                              meta={"page": p["no"], "text_layer": p["text"]}, images=[page_image(path, p["no"])])
        seen = normalise(answer.data.get("text", "")).strip()
        p["read"] = {"by": answer.model, "legible": answer.data.get("legible", True),
                     "has_table": answer.data.get("has_table", False), "has_figure": answer.data.get("has_figure", False)}
        if not seen:
            continue
        p["ocr"] = True
        p["text"] = seen if p["needs"] == "ocr" else f"{p['text']}\n\n[Read from the page image]\n{seen}"
    if progress and todo:
        progress("Reading page images", len(todo), len(todo))
    return pages


def as_text(pages: list[dict]) -> str:
    """The page-marked text the rest of the pipeline reads. Tables follow the page's own text, row by row,
    so a model sees which cell belongs to which row even when the text layer runs down the columns."""
    out = []
    for p in pages:
        body = p["text"]
        for table in p.get("tables", []):
            if p["ocr"] and p["needs"] == "ocr":
                break                                   # the image reading already wrote the tables out
            body += "\n\n[Table, row by row]\n" + "\n".join(" | ".join(row) for row in table)
        out.append(f"=== PAGE {p['no']} ==={' ocr' if p['ocr'] else ''}\n{body}\n")
    return "".join(out)


def page_words(path: str | Path, picture_pages=(), tessdata: str | Path | None = None) -> list[dict]:
    """Every page's words with their positions: {"w", "h", "words": [[x0, y0, x1, y1, text, block, line], ...]}.
    Saved when a file is first read, so a quote can be placed on its page later without opening the PDF.

    For the pages in `picture_pages` (scans, and pages read from their picture) the words are also located on the
    picture by a local reader, as "ocr_words". That needs `tessdata`, a folder holding eng.traineddata."""
    import pymupdf
    shape = lambda found: [[round(x[0], 1), round(x[1], 1), round(x[2], 1), round(x[3], 1), x[4], x[5], x[6]] for x in found]
    out = []
    with pymupdf.open(str(path)) as doc:
        for number, page in enumerate(doc, start=1):
            entry = {"w": round(page.rect.width or 1.0, 2), "h": round(page.rect.height or 1.0, 2), "words": shape(page.get_text("words"))}
            if tessdata and number in picture_pages:
                try:
                    read = page.get_textpage_ocr(flags=0, language="eng", dpi=200, full=True, tessdata=str(tessdata))
                    entry["ocr_words"] = shape(page.get_text("words", textpage=read))
                except Exception:                    # the reader could not run: the page is simply shown without marks
                    pass
            out.append(entry)
    return out


def _span(joined: str, target: str) -> tuple[int, int] | None:
    """Where `target` sits in `joined` when the two were read from the same picture by different readers, so a
    few letters may differ. The longest shared runs of letters that line up with each other give the place."""
    from difflib import SequenceMatcher
    if len(target) < 12:
        return None
    blocks = [b for b in SequenceMatcher(None, joined, target, autojunk=False).get_matching_blocks() if b.size >= 4]
    if not blocks:
        return None
    slack = len(target) * 0.15 + 6
    best = max(blocks, key=lambda b: b.size)
    lined_up = [b for b in blocks if abs((b.a - b.b) - (best.a - best.b)) <= slack]
    if sum(b.size for b in lined_up) < 0.7 * len(target):
        return None
    first, last = min(lined_up, key=lambda b: b.a), max(lined_up, key=lambda b: b.a + b.size)
    return max(0, first.a - first.b), min(len(joined), last.a + last.size + (len(target) - last.b - last.size))


def locate_in(page: dict, quote: str) -> list[list[float]]:
    """Where the quote sits on the page, as one box per line of text, in fractions of the page
    (x0, y0, x1, y1). The quote is matched to the page's own words on letters and digits alone, so it is
    found across line breaks, table cells and hyphenated words. On a page read from its picture, the words
    located on the picture are tried next, allowing small reading differences. Empty if the page does not hold it."""
    import re
    bare = lambda t: re.sub(r"[^a-z0-9]+", "", normalise(t).lower())
    target = bare(quote)
    if not target or not page:
        return []
    w, h = page["w"] or 1.0, page["h"] or 1.0
    for source, loose in (("words", False), ("ocr_words", True)):
        words = [(bare(x[4]), x) for x in page.get(source) or []]
        words = [(b, x) for b, x in words if b]
        joined = "".join(b for b, _ in words)
        at = joined.find(target)
        span = (at, at + len(target)) if at >= 0 else _span(joined, target) if loose else None
        if not span:
            continue
        lines, pos = {}, 0
        for b, x in words:
            first, pos = pos, pos + len(b)
            if pos > span[0] and first < span[1]:                   # this word holds part of the quote
                key = (x[5], x[6])                                  # block and line
                box = lines.get(key)
                lines[key] = [x[0], x[1], x[2], x[3]] if box is None else [min(box[0], x[0]), min(box[1], x[1]), max(box[2], x[2]), max(box[3], x[3])]
        return [[round(b[0] / w, 4), round(b[1] / h, 4), round(b[2] / w, 4), round(b[3] / h, 4)] for b in lines.values()]
    return []


def locate(path: str | Path, page_no: int, quote: str) -> list[list[float]]:
    """`locate_in`, reading the words from the PDF itself."""
    pages = page_words(path)
    return locate_in(pages[page_no - 1], quote) if 1 <= page_no <= len(pages) else []
