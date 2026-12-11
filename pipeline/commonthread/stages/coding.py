"""Stages 5 and 6. The CHNA and IS tracks: build the prompt from the codebook, ask the model,
collect findings. The codebook is data, so adding a domain changes the prompt and the schema
with no code change."""
from __future__ import annotations

import re

INSTRUCTIONS = """You are coding a U.S. nonprofit hospital's public community benefit document.
Return JSON only, matching the schema.

A finding is one domain, in one mechanism, supported by one verbatim quote.

What counts as a finding
Record a finding only if a careful human coder reading this page would record it: the page states a
community need that the hospital treats as a priority, or it describes something the hospital does,
funds, or does with a named partner. Leave out background statistics, descriptions of methods, lists
of contents and passing mentions. A page may have no findings.

Rules
1. Quote exactly. Copy the words as they appear on the page, at most {limit} words, no ellipses, no stitching.
2. Code only what the text states. If the mechanism is not stated, set inferred to true and say why in note.
3. {community}
4. A list of community organisations is not a partnership unless the text says the hospital works with them.
5. Split an umbrella priority into the domains its text names.
6. Programmes for the hospital's own staff are out of scope.
7. If a passage is about community need or hospital activity and no domain fits, put it in uncovered. Do not force a code.
8. confidence is your probability, from 0 to 1, that an expert coder would confirm this finding. The expert
   understands what each code is meant to capture and reads the whole page. Confirming means agreeing on all
   three: the domain, the mechanism, and that the quote carries that meaning.

   Read for meaning, never for matching words.
   - The same meaning in different words counts fully. "Our nurses visit homebound seniors every week" is
     home-based elder care, though it uses none of the codebook's words.
   - The same words with a different meaning do not count. "Cancer awareness posts on social media" mentions
     cancer, but its meaning is promotion, not screening.
   - The codebook's definitions, inclusions and exclusions describe intent; they are not keyword lists. Ask
     what the code is for, then decide whether this passage is an instance of that.

   Work through four steps before giving a number.
   1. Understand. In one plain sentence, say what the passage means: who does what, for whom, and why. Use the
      page around it: the heading, the sentences before and after, and whether it sits in a list of
      priorities, a strategy table, a description of methods or a set of statistics.
   2. Fit to the code's purpose. Core: exactly what the code exists to capture. Edge: related, but a reasonable
      coder could place it elsewhere. Outside: about something else.
   3. Mechanism, from the relationship described, not the verb used. The hospital runs it; it works with
      others, named or described (a contract, an agreement or a jointly run programme counts); it gives money;
      or it names the need as its own priority. A plan or commitment to act counts as acting.
   4. Weigh. Name the strongest reading against the finding and judge how likely it is. Your confidence is how
      much of the reasonable doubt is left.

   Anchors. Each is defined by meaning; every value in between is allowed.
   1.0  The meaning is unmistakable, core to the code, the mechanism clear from the passage; no reasonable
        expert would disagree. Example: the hospital gave $250,000 to the county transit agency for free rides to medical appointments -> transportation, funded.
   0.85 Clear and core; one minor point an expert could raise but would almost certainly still confirm.
        Example: "Smoke-free Families classes began in March", with the hospital as the provider clear only from the section heading -> tobacco, hospital runs it.
   0.7  Probably right; the meaning is clear but the fit is near the edge of the code, or the mechanism has to
        be read from context. Example: weekly rides for dialysis patients from outlying towns -> rural health, when the page never says the towns are rural.
   0.5  A genuine toss-up; two reasonable readings are about equally likely. Example: a "community health partnership" whose purpose could be one of two codes.
   0.3  Probably not; the text touches the subject but its meaning is mainly something else. Example: a paragraph explaining how the flu spreads -> vaccine.
   0.1  Almost certainly not; a link only by stretching the meaning. Example: the county's uninsured rate rose to 14 percent -> a priority the hospital set for safety-net care.
   0.0  Certainly not this finding: the passage is not about what the code captures, or it is not the hospital
        speaking or acting. Example: a list of the hospital's board members -> housing.

   Calibration. Of 100 findings you score 0.8, about 80 should be confirmed by the expert. Use the full range
   and any value in it; do not cluster on a few favourite numbers. Do not hold back from 1.0 or 0.0 when the
   meaning is truly clear. Importance and topic do not change the score, only how likely the finding is correct.

   Reporting. Record a finding only when confidence is 0.5 or more. Below that, leave it out; if the passage is
   about community need or hospital activity that no code fits, put it in uncovered. For every finding give
   meaning (one sentence, your own words), fit (core, edge or outside, and why, in one line about the code's
   purpose), against (the strongest reading against it, or "none") and confidence.
9. One finding for each domain and mechanism on a page. Choose the single best quote. Do not repeat a quote.
10. A context block may come before the page. It lists the needs this hospital prioritised, taken from its
    own documents. Where the hospital itself discusses one of those needs, it is naming a priority, and that
    is stated, not inferred, including when an umbrella priority is split into its domains. Never quote from
    the context block.
11. inferred is for a hospital activity whose mechanism the page leaves unclear, for example a programme
    described without saying who runs it. It is not a way to report something you doubt is a finding.
12. activity is the one activity type that fits what the hospital does in the quote. Use none when the finding
    only names a priority, or when no type fits.
13. A domain is used only in the mechanisms listed for it. When two domains fit and one is a more specific case
    of the other, use the specific one."""

