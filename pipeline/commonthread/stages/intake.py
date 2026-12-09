"""Stage 1. Intake and registry: one identity per file, many-to-many links to hospitals."""
from __future__ import annotations

import hashlib
import re

DOC_TYPES = ("CHNA", "IS", "990")
NAME = re.compile(r"^\s*(?:(\d+)[_-])?(\d+)[_-]\s*([A-Za-z0-9]+?)_?\s*$")


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_name(filename: str, folder_sample: str | None = None) -> dict:
    """Read hospital and type from `Sample_Hospital_TYPE.ext`, repairing the naming slips seen
    in the corpus. Returns hospital_id, doc_type (None when the name does not say) and fixes."""
    fixes: list[str] = []
    stem, _, ext = filename.strip().rpartition(".")
    if filename != filename.strip():
        fixes.append("leading or trailing space removed")
    if ext != ext.lower():
        fixes.append("upper-case extension")
    m = NAME.match(stem)
    if not m:
        return {"hospital_id": None, "doc_type": None, "fixes": fixes + ["name not understood"]}
    sample, number, kind = m.groups()
    if "-" in stem:
        fixes.append("hyphen used as separator")
    if stem.endswith("_"):
        fixes.append("trailing underscore")
    if sample is None:
        sample, _ = folder_sample, fixes.append("sample prefix missing; taken from the folder")
    elif folder_sample and sample != folder_sample:
        fixes.append(f"prefix {sample}_ disagrees with folder Sample {folder_sample}; folder trusted")
        sample = folder_sample
    kind_up = kind.upper()
    if kind_up.startswith("IS") and kind_up != "IS":
        kind_up, _ = "IS", fixes.append(f"type written as {kind!r}")
    doc_type = kind_up if kind_up in DOC_TYPES else None
    if doc_type is None:
        fixes.append(f"{kind!r} is not a document type; type will be read from the text")
    return {"hospital_id": f"{sample}_{number}" if sample else None, "doc_type": doc_type, "fixes": fixes}


def infer_type(first_pages_text: str) -> str | None:
    """Decide the document type from its opening text when the file name does not give it."""
    low = first_pages_text.lower()
    if "return of organization exempt from income tax" in low or re.search(r"\bform\s+990\b", low):
        return "990"
    if re.search(r"implementation (?:strategy|plan)|improvement plan", low) and "needs assessment" not in low[:400]:
        return "IS"
    if "needs assessment" in low:
        return "CHNA"
    return None


def build_registry(files: list[dict]) -> dict:
    """files: [{name, folder_sample, data: bytes, first_text}] -> documents, links, duplicates, issues.

    A document is a unique file content. A link says which hospital holds it and as which type,
    so a system-wide CHNA saved under three hospitals is one document with three links.
    """
    documents: dict[str, dict] = {}
    links: list[dict] = []
    issues: list[dict] = []
    for f in files:
        digest = file_hash(f["data"])
        parsed = parse_name(f["name"], f.get("folder_sample"))
        doc_type = parsed["doc_type"] or infer_type(f.get("first_text", ""))
        if parsed["fixes"]:
            issues.append({"file": f["name"], "fixes": parsed["fixes"]})
        doc = documents.setdefault(digest, {"doc_id": digest[:12], "files": [], "types": set()})
        doc["files"].append(f["name"])
        if doc_type:
            doc["types"].add(doc_type)
        links.append({"hospital_id": parsed["hospital_id"], "doc_id": digest[:12], "as_type": doc_type, "file": f["name"]})
    duplicates = [d for d in documents.values() if len(d["files"]) > 1]
    for d in documents.values():
        d["types"] = sorted(d["types"])
        d["combined_chna_is"] = {"CHNA", "IS"} <= set(d["types"])
    return {"documents": list(documents.values()), "links": links, "duplicates": duplicates, "issues": issues}
