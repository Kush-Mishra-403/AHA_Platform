"""The pipeline, written down once.

Every stage the pipeline runs is declared here. `pipeline.py` executes the
stages in this order, and the team reference's "Pipeline" page draws this same
list (exported with `python -m commonthread export`). A test checks that every
module named here exists, so the picture cannot drift from the code.

kind:    script = plain code, no model | model = a model call | human = a person
status:  runs   = implemented and exercised by the mock run in this repository
         adapter = the slot exists; an external tool must be plugged in before real use
"""
from __future__ import annotations

LANES = [
    {"id": "prepare", "name": "Prepare", "blurb": "Get every file into pages of trustworthy text, at no model cost.",
     "plain": "Sort the files, get the words off every page, and set aside the pages that are not worth reading."},
    {"id": "extract", "name": "Extract", "blurb": "Three tracks, one per document type.",
     "plain": "Read each kept page and write down what it says about needs, plans and dollars. Every item keeps its quote and its page."},
    {"id": "trust", "name": "Check and decide", "blurb": "Scripts check everything; people decide what the checks flag.",
     "plain": "Check that each quote really is on its page. Sure findings pass. Doubtful ones go to a person."},
    {"id": "learn", "name": "Learn", "blurb": "Reviewer decisions improve the next run.",
     "plain": "Use what the reviewers decided so that the next run needs less review."},
    {"id": "deliver", "name": "Deliver", "blurb": "One record, read by the hospital, the team and the report.",
     "plain": "Join the needs, the plans and the dollars into one record for each hospital."},
]

SAVINGS = [
    {"id": "S1", "name": "Skip pages with nothing to code", "note": "Blank, cover, contents and photo-only pages never reach a model."},
    {"id": "S2", "name": "Leave appendices out", "note": "Measured on the 419 CHNAs: total pages fall from 40,120 to 27,485 (31% fewer)."},
    {"id": "S3", "name": "Send text, not page images", "note": "Scanned pages are turned into text first; text costs far less than an image."},
    {"id": "S4", "name": "Read Schedule H by script", "note": "The form layout is fixed, so the line 7 table needs no model."},
    {"id": "S5", "name": "Prompt caching", "note": "Instructions and codebook are identical on every call and are re-read at a fraction of the price."},
    {"id": "S6", "name": "Batch service", "note": "Full runs are not urgent, so they go through the batch service at half price."},
    {"id": "S7", "name": "Saved answers", "note": "Each answer is stored under a fingerprint of its request; an unchanged page is never paid for twice."},
    {"id": "S8", "name": "Cheaper model for the meaning check", "note": "Scripts check every quote for free; only risky rows get a second opinion, from the cheapest model."},
    {"id": "S9", "name": "Re-code only what changed", "note": "A codebook change re-codes only the pages that mention the changed domain."},
    {"id": "S10", "name": "A cheap first reading", "note": "Optional. The cheapest model decides which pages have anything to classify; only those go to the main model."},
    {"id": "S11", "name": "Second looks only where they can help", "note": "A finding headed for a person is read again only with text it has not been read with: the part of a neighbouring page its section needs, or the strongest model."},
    {"id": "S12", "name": "A script before the model", "note": "A gap is searched for by a script first. The model is asked only about the pages the script points at, three at most."},
]