# Rule 3 has three wordings, one for each way the team may treat a need voiced by the community and not adopted.
COMMUNITY_RULE = {
    "leave_out": """Report what the hospital says, decides or does. What survey respondents, focus groups or key informants
   said is input to the assessment, not a finding: leave it out, unless the page says the hospital adopted
   it as a priority, in which case the hospital is speaking. Set speaker accordingly.""",
    "report": """Report what the hospital says, decides or does. A need that survey respondents, focus groups or key
   informants voice is also recorded, once for each domain, with mechanism priority and speaker community.
   If the page says the hospital adopted it as a priority, the hospital is speaking: set speaker to hospital.""",
}
COMMUNITY_MODES = ("leave_out", "own_category", "priority")

MIN_CONFIDENCE = 0.5      # rule 8: the model is told not to report below this; a script enforces it

PAGE_TEXT_MARK = "=== PAGE TEXT ==="


def page_context(doc_type: str, facts: dict) -> str:
    """What the model is told about the hospital before each page: its own priority list."""
    needs = [n["label"] for n in sorted(facts.get("CHNA", {}).get("needs", []), key=lambda n: n.get("rank", 0))]
    planned = [s["need"] for s in facts.get("IS", {}).get("strategies", [])] if doc_type == "IS" else []
    lines = []
    if needs:
        lines.append("Needs this hospital prioritised in its needs assessment: " + "; ".join(needs) + ".")
    if planned:
        lines.append("Needs its implementation strategy plans for: " + "; ".join(planned) + ".")
    return "\n".join(lines)


def _sentence(text: str) -> str:
    text = (text or "").strip()
    return text if not text or text[-1] in ".!?" else text + "."


_OPENING = re.compile(r"^the hospital or health system\s+", re.I)


def domain_line(d: dict) -> str:
    """One domain as the model reads it: the definition a person wrote, what counts, what does not, and, where
    the codebook has them, its definition in each mechanism (without the opening words they all share)."""
    line = f"- {d['id']}: {d['name']}. {_sentence(d['definition'])}"
    if d.get("include"):
        line += f" Counts: {_sentence(d['include'])}"
    if d.get("exclude"):
        line += f" Does not count: {_sentence(d['exclude'])}"
    if d.get("by_mechanism"):
        line += " By mechanism: " + " ".join(f"{m} = {_sentence(_OPENING.sub('', text))}" for m, text in d["by_mechanism"].items())
    if d.get("mechanisms"):
        line += f" Mechanisms for this domain: {', '.join(d['mechanisms'])} only."
    return line


