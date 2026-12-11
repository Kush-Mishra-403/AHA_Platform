"""Tests run offline on synthetic text. No model API is called and no real hospital document is read."""
import importlib
import json

import pytest

from commonthread import spec
from commonthread.cli import DATA_DIRS, cost_export, demo_run
from commonthread.pipeline import RIVERBEND, load_sample, run_packet
from commonthread.config import SAMPLES_DIR, load_all
from commonthread.cost import per_page, project_plan
from commonthread.ledger import BudgetError, Gateway
from commonthread.stages import anatomy, coding, feedback, intake, prechecks, routing, schedule_h, verify

SAMPLES = SAMPLES_DIR / "riverbend"


# -- spec: the picture cannot drift from the code ------------------------------------------
def test_every_stage_names_a_real_module():
    for stage in spec.STAGES:
        importlib.import_module(stage["module"])
    importlib.import_module(spec.CONTROL["module"])


def test_spec_is_consistent():
    ids = [s["id"] for s in spec.STAGES]
    assert len(ids) == len(set(ids)) and [s["n"] for s in spec.STAGES] == list(range(1, len(ids) + 1))
    assert all(a in ids and b in ids for a, b in spec.EDGES)
    saving_ids = {s["id"] for s in spec.SAVINGS}
    assert all(set(s["savings"]) <= saving_ids for s in spec.STAGES)
    settings, _, _ = load_all()
    assert {s["layer"] for s in spec.STAGES if s["layer"]} == set(settings["layers"])


def test_platform_data_matches_the_code():
    """If this fails, run `python -m commonthread export`."""
    if not all((d / "pipeline_spec.json").exists() for d in DATA_DIRS):
        pytest.skip("data not exported yet")
    _, codebook, cost_model = load_all()
    for folder in DATA_DIRS:                      # the platform and the team reference each keep a copy
        read = lambda name: json.loads((folder / name).read_text(encoding="utf-8"))
        assert read("pipeline_spec.json") == json.loads(json.dumps(spec.export()))
        assert read("cost_derived.json") == json.loads(json.dumps(cost_export(cost_model)))
        assert read("codebook.json") == codebook


# -- intake -----------------------------------------------------------------------------
@pytest.mark.parametrize("name,folder,hospital,doc_type", [
    ("1_9_CHNA.pdf", "1", "1_9", "CHNA"),
    (" 4_83_IS.pdf", "4", "4_83", "IS"),            # leading space
    ("4_136-IS.pdf", "4", "4_136", "IS"),           # hyphen
    ("4_239_IS.PDF", "4", "4_239", "IS"),           # upper-case extension
    ("4_274_ISpdf.pdf", "4", "4_274", "IS"),        # "ISpdf"
    ("2_58_CHNA_.pdf", "2", "2_58", "CHNA"),        # trailing underscore
    ("117_990.pdf", "6", "6_117", "990"),           # sample prefix missing
    ("9_405_990.pdf", "6", "6_405", "990"),         # prefix disagrees with folder
    ("1_81_2024.pdf", "1", "1_81", None),           # year instead of type
])
def test_naming_slips_seen_in_the_corpus(name, folder, hospital, doc_type):
    parsed = intake.parse_name(name, folder)
    assert (parsed["hospital_id"], parsed["doc_type"]) == (hospital, doc_type)


def test_type_is_read_from_text_when_the_name_does_not_say():
    assert intake.infer_type("Form 990 Return of Organization Exempt From Income Tax") == "990"
    assert intake.infer_type("2025 Community Health Needs Assessment") == "CHNA"
    assert intake.infer_type("Implementation Strategy 2026-2028") == "IS"


def test_identical_files_become_one_document_with_two_links():
    same = b"one combined report"
    reg = intake.build_registry([
        {"name": "5_132_CHNA.pdf", "folder_sample": "5", "data": same},
        {"name": "5_132_IS.pdf", "folder_sample": "5", "data": same},
        {"name": "5_132_990.pdf", "folder_sample": "5", "data": b"tax form"},
    ])
    assert len(reg["documents"]) == 2 and len(reg["links"]) == 3
    assert next(d for d in reg["documents"] if len(d["files"]) == 2)["combined_chna_is"]


# -- anatomy ------------------------------------------------------------------------------
def _doc(n, special):
    return [special.get(i, f"Section text for page {i}.\n" + "Body sentence about the community. " * 12) for i in range(1, n + 1)]


def test_appendix_heading_is_found():
    pages = _doc(30, {21: "Appendix A: Survey Instrument\nQuestion one."})
    assert anatomy.find_appendix_start(pages) == {"start": 21, "method": "heading", "label": "Appendix A: Survey Instrument"}


def test_cross_references_and_contents_pages_do_not_count():
    toc = "Table of Contents\n" + "\n".join(f"Chapter {i} ........ {i}" for i in range(1, 9)) + "\nAppendix A ........ 25"
    pages = _doc(30, {5: toc, 9: "Appendix B for more detail on the survey.\nMore text here.", 25: "APPENDICES\nData tables"})
    assert anatomy.find_appendix_start(pages)["start"] == 25


def test_navigation_menu_on_every_page_is_ignored():
    pages = [f"Home | Needs | Appendices\nPage {i} body text about the community health findings." for i in range(1, 31)]
    assert anatomy.find_appendix_start(pages)["start"] is None


def test_bookmark_wins_when_earlier():
    pages = _doc(40, {30: "Appendix A\nTables"})
    assert anatomy.find_appendix_start(pages, bookmarks=[("Appendix", 28)])["start"] == 28


def test_no_appendix_keeps_the_whole_file():
    shape = anatomy.anatomy(_doc(20, {}), "CHNA")
    assert shape["core"]["end"] == 20 and shape["appendix_pages"] == 0


def test_combined_file_is_split_where_the_strategy_begins():
    pages = _doc(20, {12: "Implementation Strategy\nWhat the hospital will do."})
    assert anatomy.find_is_start(pages) == 12


def test_system_report_is_cut_into_hospital_sections():
    pages = _doc(30, {11: "North Hospital\nCommunity report", 21: "South Hospital\nCommunity report"})
    out = anatomy.facility_sections(pages, ["South Hospital", "North Hospital"])
    assert out["shared"] == {"start": 1, "end": 10}
    assert out["sections"] == {"North Hospital": {"start": 11, "end": 20}, "South Hospital": {"start": 21, "end": 30}}


