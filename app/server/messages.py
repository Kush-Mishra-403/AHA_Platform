"""What each alert says. One message is written three ways: plain text and a simple formatted version for email, and a
short post for Slack. The wording was agreed with the team; change it here, not where alerts are sent.

Four kinds: problem (a run failed or stopped at the spending cap; always sent), finish (things for reviewers to do after
a run; optional), admin (things for administrators to do after a run; optional, off by default), and test."""
from __future__ import annotations

import html
import time

from . import config

FOOTER = {
    "problem": 'Sent to the people chosen in Settings → Alerts, "When something goes wrong".',
    "finish": 'Sent to the people chosen in Settings → Alerts, "When a run finishes".',
    "admin": 'Sent to the people chosen in Settings → Alerts, "Admin tasks after a run".',
    "test": "Sent to every list that is switched on in Settings → Alerts.",
}
RUN_KIND = {"main": "main run", "recode": "re-coding run", "compare": "model comparison"}


def link(path: str) -> str:
    return f"http://localhost:{config.PORT}/#/{path}"


def when(t: float | None) -> str:
    return time.strftime("%d %b %Y, %H:%M", time.localtime(t or time.time()))


def took(start: float | None, end: float | None) -> str:
    if not start:
        return ""
    m = round(((end or time.time()) - start) / 60)
    return "under a minute" if m < 1 else f"{m} min"


def usd(x: float | None) -> str:
    return "none" if x is None else f"${x:,.2f}"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def message(kind: str, subject: str, title: str, intro: str, rows: list[tuple[str, str]], next_title: str = "", next_text: str = "",
            path: str = "", slack: list[str] | None = None, items: list[tuple[str, str, str]] | None = None, closing: str = "") -> dict:
    """items: numbered things to do, each (what, details, where in the platform). closing: a line after them."""
    return {"kind": kind, "subject": subject, "title": title, "intro": intro, "rows": [(k, v) for k, v in rows if v not in (None, "")],
            "next_title": next_title, "next": next_text, "path": path, "slack": slack or [], "items": items or [], "closing": closing}


def run_label(run: dict) -> str:
    return f"#{run['id']} ({RUN_KIND.get(run.get('kind'), 'run')})"


# -- problems: always sent --------------------------------------------------------------------------------------------
def run_failed(name: str, hid: str, run: dict, stage: str, spent: float, error: str) -> dict:
    return message(
        "problem", f"[Common Thread] Run failed – {name} ({hid})", "Run failed",
        "A run stopped before it finished. Nothing more will be spent on it until someone starts it again.",
        [("Hospital", f"{name} ({hid})"), ("Run", run_label(run)), ("Stopped at", stage),
         ("When", f"{when(run.get('finished'))} (ran for {took(run.get('started'), run.get('finished'))})"), ("Spent so far", usd(spent)), ("Error", error)],
        "What to do", "Open Upload and runs and press Run on this hospital again. Answers already paid for are reused, so a second "
        "attempt only pays for what was not finished. If it fails again, forward this email to whoever maintains the tool.", "upload",
        [f"Stopped at: {stage} · Spent so far: {usd(spent)}", f"Error: {error}", "Press Run on this hospital again; paid answers are reused."])


def cap_stop(name: str, hid: str, run: dict, stage: str, cap: float | None, spent_all: float, next_up_to: float | None) -> dict:
    return message(
        "problem", f"[Common Thread] Run paused at the spending cap – {name} ({hid})", "Run paused at the spending cap",
        "A run stopped because its next AI call could take total spending past the cap. That call was not sent, so nothing was spent on it.",
        [("Hospital", f"{name} ({hid})"), ("Run", run_label(run)), ("Stopped at", stage), ("When", when(run.get("finished"))),
         ("Spending cap", usd(cap)), ("Spent so far, all runs", usd(spent_all)), ("Next call, up to", usd(next_up_to) if next_up_to is not None else "")],
        "What to do", "An administrator can raise the cap in Settings → Cost saving, then press Run on this hospital again. "
        "Answers already paid for are reused.", "settings/cost",
        [f"Spending cap: {usd(cap)} · Spent so far, all runs: {usd(spent_all)}", "Raise the cap in Settings → Cost saving, then press Run again."])


# -- after a run: reviewers (optional) and administrators (optional, off by default) ----------------------------------
def suggestion_text(candidates: list[dict]) -> str:
    changes = [c for c in candidates if c.get("kind") == "change"]
    new = [c for c in candidates if c.get("kind") != "change"]
    named = ", ".join(f'"{c.get("name")}"' for c in new[:3]) + (", and more" if len(new) > 3 else "")
    parts = ([plural(len(changes), "change") + " to existing codes"] if changes else []) + \
        ([plural(len(new), "new code") + (f" ({named})" if named else "")] if new else [])
    return " and ".join(parts)