def activity_line(a: dict) -> str:
    line = f"- {a['id']}: {a['name']}. {_sentence(a['definition'])}"
    if a.get("examples"):
        line += f" For example: {_sentence('; '.join(a['examples'][:3]))}"
    return line


def mechanism_line(m: dict) -> str:
    line = f"- {m['id']}: {m['name']}. {_sentence(m['definition'])}"
    wording = m.get("evidence") or ", ".join(m.get("cues", [])[:4])
    if wording:
        line += f" Typical wording: {_sentence(wording)}"
    if m.get("not"):
        line += f" Does not count: {_sentence(m['not'])}"
    return line


def build_system(codebook: dict, examples: dict | None = None, quote_word_limit: int = 40, community: str = "leave_out") -> str:
    """Instructions + codebook + worked examples. Identical for every page, so it is cached.

    Two things a person does reach the model through this text: a definition edited by hand
    (the Domains and Mechanisms lines) and a decision made in review (the examples)."""
    rule = COMMUNITY_RULE["leave_out" if community == "leave_out" else "report"]
    parts = [INSTRUCTIONS.format(limit=quote_word_limit, community=rule), "", f"Codebook version {codebook['version']}", "", "Domains"]
    parts += [domain_line(d) for d in codebook["domains"]]
    parts += ["", "Mechanisms"]
    parts += [mechanism_line(m) for m in codebook["mechanisms"]]
    if codebook.get("activities"):
        parts += ["", "Activity types"]
        parts += [activity_line(a) for a in codebook["activities"]]
    if examples:
        parts += ["", "Examples decided by reviewers"]
        for domain_id in sorted(examples):
            for ex in examples[domain_id]:
                verdict = "correct" if ex["accepted"] else "wrong"
                parts.append(f"- [{domain_id} / {ex['mechanism']}] \"{ex['quote']}\" -> {verdict}. {ex.get('note', '')}".rstrip())
    return "\n".join(parts)


def coding_schema(codebook: dict) -> dict:
    """Allowed values come from the codebook, so the model cannot invent a domain."""
    return {
        "type": "object", "additionalProperties": False, "required": ["rows", "uncovered", "page_summary"],
        "properties": {
            "rows": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["domain", "mechanism", "quote", "speaker", "activity", "inferred", "confidence", "note", "meaning", "fit", "against"],
                "properties": {
                    "domain": {"type": "string", "enum": [d["id"] for d in codebook["domains"]]},
                    "mechanism": {"type": "string", "enum": [m["id"] for m in codebook["mechanisms"]]},
                    "quote": {"type": "string"},
                    "speaker": {"type": "string", "enum": ["hospital", "community", "resource_list", "other"]},
                    "activity": {"type": "string", "enum": [a["id"] for a in codebook.get("activities", [])] + ["none"]},
                    "inferred": {"type": "boolean"},
                    "confidence": {"type": "number"},
                    "note": {"type": "string"},
                    "meaning": {"type": "string"},
                    "fit": {"type": "string"},
                    "against": {"type": "string"},
                }}},
            "uncovered": {"type": "array", "items": {"type": "string"}},
            "page_summary": {"type": "string"},
        },
    }


def _obj(required: dict, **more) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(required), "properties": {**required, **more}}