def test_prechecks_skip_only_what_is_clearly_empty():
    assert prechecks.classify_page("", 3)[0] == "SKIP"
    assert prechecks.classify_page("Photo: listening session.", 7) == ("SKIP", "cover, divider or photo page (almost no text)")
    assert prechecks.classify_page("word " * 60, 4) == ("KEEP", "")


# -- schedule H ---------------------------------------------------------------------------
def test_line7_reads_and_reconciles():
    run = demo_run()
    h = run["schedule_h"]
    assert [r["line"] for r in h["rows"]] == [f"7{c}" for c in "abcdefghijk"]
    assert h["reconciles"] and all(c["ok"] for c in h["checks"])
    b = next(r for r in h["rows"] if r["line"] == "7b")
    assert (b["total_expense"], b["offsetting_revenue"], b["net_expense"]) == (6240000, 4910000, 1330000)
    assert next(r for r in h["rows"] if r["line"] == "7c")["blank"]


def test_line7_that_does_not_add_up_goes_to_review():
    text = "a\nFinancial Assistance at cost\n100\n100\n1.0 %\nd\nTotal Financial Assistance and\n999\n999\n9.0 %\n"
    out = schedule_h.parse_line7(text)
    assert not out["reconciles"] and out["needs_review"]


# -- verify: the guard against invented quotes ---------------------------------------------
PAGES = {1: {"text": "The hospital will operate a mobile\nclinic two days a week.", "ocr": False},
         2: {"text": "Residents asked for “more counsel-\nors” in town.", "ocr": False},
         3: {"text": "Tbe hospitai will fund a grant to the food bank each year.", "ocr": True}}


@pytest.mark.parametrize("quote,page,status", [
    ("The hospital will operate a mobile clinic two days a week.", 1, "exact"),      # line break evened out
    ("residents asked for \"more counselors\" in town", 2, "normalised"),            # case, curly quotes, hyphen break
    ("The hospital will fund a grant to the food bank each year.", 3, "tolerant"),   # OCR noise, OCR page only
    ("The hospital will operate a mobile clinic two days a week.", 2, "wrong_page"),
    ("The hospital plans to operate a mobile clinic.", 1, "not_found"),              # paraphrase
])
def test_quote_check(quote, page, status):
    assert verify.check_quote(quote, page, PAGES)["status"] == status


def test_a_quote_that_is_not_in_the_document_is_never_accepted():
    f = {"id": "x", "domain": "food", "confidence": 0.99, "check": "not_found", "found_page": None, "inferred": False, "flags": []}
    assert routing.route([f], {}, 0.0, 0.0)[0]["route"] == "review"


def test_every_paraphrased_quote_in_the_mock_run_is_caught():
    run = demo_run()
    bad = [f for f in run["findings"] if f["check"] == "not_found"]
    assert bad, "the mock provider should inject at least one paraphrase"
    assert all(f["route"] == "review" and f["final"] == "rejected" for f in bad)


# -- learning loop ---------------------------------------------------------------------------
def test_thresholds_move_to_meet_the_target_precision():
    def row(score, ok):
        return {"domain": "food", "score": score, "final": "accepted" if ok else "rejected", "reviewed": True, "held_out": False}
    history = [row(0.9, True), row(0.85, True), row(0.7, True), row(0.6, False), row(0.5, True), row(0.4, False)]
    assert feedback.calibrate_thresholds(history, 0.95, 0.8)["food"] == 0.7          # lowest bar with clean record above it
    assert feedback.calibrate_thresholds(history[:3], 0.95, 0.8)["food"] == 0.8      # too little history: default kept


def test_held_out_findings_never_become_examples():
    run = demo_run()
    # One quote can back findings in several domains; the hold-out is decided per finding.
    held = {(f["domain"], f["quote"]) for f in run["findings"] if f.get("held_out")}
    used = {(domain, e["quote"]) for domain, examples in run["learning"]["examples"].items() for e in examples}
    assert not held & used


# -- control ------------------------------------------------------------------------------
def test_paid_provider_is_blocked_until_the_budget_allows_it():
    settings, _, cost_model = load_all()
    settings["routing"]["coding"] = {"provider": "anthropic", "model": "claude-sonnet-5-5"}
    with pytest.raises(BudgetError):
        Gateway(settings, cost_model).call("coding", "system", "user", {})


def test_an_unchanged_request_is_served_from_saved_answers():
    settings, codebook, cost_model = load_all()
    g = Gateway(settings, cost_model)
    args = ("coding", "system", "The hospital will operate a food pantry.", {})
    meta = {"codebook": codebook}
    assert not g.call(*args, meta=meta).from_saved
    assert g.call(*args, meta=meta).from_saved


# -- end to end -----------------------------------------------------------------------------
def test_mock_run_end_to_end():
    run = demo_run()
    chna = next(d for d in run["documents"] if d["doc_type"] == "CHNA")
    assert chna["anatomy"]["appendix"]["start"] == 13
    assert all(p["decision"] == "SKIP" for p in chna["pages"] if p["no"] >= 13)
    assert [t["status"] for t in run["threads"]] == ["connected", "connected", "no_resources", "no_resources",
                                                    "not_addressed_reason", "not_addressed_no_reason"]
    assert sum(c["found"] for c in run["checklist"]["chna"]) == 5
    assert [c["name"] for c in run["codebook"]["candidates"]] == ["Dental care", "Language access"]
    assert run["codebook"]["recode"]["pages_to_recode"] < run["codebook"]["recode"]["pages_kept"]
    assert sum(x["usd"] for x in run["ledger"]) == 0


def test_document_mode_still_finds_each_quotes_page():
    run = demo_run(mode="document")
    found = [f for f in run["findings"] if f["check"] != "not_found"]
    assert found and all(f["page"] for f in found)
    assert sum(x["calls"] for x in run["ledger"] if x["task"] == "coding") == 2


# -- cost -----------------------------------------------------------------------------------
def test_cost_arithmetic():
    _, _, cm = load_all()
    assert per_page("claude-sonnet-5-5", cm, batch=False) == pytest.approx(0.02089)
    assert per_page("claude-sonnet-5-5", cm, batch=True) == pytest.approx(0.010445)
    plan = project_plan(cm)
    assert plan["total"] == pytest.approx(plan["subtotal"] * 1.2, abs=0.02)
    assert plan["fits_total_budget"] and plan["months_over_cap"] == ["Jan", "Feb"]


# -- outputs and prompt -----------------------------------------------------------------
def test_page_ranges_read_like_the_pilot_sheet():
    from commonthread.stages.outputs import page_ranges
    assert page_ranges([21, 4, 5, 20, 23, 5]) == "4-5, 20-21, 23"
    assert page_ranges([7]) == "7"