STAGES = [
    {
        "id": "intake", "n": 1, "lane": "prepare", "kind": "script", "status": "runs",
        "name": "Intake and registry", "module": "commonthread.stages.intake", "layer": "dedupe",
        "asks": "Which files do we have, and which hospital does each belong to?",
        "purpose": "Give every file one identity and link it to the hospital or hospitals it belongs to.",
        "inputs": ["Files in any format", "The sample list of hospitals"],
        "outputs": ["Document registry (hash, type, pages)", "Hospital-to-document links", "Duplicate groups"],
        "rules": [
            "Hash every file; byte-identical files are processed once and linked to every hospital that holds a copy.",
            "Read hospital and type from the file name (Sample_Hospital_TYPE); repair known naming slips.",
            "When the name does not say the type, decide it from the text (a Form 990 has a fixed first page).",
            "Documents and hospitals are many-to-many; a link table holds the relation.",
        ],
        "handles": [
            "86 groups of byte-identical files in the corpus",
            "50 hospitals whose CHNA and IS are the same file",
            "40 groups shared across hospitals (system 990s, joint CHNAs)",
            "14 misnamed files (wrong separator, missing prefix, year instead of type)",
            "Word, PowerPoint, HTML and Pages files (converted to text first)",
        ],
        "savings": [],
    },
    {
        "id": "text", "n": 2, "lane": "prepare", "kind": "script", "status": "runs",
        "name": "Text layer and OCR", "module": "commonthread.stages.pagereader", "layer": "ocr",
        "asks": "What are the exact words on each page?",
        "purpose": "Hold the exact words of every page, because every quote is checked against them.",
        "inputs": ["Registered documents"],
        "outputs": ["Page text", "Tables written out row by row", "A picture of every page", "A flag on pages whose text came from an image"],
        "rules": [
            "Use the PDF's own text layer when it exists; it is exact.",
            "A scanned page, or a page with little text beside charts or art, is read from its image by a vision model.",
            "Words read from an image are a transcription: their quotes are matched with tolerance, get a second reading and score lower.",
            "Tables are found by their ruling and written row by row, so a cell stays with its row.",
            "Normalise non-breaking spaces and soft hyphens (every Form 990 in the corpus has them).",
        ],
        "handles": [
            "21 image-only and 24 partly image-only CHNA/IS files (about 2,250 pages)",
            "Slides and designs exported as pictures",
            "Form 990 text with digits spaced out",
        ],
        "savings": ["S3"],
    },
    {
        "id": "anatomy", "n": 3, "lane": "prepare", "kind": "script", "status": "runs",
        "name": "Document anatomy", "module": "commonthread.stages.anatomy", "layer": "appendix_split",
        "asks": "Where does the report end and the appendix begin?",
        "purpose": "Find the parts of a document: the core report, the appendices, and each hospital's own section.",
        "inputs": ["Page text", "PDF bookmarks when present"],
        "outputs": ["Core report page range", "Appendix start page", "CHNA / IS split point", "Per-hospital sections"],
        "rules": [
            "Appendix start: the earliest bookmark or page heading that reads Appendix, Appendices or Attachment.",
            "Contents pages, running headers and in-text references such as 'see Appendix B' do not count.",
            "A combined CHNA + IS file is split where the implementation strategy chapter begins.",
            "A system-wide document is cut into a shared part and one section per hospital.",
            "When nothing is found, the whole file is kept. Keeping too much is the safe error.",
        ],
        "handles": [
            "A 784-page CHNA whose core report is 49 pages",
            "A 516-page system report covering 12 hospitals",
            "Hospital addenda placed after the appendix index",
            "Files with no appendix heading at all (120 of 419 CHNAs)",
        ],
        "savings": ["S2"],
    },
    {
        "id": "prechecks", "n": 4, "lane": "prepare", "kind": "script", "status": "runs",
        "name": "Page prechecks", "module": "commonthread.stages.prechecks", "layer": "prechecks",
        "asks": "Is there anything on this page worth reading?",
        "purpose": "Decide page by page whether there is anything to read, and write down why.",
        "inputs": ["Core report pages"],
        "outputs": ["KEEP or SKIP for every page, with a reason"],
        "rules": [
            "SKIP: blank pages, covers, contents pages, pages with almost no words.",
            "KEEP: everything else. When unsure, keep.",
            "Every skip is logged, so a reviewer can see what was left out.",
        ],
        "handles": ["Photo pages", "Divider pages", "Chart pages with a caption only"],
        "savings": ["S1"],
    },
    {
        "id": "chna", "n": 5, "lane": "extract", "kind": "model", "status": "runs",
        "name": "CHNA track: needs", "module": "commonthread.stages.coding", "layer": None,
        "asks": "What does the community need?",
        "purpose": "Read what the community needs and how the hospital ranked those needs.",
        "inputs": ["Kept CHNA pages", "Codebook", "Examples from past reviews"],
        "outputs": ["Ranked list of prioritised needs", "Findings: domain, mechanism, quote, page", "The six federal content items, each with a page"],
        "rules": [
            "One finding is one domain, one mechanism, one verbatim quote, one page.",
            "Code only what the page states; anything inferred is marked inferred.",
            "An umbrella priority is split into the domains its text names.",
            "Passages no domain covers are set aside for the codebook loop, not forced into a code.",
            "An activity also gets one activity type from the codebook: education, screening, treatment, financial assistance, grants or advocacy.",
            "A code is used only in the mechanisms the codebook defines for it, and the specific code is preferred to the general one.",
            "A need the community voices and the hospital does not adopt is left out, kept in a category of its own, or counted as a priority, as the team has set.",
            "The actions the document says were taken since the previous assessment are recorded, each with the result it reports.",
            "Optional: a cheap first reading sets aside the pages with nothing to classify.",
        ],
        "handles": ["Community members quoted (need, not hospital action)", "Resource directories (a listing is not a partnership)", "Staff-only programmes (out of scope)"],
        "savings": ["S5", "S6", "S7", "S10"],
    },
    {
        "id": "is", "n": 6, "lane": "extract", "kind": "model", "status": "runs",
        "name": "IS track: strategies", "module": "commonthread.stages.coding", "layer": None,
        "asks": "What will the hospital do about each need?",
        "purpose": "Read what the hospital commits to do about each need, with whom, and with what resources.",
        "inputs": ["Kept IS pages", "The hospital's prioritised needs", "Codebook"],
        "outputs": ["Strategies per need", "Mechanism: internal, partnership, grant funding", "Named partners", "Resources committed", "Needs not addressed, and the reason given"],
        "rules": [
            "Each strategy is tied to the need it answers.",
            "A need the hospital will not address must carry its stated reason; a missing reason is flagged. The reason is sorted into a kind: lack of resources, another organisation addresses it, outside the mission, lower priority, other.",
            "Resources are recorded only when the page states them (dollars, staff, space).",
        ],
        "handles": ["One file serving as both CHNA and IS", "Plans written as tables", "Joint plans for several hospitals"],
        "savings": ["S5", "S6", "S7"],
    },
    {
        "id": "scheduleh", "n": 7, "lane": "extract", "kind": "script", "status": "runs",
        "name": "Schedule H track: dollars", "module": "commonthread.stages.schedule_h", "layer": None,
        "asks": "What did the hospital report spending?",
        "purpose": "Read the community benefit table on Form 990 Schedule H, Part I, line 7.",
        "inputs": ["Form 990 text, or the IRS e-file record for the same filing"],
        "outputs": ["Rows 7a to 7k with six columns each", "A reconcile result", "A flag when the filing covers several hospitals"],
        "rules": [
            "The table has fixed rows: financial assistance, Medicaid, other means-tested programmes, community health improvement, health professions education, subsidised services, research, cash and in-kind contributions.",
            "Totals must reconcile: 7d = a + b + c, 7j = e + f + g + h + i, 7k = d + j.",
            "A table that does not reconcile goes to a person. A model is used only when the script cannot read the page.",
            "Figures belong to the filing organisation. They are never divided among its hospitals.",
        ],
        "handles": ["Group filings covering 2 to 43 facilities", "22 filings saved under several hospitals", "4 filings with no Schedule H"],
        "savings": ["S4"],
    },
    {
        "id": "verify", "n": 8, "lane": "trust", "kind": "script", "status": "runs",
        "name": "Verify", "module": "commonthread.stages.verify", "layer": "verify",
        "asks": "Is each quote really on the page it names?",
        "purpose": "Check every finding against its source before anyone relies on it.",
        "inputs": ["Findings", "Page text"],
        "outputs": ["A check result on every finding: exact, normalised, tolerant, wrong page, or not found"],
        "rules": [
            "Search for the quote on its page after evening out spaces, quote marks, dashes and line-break hyphens.",
            "A quote found on a different page is reported with that page.",
            "A quote that is not in the document is the signature of a model making things up; it can never be auto-accepted.",
            "Quotes over the word limit and duplicate findings are flagged.",
            "Risky rows only: a cheaper model is asked whether the quote really supports the code.",
            "Optional, in place of that second reading: a stronger model argues against the code and may propose another. The first model then changes its code, withdraws it, or keeps it, and only a code still in dispute goes to a person.",
        ],
        "handles": ["Paraphrased quotes", "Quotes stitched from two places", "OCR spelling noise"],
        "savings": ["S8"],
    },
    {
        "id": "routing", "n": 9, "lane": "trust", "kind": "script", "status": "runs",
        "name": "Confidence and routing", "module": "commonthread.stages.routing", "layer": "routing",
        "asks": "Which findings does a person need to look at?",
        "purpose": "Decide which findings a person must look at.",
        "inputs": ["Findings with check results"],
        "outputs": ["Auto-accepted findings", "Review queue", "Audit sample"],
        "rules": [
            "A score combines the model's own confidence, the quote check, the inferred flag and whether the page was OCR.",
            "At or above the threshold for its domain: accepted. Below: review queue.",
            "A random sample of accepted findings is audited anyway, so the accepted set has a measured error rate.",
            "Thresholds are set per domain from review history, not guessed.",
            "A quote of a few words is a label: it is accepted automatically only when it names one of the hospital's own priorities.",
            "A finding headed for a person is read once more where there is something new to read it with: the part of the page before or after that its section needs (one page each way, further back only when the section runs over several pages), or the strongest model. If that reading lifts the score over the bar the finding is accepted; if not it goes to the person, marked.",
            "The audit share of a domain follows its audits: half the usual share after five clean ones, double for each error. Where two models agreed, at least one accepted finding is always audited.",
        ],
        "handles": ["Overconfident models (the quote check outranks stated confidence)", "Domains the model is weak on", "A list or a sentence that starts on one page and ends on the next"],
        "savings": ["S11"],
    },
    {
        "id": "review", "n": 10, "lane": "trust", "kind": "human", "status": "runs",
        "name": "Human review", "module": "commonthread.stages.feedback", "layer": None,
        "asks": "Is this finding right?",
        "purpose": "A person accepts, edits or rejects each flagged finding beside its page.",
        "inputs": ["Review queue", "Audit sample"],
        "outputs": ["Decisions with reviewer, time and note"],
        "rules": [
            "The page and the quote are shown side by side; nothing is decided from the finding alone.",
            "Gold-set hospitals are coded by two people; disagreements are adjudicated.",
            "Every decision is kept, including rejected ones.",
        ],
        "handles": ["Reviewer disagreement", "Findings the model missed (a reviewer can add one)"],
        "savings": [],
    },
    {
        "id": "learning", "n": 11, "lane": "learn", "kind": "script", "status": "runs",
        "name": "Learning loop", "module": "commonthread.stages.feedback", "layer": "learning",
        "asks": "What did the reviewers' decisions teach us?",
        "purpose": "Turn reviewer decisions into a better next run. This is the feedback loop discussed on 20 Nov.",
        "inputs": ["Review decisions"],
        "outputs": ["Example bank", "Per-domain thresholds", "Accuracy by domain", "Held-out test set"],
        "rules": [
            "Accepted and corrected findings become worked examples shown to the model for that domain.",
            "Thresholds move so that auto-accepted findings meet the target precision.",
            "A fixed share of decisions is held out and never used for tuning; accuracy is reported on it.",
            "No model is retrained. The loop changes examples, thresholds and codebook wording only.",
        ],
        "handles": ["Drift when a new model version is adopted (the held-out set re-measures it)"],
        "savings": [],
    },
    {
        "id": "codebook", "n": 12, "lane": "learn", "kind": "model", "status": "runs",
        "name": "Codebook loop", "module": "commonthread.stages.codebook_loop", "layer": "codebook_loop",
        "asks": "Is something missing from our definitions?",
        "purpose": "Find themes the codebook does not cover and let people decide whether they become domains.",
        "inputs": ["Passages set aside as uncovered", "Current codebook"],
        "outputs": ["Candidate domains with definition and supporting passages", "A new codebook version when a person approves"],
        "rules": [
            "Start from the codes the team already uses; the model only proposes additions.",
            "Nothing enters the codebook without a person saving a new version.",
            "After a change, only pages that mention the changed domain are re-coded.",
            "For the report, codes will roll up into a short list of categories. That list waits for the team's starting categories.",
        ],
        "handles": ["Childcare, telehealth, elder care and care capacity (gaps seen in the pilot)"],
        "savings": ["S9"],
    },
    {
        "id": "linkage", "n": 13, "lane": "deliver", "kind": "script", "status": "runs",
        "name": "Link need to strategy to resources", "module": "commonthread.stages.linkage", "layer": None,
        "asks": "Does each need lead to a plan and to resources?",
        "purpose": "Follow each need through the documents and say where the thread stops.",
        "inputs": ["Needs (CHNA)", "Strategies and resources (IS)", "Schedule H table"],
        "outputs": ["One thread per need: named, planned, resourced", "Gaps", "The federal content checklist"],
        "rules": [
            "A need is connected when a strategy answers it and resources are stated.",
            "A need with no strategy is a gap unless the hospital gave a reason.",
            "Before a gap is reported, the strategy is searched for that one need: by a script, and by the model only on the pages the script points at. The thread records how the gap was checked.",
            "Schedule H dollars are reported beside the threads, by IRS category. They are not split by need, because the form does not report them that way.",
        ],
        "handles": ["IS written for an earlier CHNA cycle", "Needs renamed between the two documents", "A plan stated in running text or in an appendix"],
        "savings": ["S12"],
    },
    {
        "id": "store", "n": 14, "lane": "deliver", "kind": "script", "status": "runs",
        "name": "Record and outputs", "module": "commonthread.pipeline", "layer": None,
        "asks": "Where does the finished record go?",
        "purpose": "Write one record that every screen and every report figure reads.",
        "inputs": ["Everything above"],
        "outputs": ["Hospital profile", "Codes applied: one line per document, domain and mechanism, in the pilot sheet's columns",
                    "Gaps observed: the suggested domains, in the pilot sheet's columns", "National tables", "Report figures", "Run manifest"],
        "rules": [
            "Every number links back to a quote on a page or a line on a form.",
            "Every row carries the codebook version, the prompt version and the model that produced it.",
            "Sampling weights are applied when hospital results are combined into national figures.",
        ],
        "handles": ["Strata sampled at different rates", "Hospitals with one or two of the three documents"],
        "savings": [],
    },
]