def run_finished(name: str, hid: str, run: dict, total: int, accepted: int, waiting: int, blind: int, candidates: list[dict]) -> dict:
    """For reviewers: what a person needs to do now that a run has finished."""
    items = []
    if waiting or blind:
        detail = f"{waiting} the AI was unsure of"
        if blind:
            detail += f", and {blind} blind-check passage{'s' if blind != 1 else ''} shown without the AI's answer (they measure how accurate the AI is)"
        items.append((f"Finish the classification – {plural(waiting + blind, 'passage')} {'is' if waiting + blind == 1 else 'are'} waiting for a person",
                      detail + ". Accept, reject or correct each one, on its original page.", "Review → Review"))
    if accepted:
        items.append((f"Give feedback on the automatic classification – {plural(accepted, 'passage')} {'was' if accepted == 1 else 'were'} accepted without a person",
                      "Look through them and mark any that are wrong, so the next run learns from it.", "Classification"))
    if candidates:
        items.append(("Review the AI's suggested codebook changes",
                      f"The AI found {plural(len(candidates), 'subject')} no current code covers: {suggestion_text(candidates)}. "
                      "Say whether each one should be added.", "Codebook → AI suggestions"))
    items.append(("Raise anything unclear", 'Flag a passage "To discuss" and add a note saying why, so the team can decide together.', "Review → To discuss"))
    return message(
        "finish", f"AHA Project - [Common Thread] Run Finished and Pending Review – {name}", "Run finished and pending review",
        "A run finished and its results are ready for review. Please work through the items below; your decisions are what teach the next run.",
        [("Hospital", f"{name} ({hid})"), ("Finished", when(run.get("finished"))),
         ("Findings", f"{total}: {accepted} accepted automatically, {waiting} waiting for a reviewer")],
        path="review", items=items, closing="Thank you. Please review and give your feedback.",
        slack=[f"{total} findings · {waiting + blind} waiting for a person" + (f" · {plural(len(candidates), 'codebook suggestion')}" if candidates else ""),
               "Please review and give your feedback."])


def admin_tasks(name: str, hid: str, run: dict, cost: float, spent_all: float, cap: float | None, candidates: list[dict],
                spending_check: tuple[float, float] | None, gaps: list[str], missing_parts: list[str], held_back: bool) -> dict:
    """For administrators: decisions and checks after a run."""
    items = []
    if candidates:
        items.append(("Review the AI's suggested codebook changes",
                      f"{plural(len(candidates), 'new suggestion')} ({suggestion_text(candidates)}). Nothing changes until one is accepted.",
                      "Codebook → AI suggestions"))
    if spending_check:
        printed, read = spending_check
        items.append(("Check the reported spending", f"The Schedule H line 7 table does not add up to the form's totals "
                      f"(${printed / 1e6:,.1f}M printed, ${read / 1e6:,.1f}M read).", "Hospital profile → Reported spending"))
    if gaps:
        items.append(("Confirm the gaps", f"{plural(len(gaps), 'need')} {'has' if len(gaps) == 1 else 'have'} no plan found in the action plan "
                      f"({', '.join(gaps)}).", "Hospital profile → Needs and plans"))
    if missing_parts:
        items.append(("Federal content checklist", f"{len(missing_parts)} of the 10 required parts {'was' if len(missing_parts) == 1 else 'were'} "
                      f"not found ({', '.join(missing_parts)}).", "Hospital profile → Document contents"))
    if held_back:
        items.append(("Feedback held back by the checker", "A set of corrections did worse in the test and was not used. Use it anyway, or remove it.",
                      "Human feedback loop → Checks on the method"))
    items.append(("Second review (optional)", "Once Review is done, send a random share of the decided passages to the second reviewer.",
                  "Review → Reviewer agreement"))
    items.append(("Write the report", "When review is finished.", "Report"))
    return message(
        "admin", f"AHA Project - [Common Thread] Admin Tasks After Run – {name}", "Admin tasks after a run",
        "A run finished. These items need an administrator's decision or check.",
        [("Hospital", f"{name} ({hid})"),
         ("Run", f"{run_label(run)}, finished {when(run.get('finished'))} (took {took(run.get('started'), run.get('finished'))})"),
         ("Cost of this run", usd(cost)), ("Spent so far", f"{usd(spent_all)}, all runs (spending cap: {usd(cap)})")],
        path="codebook/suggestions", items=items,
        slack=[f"Cost {usd(cost)} · {plural(len(items), 'item')} to check", "The list is in the email: codebook suggestions, spending, gaps and the checklist."])


