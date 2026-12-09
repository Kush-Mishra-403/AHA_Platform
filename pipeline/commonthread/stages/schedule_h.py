"""Stage 7. Schedule H: Part I line 7 (the community benefit table), Part II (community building activities)
and Part III (bad debt and Medicare). Script only.

How the real text looks (checked against a filing in the corpus): each row letter sits on its own
line, then the label, then each filled cell on its own line. Empty cells leave no trace, so the
position of a number does not say which column it belongs to. This reader therefore assigns
columns by arithmetic (net = total - offsetting revenue) and says so when the numbers allow more
than one reading. For real use, prefer the IRS e-file record of the same filing, which names
every cell; this reader is then the cross-check.
"""
from __future__ import annotations

import re

ROWS = [
    ("a", "Financial assistance at cost", r"financial assistance at cost"),
    ("b", "Medicaid", r"medicaid"),
    ("c", "Other means-tested government programs", r"costs of other means"),
    ("d", "Total financial assistance and means-tested programs", r"total\.? financial assistance"),
    ("e", "Community health improvement and community benefit operations", r"community health improvement"),
    ("f", "Health professions education", r"health professions education"),
    ("g", "Subsidized health services", r"subsidized health services"),
    ("h", "Research", r"^research"),
    ("i", "Cash and in-kind contributions", r"cash and in-?kind"),
    ("j", "Total other benefits", r"total\.? other benefits"),
    ("k", "Total community benefit", r"total\.? add lines"),
]
COLUMNS = ["activities", "persons_served", "total_expense", "offsetting_revenue", "net_expense", "percent"]
NUMBER = re.compile(r"^\(?-?[\d,]+(?:\.\d+)?\)?$")
PERCENT = re.compile(r"^(-?[\d.]+)\s*%$")


def _to_number(token: str) -> float:
    negative = token.startswith("(") or token.startswith("-")
    value = float(token.strip("()-").replace(",", ""))
    return -value if negative else value


def _assign(money: list[float], net_shown: bool = True) -> tuple[dict, bool]:
    """Place a row's money cells into columns. Returns (cells, certain).
    net_shown: whether the row is read as having a net expense. Two equal numbers are (total, net)
    when it does, and (total, offsetting revenue) with nothing left over when it does not."""
    k = len(money)
    cells = dict.fromkeys(COLUMNS[:5])
    if k == 0:
        return cells, True
    if k == 1:
        cells.update(total_expense=money[0], offsetting_revenue=0.0, net_expense=money[0])
        return cells, False
    # try every way of reading the last 2 or 3 numbers as total / offsetting / net
    if k >= 3 and abs(money[-3] - money[-2] - money[-1]) < 1:
        cells.update(total_expense=money[-3], offsetting_revenue=money[-2], net_expense=money[-1])
        lead = money[:-3]
    elif abs(money[-2] - money[-1]) < 1:
        if net_shown:
            cells.update(total_expense=money[-2], offsetting_revenue=0.0, net_expense=money[-1])
        else:
            cells.update(total_expense=money[-2], offsetting_revenue=money[-1], net_expense=0.0)
        lead = money[:-2]
    else:
        cells.update(total_expense=money[-2], offsetting_revenue=money[-1], net_expense=money[-2] - money[-1])
        return cells, False
    if len(lead) == 2:
        cells.update(activities=lead[0], persons_served=lead[1])
    elif len(lead) == 1:
        cells.update(activities=lead[0])           # one leading count: activities or persons, not knowable from text
    return cells, len(lead) != 1


