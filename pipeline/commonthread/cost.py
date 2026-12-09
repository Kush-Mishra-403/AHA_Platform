"""Cost estimates. Every number comes from config/cost_model.json; nothing is hard-coded here.

The platform's Cost planner repeats this arithmetic in the browser from the same file, and a
test checks the two agree.
"""
from __future__ import annotations

from .config import load_json
from .providers.base import Usage


def price_usage(usage: Usage, model: str, cost_model: dict, batch: bool = False) -> float:
    """Dollars for one usage record. Unknown models (the mock) cost nothing."""
    p = cost_model["models"].get(model)
    if not p:
        return 0.0
    usd = (usage.input_tokens * p["input"] + usage.cache_read_tokens * p["cache_read"]
           + usage.cache_write_tokens * p["input"] * 1.25 + usage.output_tokens * p["output"]) / 1_000_000
    return usd * (cost_model["batch_discount"] if batch else 1.0)


def per_page(model: str, cost_model: dict, batch: bool, caching: bool = True, output_tokens: int | None = None) -> float:
    """Dollars for one page-coding call."""
    a = cost_model["assumptions"]["per_page_call"]
    usage = Usage(
        input_tokens=a["fresh_input_tokens"] + (0 if caching else a["cached_tokens"]),
        cache_read_tokens=a["cached_tokens"] if caching else 0,
        output_tokens=a["output_tokens"] if output_tokens is None else output_tokens,
    )
    return price_usage(usage, model, cost_model, batch)


def per_hospital(model: str, cost_model: dict, batch: bool, mode: str = "page", stat: str = "median") -> dict:
    """Tokens and dollars for one hospital's packet."""
    a, h = cost_model["assumptions"], cost_model["corpus"]["per_hospital"]
    core_tokens = round(h["core_words"][stat] * a["tokens_per_word"])
    raw_tokens = round(h["raw_words"][stat] * a["tokens_per_word"])
    if mode == "page":
        calls = round(h["core_pages"][stat] * a["share_of_pages_kept"])
        c = a["per_page_call"]
        usage = Usage(input_tokens=calls * c["fresh_input_tokens"], cache_read_tokens=calls * c["cached_tokens"],
                      output_tokens=calls * c["output_tokens"])
    else:
        calls = a["documents_per_hospital"]
        usage = Usage(input_tokens=core_tokens + a["per_page_call"]["cached_tokens"],
                      cache_read_tokens=(calls - 1) * a["per_page_call"]["cached_tokens"],
                      output_tokens=calls * a["per_document_call"]["output_tokens"])
    return {"calls": calls, "raw_packet_tokens": raw_tokens, "core_text_tokens": core_tokens,
            "input_tokens": usage.input_tokens, "cached_tokens": usage.cache_read_tokens,
            "output_tokens": usage.output_tokens, "usd": round(price_usage(usage, model, cost_model, batch), 4)}


def project_plan(cost_model: dict) -> dict:
    """Every planned pass priced, summed by month, and compared with the monthly budget."""
    rows, by_month = [], {m: 0.0 for m in cost_model["budget"]["months"]}
    for p in cost_model["passes"]:
        usd = p["pages"] * per_page(p["model"], cost_model, p["batch"])
        rows.append({**p, "usd": round(usd, 2)})
        by_month[p["month"]] += usd
    for o in cost_model["other_costs"]:
        rows.append({**o, "pages": None, "model": None, "batch": None})
        by_month[o["month"]] += o["usd"]
    subtotal = sum(r["usd"] for r in rows)
    total = subtotal * (1 + cost_model["contingency"])
    budget = cost_model["budget"]["monthly_usd"] * len(cost_model["budget"]["months"])
    return {
        "rows": rows,
        "by_month": {m: round(v, 2) for m, v in by_month.items()},
        "subtotal": round(subtotal, 2),
        "contingency": round(total - subtotal, 2),
        "total": round(total, 2),
        "budget_total": budget,
        "fits_total_budget": total <= budget,
        "months_over_cap": [m for m, v in by_month.items() if v > cost_model["budget"]["monthly_usd"]],
    }


def report(cost_model: dict | None = None) -> str:
    """Plain-text answer to the four budget questions."""
    cm = cost_model or load_json("cost_model.json")
    lines = [f"Cost estimate (prices as of {cm['as_of']})", ""]
    lines.append("1. Tokens per hospital packet (typical / small / large)")
    for stat in ("median", "p10", "p90"):
        h = per_hospital("claude-sonnet-5-5", cm, batch=True, stat=stat)
        lines.append(f"   {stat:>6}: raw packet {h['raw_packet_tokens']:>8,} tokens | text the pipeline reads {h['core_text_tokens']:>7,} | "
                     f"{h['calls']:>3} calls | in {h['input_tokens']:>7,} + cached {h['cached_tokens']:>7,} | out {h['output_tokens']:>7,}")
    lines += ["", "2. Cost per hospital by model (typical packet, batch price)"]
    for model, p in cm["models"].items():
        page = per_hospital(model, cm, batch=True)["usd"]
        doc = per_hospital(model, cm, batch=True, mode="document")["usd"]
        lines.append(f"   {p['name']:<18} page by page ${page:>6.3f}   one call per document ${doc:>6.3f}")
    plan = project_plan(cm)
    lines += ["", "3. Passes across the project"]
    for r in plan["rows"]:
        pages = f"{r['pages']:>6,} pages" if r["pages"] else " " * 12
        lines.append(f"   {r['month']}  {r['name']:<42} {pages}  ${r['usd']:>7.2f}")
    lines += ["", "4. By month"]
    lines += [f"   {m}: ${v:>7.2f}" for m, v in plan["by_month"].items()]
    lines += ["", f"   Subtotal ${plan['subtotal']:.2f} + {int(cm['contingency'] * 100)}% contingency ${plan['contingency']:.2f} = ${plan['total']:.2f}",
              f"   Budget: ${plan['budget_total']} over {len(cm['budget']['months'])} months. "
              f"{'Fits in total.' if plan['fits_total_budget'] else 'Over budget.'} "
              f"Months above the ${cm['budget']['monthly_usd']} cap: {', '.join(plan['months_over_cap']) or 'none'}."]
    return "\n".join(lines)