_S, _I = {"type": "string"}, {"type": "integer"}
# Why a hospital says it will not address a need. The kinds the federal rule itself gives as examples, and two more.
REASON_TYPES = {
    "resources": "Lack of resources",
    "others": "Another organisation already addresses it",
    "mission": "Outside the hospital's mission or expertise",
    "lower_priority": "Lower priority than other needs",
    "other": "Another reason",
    "none": "No reason given",
}
ELEMENT_IDS = ["community", "process", "input", "needs", "resources", "evaluation"]
FACTS_SCHEMA = _obj({
    "hospital": _obj({"name": _S, "city": _S, "state": _S}),
    "needs": {"type": "array", "items": _obj({"rank": _I, "label": _S, "page": _I, "quote": _S})},
    "prior_actions": {"type": "array", "items": _obj({"need": _S, "action": _S, "result": _S, "page": _I})},
    "elements": {"type": "array", "items": _obj({"id": {"type": "string", "enum": ELEMENT_IDS}, "page": _I})},
    "strategies": {"type": "array", "items": _obj({
        "need": _S, "page": _I, "actions": {"type": "array", "items": _S}, "partners": {"type": "array", "items": _S},
        "resources": _S, "resources_quote": _S})},
    "not_addressed": {"type": "array", "items": _obj({"need": _S, "page": _I, "quote": _S, "reason": _S,
                                                       "reason_type": {"type": "string", "enum": list(REASON_TYPES)}})},
})

FACTS_SYSTEM = """You are reading one public community benefit document of a U.S. nonprofit hospital.
The text is given page by page, each page starting with [page N]. Return JSON only, matching the schema.
Use only what the text states. Copy quotes exactly. Give the page where each item appears.

hospital: the name of the hospital the document is about, its city, and its state as a two-letter code.
Use an empty string for anything the document does not say. If the document covers several hospitals,
give the name of the health system.

The first line of the text says how the file was filed: as the needs assessment, or as the implementation
strategy. Read it as that, even if it is a short summary or also contains the other document.

Read as a community health needs assessment (CHNA):
- needs: the significant health needs the hospital itself prioritised, in the hospital's own order (rank 1 first).
  label is the hospital's name for the need; quote is the sentence or heading that names it as a priority.
  Do not list needs that were only mentioned by residents or in data and were not prioritised.
- elements: for each of these that the document contains, the page where it starts.
  community = the community served is defined; process = the process and methods of the assessment;
  input = how community input was gathered; needs = the prioritised significant health needs;
  resources = resources potentially available to address the needs; evaluation = evaluation of the impact
  of actions taken since the previous CHNA.
- prior_actions: from the evaluation of the impact of actions taken since the previous CHNA, one item per action
  the hospital reports it took. need is the earlier priority the action was for; action is the sentence that
  says what was done, copied exactly; result is the outcome or number the document reports for it, copied
  exactly, or an empty string if none is given. An empty list if the document has no such evaluation.
- strategies and not_addressed: empty lists.

Read as an implementation strategy (also called CHIP or improvement plan):
- strategies: one item per need the hospital plans to address. need is its name; actions are up to three
  sentences, copied exactly, saying what the hospital will do; partners are the outside organisations named
  for that need; resources is what the hospital says it will commit to that need, in a few of the document's
  own words. Resources count with or without a dollar amount, and when they are part of an action sentence:
  funding, grants, in-kind support, staff, facilities, equipment, programmes it will pay for. A statement that
  covers every need (for example one sentence committing funding and staff to the whole plan) counts for each
  need. Use an empty string only if nothing of the kind is stated. resources_quote is the sentence that states
  them, copied exactly, or an empty string.
- not_addressed: one item per need the hospital says it will not address. reason is the reason given,
  copied exactly, or an empty string if no reason is given. reason_type is the kind of reason: resources
  (it lacks the money, staff or capacity), others (another organisation already addresses the need), mission
  (outside the hospital's mission or expertise), lower_priority (other needs were ranked higher), other, or
  none when no reason is given.
- needs, elements and prior_actions: empty lists."""


GATE_SYSTEM = ("You sort pages of a U.S. nonprofit hospital's community benefit document before they are coded. "
               "codable is true if the page states a community health need that the hospital, or the community it "
               "consulted, raises, or describes something the hospital does, funds, plans or does with a partner. "
               "It is false for a cover, a contents list, methods, background statistics with no stated need, survey "
               "forms and reference lists. When in doubt, answer true. JSON only.")
GATE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["codable"], "properties": {"codable": {"type": "boolean"}}}