def parse_line7(text: str) -> dict:
    """Read rows a-k from the text of the Schedule H page that holds Part I line 7."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    raw, order = {}, [r[0] for r in ROWS]
    i = 0
    while i < len(lines):
        letter = lines[i]
        if letter in order and letter not in raw and i + 1 < len(lines):
            label_re = next(r[2] for r in ROWS if r[0] == letter)
            if re.search(label_re, lines[i + 1], re.I):
                money, percent, j = [], None, i + 1
                while j < len(lines) and not (lines[j] in order and lines[j] != letter and order.index(lines[j]) > order.index(letter)):
                    token = lines[j]
                    if PERCENT.match(token):
                        percent = float(PERCENT.match(token).group(1))
                        j += 1
                        break                       # the percent is the last cell of a row
                    if NUMBER.match(token):
                        money.append(_to_number(token))
                    j += 1
                raw[letter] = (money, percent)
                i = j
                continue
        i += 1

    def build(flipped: frozenset) -> dict:
        rows = {}
        for letter, (money, percent) in raw.items():
            net_shown = (percent is not None) != (letter in flipped)
            cells, certain = _assign(money, net_shown)
            rows[letter] = {"line": f"7{letter}", "label": next(r[1] for r in ROWS if r[0] == letter),
                            **cells, "percent": percent, "certain": certain, "blank": not money}
        return rows

    # Rows whose last two numbers are equal can be read two ways. Start from what the percent column
    # says, and if the form's totals do not add up, try the other reading of those rows.
    doubtful = [l for l, (money, _) in raw.items() if len(money) >= 2 and abs(money[-2] - money[-1]) < 1
                and not (len(money) >= 3 and abs(money[-3] - money[-2] - money[-1]) < 1)]
    rows = build(frozenset())
    if not reconcile(rows)["reconciles"] and len(doubtful) <= 8:
        for mask in range(1, 2 ** len(doubtful)):
            trial = build(frozenset(l for n, l in enumerate(doubtful) if mask >> n & 1))
            if reconcile(trial)["reconciles"]:
                rows = trial
                break
    return {"rows": [rows[l] for l in order if l in rows], **reconcile(rows)}


def reconcile(rows: dict) -> dict:
    """The form's own totals: 7d = a+b+c, 7j = e+f+g+h+i, 7k = d+j. Net expense must add up, and so
    must total expense, which is what tells a net from an offsetting revenue."""
    def cell(letter, column="net_expense"):
        return (rows.get(letter) or {}).get(column) or 0.0

    def net(letter):
        return cell(letter)

    checks = []
    for total, parts in (("d", "abc"), ("j", "efghi"), ("k", "dj")):
        if total in rows and not rows[total]["blank"]:
            expected = sum(net(p) for p in parts)
            gross_ok = abs(sum(cell(p, "total_expense") for p in parts) - cell(total, "total_expense")) <= 1
            checks.append({"line": f"7{total}", "expected": expected, "found": net(total),
                           "ok": abs(expected - net(total)) <= 1 and gross_ok})
    missing = [f"7{l}" for l, *_ in ROWS if l not in rows]
    ok = bool(checks) and all(c["ok"] for c in checks) and not missing
    return {"checks": checks, "missing_rows": missing, "reconciles": ok,
            "needs_review": not ok or any(not r["certain"] for r in rows.values() if not r["blank"])}


# ---------------------------------------------------------------------------------------------------
# Part II: community building activities. The same layout as line 7: a row number, its label, then
# each filled cell on its own line, ending with the percent. Row 10 is the total.
# ---------------------------------------------------------------------------------------------------
PART2 = [
    ("1", "Physical improvements and housing", r"physical improvements"),
    ("2", "Economic development", r"economic development"),
    ("3", "Community support", r"community support"),
    ("4", "Environmental improvements", r"environmental improvements"),
    ("5", "Leadership development and training for community members", r"leadership development"),
    ("6", "Coalition building", r"coalition building"),
    ("7", "Community health improvement advocacy", r"community health improvement"),
    ("8", "Workforce development", r"workforce development"),
    ("9", "Other", r"^other$"),
]


def _cells_after(lines: list[str], start: int) -> tuple[list[float], float | None, int]:
    """The numbers of one row, from `start` to its percent cell."""
    money, percent, j = [], None, start
    while j < len(lines) and j < start + 2 and not (NUMBER.match(lines[j]) or PERCENT.match(lines[j]) or re.match(r"^\d+\s", lines[j])):
        j += 1                                        # a label that runs onto a second line
    start = j
    while j < len(lines) and j < start + 14:
        token = lines[j]
        if PERCENT.match(token):
            return money, float(PERCENT.match(token).group(1)), j + 1
        if NUMBER.match(token):
            money.append(_to_number(token))
        else:                                         # words before a percent: the row is blank, and any number seen was a row number
            return [], None, j
        j += 1
    return [], None, j                                # a filled row always ends with its percent


def parse_part2(text: str) -> dict:
    """Rows 1-9 and the total of Schedule H, Part II. Checked: the rows add up to row 10."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    rows = {}
    for i, line in enumerate(lines[:-1]):
        for n, label, pattern in PART2:
            if line == n and n not in rows and re.search(pattern, lines[i + 1], re.I):
                money, percent, _ = _cells_after(lines, i + 2)
                cells, certain = _assign(money, percent is not None)
                rows[n] = {"line": n, "label": label, **cells, "percent": percent, "certain": certain, "blank": not money}
        if re.match(r"^10\s*total$", line, re.I) and "10" not in rows:
            money, percent, _ = _cells_after(lines, i + 1)
            cells, certain = _assign(money, percent is not None)
            rows["10"] = {"line": "10", "label": "Total", **cells, "percent": percent, "certain": certain, "blank": not money}
    parts = [rows[n] for n, *_ in PART2 if n in rows]
    total = rows.get("10")
    adds = total is not None and abs(sum(r["net_expense"] or 0 for r in parts) - (total["net_expense"] or 0)) <= 1
    found = bool(parts) and total is not None
    return {"rows": parts + ([total] if total else []), "found": found, "reconciles": found and adds,
            "needs_review": not found or not adds or any(not r["certain"] for r in parts if not r["blank"])}


