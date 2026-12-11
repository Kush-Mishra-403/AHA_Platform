"""A stand-in model that runs offline and costs nothing.

It codes pages with the codebook's keyword cues, so the whole pipeline can be exercised end to
end before any budget is approved. It is deliberately imperfect: every Nth finding gets a
slightly reworded quote, the way a real model sometimes paraphrases. The verify stage must
catch those, and the tests check that it does.

Nothing here is a claim about how well a real model performs.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import Counter

from .base import Provider, Request, Response, Usage, estimate_tokens

SENTENCE = re.compile(r"(?<=[.!?])\s+")
RANKED = re.compile(r"^\s*(\d{1,2})[.)]\s+(.+?)\s*$")
NOT_ADDRESSED = re.compile(r"not\s+(?:be\s+)?address", re.I)
MONEY = re.compile(r"\$\s?[\d,]+(?:\.\d+)?(?:\s?(?:million|thousand))?|\b\d+(?:\.\d+)?\s+FTE\b", re.I)
REASON = re.compile(r"because|due to|already (?:being )?address|lack(?:s)? |limited resources|outside (?:the|our)", re.I)
UNCOVERED = re.compile(r"dentist|dental|interpreter|broadband", re.I)
PARTNER = re.compile(r"(?:partnership with|partner with|collaborat\w+ with|grant to) (?:the )?([A-Z][\w&' -]{3,50}?)(?:,| to | and will|\.)")
LABEL = re.compile(r"^\s*(?:Need|Priority|Resources|Anticipated impact)\s*:", re.I)
MECHANISM_ORDER = ("grant", "partnership", "internal")       # most specific wording first
FIGURE = re.compile(r"^\[Figure:\s*(.+?)\]?$")
DATA_POINT = re.compile(r"^[^.|]{2,60}:\s*[\d$.,% ]+$")           # "Alder County: 18%", a value printed on a chart
NEED_LINE = re.compile(r"\s*(?:Need|Priority)\s*:", re.I)


def need_blocks(text: str) -> list[list[str]]:
    """Each "Need: ..." line with the lines under it, up to a blank line, a marker line or the next need."""
    blocks, current = [], None
    for line in text.splitlines():
        if NEED_LINE.match(line):
            current = [line]
            blocks.append(current)
        elif not line.strip() or line.strip().startswith("["):
            current = None
        elif current is not None:
            current.append(line)
    return blocks


def split_units(text: str) -> list[tuple[str, bool]]:
    """Split a page into (sentence, is_ranked_item). Ranked list lines stand alone, without their number."""
    out: list[tuple[str, bool]] = []
    buf: list[str] = []

    def flush():
        if buf:
            out.extend((s.strip(), False) for s in SENTENCE.split(" ".join(buf)) if len(s.split()) >= 4)
            buf.clear()

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):                 # "[Table, row by row]", "[Figure: its title]", "[Read from the page image]"
            flush()
            title = FIGURE.match(stripped)
            if title and len(title.group(1).split()) >= 4:
                out.append((title.group(1), False))
            continue
        if " | " in stripped:                        # a table row stands alone
            flush()
            if len(stripped.split()) >= 4:
                out.append((stripped, False))
            continue
        if DATA_POINT.match(stripped):               # a value on a chart is not a sentence
            flush()
            continue
        m = RANKED.match(line)
        if m:
            flush()
            out.append((m.group(2).rstrip("."), True))
        elif not line.strip():
            flush()
        elif LABEL.match(line):
            flush()                                  # "Need: ..." is a label, not a sentence
            if not re.match(r"\s*(?:Need|Priority)\s*:", line, re.I):
                buf.append(line.strip())
        else:
            buf.append(line.strip())
    flush()
    return out


MAIN_MODELS = ("mock-coder", "mock-checker", "mock-reader", "mock-strong")
SINCE = re.compile(r"since the (?:previous|last|prior) (?:assessment|chna)", re.I)
PRIORITY_WORDS = re.compile(r"priorit|significant|ranked|focus area|goal", re.I)
# A sentence that only reports a number: "One in five adults ...", "Rents rose 22 percent ...". Real models are unsure of these,
# because a statistic does not say the hospital treats the subject as a priority.
STATISTIC = re.compile(r"\b\d+(?:\.\d+)?\s?(?:percent|%)|\b(?:one|two|three) (?:\w+ )?in (?:four|five|six|ten|three)\b|\b(?:half|a third|a quarter) of\b"
                       r"|\b(?:eleven|fourteen|twenty|thirty) percent\b|\bfor every [\d,]+\b|\b[\d,]{2,} (?:people|residents|households)\b", re.I)
REASONING = 500           # output tokens added per call for the reasoning a real model does; from the live runs, about $0.009 a page
MECHANISM_WORDS = {"internal": ("run", "operate", "itself", "directly"), "partnership": ("partner", "collaborat"),
                   "grant": ("fund", "grant", "donat", "sponsor"), "priority": ("priorit", "names", "named")}
_READINGS: dict = {}


def _readings() -> dict:
    path = os.environ.get("CT_STANDIN_READINGS")
    if path and path not in _READINGS:
        try:
            with open(path, encoding="utf-8") as f:
                _READINGS[path] = json.load(f)
        except OSError:
            _READINGS[path] = {}
    return _READINGS.get(path, {})


MEANING_OF = {"priority": "The hospital names {name} as a need it means to address.",
              "internal": "The hospital itself runs work on {name}.",
              "partnership": "The hospital works with other organisations on {name}.",
              "grant": "The hospital gives money to others for {name}."}

class MockProvider(Provider):
    name = "mock"
    paid = False

    def __init__(self, fault_every: int = 7, **options):
        super().__init__(**options)
        self.fault_every = fault_every

    def complete(self, request: Request) -> Response:
        pause = float(os.environ.get("CT_STANDIN_DELAY") or 0)        # lets a person watch a mock run progress
        if pause:
            time.sleep(pause)
        data = getattr(self, f"_task_{request.task}")(request)
        # A page picture is counted as about 1,500 tokens, so estimated costs are of the right size.
        usage = Usage(input_tokens=estimate_tokens(request.user) + 1500 * len(request.images),
                      cache_read_tokens=estimate_tokens(request.system), output_tokens=estimate_tokens(str(data)) + REASONING)
        return Response(data=data, usage=usage, model=request.model)

    # -- coding -------------------------------------------------------------------
    def _task_coding(self, request: Request) -> dict:
        codebook = request.meta["codebook"]
        limit = request.meta.get("quote_word_limit", 40)
        mechanisms = {m["id"]: m for m in codebook["mechanisms"]}
        rows, uncovered = [], []
        page_text = request.user.split("=== PAGE TEXT ===")[-1]      # the context block is not coded
        # A table is on the page twice: once in the text layer, cell by cell, and once written out row by row. Read the rows.
        cells = {c.strip() for l in page_text.splitlines() if " | " in l for c in l.split(" | ")}
        page_text = "\n".join(l for l in page_text.splitlines() if " | " in l or l.strip() not in cells)
        for sentence, ranked in split_units(page_text):
            low = sentence.lower()
            hits = [d for d in codebook["domains"] if any(c in low for c in d["cues"])]
            if NOT_ADDRESSED.search(low):
                continue                             # a need the hospital declines is not an activity
            if not hits:
                if UNCOVERED.search(low):
                    uncovered.append(" ".join(sentence.split()[:limit]))
                continue
            mech_id = next((m for m in MECHANISM_ORDER if any(c in low for c in mechanisms[m]["cues"])), None)
            stated = mech_id is not None or ranked or any(c in low for c in mechanisms["priority"]["cues"])
            mech_id = mech_id or "priority"
            if re.search(r"resources (?:potentially )?available|existing (?:community )?resources", low):
                speaker = "resource_list"
            elif re.search(r"respondents?|residents? (?:said|reported|told)|interviewees?|participants? (?:said|described)", low):
                speaker = "community"
            else:
                speaker = "hospital"
            quote = " ".join(sentence.split()[:limit])
            activity = "none" if mech_id == "priority" else next(
                (a["id"] for a in codebook.get("activities", []) if any(c in low for c in a["cues"])), "none")
            for domain in hits:
                if mech_id not in domain.get("mechanisms", [mech_id]):
                    continue                         # the codebook has no code for this domain in this mechanism
                key = hashlib.md5((domain["id"] + quote).encode()).hexdigest()
                if request.model not in MAIN_MODELS and int(hashlib.md5((request.model + key).encode()).hexdigest(), 16) % 4 == 0:
                    continue                         # a second stand-in, for model comparisons: it misses about one finding in four
                bare_number = not stated and " | " not in sentence and bool(STATISTIC.search(sentence))
                confidence = 0.55 if speaker == "resource_list" or bare_number else 0.78 if len(hits) > 1 else 0.93 if stated else 0.92
                if confidence == 0.55 and int(key, 16) % 3 == 0:
                    confidence = 0.4                 # too unsure to report: turned down, and kept for the blind check
                # A repeat run: a real model does not give the same answer every time, and the findings it is least
                # sure of are the ones that come and go. The stand-in leaves out about a third of those.
                if request.salt and confidence < 0.9 and int(hashlib.md5((request.salt + key).encode()).hexdigest(), 16) % 3 == 0:
                    continue
                faulty = bool(self.fault_every) and int(key, 16) % self.fault_every == 0
                rows.append({
                    "domain": domain["id"], "mechanism": mech_id,
                    "quote": self._reword(quote) if faulty else quote,
                    "speaker": speaker, "activity": activity, "inferred": not stated,
                    # A stand-in for a competent model: sure of plain statements, less sure when one passage
                    # carries two domains, and unsure of a list of other organisations.
                    "confidence": confidence,
                    "note": "A statistic. The page does not say the hospital treats it as a priority." if bare_number
                            else "" if stated else "Mechanism not stated on the page; recorded as a named priority.",
                    # The reason for the score, in the three parts the instructions ask for
                    "meaning": MEANING_OF[mech_id].format(name=domain["name"].lower()),
                    "fit": ("edge: the same passage also speaks to " + ", ".join(d["name"].lower() for d in hits if d is not domain)
                            + ", so another code could fit") if len(hits) > 1 else f"core: the passage is about {domain['name'].lower()}, what this code exists to capture",
                    "against": ("it may be a list of other organisations rather than the hospital's own work" if speaker == "resource_list"
                                else "it may be a background statistic rather than a priority the hospital set" if bare_number
                                else "the page does not say who runs it" if not stated else "none"),
                })
        first_line = next((l.strip() for l in page_text.splitlines() if l.strip()), "")
        return {"rows": rows, "uncovered": uncovered, "page_summary": first_line[:80]}

    # -- document facts -----------------------------------------------------------
    def _task_document_facts(self, request: Request) -> dict:
        pages = request.meta["pages"]          # [(page_no, text)]
        out: dict = {"needs": [], "elements": {}, "strategies": [], "not_addressed": [], "prior_actions": []}
        if request.meta["doc_type"] == "CHNA":
            from ..stages.compliance import CHNA_ELEMENTS
            for no, text in pages:
                low = text.lower()
                if re.search(r"prioriti[sz]ed|ranked", low):
                    for line in text.splitlines():
                        m = RANKED.match(line)
                        if m:
                            out["needs"].append({"rank": int(m.group(1)), "label": m.group(2).rstrip("."),
                                                 "page": no, "quote": line.strip()})
                for el in CHNA_ELEMENTS:
                    if el["id"] not in out["elements"] and any(re.search(p, low) for p in el["patterns"]):
                        out["elements"][el["id"]] = {"page": no}
            words = lambda t: {w[:6] for w in re.findall(r"[a-z]{4,}", t.lower())} - {"health", "access", "servic", "commun"}
            for no, text in pages:                   # what the hospital says it did since the last assessment
                for sentence, _ in split_units(text):
                    if SINCE.search(sentence) and not re.search(r"evaluation of (?:the )?impact", sentence, re.I):
                        need = max(out["needs"], key=lambda n: len(words(n["label"]) & words(sentence)), default=None)
                        figure = re.search(r"[^,.;]*\b\d[\d,.]*\b[^,.;]*", sentence.split(",", 1)[-1])
                        out["prior_actions"].append({"need": need["label"] if need and words(need["label"]) & words(sentence) else "",
                                                     "action": sentence, "result": figure.group(0).strip() if figure else "", "page": no})
            return out
        for no, text in pages:
            for lines in need_blocks(text):
                m = re.match(r"\s*(?:Need|Priority)\s*:\s*(.+)", lines[0], re.I)
                label = m.group(1).strip().rstrip(".")
                body = " ".join(" ".join(lines[1:]).split())
                sentences = [s for s, _ in split_units(body)]
                if NOT_ADDRESSED.search(body):
                    out["not_addressed"].append({"need": label, "page": no, "quote": body[:240],
                                                 "reason": next((s for s in sentences if REASON.search(s)), "")})
                    continue
                money = MONEY.search(body)
                out["strategies"].append({
                    "need": label, "page": no,
                    "actions": [s for s in sentences if re.search(r"\bwill\b", s)][:3],
                    "partners": sorted(set(PARTNER.findall(body))),
                    "resources": money.group(0) if money else "",
                    "resources_quote": next((s for s in sentences if MONEY.search(s)), ""),
                })
        return out

    # -- small tasks ----------------------------------------------------------------
    def _task_meaning_check(self, request: Request) -> dict:
        row = request.meta["row"]
        domain = next(d for d in request.meta["codebook"]["domains"] if d["id"] == row["domain"])
        if row.get("speaker") == "resource_list":     # a second reader does not take a directory of organisations for a hospital activity
            return {"supported": False, "reason": "The passage lists other organisations. It does not say the hospital works with them."}
        supported = any(c in row["quote"].lower() for c in domain["cues"])
        return {"supported": supported, "reason": "" if supported else "The quote does not mention the domain."}

    def _task_page_gate(self, request: Request) -> dict:
        """Whether a page has anything to code: a signal word of any domain, a ranked list, or a subject the codebook lacks."""
        low = request.user.lower()
        book = request.meta.get("codebook") or {"domains": []}
        return {"codable": any(c in low for d in book["domains"] for c in d["cues"]) or bool(UNCOVERED.search(low)) or bool(RANKED.search(request.user))}

    def _task_second_look(self, request: Request) -> dict:
        """The last reading before a person. The stand-in looks for the domain's signal words in the quote, and, for a
        label, for words in the text around it that say the hospital is naming its priorities."""
        row, context = request.meta["row"], request.meta.get("context") or {}
        domain = next(d for d in request.meta["codebook"]["domains"] if d["id"] == row["domain"])
        quote = row["quote"].lower()
        about = any(c in quote for c in domain["cues"])
        around = " ".join([context.get("heading", ""), context.get("before", ""), context.get("after", "")])
        strong = request.model == "mock-strong"
        if row.get("speaker") == "resource_list":
            return {"supported": False, "confidence": 0.15, "reason": "The passage lists other organisations; it does not say what the hospital does."}
        if STATISTIC.search(quote) and not PRIORITY_WORDS.search(quote) and not re.search(r"\bwill\b|\bwe (?:provide|offer|operate)\b", quote):
            return {"supported": False, "confidence": 0.3, "reason": "The passage is a statistic. It does not say the hospital treats this as a priority or acts on it."}
        if len(quote.split()) < 7 and not quote.endswith((".", "!", "?")):          # a label
            named = bool(PRIORITY_WORDS.search(around)) or any(set(re.findall(r"[a-z]{5,}", quote)) & set(re.findall(r"[a-z]{5,}", n.lower())) for n in request.meta.get("needs", []))
            if about and named:
                return {"supported": True, "confidence": 0.9 if strong else 0.86, "reason": "The label sits under a heading that lists the hospital's priorities."}
            return {"supported": False, "confidence": 0.3, "reason": "Nothing around the label says the hospital names it as its own priority."}
        if about or any(c in around.lower() for c in domain["cues"]):
            return {"supported": True, "confidence": 0.93 if strong else 0.85, "reason": "The passage is about the domain, and the text around it fits the mechanism."}
        return {"supported": False, "confidence": 0.2, "reason": "The passage does not mention the domain."}

    _task_strong_look = _task_second_look

    def _task_argue(self, request: Request) -> dict:
        """The case against a code. The stand-in has three: the passage is a list of other organisations, the quote
        carries another domain's signal words and not this one's, or the mechanism's wording is not in the quote."""
        row, book = request.meta["row"], request.meta["codebook"]
        quote = row["quote"].lower()
        mine = next(d for d in book["domains"] if d["id"] == row["domain"])
        mechanisms = {m["id"]: m for m in book["mechanisms"]}
        if row.get("speaker") == "resource_list":
            return {"verdict": "wrong", "argument": "This is a list of other organisations. It does not say the hospital works with them or names the subject as a priority.", "domain": "none", "mechanism": "none"}
        if not any(c in quote for c in mine["cues"]):
            other = next((d for d in book["domains"] if any(c in quote for c in d["cues"])), None)
            if other:
                return {"verdict": "should_be", "argument": f"The quote does not mention {mine['name'].lower()}; its words are about {other['name'].lower()}.", "domain": other["id"], "mechanism": row["mechanism"]}
            return {"verdict": "wrong", "argument": f"The quote does not mention {mine['name'].lower()} or any other domain.", "domain": "none", "mechanism": "none"}
        if row["mechanism"] in ("partnership", "grant") and not any(c in quote for c in mechanisms[row["mechanism"]]["cues"]):
            return {"verdict": "should_be", "argument": "The quote names no partner and no funding to another organisation.", "domain": row["domain"],
                    "mechanism": "internal" if re.search(r"\bwill\b", quote) else "priority"}
        return {"verdict": "stands", "argument": "The quote names the subject and the wording fits the mechanism.", "domain": "none", "mechanism": "none"}

    def _task_reconsider(self, request: Request) -> dict:
        row, suggest, book = request.meta["row"], request.meta.get("suggest"), request.meta["codebook"]
        quote = row["quote"].lower()
        if request.meta.get("verdict") == "wrong":
            return {"decision": "withdraw", "reason": "The passage does not state a need or something the hospital does.", "domain": "none", "mechanism": "none"}
        if suggest:
            to = next(d for d in book["domains"] if d["id"] == suggest["domain"])
            if suggest["domain"] == row["domain"] or any(c in quote for c in to["cues"]):
                return {"decision": "change", "reason": "The reader is right about what the quote says.", **suggest}
        return {"decision": "keep", "reason": "The quote supports the code as it is.", "domain": "none", "mechanism": "none"}

    def _task_gap_check(self, request: Request) -> dict:
        """Search the pages for a sentence that says what the hospital will do about one need."""
        stems = {w[:6] for w in re.findall(r"[a-z]{4,}", request.meta["need"].lower())} - {"health", "access", "servic", "commun"}
        stems |= set(request.meta.get("also", []))     # the codebook's other names for the need
        none = {"found": "none", "page": 0, "quote": "", "actions": [], "partners": [], "resources": "", "resources_quote": "", "reason": ""}
        for no, text in request.meta["pages"]:
            for sentence, _ in split_units(text):
                low = sentence.lower()
                if " | " in sentence or not any(s in low for s in stems):
                    continue
                if NOT_ADDRESSED.search(low):
                    return {**none, "found": "declined", "page": no, "quote": sentence, "reason": sentence if REASON.search(sentence) else ""}
                if re.search(r"\bwill\b", low):
                    money = MONEY.search(sentence)
                    return {**none, "found": "plan", "page": no, "quote": sentence, "actions": [sentence], "partners": sorted(set(PARTNER.findall(sentence))),
                            "resources": money.group(0) if money else "", "resources_quote": sentence if money else ""}
        return none

    def _task_wording(self, request: Request) -> dict:
        """A fixed sentence, so the flow can be tested offline. A real model reads the rejected passages."""
        passages = request.meta.get("passages", [])
        ids = [p["id"] for p in passages]
        lists = sum(bool(re.search(r"resources|include the|available to", p.get("quote", ""), re.I)) for p in passages)
        if lists * 2 >= len(passages):
            return {"field": "exclude", "draft": "A passage that only lists other organisations, with no stated tie to the hospital.",
                    "reason": "The rejected passages are lists of community resources.", "based_on": ids}
        return {"field": "exclude", "draft": "A passage that mentions the subject in passing, without stating a need or something the hospital does.",
                "reason": "The rejected passages mention the subject without a need or an activity.", "based_on": ids}

    def _task_ask(self, request: Request) -> dict:
        """The stand-in does not understand language. It answers by counting the stored passages that match the
        domains, mechanisms and documents named in the question."""
        rows, question = request.meta.get("rows"), request.meta.get("question", "").lower()
        if not rows:
            return {"answer": "The offline stand-in cannot answer questions.", "table": {"head": [], "rows": []}, "quotes": [], "cannot_answer": True}
        said = lambda label, extra=(): any(w in question for w in [label.lower(), *extra])
        domains = sorted({r["domain"] for r in rows if said(r["domain"], [c for c in r.get("cues", []) if len(c) > 4])})
        mechanisms = sorted({r["mechanism"] for r in rows if said(r["mechanism"], MECHANISM_WORDS.get(r["mechanism_id"], ()))})
        doc = "IS" if re.search(r"strateg|plan\b", question) else "CHNA" if re.search(r"assessment|chna|needs? ", question) else ""
        match = [r for r in rows if (not domains or r["domain"] in domains) and (not mechanisms or r["mechanism"] in mechanisms)
                 and (not doc or r["document"] == doc)]
        note = " (Counted by the offline stand-in; in the live version an AI model reads the stored results and answers in its own words.)"
        if not (domains or mechanisms):
            top = Counter(r["domain"] for r in rows).most_common(8)
            return {"answer": "The stand-in can count passages for a domain or a kind of involvement named in the question. "
                              "None was recognised, so here is the number of accepted passages in each domain." + note,
                    "table": {"head": ["Domain", "Accepted passages"], "rows": [[d, str(n)] for d, n in top]}, "quotes": [], "cannot_answer": False}
        by_hospital = Counter(r["hospital"] for r in match)
        everyone = sorted({r["hospital"] for r in rows})
        about = " and ".join(filter(None, [", ".join(domains), ", ".join(m.lower() for m in mechanisms)]))
        where = {"IS": " in the implementation strategy", "CHNA": " in the needs assessment"}.get(doc, "")
        return {"answer": f"{len(by_hospital)} of {len(everyone)} hospitals have accepted passages about {about}{where}: {len(match)} passages in all." + note,
                "table": {"head": ["Hospital", "Passages"], "rows": [[h, str(by_hospital.get(h, 0))] for h in everyone]},
                "quotes": [{"hospital": r["hospital"], "document": r["document"], "page": str(r["page"]), "quote": r["quote"]} for r in match[:4]],
                "cannot_answer": False}

    def _task_page_read(self, request: Request) -> dict:
        """The stand-in cannot see. It recognises only the page pictures of the invented sample documents, listed
        in the file named by CT_STANDIN_READINGS; any other scanned page stays unread in a mock run."""
        known = _readings().get(hashlib.sha256(request.images[0]).hexdigest()) if request.images else None
        if known:
            return {"text": known["text"], "has_table": bool(known.get("has_table")), "has_figure": bool(known.get("has_figure")), "legible": True}
        return {"text": "", "has_table": False, "has_figure": False, "legible": False}

    def _task_concept_induction(self, request: Request) -> dict:
        themes = {
            "Transportation": r"transportation|\brides?\b|bus route",
            "Dental care": r"dental|dentist",
            "Language access": r"interpreter|language",
        }
        out, book = [], (request.meta.get("codebook") or {}).get("domains", [])
        for name, pattern in themes.items():
            ids = [p["id"] for p in request.meta["passages"] if re.search(pattern, p["text"], re.I)]
            if not ids:
                continue
            # The stand-in reads the whole codebook: a domain whose name, definition or list of what counts already names
            # the subject takes it as a change to that domain.
            near = next((d for d in book if re.search(pattern, " ".join([d.get("name", ""), d.get("definition", ""), d.get("include") or ""]), re.I)), None)
            if near:
                out.append({"kind": "change", "existing_domain": near["id"], "name": name, "definition": "",
                            "why_no_code_fits": f"{near['name']} already covers {name.lower()}, but its list of what counts does not name these passages.",
                            "addition": f"{name} named as a need or provided by the hospital.", "passage_ids": ids})
            else:
                out.append({"kind": "new", "existing_domain": "", "name": name, "definition": f"Community need or hospital activity about {name.lower()}.",
                            "why_no_code_fits": "No current domain names this subject, in its definition or in what counts.", "addition": "", "passage_ids": ids})
        return {"candidates": out}

    def _task_report(self, request: Request) -> dict:
        """The stand-in cannot write. It fills sentences with the report's own numbers, so the mock shows the whole report."""
        d = request.meta["data"]
        s, n = d["sample"], d["sample"]["hospitals"]
        pct = lambda a, b: f"{round(100 * a / b)}%" if b else "0%"
        docs = s["documents"]
        top = d["domains"][0] if d["domains"] else None
        gaps = [x for x in d["domains"] if x["gap"]]
        rel = d["reliability"]
        who = d["hospital"]["name"] if "hospital" in d else f"the {n} hospital{'s' if n != 1 else ''}"
        spend = sorted(d["spending"], key=lambda x: -x["total"])
        mech = list(d["mechanisms"].items())
        note = " (Written by the offline stand-in from the report's numbers. In the real platform the AI writes this text.)"
        pl = lambda k, word: f"{k} {word}{'' if k == 1 else 's'}"
        if "hospital" in d:
            have = [k.lower() for k, v in docs.items() if v]
            key = [
                f"The hospital's documents were read: {', '.join(have) if have else 'none'}.",
                f"{top['name']} is among the needs it names, with {len(d['domains'])} domains found in its documents." if top else "No need was found in its documents.",
                f"Of {pl(d['needs'], 'need')} it prioritised, {d['connected']} ({pct(d['connected'], d['needs'])}) were followed to a plan with resources stated.",
                f"{pl(len(gaps), 'domain')} named as a need did not appear in the strategy." if gaps else "Every domain named as a need also appears in the strategy.",
                f"{rel['reviewed']} of {pl(rel['passages'], 'passage')} were checked by a person, and {rel['automatic']} were accepted automatically after the checks.",
            ]
        else:
            key = [
                f"{pl(n, 'hospital')} {'were' if n != 1 else 'was'} read: {pl(docs.get('Community health needs assessment', 0), 'needs assessment')}, "
                f"{pl(docs.get('Implementation strategy', 0), 'implementation strategy').replace('strategys', 'strategies')} and {pl(docs.get('Form 990, Schedule H', 0), 'Schedule H filing')}.",
                f"{top['name']} was the domain named as a need most often, by {top['named']} of {pl(n, 'hospital')} ({pct(top['named'], n)})." if top else "No domain was named as a need.",
                f"Of {pl(d['needs'], 'need')} the hospitals prioritised, {d['connected']} ({pct(d['connected'], d['needs'])}) were followed to a plan with resources stated.",
                f"{pl(len(gaps), 'domain')} {'were' if len(gaps) != 1 else 'was'} named as a need by at least one hospital that did not plan for it." if gaps else "Every domain named as a need was also planned for.",
                f"{rel['reviewed']} of {pl(rel['passages'], 'passage')} were checked by a person, and {rel['automatic']} were accepted automatically after the checks.",
            ]
        sections = {
            "introduction": f"This report describes what {who} say in their community health needs assessments, implementation strategies and "
                            f"Schedule H filings. {s['pages_read']} of {s['pages']} pages were read and classified against codebook version {d['codebook_version']}.",
            "needs": (f"The domain named most often as a need was {top['name']}, by {top['named']} hospitals ({pct(top['named'], n)}). "
                      + (f"{len(d['voiced'])} need{'s were' if len(d['voiced']) != 1 else ' was'} voiced by residents but not adopted by the hospital." if d["voiced"] else "")) if top else "No need was found.",
            "plans": (f"Hospitals most often act on a need as follows: " + "; ".join(f"{k} in {v} passages" for k, v in mech[:3]) + ". "
                      f"{d['connected']} of {d['needs']} needs were connected from the assessment to a plan and to stated resources.") if mech else "No plan was found.",
            "actions": f"{d['prior']['reporting']} hospital{'s' if d['prior']['reporting'] != 1 else ''} reported what they did since the last assessment: "
                       f"{d['prior']['actions']} actions, {d['prior']['measured']} with a figure.",
            "spending": (f"{len(spend)} Schedule H categories were reported. The largest was {spend[0]['category'].lower()}, "
                         f"${spend[0]['total']:,} in net expense across {spend[0]['hospitals']} filing{'s' if spend[0]['hospitals'] != 1 else ''}.") if spend else "No Schedule H filing was available.",
            "variation": f"The hospitals are in {len(s['states'])} state{'s' if len(s['states']) != 1 else ''}; by setting: "
                         + ", ".join(f"{k} {v}" for k, v in s["settings"].items()) + ". With this few hospitals, differences between groups are not reported.",
            "reliability": f"{rel['to_a_person']} passages went to a person because the AI was unsure or a check failed; {rel['reviewed']} have been decided. "
                           f"In the blind check, reviewers chose the AI's code in {rel['blind']['accepted']['same']} of {rel['blind']['accepted']['n']} accepted passages, "
                           f"and found a finding in {rel['blind']['rejected']['found']} of {rel['blind']['rejected']['n']} rejected ones.",
            "limitations": f"{len(d['limits']['missing'])} hospital{'s are' if len(d['limits']['missing']) != 1 else ' is'} missing at least one document, "
                           f"and {d['limits']['waiting']} passages still wait for a person. The figures describe these hospitals only.",
            "discussion": "The documents show which needs hospitals name and how far each is followed into a plan and into spending. "
                          "More hospitals are needed before the shares can be read as national patterns.",
        }
        return {"key_findings": key, "executive_summary": " ".join(key) + note, "sections": sections}

    @staticmethod
    def _reword(quote: str) -> str:
        """Swap one word so the quote is no longer verbatim (a simulated paraphrase)."""
        words = quote.split()
        if len(words) < 6:
            return quote + " overall"
        i = int(hashlib.md5(quote.encode()).hexdigest(), 16) % (len(words) - 4) + 2
        words[i] = {"will": "plans to", "and": "as well as", "the": "its"}.get(words[i].lower(), words[i] + "s")
        return " ".join(words)
