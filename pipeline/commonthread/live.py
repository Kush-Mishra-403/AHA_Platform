"""A live run: one hospital's real documents through the pipeline with a paid model, under a cap.

    python -m commonthread live --folder data/local/3_17 --dry          count the calls and price them; send nothing
    python -m commonthread live --folder data/local/3_17 --cap 2.50     run, stopping before the cap can be passed
    python -m commonthread live --pdf some/folder --cap 2.50           the same, starting from PDFs

The folder holds text files named like the samples (`3_17_CHNA.txt`, `3_17_IS.txt`), with
`=== PAGE n ===` markers. Everything a live run reads or writes stays under `data/local/` and
`pipeline/data/local/`, which git ignores: real hospital text never enters the repository.
The cap counts every live run made from this folder, not only the current one.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from .config import ROOT, load_all
from .cost import per_page
from .ledger import BudgetError, Gateway
from .pipeline import load_sample, run_packet
from .providers import Request
from .stages import coding

LOCAL = ROOT / "data" / "local"
PLATFORM_LOCAL = LOCAL

# Direct calls, so no batch discount is assumed. Sonnet codes and extracts; Haiku gives the second opinion.
LIVE_ROUTING = {
    "page_read":         {"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "low",    "batch": False, "max_tokens": 6000},
    "coding":            {"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium", "batch": False, "max_tokens": 8000},
    "document_facts":    {"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium", "batch": False, "max_tokens": 8000},
    "meaning_check":     {"provider": "anthropic", "model": "claude-haiku-5-5",  "effort": "medium", "batch": False, "max_tokens": 2000},
    "concept_induction": {"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium", "batch": False, "max_tokens": 16000},
    # The optional readings. The gate and the second look are small jobs for the cheapest model; the strongest model
    # reads only what is about to go to a person, or argues against a code when that setting is on.
    "page_gate":         {"provider": "anthropic", "model": "claude-haiku-5-5",  "effort": "low",    "batch": False, "max_tokens": 2000},
    "second_look":       {"provider": "anthropic", "model": "claude-haiku-5-5",  "effort": "medium", "batch": False, "max_tokens": 2000},
    "strong_look":       {"provider": "anthropic", "model": "claude-opus-5-5",   "effort": "medium", "batch": False, "max_tokens": 3000},
    "argue":             {"provider": "anthropic", "model": "claude-opus-5-5",   "effort": "medium", "batch": False, "max_tokens": 3000},
    "reconsider":        {"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium", "batch": False, "max_tokens": 3000},
    "gap_check":         {"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium", "batch": False, "max_tokens": 4000},
    "ask":               {"provider": "mock", "model": "mock-coder", "effort": "low", "batch": False},
}


def prepare(pdf_folder: Path) -> Path:
    """Turn a folder of PDFs named like `3_17_CHNA.pdf` into page-marked text under data/local/<hospital>/."""
    from .stages import intake, textlayer
    out = None
    for pdf in sorted(pdf_folder.glob("*.pdf")):
        name = intake.parse_name(pdf.name)
        if not name["hospital_id"] or name["doc_type"] not in ("CHNA", "IS"):
            continue
        out = LOCAL / name["hospital_id"]
        out.mkdir(parents=True, exist_ok=True)
        pages = textlayer.read_pages_pdf(str(pdf))
        text = "".join(f"=== PAGE {p['no']} ===\n{p['text']}\n" for p in pages)
        (out / f"{name['hospital_id']}_{name['doc_type']}.txt").write_text(text, encoding="utf-8", newline="\n")
    if out is None:
        raise SystemExit(f"No PDFs named <sample>_<hospital>_CHNA.pdf or _IS.pdf in {pdf_folder}")
    return out


def live_settings(settings: dict, cap: float) -> dict:
    s = copy.deepcopy(settings)
    s["routing"] = copy.deepcopy(LIVE_ROUTING)
    s["budget"] = {**s["budget"], "allow_paid_calls": True, "cap_usd": cap, "state_dir": str(LOCAL / "state")}
    return s


def spent() -> float:
    total = LOCAL / "state" / "spend.json"
    return json.loads(total.read_text(encoding="utf-8"))["usd"] if total.exists() else 0.0


def plan(files: list[dict], settings: dict, codebook: dict, cost_model: dict) -> dict:
    """Free: run the script stages with the mock model to learn how many pages would be sent."""
    mock = run_packet({"id": "dry", "name": "dry"}, files, settings, codebook, cost_model)
    gate = Gateway(live_settings(settings, 0), cost_model)
    system = coding.build_system(codebook, None, settings["review"]["quote_word_limit"])
    docs, worst, likely = [], 0.0, 0.0
    for d in mock["documents"]:
        if d["doc_type"] == "990":
            continue
        kept = [p for p in d["pages"] if p["decision"] == "KEEP"]
        route = LIVE_ROUTING["coding"]
        for p in kept:
            worst += gate.worst_case(Request("coding", system, p["text"], {}, model=route["model"], max_tokens=route["max_tokens"]))
        likely += len(kept) * per_page(route["model"], cost_model, batch=False)
        whole = "\n\n".join(p["text"] for p in kept)
        facts = LIVE_ROUTING["document_facts"]
        worst += gate.worst_case(Request("document_facts", coding.FACTS_SYSTEM, whole, {}, model=facts["model"], max_tokens=facts["max_tokens"]))
        likely += gate.worst_case(Request("document_facts", coding.FACTS_SYSTEM, whole, {}, model=facts["model"], max_tokens=2500))
        docs.append({"file": d["file"], "doc_type": d["doc_type"], "pages": len(d["pages"]), "kept": len(kept),
                     "appendix_from": d["anatomy"]["appendix"]["start"], "words_kept": sum(p["words"] for p in kept)})
    return {"documents": docs, "coding_calls": sum(d["kept"] for d in docs), "likely_usd": round(likely + 0.10, 2),
            "worst_case_usd": round(worst + 0.30, 2), "already_spent": gate.spent}


def publish() -> int:
    """Write every hospital run so far into one file, data/local/live_runs.json."""
    PLATFORM_LOCAL.mkdir(parents=True, exist_ok=True)
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((LOCAL / "runs").glob("*.json"))]
    (PLATFORM_LOCAL / "live_runs.json").write_text(json.dumps(runs, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(runs)


def run(folder: Path, cap: float, dry: bool = False, only: str | None = None) -> dict:
    settings, codebook, cost_model = load_all()
    files = [f for f in load_sample(folder) if not only or f"_{only}." in f["name"]]
    if not files:
        raise SystemExit(f"No .txt documents in {folder}")
    hospital_id = "_".join(files[0]["name"].split("_")[:2])
    hospital = {"id": hospital_id, "name": f"Hospital {hospital_id}", "city": "", "state": "", "stratum": "", "beds": 0, "synthetic": False}
    p = plan(files, settings, codebook, cost_model)
    if dry:
        return {"plan": p}
    before = spent()
    try:
        record = run_packet(hospital, files, live_settings(settings, cap), codebook, cost_model, decisions={})
    except BudgetError as stop:
        return {"plan": p, "stopped": str(stop), "spent_usd": spent()}
    record["manifest"]["live"] = {"cap_usd": cap, "spent_this_run": round(spent() - before, 4), "spent_usd_all_runs": round(spent(), 4)}
    (LOCAL / "runs").mkdir(parents=True, exist_ok=True)
    (LOCAL / "runs" / f"{hospital_id}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    publish()
    return {"plan": p, "record": record}