CONTROL = {
    "id": "control", "name": "Control", "module": "commonthread.ledger",
    "purpose": "Runs above every stage.",
    "parts": [
        {"name": "Model gateway", "note": "One interface for every model provider. A stage asks for a task; settings decide which provider and model answer."},
        {"name": "Budget guard", "note": "Estimates the cost of a run before it starts and stops when the monthly budget would be passed. Paid calls are off by default."},
        {"name": "Saved answers", "note": "A fingerprint of each request is the key; a repeat is served from disk."},
        {"name": "Batches", "note": "The classifying calls of a run can be held, sent together at half price, and stored as saved answers when they come back; the run then goes on from them."},
        {"name": "Repeat runs", "note": "A salt makes the same page count as a new request, so it can be classified several times to see which findings hold."},
        {"name": "Run manifest", "note": "Codebook, prompt and model versions, pages sent and skipped, tokens and dollars."},
    ],
}

# Order of flow. A pair is (from, to); loops go back up the list.
EDGES = [
    ("intake", "text"), ("text", "anatomy"), ("anatomy", "prechecks"),
    ("prechecks", "chna"), ("prechecks", "is"), ("text", "scheduleh"),
    ("chna", "verify"), ("is", "verify"), ("scheduleh", "verify"),
    ("verify", "routing"), ("routing", "review"), ("routing", "linkage"), ("review", "linkage"),
    ("review", "learning"), ("learning", "chna"), ("learning", "is"), ("learning", "routing"),
    ("chna", "codebook"), ("is", "codebook"), ("codebook", "chna"), ("codebook", "is"),
    ("linkage", "store"),
]
LOOPS = {("learning", "chna"), ("learning", "is"), ("learning", "routing"), ("codebook", "chna"), ("codebook", "is")}


def export() -> dict:
    """The spec as plain data, for the platform and the docs."""
    return {
        "lanes": LANES,
        "stages": STAGES,
        "control": CONTROL,
        "savings": SAVINGS,
        "edges": [{"from": a, "to": b, "loop": (a, b) in LOOPS} for a, b in EDGES],
    }