# ---------------------------------------------------------------------------------------------------
# Part III: bad debt (Section A) and Medicare (Section B). Each line's number is printed twice: before its
# words, and again just before the amount.
# ---------------------------------------------------------------------------------------------------
PART3 = [
    ("2", "bad_debt", "Bad debt expense", r"amount of the organization.s bad debt"),
    ("3", "bad_debt_assistance", "Bad debt from patients eligible for financial assistance", r"attributable to"),
    ("5", "medicare_revenue", "Revenue from Medicare", r"revenue received from medicare"),
    ("6", "medicare_costs", "Medicare allowable costs", r"medicare allowable costs"),
    ("7", "medicare_gap", "Medicare surplus or shortfall", r"surplus \(or shortfall\)"),
]


def parse_part3(text: str) -> dict:
    """Bad debt and Medicare amounts from Schedule H, Part III. Checked: line 7 is line 5 less line 6."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    out = {}
    for n, key, label, pattern in PART3:
        start = next((i for i, l in enumerate(lines[:-1]) if l == n and re.search(pattern, " ".join(lines[i + 1:i + 3]), re.I)), None)
        if start is None:
            continue
        again = next((j for j in range(start + 1, min(start + 40, len(lines) - 1)) if lines[j] == n), None)
        if again is None or not NUMBER.match(lines[again + 1]):
            continue
        following = lines[again + 2] if again + 2 < len(lines) else ""
        if lines[again + 1] == str(int(n) + 1) and following and not NUMBER.match(following):
            continue                                  # a blank line: the "amount" is the next line's number, followed by its words
        out[key] = {"line": n, "label": label, "amount": _to_number(lines[again + 1])}
    rev, cost, gap = (out.get(k, {}).get("amount") for k in ("medicare_revenue", "medicare_costs", "medicare_gap"))
    medicare_ok = None if None in (rev, cost, gap) else abs(abs(rev - cost) - abs(gap)) <= 1
    if medicare_ok and rev is not None and cost is not None:
        out["medicare_gap"]["amount"] = rev - cost          # the form prints a shortfall without its sign: put it back
    debt_ok = None if "bad_debt" not in out or "bad_debt_assistance" not in out else out["bad_debt_assistance"]["amount"] <= out["bad_debt"]["amount"] + 1
    return {"lines": [out[k] for _, k, *_ in PART3 if k in out], "found": bool(out),
            "checks": {"medicare": medicare_ok, "bad_debt": debt_ok},
            "needs_review": not out or medicare_ok is False or debt_ok is False}


def read_all(pages: list[dict]) -> dict | None:
    """Every part this reader knows, from the pages of a Form 990. None when there is no Schedule H."""
    def page_with(*words):
        return next((p for p in pages if all(w in p["text"].lower() for w in words)), None)
    line7_page = page_with("financial assistance at cost")
    if not line7_page:
        return None
    out = {"page": line7_page["no"], **parse_line7(line7_page["text"])}
    p2 = page_with("community building activities", "physical improvements")
    out["part2"] = {"page": p2["no"], **parse_part2(p2["text"])} if p2 else {"page": None, "rows": [], "found": False, "reconciles": False, "needs_review": True}
    p3 = page_with("medicare allowable costs")
    out["part3"] = {"page": p3["no"], **parse_part3(p3["text"])} if p3 else {"page": None, "lines": [], "found": False, "checks": {}, "needs_review": True}
    return out
