"""Taking documents in: storing a file once, working out whose it is, and turning it into page text.

Kinds of file: PDF (text layer, tables, page pictures, image reading), Word, PowerPoint, plain text, saved web page.
"""
from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import os
import re
import socket
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import config
from commonthread.stages import intake, pagereader, textlayer

KINDS = {".pdf": "pdf", ".docx": "word", ".pptx": "powerpoint", ".txt": "text", ".htm": "web", ".html": "web"}
WORDS_PER_PAGE = 450
READER = 2      # how a file's text is made. 2: table cells are filled from the page's own words. An older file is read again on its next run
MAX_BYTES = 80 * 1024 * 1024


class Refused(ValueError):
    """A file or a link this program will not take, with a reason a person can act on."""


def kind_of(filename: str) -> str:
    kind = KINDS.get(Path(filename).suffix.lower())
    if not kind:
        raise Refused(f"{filename}: this kind of file is not read. Use PDF, Word, PowerPoint, text or a saved web page.")
    return kind


def store(db, data: bytes, filename: str, user: dict | None, source: str = "upload", url: str = "") -> dict:
    """Keep the file once. The same bytes uploaded again, under any name, are the same file."""
    if len(data) > MAX_BYTES:
        raise Refused(f"{filename}: larger than {MAX_BYTES // 1024 // 1024} MB.")
    kind = kind_of(filename)
    digest = hashlib.sha256(data).hexdigest()
    existing = db.one("SELECT * FROM files WHERE sha256 = ?", digest)
    if existing:
        return {**existing, "duplicate": True}
    config.ensure_dirs()
    (config.FILES / f"{digest}{Path(filename).suffix.lower()}").write_bytes(data)
    fid = db.run("INSERT INTO files (sha256, filename, kind, bytes, source, source_url, uploaded_by, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 digest, Path(filename).name, kind, len(data), source, url, user and user["id"], time.time())
    return {**db.one("SELECT * FROM files WHERE id = ?", fid), "duplicate": False}


def path_of(f: dict) -> Path:
    return config.FILES / f"{f['sha256']}{Path(f['filename']).suffix.lower()}"


def whose(db, filename: str, folder: str = "") -> dict:
    """Hospital and kind of document from the file name, with the folder as a hint for the sample number."""
    sample = re.search(r"sample\s*(\d+)", folder, re.I)
    parsed = intake.parse_name(Path(filename).name, sample.group(1) if sample else None)
    hospital = parsed["hospital_id"]
    if not hospital:                                # no number in the name: give it the next free one in sample 0
        stem = re.sub(r"[_\- ]*(chna|is|chip|990|implementation.*|needs.*)$", "", Path(filename).stem, flags=re.I).strip() or Path(filename).stem
        known = db.one("SELECT id FROM hospitals WHERE name = ?", stem)
        if known:
            hospital = known["id"]
        else:
            taken = [int(r["id"].split("_")[1]) for r in db.all("SELECT id FROM hospitals WHERE id LIKE '0\\_%' ESCAPE '\\'")]
            hospital = f"0_{max(taken, default=100) + 1}"
        parsed["name_hint"] = stem
    low = Path(filename).stem.lower()
    doc_type = parsed["doc_type"] or ("990" if "990" in low else "IS" if re.search(r"implementation|strategy|chip|improvement plan", low)
                                      else "CHNA" if re.search(r"chna|needs assessment", low) else None)
    return {"hospital_id": hospital, "doc_type": doc_type, "fixes": parsed["fixes"], "name_hint": parsed.get("name_hint", "")}


def link(db, hospital_id: str, f: dict, doc_type: str, name_hint: str = "") -> None:
    if not db.one("SELECT id FROM hospitals WHERE id = ?", hospital_id):
        db.run("INSERT INTO hospitals (id, name, created) VALUES (?, ?, ?)", hospital_id, name_hint or f"Hospital {hospital_id}", time.time())
    db.run("INSERT INTO documents (hospital_id, file_id, doc_type) VALUES (?, ?, ?) "
           "ON CONFLICT(hospital_id, doc_type) DO UPDATE SET file_id = excluded.file_id", hospital_id, f["id"], doc_type)


# ---------------------------------------------------------------------------------------------------
# Reading a stored file into page-marked text
# ---------------------------------------------------------------------------------------------------
def _chunks(paragraphs: list[str]) -> list[str]:
    """Files with no pages of their own are cut into pages of about the same length, at paragraph ends."""
    pages, current, count = [], [], 0
    for para in paragraphs:
        n = len(para.split())
        if current and count + n > WORDS_PER_PAGE:
            pages.append("\n".join(current))
            current, count = [], 0
        current.append(para)
        count += n
    if current:
        pages.append("\n".join(current))
    return pages or [""]


def _word(path: Path) -> list[str]:
    import docx
    document = docx.Document(str(path))
    pages, current = [], []
    for block in document.element.body.iterchildren():
        tag = block.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = "".join(t.text or "" for t in block.iter() if t.tag.endswith("}t"))
            page_break = any(e.tag.endswith("}br") and e.get(e.tag.rsplit("}", 1)[0] + "}type") == "page" for e in block.iter())
            if page_break and current:
                pages.append(current)
                current = []
            if text.strip():
                current.append(text.strip())
        elif tag == "tbl":
            rows = []
            for row in block.iter():
                if row.tag.endswith("}tr"):
                    cells = [" ".join("".join(t.text or "" for t in c.iter() if t.tag.endswith("}t")).split())
                             for c in row.iter() if c.tag.endswith("}tc")]
                    rows.append(" | ".join(cells))
            if rows:
                current.append("[Table, row by row]\n" + "\n".join(rows))
    if current:
        pages.append(current)
    if len(pages) <= 1:                              # no page breaks in the file: cut by length
        return _chunks(pages[0] if pages else [])
    return ["\n".join(p) for p in pages]


def _powerpoint(path: Path) -> list[str]:
    from pptx import Presentation
    pages = []
    for slide in Presentation(str(path)).slides:
        lines = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                lines += [p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip()]
            if getattr(shape, "has_table", False) and shape.has_table:
                lines.append("[Table, row by row]\n" + "\n".join(" | ".join(c.text.strip() for c in r.cells) for r in shape.table.rows))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            lines.append("[Speaker notes] " + slide.notes_slide.notes_text_frame.text.strip())
        pages.append("\n".join(lines))
    return pages or [""]


def _web(raw: str) -> list[str]:
    raw = re.sub(r"(?is)<(script|style|nav|footer|header)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<(br|/p|/div|/li|/h[1-6]|/tr)\s*/?>", "\n", raw)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return _chunks([" ".join(l.split()) for l in text.splitlines() if l.strip()])


def read(db, f: dict, doc_type: str, gateway, vision_mode: str, limit: int, progress=None) -> str:
    """Page-marked text of a stored file, made once and kept. Page pictures are saved for PDFs."""
    text_path = config.TEXT / f"{f['id']}.txt"
    info = json.loads(f.get("info") or "{}")
    if text_path.exists() and info.get("read_as") == ("990" if doc_type == "990" else "report") and info.get("reader", 1) >= READER:
        return text_path.read_text(encoding="utf-8")
    path = path_of(f)
    if f["kind"] == "pdf":
        form = doc_type == "990"
        pages = pagereader.inspect_pdf(path, image_dir=config.PAGES / str(f["id"]), mode="off" if form else vision_mode, tables=not form)
        if not form:
            pagereader.read_images(path, pages, gateway, limit=limit, progress=progress)
        text = pagereader.as_text(pages)
        meta = [{"no": p["no"], "words": p["words"], "needs": p["needs"], "ocr": p["ocr"], "tables": len(p["tables"]),
                 "picture": p["picture"], "read": p.get("read")} for p in pages]
        count, images = len(pages), True
    else:
        raw_pages = (_word(path) if f["kind"] == "word" else _powerpoint(path) if f["kind"] == "powerpoint"
                     else _web(path.read_text(encoding="utf-8", errors="replace")) if f["kind"] == "web" else None)
        if raw_pages is None:                         # plain text: keep its own page markers if it has them
            raw = path.read_text(encoding="utf-8", errors="replace")
            raw_pages = [p["text"] for p in textlayer.read_pages_txt(raw)] if textlayer.PAGE_MARK.search(raw) else _chunks(raw.splitlines())
        text = "".join(f"=== PAGE {n} ===\n{textlayer.normalise(t)}\n" for n, t in enumerate(raw_pages, start=1))
        meta = [{"no": n, "words": len(t.split()), "needs": None, "ocr": False, "tables": t.count("[Table, row by row]")} for n, t in enumerate(raw_pages, start=1)]
        count, images = len(raw_pages), False
    config.TEXT.mkdir(parents=True, exist_ok=True)
    text_path.write_text(text, encoding="utf-8", newline="\n")
    db.run("UPDATE files SET pages = ?, status = 'read', info = ? WHERE id = ?", count,
           json.dumps({"read_as": "990" if doc_type == "990" else "report", "pages": meta, "images": images, "reader": READER}), f["id"])
    if f["kind"] == "pdf" and doc_type != "990":      # where each word sits, for marking quotes on the page picture later
        positions(db.one("SELECT * FROM files WHERE id = ?", f["id"]))
    return text


# ---------------------------------------------------------------------------------------------------
# Where the words are on each page
# ---------------------------------------------------------------------------------------------------
TESSDATA_URL = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/eng.traineddata"
_no_tessdata = False


def tessdata() -> Path | None:
    """The folder with the language file the local reader needs to locate words on a page picture.
    It is a public 4 MB file, fetched once. Without it, quotes on scanned pages are shown without marks."""
    global _no_tessdata
    folder = Path(os.environ.get("CT_TESSDATA") or config.DATA / "tessdata")
    target = folder / "eng.traineddata"
    if target.exists() and target.stat().st_size > 1_000_000:
        return folder
    if _no_tessdata or config.STANDALONE:
        return None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(TESSDATA_URL, headers={"User-Agent": "community-benefit-research-tool"}), timeout=60) as response:
            data = response.read()
        if len(data) < 1_000_000:
            raise ValueError("incomplete download")
        target.write_bytes(data)
        return folder
    except Exception:
        _no_tessdata = True                           # do not try again until the server restarts
        return None


