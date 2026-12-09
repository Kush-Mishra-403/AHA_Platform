"""Command line.

    python -m commonthread demo       run the pipeline on the synthetic sample hospital (offline, free)
    python -m commonthread estimate   print the cost estimate
    python -m commonthread spec       print the stages in order
    python -m commonthread export     write the data files the team reference reads
    python -m commonthread live       run real documents with a paid model, under a cap (see live.py)
"""
from __future__ import annotations

import argparse
import json
import sys

from . import spec
from .config import ROOT, SAMPLES_DIR, load_all
from .cost import per_hospital, per_page, project_plan, report
from .pipeline import RIVERBEND, load_sample, run_packet

# The team reference keeps a copy of the exported data. The tool itself (live and mock) asks its server instead.
REFERENCE_DATA = ROOT.parent / "reference" / "src" / "data" / "generated"
DATA_DIRS = [d for d in (REFERENCE_DATA,) if d.parent.parent.exists()]      # only where the team reference is present


def demo_run(mode: str | None = None, features: dict | None = None) -> dict:
    """The invented hospital through the whole pipeline. `features` switches the optional parts of a run."""
    settings, codebook, cost_model = load_all()
    if mode:
        settings["mode"] = mode
    if features:
        settings["features"] = {**settings.get("features", {}), **features}
    return run_packet(RIVERBEND, load_sample(SAMPLES_DIR / "riverbend"), settings, codebook, cost_model)


def cost_export(cost_model: dict) -> dict:
    """Derived cost figures, so the platform and the docs quote the same numbers."""
    models = list(cost_model["models"])
    return {
        "per_page": {m: {"standard": round(per_page(m, cost_model, False), 5), "batch": round(per_page(m, cost_model, True), 5),
                         "batch_no_cache": round(per_page(m, cost_model, True, caching=False), 5)} for m in models},
        "per_hospital": {m: {stat: {"page": per_hospital(m, cost_model, True, "page", stat),
                                    "document": per_hospital(m, cost_model, True, "document", stat)}
                             for stat in ("p10", "median", "p90")} for m in models},
        "plan": project_plan(cost_model),
    }


def export() -> list[str]:
    settings, codebook, cost_model = load_all()
    files = {
        "pipeline_spec.json": spec.export(),
        "codebook.json": codebook,
        "settings.json": settings,
        "cost_model.json": cost_model,
        "cost_derived.json": cost_export(cost_model),
        "demo_run.json": demo_run(),
    }
    for folder in DATA_DIRS:
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (folder / name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return sorted(files)


def main(argv: list[str] | None = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="commonthread", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["demo", "estimate", "spec", "export", "live"])
    parser.add_argument("--folder", help="live only: folder with the hospital's text documents")
    parser.add_argument("--pdf", help="live only: folder with the hospital's PDFs; their text is extracted first")
    parser.add_argument("--cap", type=float, default=2.50, help="live only: hard cap in dollars, across runs")
    parser.add_argument("--dry", action="store_true", help="live only: count and price the calls; send nothing")
    parser.add_argument("--only", choices=["CHNA", "IS"], help="live only: run one document")
    parser.add_argument("--mode", choices=["page", "document"], help="demo only: override settings.mode")
    args = parser.parse_args(argv)

    if args.command == "live":
        from pathlib import Path
        from . import live
        folder = live.prepare(Path(args.pdf)) if args.pdf else Path(args.folder)
        out = live.run(folder, args.cap, args.dry, args.only)
        plan = out["plan"]
        for d in plan["documents"]:
            print(f"{d['file']:<16} {d['pages']:>3} pages, {d['kept']:>3} sent to the model, appendix from page {d['appendix_from']}")
        print(f"Coding calls: {plan['coding_calls']}   likely ${plan['likely_usd']:.2f}   worst case ${plan['worst_case_usd']:.2f}   "
              f"spent so far ${plan['already_spent']:.4f}   cap ${args.cap:.2f}")
        if "stopped" in out:
            print("STOPPED:", out["stopped"], f"   spent ${out['spent_usd']:.4f}")
        elif "record" in out:
            r = out["record"]
            for row in r["ledger"]:
                print(f"  {row['task']:<18} {row['model']:<20} calls {row['calls']:>3}  saved {row['saved_hits']:>3}  "
                      f"in {row['input_tokens']:>7}  cached {row['cached_tokens']:>7}  out {row['output_tokens']:>7}  ${row['usd']:.4f}")
            f = r["findings"]
            print(f"Findings {len(f)}: accepted automatically {sum(x['route'] == 'accept' for x in f)}, "
                  f"to a person {sum(x['route'] == 'review' for x in f)}, quote not found {sum(x['check'] == 'not_found' for x in f)}")
            print(f"Spent across all live runs: ${r['manifest']['live']['spent_usd_all_runs']:.4f} of ${args.cap:.2f}")
    elif args.command == "estimate":
        print(report())
    elif args.command == "spec":
        for s in spec.STAGES:
            print(f"{s['n']:>2}. {s['name']:<38} {s['kind']:<7} {s['status']:<8} {s['module']}")
    elif args.command == "export":
        print("Wrote to", " and ".join(str(d) for d in DATA_DIRS))
        for name in export():
            print("  ", name)
    else:
        r = demo_run(args.mode)
        f = r["findings"]
        print(f"Hospital: {r['hospital']['name']} (synthetic)   mode: {r['manifest']['mode']}")
        for d in r["documents"]:
            kept = sum(p["decision"] == "KEEP" for p in d["pages"])
            a = d["anatomy"]["appendix"]
            print(f"  {d['doc_type']:<5} {len(d['pages']):>2} pages, {kept:>2} kept; appendix starts: {a['start'] or '-'} ({a['method']})")
        print(f"Findings: {len(f)}  accepted without review: {sum(x['route'] == 'accept' for x in f)}  sent to review: {sum(x['route'] == 'review' for x in f)}")
        print(f"  quotes not found in the document: {sum(x['check'] == 'not_found' for x in f)} (all sent to review)")
        print("Threads:")
        for t in r["threads"]:
            print(f"  {t['rank']}. {t['label']:<34} {t['status']}")
        h = r["schedule_h"]
        print(f"Schedule H line 7: {len(h['rows'])} rows, reconciles: {h['reconciles']}")
        print("CHNA content items found:", sum(c["found"] for c in r["checklist"]["chna"]), "of 6")
        print("Suggested domains:", ", ".join(c["name"] for c in r["codebook"]["candidates"]) or "none")
        print("Model calls:", sum(x["calls"] for x in r["ledger"]), " cost: $%.2f (mock provider)" % sum(x["usd"] for x in r["ledger"]))


if __name__ == "__main__":
    main()