def test_codes_applied_merges_accepted_findings_only():
    from commonthread.stages.outputs import codes_applied
    r = demo_run()
    rows = codes_applied(r["findings"], load_all()[1])
    accepted = [f for f in r["findings"] if f["final"] == "accepted"]
    assert sum(row["findings"] for row in rows) == len(accepted)
    assert len({(row["doc_type"], row["domain"], row["mechanism"]) for row in rows}) == len(rows)      # one line each
    rejected_quotes = {f["quote"] for f in r["findings"] if f["final"] != "accepted"}
    assert not any(q in rejected_quotes for row in rows for q in row["evidence"])
    assert all(row["location"].startswith(row["doc_type"] + " p.") for row in rows)
    assert r["codes_applied"] == rows and len(r["gaps_observed"]) == len(r["codebook"]["candidates"])


def test_a_definition_edited_by_hand_reaches_the_prompt():
    from commonthread.stages.coding import build_system
    codebook = load_all()[1]
    before = build_system(codebook)
    assert "Does not count:" in before and "Counts:" in before            # include and exclude rules are in the prompt
    edited = json.loads(json.dumps(codebook))
    edited["domains"][0]["exclude"] = "A food drive for hospital staff only"
    after = build_system(edited)
    assert "A food drive for hospital staff only." in after and after != before
    examples = {"food": [{"quote": "q", "mechanism": "priority", "accepted": False, "note": "A list is not an action."}]}
    assert "Examples decided by reviewers" in build_system(codebook, examples)   # review reaches the prompt too


def test_a_need_renamed_between_documents_is_still_linked():
    from commonthread.stages.linkage import build_threads
    needs = [{"rank": 1, "label": "Access to Healthcare", "page": 21, "quote": "q"}]
    plans = [{"need": "Access to Health Care", "page": 13, "actions": ["a"], "partners": [], "resources": "funding", "resources_quote": "q"}]
    assert build_threads(needs, plans, [])[0]["status"] == "connected"
    assert build_threads([{"rank": 1, "label": "Food security", "page": 1, "quote": "q"}], plans, [])[0]["status"] == "no_strategy"


def test_a_quote_broken_by_hyphens_lines_or_table_bars_is_still_found():
    page = {7: {"text": "Strategy 2: Through eventual \ncoalition, offer training, de-\nescalation tactics, and \nresources.\nGoal | Owner | Date", "ocr": False}}
    for quote in ("Through eventual coalition, offer training, de-escalation tactics, and resources.",
                  "Through eventual coalition, offer training, de- escalation tactics, and resources.",
                  "offer training, deescalation tactics, and resources. Goal Owner Date"):
        assert verify.check_quote(quote, 7, page)["status"] in ("exact", "normalised"), quote
    # a paraphrase has different letters, so it is still caught
    assert verify.check_quote("Through an eventual coalition, provide training and de-escalation resources.", 7, page)["status"] == "not_found"


# ---------------------------------------------------------------------------------------------------
# Reading text that came from a real PDF: table rows, figure titles, plans with no blank line between them
# ---------------------------------------------------------------------------------------------------
def test_the_stand_in_reads_table_rows_and_figure_titles_as_units():
    from commonthread.providers.mock import need_blocks, split_units
    text = ("Health Indicators\nIndicator\nCounty\nHouseholds experiencing food insecurity\n14%\n\n[Table, row by row]\nIndicator | County\n"
            "Households experiencing food insecurity | 14%\n\n[Read from the page image]\n[Figure: Share of adults reporting poor mental health, by area]\nAlder County: 18%\n")
    units = [u for u, _ in split_units(text)]
    assert "Households experiencing food insecurity | 14%" in units and "Share of adults reporting poor mental health, by area" in units
    assert not any("18%" in u and "Alder" in u for u in units)                     # a value printed on a chart is not a sentence
    plans = need_blocks("Priority strategies\nNeed: Food security\nThe hospital will screen patients.\nNeed: Housing\nThe hospital will not address housing.\n[Table, row by row]\nNeed | Each year")
    assert [b[0] for b in plans] == ["Need: Food security", "Need: Housing"] and all(len(b) == 2 for b in plans)


def test_a_quote_is_placed_from_saved_word_positions():
    from commonthread.stages.pagereader import locate_in
    words = [[72, 100, 110, 112, "Food", 0, 0, 0], [114, 100, 170, 112, "inse-", 0, 0, 1], [72, 116, 120, 128, "curity", 0, 1, 0],
             [300, 100, 330, 112, "14%", 1, 0, 0], [72, 140, 100, 152, "Other", 2, 0, 0]]
    boxes = locate_in({"w": 612, "h": 792, "words": words}, "food insecurity | 14%")
    assert len(boxes) == 3 and all(0 <= v <= 1 for b in boxes for v in b)           # one box per line of text, as fractions of the page
    assert locate_in({"w": 612, "h": 792, "words": words}, "housing") == []


def test_the_gateway_prices_a_stand_in_call_as_the_live_model_would_be():
    settings, codebook, cost_model = load_all()
    settings["budget"] = {"allow_paid_calls": True, "hard_stop": False, "monthly_usd": 0, "cap_usd": None, "price_as": {"coding": "claude-sonnet-5-5"}}
    gateway = Gateway(settings, cost_model)
    gateway.call("coding", "system text", "=== PAGE TEXT ===\nThe hospital will operate a food pantry.", {}, meta={"codebook": codebook})
    assert gateway.spent > 0 and gateway.summary()[0]["usd"] > 0
    settings["budget"]["cap_usd"] = 0.00001
    with pytest.raises(BudgetError):
        Gateway(settings, cost_model).call("coding", "system text", "=== PAGE TEXT ===\nAnother page.", {}, meta={"codebook": codebook})