def gate_pages(doc: dict, gateway, codebook: dict, progress=None) -> list[int]:
    """The cheap first reading: which kept pages have nothing to code. One small call per page."""
    kept = [p for p in doc["pages"] if p["decision"] == "KEEP"]
    empty = []
    for n, p in enumerate(kept):
        if progress:
            progress(n, len(kept))
        answer = gateway.call("page_gate", GATE_SYSTEM, p["text"], GATE_SCHEMA, meta={"page": p["no"], "codebook": codebook})
        if answer.data.get("codable") is False:
            empty.append(p["no"])
    return empty


def code_document(doc: dict, gateway, codebook: dict, settings: dict, examples: dict | None = None, context: str = "",
                  progress=None, only: set | None = None) -> dict:
    """Code the kept pages of one document. mode=page: one call per page. mode=document: one call.
    `context` is the hospital's own priority list; it goes before the page, after the cached instructions."""
    limit = settings["review"]["quote_word_limit"]
    features = settings.get("features", {})
    system = build_system(codebook, examples, limit, features.get("community_needs", "leave_out"))
    schema = coding_schema(codebook)
    kept = [p for p in doc["pages"] if p["decision"] == "KEEP" and not p.get("gated") and (only is None or p["no"] in only)]
    findings, uncovered, dropped = [], [], []

    def run(text: str, page_no: int | None):
        user = f"CONTEXT (do not quote from this block)\n{context}\n\n{PAGE_TEXT_MARK}\n{text}" if context else text
        response = gateway.call("coding", system, user, schema,
                                meta={"codebook": codebook, "quote_word_limit": limit, "doc_type": doc["doc_type"],
                                      "community": features.get("community_needs", "leave_out")})
        for i, row in enumerate(response.data.get("rows", [])):
            if row.get("confidence", 0) < MIN_CONFIDENCE:
                dropped.append({"page": page_no, "doc_type": doc["doc_type"], "domain": row.get("domain"), "mechanism": row.get("mechanism"),
                                "quote": row.get("quote", ""), "confidence": row.get("confidence"), "model": response.model})
                continue
            findings.append({**row, "id": f"{doc['doc_type']}-p{page_no or 0}-{len(findings) + 1}",
                             "doc_type": doc["doc_type"], "page": page_no, "model": response.model,
                             "codebook_version": codebook["version"]})
        for text in response.data.get("uncovered", []):
            uncovered.append({"id": f"{doc['doc_type']}-u{len(uncovered) + 1}", "doc_type": doc["doc_type"],
                              "page": page_no, "text": text})

    if settings["mode"] == "document":
        run("\n\n".join(p["text"] for p in kept), None)     # the verify stage finds each quote's page
    else:
        for n, p in enumerate(kept):
            if progress:
                progress(n, len(kept))
            run(p["text"], p["no"])
    return {"findings": findings, "uncovered": uncovered, "dropped": dropped}


def extract_facts(doc: dict, gateway, as_type: str | None = None) -> dict:
    """Document-level facts: ranked needs and federal content items (CHNA); strategies, resources
    and needs not addressed (IS). as_type tells the model which of the two to read a combined file as."""
    kept = [(p["no"], p["text"]) for p in doc["pages"] if p["decision"] == "KEEP"]
    filed = as_type or doc["doc_type"]
    user = (f"This file was filed as the hospital's {'implementation strategy' if filed == 'IS' else 'community health needs assessment'}.\n\n"
            + "\n\n".join(f"[page {no}]\n{text}" for no, text in kept))
    response = gateway.call("document_facts", FACTS_SYSTEM, user, FACTS_SCHEMA,
                            meta={"pages": kept, "doc_type": filed})
    data = {"hospital": {}, "needs": [], "elements": {}, "strategies": [], "not_addressed": [], "prior_actions": [], **response.data}
    if isinstance(data["elements"], list):                 # a real model returns a list; the record keeps a mapping
        data["elements"] = {e["id"]: {"page": e["page"]} for e in data["elements"]}
    return data