def positions(f: dict) -> list | None:
    """Word positions for every page of a stored PDF, made once and kept beside its page pictures.
    Pages that were read from their picture also get the positions of the words on the picture."""
    path = config.PAGES / str(f["id"]) / "words.json"
    info = json.loads(f.get("info") or "{}")
    from_picture = [p["no"] for p in info.get("pages", []) if p.get("needs") or p.get("ocr")]
    pages = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if pages is not None and (not from_picture or any("ocr_words" in pages[n - 1] for n in from_picture if n <= len(pages))):
        return pages
    folder = tessdata() if from_picture else None
    if pages is not None and not folder:
        return pages                                  # nothing can be added
    try:
        pages = pagereader.page_words(path_of(f), from_picture, folder)
    except Exception:                                 # no PDF reader here (the in-page mock), or the file is gone
        return pages
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pages), encoding="utf-8")
    return pages


def guess_type(text: str) -> str | None:
    return intake.infer_type(text[:6000])


# ---------------------------------------------------------------------------------------------------
# Fetching a document from a web address
# ---------------------------------------------------------------------------------------------------
def _public(url: str) -> urllib.parse.ParseResult:
    parts = urllib.parse.urlparse(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Refused("The address must start with http:// or https://")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, None)}
    except socket.gaierror as exc:
        raise Refused(f"{parts.hostname} could not be found.") from exc
    for a in addresses:                               # never fetch from this machine or a private network
        ip = ipaddress.ip_address(a)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise Refused("That address is on a private network and will not be fetched.")
    return parts