def test(sender: str, problem_to: list[str], finish_to: list[str] | None, admin_to: list[str] | None = None) -> dict:
    return message(
        "test", "[Common Thread] Test alert", "Test alert",
        f"This is a test from Common Thread, sent by {sender} on {when(None).replace(', ', ' at ')}. If you can read it, alerts are working.",
        [("Problem alerts go to", ", ".join(problem_to) or "nobody yet"),
         ("Run-finished alerts go to", ", ".join(finish_to) if finish_to is not None else 'off (tick "Also tell us when a run finishes")'),
         ("Admin-task alerts go to", ", ".join(admin_to) if admin_to is not None else 'off (tick "Send admin tasks after a run")')])


# -- the three ways of writing one ---------------------------------------------------------------------------------------
def heading_of_items(m: dict) -> str:
    return "What to do" if m["kind"] == "finish" else "To do"


def as_text(m: dict) -> str:
    width = max((len(k) for k, _ in m["rows"]), default=0) + 3
    out = [m["intro"], ""] + [f"  {k.ljust(width)}{v}" for k, v in m["rows"]]
    if m["next"]:
        out += ["", m["next_title"], m["next"]]
    if m["items"]:
        out += ["", heading_of_items(m)]
        for n, (what, details, where) in enumerate(m["items"], 1):
            out += [f"  {n}. {what}", f"     {details}", f"     Where: {where}"]
    if m["closing"]:
        out += ["", m["closing"]]
    if m["path"]:
        out += ["", f"Open the platform: {link(m['path'])}"]
    out += ["", "—", f"Common Thread · {FOOTER[m['kind']]}"]
    return "\n".join(out)


def as_html(m: dict) -> str:
    e = html.escape
    rows = "".join(f'<tr><td style="padding:7px 14px 7px 0;color:#525c58;white-space:nowrap;vertical-align:top">{e(k)}</td>'
                   f'<td style="padding:7px 0;color:#151a18">{e(v)}</td></tr>' for k, v in m["rows"])
    nxt = (f'<h3 style="margin:22px 0 6px;font-size:15px;color:#151a18">{e(m["next_title"])}</h3>'
           f'<p style="margin:0;line-height:1.55;color:#151a18">{e(m["next"])}</p>') if m["next"] else ""
    if m["items"]:
        nxt += (f'<h3 style="margin:22px 0 6px;font-size:15px;color:#151a18">{heading_of_items(m)}</h3>'
                '<ol style="margin:0;padding-left:20px;color:#151a18;line-height:1.5">' + "".join(
                    f'<li style="margin-bottom:10px"><b>{e(what)}</b><br>{e(details)}<br><span style="color:#525c58">Where: {e(where)}</span></li>'
                    for what, details, where in m["items"]) + "</ol>")
    if m["closing"]:
        nxt += f'<p style="margin:14px 0 0;line-height:1.55;color:#151a18">{e(m["closing"])}</p>'
    button = (f'<p style="margin:22px 0 0"><a href="{e(link(m["path"]))}" style="background:#00463c;color:#ffffff;text-decoration:none;'
              f'padding:10px 18px;border-radius:6px;display:inline-block;font-weight:600">Open the platform</a></p>') if m["path"] else ""
    return (f'<!DOCTYPE html><html><body style="margin:0;background:#f3f5f4;font-family:Arial,Helvetica,sans-serif;font-size:14px">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px">'
            f'<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;background:#ffffff;border-radius:8px;overflow:hidden">'
            f'<tr><td style="background:#00463c;padding:18px 24px;color:#ffffff"><div style="font-size:12px;letter-spacing:.04em;opacity:.85">COMMON THREAD</div>'
            f'<div style="font-size:20px;font-weight:700;margin-top:4px">{e(m["title"])}</div></td></tr>'
            f'<tr><td style="padding:22px 24px"><p style="margin:0 0 14px;line-height:1.55;color:#151a18">{e(m["intro"])}</p>'
            f'<table role="presentation" cellpadding="0" cellspacing="0" style="border-top:1px solid #e3e8e6;width:100%">{rows}</table>{nxt}{button}</td></tr>'
            f'<tr><td style="padding:14px 24px;border-top:1px solid #e3e8e6;color:#7a8481;font-size:12px">Common Thread · {e(FOOTER[m["kind"]])}</td></tr>'
            f'</table></td></tr></table></body></html>')


def as_slack(m: dict) -> str:
    hospital = next((v for k, v in m["rows"] if k == "Hospital"), "")
    lines = [f"*{m['title']}*" + (f" · {hospital}" if hospital else "")] + (m["slack"] or [f"{k}: {v}" for k, v in m["rows"]])
    if m["path"]:
        lines[-1] += f" <{link(m['path'])}|Open the platform>"
    return "\n".join(lines)