def test_a_quote_is_placed_on_a_scanned_page_despite_small_reading_differences():
    from commonthread.stages.pagereader import locate_in
    seen = "The hospital will 0perate a weekly supp0rt group for people with substance use disorder in partnership with the county".split()
    page = {"w": 600, "h": 800, "words": [], "ocr_words": [[50 + 40 * (n % 8), 100 + 20 * (n // 8), 85 + 40 * (n % 8), 114 + 20 * (n // 8), w, 0, n // 8] for n, w in enumerate(seen)]}
    boxes = locate_in(page, "the hospital will operate a weekly support group for people with substance use disorder")
    assert len(boxes) == 2 and boxes[0][1] < boxes[1][1]                             # two lines of the picture, the reader's two slips forgiven
    assert locate_in(page, "the hospital will fund a grant to the food bank for healthy food") == []    # a different sentence is not forced onto the page


# ---------------------------------------------------------------------------------------------------
# Thin evidence, and a strategy that starts part-way down a page
# ---------------------------------------------------------------------------------------------------
def test_a_label_is_accepted_only_when_it_names_one_of_the_hospitals_own_priorities():
    base = {"id": "x", "domain": "behavioral", "confidence": 0.9, "check": "exact"}
    rows = [{**base, "id": "a", "mechanism": "priority", "quote": "Health issues ranked highest:\nMental Health"},        # a label naming an own priority
            {**base, "id": "b", "mechanism": "priority", "quote": "Healthy Weight - Activity"},                             # a label, but not one of this hospital's needs
            {**base, "id": "c", "mechanism": "partnership", "quote": "Open Door Counseling, Second Table"},                       # a label cannot show that the hospital partners
            {**base, "id": "d", "mechanism": "internal", "quote": "Open a weekly counseling clinic."},             # short, but a sentence
            {**base, "id": "e", "mechanism": "internal", "quote": "The hospital will hire two behavioral health counselors for its clinic."}]
    out = {r["id"]: r for r in routing.route(rows, {}, 0.6, 0.0, ["Mental Health", "Heart Disease"])}
    assert [out[k]["route"] for k in "abcde"] == ["accept", "review", "review", "accept", "accept"]
    assert [out[k]["label_only"] for k in "abcde"] == [True, True, True, False, False]
    assert any("Label only" in why for why in out["b"]["reasons"]) and not any("Label only" in why for why in out["a"]["reasons"])
    page = "What the county told us\nHealth issues ranked highest:\nMental Health\nCancer\nSubstance Use\nOther concerns:\nSmoking"
    assert routing.line_above(page, "Substance Use") == "Health issues ranked highest:" and routing.line_above(page, "not on the page") == ""


def test_a_strategy_that_starts_part_way_down_a_page_is_cut_there():
    pages = ["Community Health Needs Assessment\nAlder County",
             "What the data show\nHeart disease is the first cause of death\nOne adult in five reports poor mental health\nImplementation Strategy: What the Hospital Will Do\n1. Mental Health\nOpen a weekly counseling clinic.",
             "Strategic focus summary"]
    assert anatomy.find_is_split(pages) == {"page": 2, "line": 3}
    assert anatomy.find_is_split(["Cover", "Contents", "Implementation Strategy\nNeed: Food security"]) == {"page": 3, "line": 0}
    assert anatomy.find_is_split(["Cover", "A report with no strategy chapter.", "More findings."]) is None

    settings, codebook, cost_model = load_all()
    text = ("=== PAGE 1 ===\nRiverbend Community Hospital\nCommunity Health Needs Assessment and Plan\n"
            "=== PAGE 2 ===\nPrioritized Health Needs\nThe committee ranked the significant health needs. The prioritized needs are:\n1. Mental health and substance use\n2. Food security\n"
            "Survey respondents said the wait for counseling is the hardest part of getting help.\nOne in five adults reports poor mental health.\n"
            "Implementation Strategy 2026-2028\nNeed: Mental health and substance use\nThe hospital will hire two behavioral health counselors for its clinic. Resources: $180,000 per year.\n"
            "=== PAGE 3 ===\nNeed: Food security\nIn partnership with the Alder County Food Bank, the hospital will screen every clinic patient for food insecurity and will refer patients to the food pantry on the same day. Anticipated impact: every clinic patient screened once a year. The hospital will report the results to its community benefit committee each quarter, and the committee will publish them every year.\n")
    record = run_packet(RIVERBEND, [{"name": "9_901_CHNA.txt", "raw": text}, {"name": "9_901_IS.txt", "raw": text}], settings, codebook, cost_model)
    assert record["combined_file"] == "split"
    by_doc = {d: [f for f in record["findings"] if f["doc_type"] == d] for d in ("CHNA", "IS")}
    assert any("hire two behavioral health counselors" in f["quote"] for f in by_doc["IS"]) and not any("will hire" in f["quote"] for f in by_doc["CHNA"])
    assert any(f["mechanism"] == "priority" and f["page"] == 2 for f in by_doc["CHNA"])                # the list of needs stays with the needs assessment
    assert [t["status"] for t in record["threads"]] == ["connected", "no_resources"]


def test_on_a_chart_page_a_quote_from_the_pages_own_text_is_not_treated_as_read_from_a_picture():
    page = {"no": 1, "ocr": True, "text": "Our hospital will operate a food pantry every week.\n\n[Read from the page image]\n[Figure: Households short of food]\nCounty: 14%\n\n[Table, row by row]\nFood pantry visits | 1,200"}
    scan = {"no": 2, "ocr": True, "text": "The hospital will operate a mobile clinic in the north county."}
    assert verify.from_picture("Our hospital will operate a food pantry every week.", page) is False
    assert verify.from_picture("Food pantry visits | 1,200", page) is False            # a table written out from the text layer
    assert verify.from_picture("Households short of food", page) is True               # only the picture reading has it
    assert verify.from_picture("The hospital will operate a mobile clinic", scan) is True
    assert routing.line_above("Concerns\nHealth issues ranked highest:\nMental Health\nCancer", "Health issues ranked highest:\nMental Health") == ""
    assert routing.line_above("Survey ranking\nDiabetes\nMental Health", "Mental Health") == ""       # a neighbour in a list is not a heading


# -- the revised codebook ---------------------------------------------------------------------
def test_the_codebook_has_a_definition_for_each_mechanism_and_activity_types():
    _, book, _ = load_all()
    ids = [d["id"] for d in book["domains"]]
    assert {"transportation", "public_safety", "religious", "cancer_screening", "breast_cancer", "prescription", "minority"} <= set(ids)
    assert [a["id"] for a in book["activities"]] == ["education", "screening", "treatment", "financial_assistance", "grants", "advocacy"]
    safety = next(d for d in book["domains"] if d["id"] == "public_safety")
    assert safety["mechanisms"] == ["partnership", "grant", "priority"] and "internal" not in safety["by_mechanism"]
    text = coding.build_system(book, None, 40)
    assert "Mechanisms for this domain: partnership, grant, priority only." in text and "Activity types" in text
    assert "the hospital or health system has programming" not in text.lower()          # the shared opening words are not repeated 95 times
    schema = coding.coding_schema(book)["properties"]["rows"]["items"]
    assert schema["properties"]["activity"]["enum"][-1] == "none" and "activity" in schema["required"]


def test_a_code_in_a_mechanism_the_codebook_lacks_goes_to_a_person():
    f = {"id": "IS-p1-1", "domain": "public_safety", "mechanism": "internal", "quote": "The hospital will operate its own ambulance service for the county.",
         "confidence": 0.95, "check": "exact", "inferred": False, "flags": []}
    out = routing.route([f], {}, 0.6, 0.0, [], None, {"public_safety": ["partnership", "grant", "priority"]})[0]
    assert out["route"] == "review" and "The codebook has no code for this domain in this mechanism" in out["reasons"]


def test_the_community_setting_changes_the_instructions_and_what_is_kept():
    _, book, _ = load_all()
    assert "leave it out" in coding.build_system(book, None, 40, "leave_out")
    assert "speaker community" in coding.build_system(book, None, 40, "own_category")
    left = demo_run()
    kept = demo_run(features={"community_needs": "own_category"})
    assert left["community_voiced"] and not any(f.get("voiced") for f in left["findings"])
    voiced = [f for f in kept["findings"] if f.get("voiced")]
    assert voiced and len(kept["findings"]) == len(left["findings"]) + len(voiced)
    assert all(l["mechanism"] != "voiced" for l in left["codes_applied"])


# -- the second look ---------------------------------------------------------------------------
LOOK_PAGES = [
    {"no": 1, "decision": "KEEP", "text": "Introduction\nThis report describes the county and its people in some detail."},
    {"no": 2, "decision": "KEEP", "text": "Community Profile\nThe county has 40,000 residents.\nPrioritized Health Needs:\nThe committee ranked the significant needs below"},
    {"no": 3, "decision": "KEEP", "text": "Mental Health\nHousing\nFood Security\nThese needs guide the next three years of our work."},
    {"no": 4, "decision": "KEEP", "text": "Our Response\nThe hospital will hire two counselors.\nIt will also open a food pantry"},
    {"no": 5, "decision": "KEEP", "text": "in the clinic waiting room by June.\nPartners\nThe hospital works with the county food bank."},
]


def test_neighbouring_text_is_given_only_where_the_section_needs_it():
    from commonthread.stages import second
    assert second.is_heading("Prioritized Health Needs:") and second.is_heading("Our Response") and not second.is_heading("The county has 40,000 residents.")
    label = second.context_for(LOOK_PAGES, 3, "Mental Health")              # the list starts on page 2, under its heading
    assert label["before_pages"] == [2] and label["before"].startswith("Prioritized Health Needs:") and "40,000" not in label["before"]
    assert second.context_for(LOOK_PAGES, 4, "The hospital will hire two counselors.") is None       # its heading is on its own page
    runs_on = second.context_for(LOOK_PAGES, 4, "It will also open a food pantry")
    assert runs_on["after_page"] == 5 and runs_on["after"] == "in the clinic waiting room by June." and not runs_on["before"]


def test_a_section_that_runs_over_pages_is_followed_back_to_its_heading_and_no_further():
    from commonthread.stages import second
    pages = [{"no": 1, "decision": "KEEP", "text": "Other Things\nSomething else entirely is said here."},
             {"no": 2, "decision": "KEEP", "text": "Priority Needs:\nthe first part of a long list of needs follows here"},
             {"no": 3, "decision": "KEEP", "text": "more of the list with no heading on the page at all"},
             {"no": 4, "decision": "KEEP", "text": "Dental Care\nand the end of the list."}]
    out = second.context_for(pages, 4, "Dental Care")
    assert out["before_pages"] == [2, 3] and out["heading"] == "Priority Needs:" and "Something else" not in out["before"]


def test_a_second_look_can_settle_a_finding_and_a_stronger_model_is_named():
    base = {"id": "CHNA-p3-1", "domain": "behavioral", "mechanism": "priority", "quote": "Mental Health", "confidence": 0.7, "check": "exact",
            "inferred": False, "flags": []}
    alone = routing.route([base], {}, 0.6, 0.0, [])[0]
    assert alone["route"] == "review" and alone["label_only"]
    look = {"model": "x", "strong": False, "supported": True, "confidence": 0.88, "reason": "", "pages_before": [2], "page_after": None, "heading": "Prioritized Health Needs:"}
    settled = routing.route([{**base, "second_look": look}], {}, 0.6, 0.0, [])[0]
    assert settled["route"] == "accept" and settled["settled_by"] == "the neighbouring page"
    refused = routing.route([{**base, "second_look": {**look, "strong": True, "supported": False}}], {}, 0.6, 0.0, [])[0]
    assert refused["route"] == "review" and "Also checked by a stronger model: it does not support the code" in refused["reasons"]
    weak = routing.route([{**base, "second_look": {**look, "confidence": 0.7}}], {}, 0.6, 0.0, [])[0]
    assert weak["route"] == "review"                                   # a label needs a confident second look


def test_the_stronger_pass_reads_only_what_was_headed_for_a_person():
    plain = demo_run(features={"neighbour_pages": False})
    strong = demo_run(features={"neighbour_pages": False, "stronger_pass": True})
    sent = [f for f in plain["findings"] if f["route"] == "review" and f["check"] != "not_found"]
    looked = [f for f in strong["findings"] if f.get("second_look")]
    assert sent and len(looked) == len(sent) and all(f["second_look"]["strong"] for f in looked)
    calls = sum(x["calls"] for x in strong["ledger"] if x["task"] == "strong_look")
    assert calls == len(sent) and not any(x["task"] == "strong_look" for x in plain["ledger"])
    assert sum(f["route"] == "review" for f in strong["findings"]) <= sum(f["route"] == "review" for f in plain["findings"])


def test_arguing_against_can_change_or_withdraw_a_code():
    plain = demo_run()
    argued = demo_run(features={"argue_against": True})
    assert any(x["task"] == "argue" for x in argued["ledger"]) and not any(x["task"] == "meaning_check" for x in argued["ledger"])
    assert all(f["argued"]["reply"] == "withdraw" for f in argued["withdrawn"])
    assert len(argued["findings"]) + len(argued["withdrawn"]) == len(plain["findings"])
    assert any(f.get("argued") for f in argued["findings"])


def test_the_page_gate_skips_pages_with_nothing_to_classify():
    plain = demo_run()
    gated = demo_run(features={"page_gate": True})
    coded = lambda run: sum(x["calls"] for x in run["ledger"] if x["task"] == "coding")
    assert gated["gated_pages"] > 0 and coded(gated) == coded(plain) - gated["gated_pages"]
    assert {(f["doc_type"], f["page"], f["domain"]) for f in gated["findings"]} == {(f["doc_type"], f["page"], f["domain"]) for f in plain["findings"]}


# -- audits ------------------------------------------------------------------------------------
def test_the_audit_share_follows_what_audits_found():
    seen = lambda domain, decisions: [{"domain": domain, "audit": True, "reviewed": True, "decision": d} for d in decisions]
    rates = routing.audit_rates(seen("food", ["accept"] * 5) + seen("housing", ["accept", "reject"]) + seen("rural", ["accept"] * 2), 0.05)
    assert rates == {"food": 0.025, "housing": 0.1}                    # clean: half. An error: double. Too few audits: unchanged


def test_where_two_models_agree_one_finding_is_still_audited():
    rows = [{"id": f"IS-p1-{n}", "domain": "food", "mechanism": "partnership", "quote": "In partnership with the food bank the hospital will run a pantry.",
             "confidence": 0.95, "check": "exact", "inferred": False, "flags": [], "meaning_supported": True} for n in range(4)]
    out = routing.route(rows, {}, 0.6, 0.0, [])
    assert sum(f["audit"] for f in out) == 1


# -- gaps, reasons and reported actions ----------------------------------------------------------
def test_a_gap_is_searched_for_before_it_is_reported():
    from commonthread.stages import gaps
    settings, _, cm = load_all()
    thread = lambda label: {"rank": 1, "label": label, "named": {"page": 1, "quote": label}, "planned": None, "resourced": None, "declined": None, "status": "no_strategy"}
    strategy = {"pages": [{"no": 1, "text": "Introduction to the strategy and how it was written by the committee this year."},
                          {"no": 2, "text": "Our work on dental care\nThe hospital will open a dental clinic two days a week with $50,000 per year.\nIt will also hold a health fair."}]}
    g = Gateway(settings, cm)
    found, absent = gaps.verify_gaps([thread("Dental care"), thread("Broadband")], strategy, g)
    assert found["status"] == "connected" and found["planned"]["page"] == 2 and found["gap_check"]["result"] == "found"
    assert absent["status"] == "no_strategy" and absent["gap_check"] == {"result": "confirmed", "how": "script", "pages": [], "searched": 2}
    assert sum(x["calls"] for x in g.summary()) == 1                   # the script settled the second one without a model
    assert gaps.verify_gaps([thread("Dental care")], None, g)[0]["gap_check"] == {"result": "no_document"}


def test_reasons_for_declining_are_sorted_into_kinds():
    from commonthread.stages import gaps
    kind = gaps.reason_type
    assert kind("because the Housing Coalition is already addressing this need") == "others"
    assert kind("due to limited resources at a hospital of this size") == "resources"
    assert kind("it falls outside our mission") == "mission" and kind("") == "none" and kind("for reasons of timing") == "other"
    assert kind("due to limited resources", "mission") == "mission"      # the model's own answer is kept
    run = demo_run()
    declined = [t["declined"] for t in run["threads"] if t["declined"]]
    assert [d["reason_type"] for d in declined] == ["others", "none"]


def test_reported_actions_are_kept_only_when_their_words_are_on_the_page():
    from commonthread.stages import gaps
    pages = [{"no": 7, "text": "Evaluation of Impact\nSince the previous assessment, the hospital opened a food pantry that served 1,240 residents."}]
    needs = [{"label": "Food security", "rank": 1}]
    items = [{"need": "Food access", "action": "Since the previous assessment, the hospital opened a food pantry that served 1,240 residents.", "result": "served 1,240 residents", "page": 7},
             {"need": "Housing", "action": "The hospital built forty homes.", "result": "", "page": 7}]
    out = gaps.prior_actions(items, pages, needs)
    assert len(out) == 1 and out[0]["measured"] and out[0]["still_priority"] == "Food security" and out[0]["page"] == 7
    settings, _, cm = load_all()
    doc = {"doc_type": "CHNA", "pages": [
        {"no": 1, "decision": "KEEP", "text": "Prioritized Health Needs\nThe committee ranked the needs. The prioritized needs are:\n1. Food security\n2. Housing"},
        {"no": 2, "decision": "KEEP", "text": "Evaluation of Impact\nThis section is the evaluation of the impact of actions taken since the previous CHNA. "
                                               "Since the previous assessment, we operate a food pantry shelf, which served 1,240 residents last year."}]}
    read = coding.extract_facts(doc, Gateway(settings, cm))["prior_actions"]
    assert len(read) == 1 and read[0]["need"] == "Food security" and read[0]["page"] == 2 and "1,240" in read[0]["result"]


def test_actions_reported_after_the_strategy_heading_of_a_combined_file_are_found():
    settings, codebook, cost_model = load_all()
    text = ("=== PAGE 1 ===\nRiverbend Community Hospital\nCommunity Health Needs Assessment and Plan\n"
            "=== PAGE 2 ===\nPrioritized Health Needs\nThe committee ranked the significant health needs. The prioritized needs are:\n1. Mental health and substance use\n2. Food security\n"
            "=== PAGE 3 ===\nImplementation Strategy 2026-2028\nNeed: Mental health and substance use\nThe hospital will hire two behavioral health counselors for its clinic. Resources: $180,000 per year.\n"
            "Need: Food security\nThe hospital will screen every clinic patient for food insecurity. Resources: staff time.\n"
            "=== PAGE 4 ===\nEvaluation of Impact\nThis section is the evaluation of the impact of actions taken since the previous CHNA. "
            "Since the previous assessment, we operate a food pantry shelf, which served 1,240 residents last year.\n")
    record = run_packet(RIVERBEND, [{"name": "9_901_CHNA.txt", "raw": text}, {"name": "9_901_IS.txt", "raw": text}], settings, codebook, cost_model)
    assert record["combined_file"] == "split"
    actions = record["prior_actions"]
    assert len(actions) == 1 and actions[0]["page"] == 4 and actions[0]["measured"] and "1,240" in actions[0]["result"]


# -- batches and repeat runs ---------------------------------------------------------------------
def test_a_batch_holds_the_classifying_calls_and_stores_their_answers(tmp_path):
    settings, book, cm = load_all()
    settings = {**settings, "budget": {**settings["budget"], "state_dir": str(tmp_path), "price_as": {"coding": "claude-sonnet-5-5"}}}
    settings["routing"] = {**settings["routing"], "coding": {**settings["routing"]["coding"], "batch": True}}
    files = load_sample(SAMPLES)
    g = Gateway(settings, cm)
    g.hold = True
    first = run_packet(RIVERBEND, files, settings, book, cm, gateway=g)
    assert g.held and not first["findings"]                             # nothing was classified yet
    batch = g.submit_held()
    assert g.batch_done(batch) and not g.held
    got = Gateway(settings, cm).collect(batch)
    assert got["answered"] == got["asked"] == len(batch["requests"]) and got["usd"] > 0
    second = Gateway(settings, cm)
    done = run_packet(RIVERBEND, files, settings, book, cm, gateway=second)
    coding_line = next(x for x in done["ledger"] if x["task"] == "coding")
    assert done["findings"] and coding_line["calls"] == 0 and coding_line["saved_hits"] == got["asked"]
    direct = Gateway({**settings, "budget": {**settings["budget"], "state_dir": None}, "routing": {**settings["routing"], "coding": {**settings["routing"]["coding"], "batch": False}}}, cm)
    run_packet(RIVERBEND, files, {**settings, "budget": {**settings["budget"], "state_dir": None}}, book, cm, gateway=direct)
    full = next(x["usd"] for x in direct.summary() if x["task"] == "coding")
    assert got["usd"] == pytest.approx(full * cm["batch_discount"], rel=0.02)


def test_a_salt_makes_the_same_request_a_new_one_for_the_classifying_call_only():
    settings, book, cm = load_all()
    g = Gateway(settings, cm)
    g.call("coding", "s", "page text", {}, meta={"codebook": book})
    assert g.call("coding", "s", "page text", {}, meta={"codebook": book}).from_saved
    g.salt = "again"
    assert not g.call("coding", "s", "page text", {}, meta={"codebook": book}).from_saved
    g.call("meaning_check", "s", "u", {}, meta={"row": {"quote": "food bank", "domain": "food"}, "codebook": book})
    g.salt = "once more"
    assert g.call("meaning_check", "s", "u", {}, meta={"row": {"quote": "food bank", "domain": "food"}, "codebook": book}).from_saved


def test_a_gap_search_knows_the_codebooks_other_names_for_a_need():
    from commonthread.stages import gaps
    settings, book, cm = load_all()
    assert "behavioral health" in gaps.other_names("Mental Health", book) and "food pantry" in gaps.other_names("Food security", book)
    assert gaps.other_names("Broadband", book) == []
    thread = {"rank": 1, "label": "Mental Health", "named": {"page": 1, "quote": "Mental Health"}, "planned": None, "resourced": None, "declined": None, "status": "no_strategy"}
    strategy = {"pages": [{"no": 1, "text": "Introduction to the strategy and how the committee wrote it this year, with thanks to everyone."},
                          {"no": 2, "text": "Behavioral health\nThe hospital will hire two behavioral health counselors for its clinic by June."}]}
    assert gaps.verify_gaps([thread], strategy, Gateway(settings, cm))[0]["gap_check"]["how"] == "script"       # its own words are nowhere: confirmed without a model
    found = gaps.verify_gaps([thread], strategy, Gateway(settings, cm), codebook=book)[0]
    assert found["status"] == "no_resources" and found["planned"]["page"] == 2 and found["gap_check"]["result"] == "found"


def test_a_judgement_call_and_a_quote_without_the_codes_words_get_a_second_reading():
    _, book, _ = load_all()
    food = next(d for d in book["domains"] if d["id"] == "food")
    sure = {"inferred": False, "mechanism": "priority", "check": "exact", "confidence": 0.9, "quote": "Food insecurity is our first priority."}
    assert not verify.is_risky(sure, food)
    assert verify.is_risky({**sure, "confidence": 0.7}, food)                                        # the model's own doubt
    assert verify.is_risky({**sure, "quote": "The hospital will focus on the following areas:"}, food)      # the quote does not name the subject
    assert verify.grounded("a weekly box of healthy food", food) and verify.grounded("visits to the Food Pantry", food)
    assert "pantry" in verify.own_words(food) and "health" not in verify.own_words(next(d for d in book["domains"] if d["id"] == "women"))
    assert "must carry the evidence" in verify.MEANING_SYSTEM and "Priority 3: Transportation" in verify.MEANING_SYSTEM


def test_a_wrapped_sentence_is_not_the_strategy_heading():
    assert anatomy.is_strategy_heading("Implementation Plan for Priority Needs") and anatomy.is_strategy_heading("IMPLEMENTATION STRATEGY 2026-2028")
    assert anatomy.is_strategy_heading("4. Implementation Strategy")
    assert not anatomy.is_strategy_heading("implementation strategy for meeting the community health needs identified in the")
    assert not anatomy.is_strategy_heading("Implementation strategy for meeting the community health needs identified in the assessment")
    pages = ["Cover", "Letter from the chief executive.", "Background\nThe hospital adopted an\nimplementation strategy for meeting the community health needs identified in the\nassessment and made it public.",
             "Findings\nResidents named three needs.", "Implementation Plan for Priority Needs\nPriority 1: Transportation"]
    assert anatomy.find_is_split(pages) == {"page": 5, "line": 0}


def test_a_file_is_read_as_the_kind_it_was_filed_as():
    settings, book, cm = load_all()
    raw = load_sample(SAMPLES)
    chna = next(f for f in raw if "CHNA" in f["name"])["raw"]
    files = [{"name": "N_01_CHNA.txt", "raw": chna, "doc_type": "CHNA"}, {"name": "N_01_IS.txt", "raw": chna, "doc_type": "IS"}]
    run = run_packet({"id": "N_01", "name": "A hospital whose id is not in the usual form"}, files, settings, book, cm)
    assert {d["doc_type"] for d in run["documents"]} == {"CHNA", "IS"} and run["combined_file"] != "none"


def test_need_names_made_of_common_words_are_still_matched():
    from commonthread.stages.linkage import _same_need
    assert _same_need("Access to Health Services", "Access to Care and Health Resources")
    assert _same_need("Access to Care", "Access to Health Care Services") and _same_need("Mental Health", "Mental and Behavioral Health")
    assert not _same_need("Access to Care", "Mental Health Care") and not _same_need("Food Security", "Housing")
    assert _same_need("Homelessness & Housing Instability", "Housing & Homelessness")


def test_a_year_or_the_number_of_a_law_is_not_a_figure():
    from commonthread.stages.gaps import has_figure
    assert has_figure("42 units PSH 6 units recuperative care") and has_figure("Over 90,000 encounters in 2022") and has_figure("ended the year at 87.8% screenings")
    assert has_figure("and 310 residents used them last year") and has_figure("which served 1,240 households last year") and has_figure("A 12 bed residential facility")
    assert not has_figure("Change to state law (AB 2176), more inclusive art") and not has_figure("Expanded in 2023") and not has_figure("")


def test_a_need_is_linked_to_the_plan_that_fits_it_best_and_goal_verbs_do_not_count():
    from commonthread.stages.linkage import _same_need, build_threads
    assert not _same_need("Increase Access to Affordable Healthcare", "Increase Access to Healthcare Providers")
    assert _same_need("Increase access to healthy food", "Healthy food access") and _same_need("Mental Health", "Improve Mental Health")
    needs = [{"rank": 1, "label": "Increase Access to Healthcare Providers", "page": 1, "quote": ""}, {"rank": 2, "label": "Increase Access to Affordable Healthcare", "page": 1, "quote": ""}]
    plans = [{"need": "Access to Healthcare Providers", "page": 5, "actions": ["a"], "partners": [], "resources": "", "resources_quote": ""},
             {"need": "Affordable Healthcare", "page": 7, "actions": ["b"], "partners": [], "resources": "", "resources_quote": ""}]
    assert [t["planned"]["page"] for t in build_threads(needs, plans, [])] == [5, 7]


def test_a_subject_an_existing_code_covers_becomes_a_change_not_a_new_code():
    from commonthread.stages import codebook_loop
    settings, codebook, cost_model = load_all()
    passages = [{"id": "u1", "text": "The hospital runs a dental van for children.", "doc_type": "IS", "page": 4},
                {"id": "u2", "text": "Free bus rides to appointments for older adults.", "doc_type": "IS", "page": 5}]
    book = json.loads(json.dumps(codebook))
    book["domains"][0]["include"] = (book["domains"][0].get("include") or "") + " Transportation to food sites."
    got = {c["name"]: c for c in codebook_loop.propose(passages, Gateway(settings, cost_model), book)}
    assert got["Transportation"]["kind"] == "change" and got["Transportation"]["existing_domain"] == book["domains"][0]["id"] and got["Transportation"]["addition"]
    assert got["Dental care"]["kind"] == "new" and not got["Dental care"]["existing_domain"]
    assert "Counts:" in codebook_loop.full_text(book)                        # the AI is given every definition, not only the names


def test_schedule_h_parts_two_and_three_are_read_and_checked():
    # Text in the layout of a real filing: blank rows print nothing, a label can run onto a second line,
    # and Part III prints each line number twice, the second time just before its amount.
    part2 = "\n".join(["1", "Physical improvements and housing", "2", "Economic development", "3", "Community support",
                       "4", "Environmental improvements", "5", "Leadership development and", "training for community members",
                       "6", "Coalition building", "7", "Community health improvement", "advocacy", "16,254", "16,254", "0 %",
                       "8", "Workforce development", "1,191", "1,191", "0 %", "9", "Other", "10 Total", "17,445", "17,445", "0 %",
                       "1", "2", "3", "Part IV"])
    got = schedule_h.parse_part2(part2)
    filled = {r["line"]: r["net_expense"] for r in got["rows"] if not r["blank"]}
    assert filled == {"7": 16254.0, "8": 1191.0, "10": 17445.0} and got["reconciles"]
    part3 = "\n".join(["2", "Enter the amount of the organization's bad debt expense.", ".", "2", "637,154",
                       "3", "Enter the estimated amount of the organization's bad debt expense attributable to", "patients eligible", "3",
                       "4", "Provide in Part VI the text of the footnote", "Section B. Medicare",
                       "5", "Enter total revenue received from Medicare (including DSH and IME)", ".", "5", "18,660,065",
                       "6", "Enter Medicare allowable costs of care relating to payments on line 5", "6", "25,929,206",
                       "7", "Subtract line 6 from line 5. This is the surplus (or shortfall)", ".", "7", "7,269,141"])
    got = schedule_h.parse_part3(part3)
    amounts = {x["line"]: x["amount"] for x in got["lines"]}
    assert amounts == {"2": 637154.0, "5": 18660065.0, "6": 25929206.0, "7": -7269141.0}      # line 3 is blank; a shortfall keeps its sign
    assert got["checks"]["medicare"] is True and not got["needs_review"]


def test_a_codebook_suggestion_cut_off_at_its_limit_does_not_stop_the_run(tmp_path):
    from commonthread.ledger import Gateway
    from commonthread.providers.base import Response, Usage
    from commonthread.stages import codebook_loop

    class CutOff:
        def call(self, *args, **kwargs):
            return Response(data={}, usage=Usage(output_tokens=6000), model="m", stop_reason="max_tokens")

    book = {"domains": [{"id": "food", "name": "Food", "definition": "d", "include": "", "exclude": ""}]}
    assert codebook_loop.propose([{"id": "p1", "text": "a passage", "doc_type": "CHNA", "page": 1}], CutOff(), book) == []
    gateway = Gateway({"budget": {"state_dir": str(tmp_path)}}, {"models": {}, "batch_discount": 0.5})
    gateway._store("k", Response(data={}, usage=Usage(), model="m", stop_reason="max_tokens"), 0.1, "concept_induction")
    assert "k" not in gateway.saved and not (tmp_path / "answers" / "k.json").exists()


# -- the reason for each score ------------------------------------------------------------------

def test_confidence_is_judged_by_meaning_and_every_finding_carries_its_reason():
    _, book, _ = load_all()
    text = coding.build_system(book, None, 40)
    assert "Read for meaning, never for matching words." in text and "0.85 Clear and core" in text
    row = coding.coding_schema(book)["properties"]["rows"]["items"]
    assert {"meaning", "fit", "against"} <= set(row["required"])
    record = demo_run()
    found = record["findings"]
    assert found and all(f.get("meaning") and f.get("fit") and f.get("against") for f in found)
    for f in found:                                   # accepted and sent to a person alike
        assert f["score_why"].startswith("AI's confidence") and f"score {f['score']:.2f}, bar {f['threshold']:.2f}" in f["score_why"]
        assert ("accepted automatically" in f["score_why"]) == (f["route"] == "accept")


def test_the_score_steps_follow_the_score():
    f = {"id": "IS-p2-1", "domain": "food", "mechanism": "internal", "quote": "We run a food pantry for families in need.",
         "confidence": 0.9, "check": "tolerant", "inferred": True, "ocr": True, "flags": []}
    out = routing.route([f], {}, 0.6, 0.0)[0]
    assert out["score"] == round(0.9 * 0.85 * 0.9 * 0.9, 3)
    assert out["score_why"] == ("AI's confidence 0.90; x 0.85 quote matched only loosely; x 0.9 mechanism inferred, not stated; "
                                "x 0.9 page text read from a picture = score 0.62, bar 0.60: accepted automatically.")