def fetch(url: str) -> dict:
    """A PDF at the address, or the PDF links found on the page there for a person to pick from."""
    _public(url)
    request = urllib.request.Request(url, headers={"User-Agent": "community-benefit-research-tool"})
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            kind = response.headers.get_content_type()
            data = response.read(MAX_BYTES + 1)
            final = response.geturl()
    except Exception as exc:
        raise Refused(f"The address could not be read: {exc}") from exc
    if len(data) > MAX_BYTES:
        raise Refused("The file at that address is too large.")
    name = Path(urllib.parse.unquote(urllib.parse.urlparse(final).path)).name or "document"
    if kind == "application/pdf" or data[:5] == b"%PDF-":
        return {"file": data, "filename": name if name.lower().endswith(".pdf") else name + ".pdf", "url": final}
    page = data.decode("utf-8", errors="replace")
    links = []
    for href, label in re.findall(r'(?is)<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', page):
        full = urllib.parse.urljoin(final, html.unescape(href))
        if ".pdf" in full.lower() and full not in [l["url"] for l in links]:
            links.append({"url": full, "label": " ".join(re.sub(r"<[^>]+>", " ", label).split())[:120] or Path(full).name})
    if links:
        return {"links": links[:40], "url": final}
    return {"file": data, "filename": (name if name.lower().endswith((".htm", ".html")) else name + ".html"), "url": final}
