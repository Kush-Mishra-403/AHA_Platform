"""Write the invented documents the mock version runs on.

Every hospital, county, partner and figure here is made up. The files are built to exercise what the tool
handles in real documents: text PDFs with tables and a chart page, a scanned PDF, Word and PowerPoint files,
one system report shared by two hospitals, one file that holds both the assessment and the strategy, and
Form 990 with its Schedule H table.

    python mock/build/make_samples.py            writes mock/samples/
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import random
import sys
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent.parent          # the mock/ folder
OUT = HERE / "samples"
sys.path.insert(0, str(HERE.parent / "pipeline"))
from commonthread.stages import pagereader  # noqa: E402

# ---------------------------------------------------------------------------------------------------
# What a hospital can say about each subject. {county}, {clinic} and {partner} are filled in per hospital.
# ---------------------------------------------------------------------------------------------------
BANK = {
    "behavioral": dict(
        need="Mental health and substance use", row=("Adults reporting poor mental health on 14 or more days a month", "18%", "14%"),
        chart="Share of adults reporting poor mental health, by area",
        data="One in five adults in {county} reports poor mental health, and deaths from opioid overdose have doubled since 2019.",
        heard="Survey respondents said the wait for counseling is the hardest part of getting help.",
        past="Since the previous assessment, we provide walk-in counseling hours at the {clinic} two evenings a week, and 310 residents used them last year.",
        internal="The hospital will hire two behavioral health counselors for its {clinic}.",
        partnership="In partnership with {partner}, the hospital will operate a weekly support group for people with substance use disorder.",
        grant="The hospital will fund a grant to {partner} for a crisis counseling line.",
        impact="a wait for a first counseling visit of under fourteen days", plan="Add behavioral health counselors and a weekly support group"),
    "access": dict(
        need="Access to primary care", row=("Residents per primary care physician", "2,900", "1,300"),
        chart="Residents per primary care physician, by area",
        data="Primary care access is the concern residents raised most often: the county has one primary care physician for every 2,900 people.",
        heard="Focus group participants described waiting six weeks for a routine appointment.",
        past="Since the previous assessment, the hospital opened Saturday hours to improve primary care access.",
        internal="The hospital will expand services at its {clinic}, adding evening hours to improve primary care access.",
        partnership="The hospital will partner with {partner} to bring specialty care clinics to the county twice a month.",
        grant="The hospital will fund a grant to {partner} to buy diagnostic equipment for the free clinic.",
        impact="1,500 additional primary care visits a year", plan="Evening hours to improve primary care access"),
    "food": dict(
        need="Food security", row=("Households experiencing food insecurity", "14%", "11%"),
        chart="Share of households experiencing food insecurity, by area",
        data="Fourteen percent of households in {county} experience food insecurity, and the nearest full grocery store is 23 miles from the north end of the county.",
        heard="Focus group participants described skipping meals at the end of the month.",
        past="Since the previous assessment, we operate a food pantry shelf in the clinic waiting room, which served 1,240 households last year.",
        internal="The hospital will offer a weekly box of healthy food to patients who screen positive for food insecurity.",
        partnership="In partnership with {partner}, the hospital will screen every clinic patient for food insecurity and will refer patients to the food pantry on the same day.",
        grant="The hospital will fund a grant to {partner} to stock healthy food for patients with diabetes.",
        impact="every clinic patient screened once a year", plan="Screen clinic patients for food insecurity and refer them to the food pantry"),
    "housing": dict(
        need="Housing", row=("Renters paying more than 30% of income for housing", "46%", "41%"),
        chart="Share of renters paying more than 30% of income for housing",
        data="Rents rose 22 percent in three years, and 61 people were counted as homeless in the last winter count.",
        heard="Survey respondents said stable housing comes before any medical appointment.",
        past="Since the previous assessment, the hospital began asking every admitted patient about housing.",
        internal="The hospital will hire a housing navigator for its emergency department.",
        partnership="The hospital will partner with {partner} to place patients who are homeless into a shelter bed on the day they leave the hospital.",
        grant="The hospital will fund a grant to {partner} for emergency housing vouchers.",
        impact="40 patients placed a year", plan="Place patients who are homeless into a shelter bed at discharge"),
    "childcare": dict(
        need="Childcare access", row=("Licensed childcare places per 100 children under five", "21", "34"),
        chart="Licensed childcare places per 100 children under five",
        data="Parents told us that a lack of childcare is the most common reason for a missed appointment.",
        heard="Survey respondents said they bring three children to every clinic visit because there is no daycare nearby.",
        past="Since the previous assessment, the hospital surveyed its patients about child care for the first time.",
        internal="The hospital will offer drop-in child care during clinic hours.",
        partnership="In partnership with {partner}, the hospital will offer drop-in child care during clinic hours.",
        grant="The hospital will fund a grant to {partner} to add infant childcare places, so that parents can keep medical appointments.",
        impact="24 new infant places", plan="Add infant childcare places"),
    "women": dict(
        need="Maternal and women's health", row=("Women with no prenatal care in the first trimester", "17%", "12%"),
        chart="Share of women with no prenatal care in the first trimester",
        data="{county} has no obstetric unit, and one woman in six receives no prenatal care in the first trimester.",
        heard="Focus group participants described driving ninety minutes for a prenatal visit.",
        past="Since the previous assessment, we offer a monthly prenatal class at the public library.",
        internal="The hospital will offer prenatal visits at its {clinic} two days a week.",
        partnership="In partnership with {partner}, the hospital will operate a mammography day each quarter.",
        grant="The hospital will fund a grant to {partner} for a maternal home-visiting nurse.",
        impact="first-trimester prenatal care in nine of ten pregnancies", plan="Prenatal visits two days a week"),
    "elder": dict(
        need="Aging and home-based care", row=("Residents aged 65 or over", "24%", "17%"),
        chart="Share of residents aged 65 or over, by area",
        data="One resident in four is over 65, and most told us they want aging in place to be possible.",
        heard="Survey respondents said home health visits end too soon after a hospital stay.",
        past="Since the previous assessment, we provide home nursing visits in the week after discharge, reaching 420 patients.",
        internal="The hospital will expand its home health service to the north of the county.",
        partnership="The hospital will partner with {partner} to check on elder residents who live alone.",
        grant="The hospital will fund a grant to {partner} for home services such as ramps and grab bars.",
        impact="300 more home health visits a year", plan="Expand the home health service"),
    "tobacco": dict(
        need="Tobacco and vaping", row=("Adults who report smoking", "22%", "16%"),
        chart="Share of adults who report smoking, by area",
        data="Smoking is more common here than in the state as a whole, and vaping among high school students has tripled.",
        heard="Focus group participants described vaping in the school bathrooms as routine.",
        past="Since the previous assessment, the hospital campus became tobacco free.",
        internal="The hospital will offer free cessation counseling to every patient who smokes.",
        partnership="The hospital will partner with {partner} to run tobacco cessation classes in three towns.",
        grant="The hospital will fund a grant to {partner} for a youth vaping prevention campaign.",
        impact="200 residents enrolled in cessation classes", plan="Tobacco cessation classes in three towns"),
    "weight": dict(
        need="Obesity and physical activity", row=("Adults with obesity", "38%", "33%"),
        chart="Share of adults with obesity, by area",
        data="Adult obesity has risen to 38 percent, and one adult in three reports no physical activity outside work.",
        heard="Survey respondents said there is nowhere safe to walk after dark.",
        past="Since the previous assessment, we offer a walking group that meets at the hospital each Tuesday for exercise.",
        internal="The hospital will offer a free nutrition class and a walking group each month.",
        partnership="In partnership with {partner}, the hospital will open the school gym for evening exercise.",
        grant="The hospital will sponsor {partner} to mark a walking trail for physical activity.",
        impact="150 residents in the walking group", plan="Monthly nutrition class and walking group"),
    "financial": dict(
        need="Cost of care", row=("Adults under 65 who are uninsured", "11%", "8%"),
        chart="Share of adults under 65 who are uninsured, by area",
        data="Eleven percent of working-age adults are uninsured, and medical debt was the top worry in the survey.",
        heard="Survey respondents said they put off care because of billing surprises.",
        past="Since the previous assessment, the hospital doubled the income limit of its charity care policy.",
        internal="The hospital will expand its financial assistance program and shorten the application to one page.",
        partnership="The hospital will partner with {partner} to provide Medicaid enrollment assistance at the clinic.",
        grant="The hospital will fund a grant to {partner} for benefits navigation at the food bank.",
        impact="a financial assistance decision within five days", plan="One-page financial assistance application"),
    "workforce": dict(
        need="Health workforce", row=("Nursing vacancies at local employers", "19%", "12%"),
        chart="Nursing vacancies at local employers, by area",
        data="Three of the county's seven family physicians plan to retire within five years, and local employers cannot recruit nurses.",
        heard="Focus group participants described students leaving the county to train and not returning.",
        past="Since the previous assessment, the hospital hosted its first nursing student placements.",
        internal="The hospital will recruit one family physician and will offer a nursing student scholarship each year.",
        partnership="The hospital will partner with {partner} on a training program for medical assistants.",
        grant="The hospital will fund a grant to {partner} for a high school health careers course and workforce fair.",
        impact="one scholarship and six trainees a year", plan="Nursing student scholarship each year"),
    "telehealth": dict(
        need="Telehealth", row=("Households with a connection fast enough for a video visit", "58%", "81%"),
        chart="Share of households able to make a video visit, by area",
        data="Half of the households in the north of the county cannot make a telehealth visit from home.",
        heard="Survey respondents said they would use telehealth if a private room and a connection were available.",
        past="Since the previous assessment, we offer telemedicine follow-up for patients with diabetes.",
        internal="The hospital will offer telehealth visits from a private room at the public library.",
        partnership="The hospital will partner with {partner} to set up a telehealth room in each branch library.",
        grant="The hospital will fund a grant to {partner} to lend tablets for virtual care.",
        impact="600 telehealth visits a year", plan="Telehealth room at the public library"),
    # Transportation is a code of its own. Dental care is a subject the codebook has no domain for: the tool should notice it and suggest one.
    "transportation": dict(
        need="Transportation", row=("Households with no vehicle", "9%", "6%"), chart="Share of households with no vehicle, by area",
        data="Residents told us the bus route does not reach the clinic, and there is no service on weekends.",
        heard="Survey respondents said a ride to the clinic costs more than the visit.", past="", impact="", plan=""),
    "dental": dict(
        need="Dental care", row=("Residents per dentist", "4,100", "1,600"), chart="Residents per dentist, by area",
        data="There is one dentist for every 4,100 residents, and none accepts new adult patients.",
        heard="Focus group participants described pulling a tooth at home.", past="", impact="", plan=""),
}

# Each plan: (subject, how the hospital is involved, partner, resources). Each declined need: (subject, reason, organisation).
HOSPITALS = [
    dict(id="9_901", name="Riverbend Community Hospital", county="Alder County", state="MI", setting="rural", beds=25, system="",
         clinic="rural health clinic", dept="Alder County Public Health", people=412, color=(0.10, 0.27, 0.49),
         plans=[("behavioral", ["internal", "partnership"], "Alder County Public Health", "$180,000 per year and 2.0 FTE"),
                ("access", ["internal"], "", "$240,000 for staff in the first year"),
                ("food", ["partnership"], "the Alder County Food Bank", ""),
                ("childcare", ["grant"], "Little Sprouts Early Learning Center", "$60,000")],
         declined=[("housing", "because the Alder Housing Coalition is already addressing this need and the hospital lacks expertise in housing development"),
                   ("transportation", "")],
         gaps=["tobacco"],
         others=["the Alder County Food Bank", "the Alder Housing Coalition", "Northfork Counseling Center"]),
    dict(id="9_902", name="Tallow Ridge Memorial Hospital", county="Quill County", state="NE", setting="rural", beds=18, system="",
         clinic="family clinic", dept="the Quill County Health Department", people=268, color=(0.33, 0.24, 0.12),
         plans=[("access", ["internal"], "", "$95,000 per year"),
                ("elder", ["internal", "partnership"], "Quill County Senior Services", "$120,000 and 1.5 FTE"),
                ("tobacco", ["partnership"], "the Prairie Lung Alliance", "$18,000"),
                ("behavioral", ["grant"], "Open Door Counseling", "$40,000")],
         declined=[("dental", "because no dentist practises in the county and the hospital has no dental staff")],
         others=["Quill County Senior Services", "Open Door Counseling", "the Tallow Ridge Ministerial Alliance"]),
    dict(id="9_903", name="Harrow Valley Medical Center", county="Brindle County", state="OH", setting="urban", beds=240, system="",
         clinic="outpatient center", dept="Brindle County Public Health", people=1840, color=(0.40, 0.11, 0.20),
         plans=[("behavioral", ["internal"], "", "$1.2 million over three years"),
                ("housing", ["partnership"], "the Brindle Housing Trust", "$250,000"),
                ("food", ["grant"], "Second Table Food Bank", "$150,000"),
                ("women", ["internal", "partnership"], "the Brindle Birth Network", "$310,000 and 3.0 FTE"),
                ("weight", ["internal"], "", ""),
                ("workforce", ["partnership"], "Brindle Community College", "$85,000")],
         declined=[("transportation", "because the regional transit authority is already addressing this need")],
         aside=[("telehealth", "internal")],
         others=["Second Table Food Bank", "the Brindle Housing Trust", "Harbor Light Recovery Center", "the Brindle Birth Network"]),
    dict(id="9_904", name="Lantern Health Eastgate Hospital", county="Marlow County", state="TX", setting="urban", beds=310, system="Lantern Health System",
         clinic="Eastgate clinic", dept="Marlow County Public Health", people=2210, color=(0.05, 0.36, 0.38),
         plans=[("access", ["internal"], "", "$2.4 million"),
                ("behavioral", ["partnership"], "the Marlow County Crisis Network", "$400,000"),
                ("financial", ["internal", "partnership"], "the Marlow Benefits Center", "$90,000"),
                ("housing", ["grant"], "the Eastgate Housing Collaborative", "$200,000")],
         declined=[("tobacco", "")],
         others=["the Marlow County Crisis Network", "the Eastgate Housing Collaborative", "the Marlow Benefits Center"]),
    dict(id="9_905", name="Lantern Health Pecan Flats Hospital", county="Pecan County", state="TX", setting="rural", beds=25, system="Lantern Health System",
         clinic="Pecan Flats clinic", dept="the Pecan County Health Office", people=305, color=(0.05, 0.36, 0.38),
         plans=[("access", ["internal"], "", "$160,000"),
                ("telehealth", ["internal"], "", "$70,000"),
                ("food", ["partnership"], "the Pecan Flats Food Pantry", ""),
                ("elder", ["grant"], "Pecan County Meals on Wheels", "$25,000")],
         declined=[("housing", "due to limited resources at a hospital of this size")],
         others=["the Pecan Flats Food Pantry", "Pecan County Meals on Wheels"]),
    dict(id="9_906", name="Cedar Hollow Hospital", county="Tamarack County", state="WA", setting="rural", beds=42, system="",
         clinic="walk-in clinic", dept="Tamarack County Public Health", people=530, color=(0.13, 0.33, 0.20),
         plans=[("behavioral", ["internal"], "", "$210,000 and 2.0 FTE"),
                ("women", ["partnership"], "the Tamarack Midwives Cooperative", "$55,000"),
                ("childcare", ["grant"], "Cedar Hollow Family Center", "$30,000"),
                ("weight", ["internal"], "", "$12,000")],
         declined=[("dental", "")],
         others=["the Tamarack Midwives Cooperative", "Cedar Hollow Family Center", "the Tamarack Trails Association"]),
    dict(id="9_907", name="Mossgrove District Hospital", county="Fennick County", state="AR", setting="rural", beds=30, system="",
         clinic="primary care clinic", dept="the Fennick County Health Unit", people=356, color=(0.28, 0.18, 0.42),
         plans=[("food", ["internal", "grant"], "the Fennick Food Shelf", "$45,000"),
                ("tobacco", ["internal"], "", "$9,000"),
                ("access", ["partnership"], "Delta Specialty Outreach", "$130,000"),
                ("elder", ["internal"], "", "$60,000 and 1.0 FTE")],
         declined=[("housing", "because the Fennick Housing Authority is already addressing this need"), ("transportation", "")],
         others=["the Fennick Food Shelf", "the Fennick Housing Authority", "Delta Specialty Outreach"]),
    dict(id="9_908", name="Saint Brannoc Medical Center", county="Ocotillo County", state="AZ", setting="urban", beds=150, system="",
         clinic="downtown clinic", dept="Ocotillo County Public Health", people=1125, color=(0.45, 0.22, 0.08),
         plans=[("behavioral", ["internal", "partnership"], "the Ocotillo Recovery Alliance", "$520,000"),
                ("financial", ["internal"], "", "$75,000"),
                ("workforce", ["internal"], "", "$140,000"),
                ("telehealth", ["partnership"], "the Ocotillo Library District", "$48,000")],
         declined=[("housing", "because the city housing office is already addressing this need and the hospital lacks expertise in this area")],
         others=["the Ocotillo Recovery Alliance", "the Ocotillo Library District", "Desert Table Community Kitchen"]),
]
BY_ID = {h["id"]: h for h in HOSPITALS}


def fill(text: str, h: dict, partner: str = "") -> str:
    return text.format(county=h["county"], clinic=h["clinic"], partner=partner)


def subjects(h: dict) -> list[str]:
    """Every need the hospital prioritises: the ones it plans for, the ones it declines, one it says nothing more
    about (a gap), and one it plans for in a paragraph that is not set out like the others."""
    return [p[0] for p in h["plans"]] + [d[0] for d in h["declined"]] + list(h.get("gaps", [])) + [s for s, _ in h.get("aside", [])]


# ---------------------------------------------------------------------------------------------------
# The documents, as pages of blocks. A block is ("h", text), ("p", text), ("need", label, body), ("ol", items),
# ("toc", rows), ("table", head, rows, widths), ("chart", title, bars), ("lines", lines) or ("cover", name, title).
# ---------------------------------------------------------------------------------------------------
def chna_pages(h: dict, short: bool = False) -> list[list]:
    subs = subjects(h)
    planned = [p[0] for p in h["plans"]]
    lead = BANK[planned[0]]
    pages = [
        [("cover", h["name"], "2025 Community Health Needs Assessment")],
        [("h", "Table of Contents"), ("toc", [("Letter from the Chief Executive", 3), ("Community Served", 4), ("Process and Methods", 5),
                                              ("Community Input", 6), ("Health Indicators", 7), ("What We Heard", 9), ("Prioritized Health Needs", 10),
                                              ("Community Resources", 11), ("Evaluation of Impact", 12), ("Appendix A: Survey Instrument", 13)])],
        [("h", "Letter from the Chief Executive"),
         ("p", f"Every three years {h['name']} asks the people of {h['county']} what stands between them and good health. This report is what they told us. "
               "Over the past three years we provide free flu shot clinics at the county fair and at both senior centers. "
               f"We are grateful to the {h['people']:,} residents who answered the survey and to our partners at {h['dept'].removeprefix('the ')}.")],
        [("h", "Community Served"),
         ("p", f"The community served by {h['name']} is {h['county']}, which is also its primary service area. "
               + ("Many rural residents drive more than forty minutes to reach a clinic. " if h["setting"] == "rural" else
                  "Most patients live within eight miles of the hospital, and a third of them rent their home. ")
               + "The county was chosen because four of every five patients admitted last year live in it.")],
        [("h", "Process and Methods"),
         ("p", "This assessment used three methods: a community survey, a set of focus groups, and a review of public data sources. "
               "The survey was offered on paper and online from March to May. Data sources include the state health department, the census and the hospital's own records. "
               "Information gaps remain for residents who do not speak English at home.")],
        [("h", "Community Input"),
         ("p", f"Community input was gathered from {h['people']:,} survey responses, four focus groups and interviews with {h['dept']}, the public health department for the county. "
               "Written comments on the previous assessment were also read; two were received.")]
        + [("p", " ".join(fill(BANK[s]["heard"], h) for s in subs[:3]))],
        [("h", "Health Indicators"),
         ("p", "The table compares the county with the state on the measures behind each need. Figures are the most recent available."),
         ("table", ["Indicator", h["county"], "State"], [list(BANK[s]["row"]) for s in subs], [300, 92, 92]),
         ("p", " ".join(fill(BANK[s]["data"], h) for s in subs[:2]))],
        [("h", "Health Indicators at a Glance"), ("chart", lead["chart"], [(h["county"], lead["row"][1]), ("State", lead["row"][2])])],
        [("h", "What We Heard"),
         ("p", " ".join(fill(BANK[s]["heard"], h) for s in subs[3:]) or "Residents spoke most often about the cost of care."),
         ("p", " ".join(fill(BANK[s]["data"], h) for s in subs[2:]))],
        [("h", "Prioritized Health Needs"),
         ("p", "A committee of hospital leaders, public health staff and residents ranked the significant health needs using three criteria: how many people are "
               "affected, how serious the harm is, and whether the hospital can make a difference. The prioritized needs are:"),
         ("ol", [BANK[s]["need"] for s in subs])],
        [("h", "Community Resources"),
         ("p", f"Existing community resources available to address these needs include {', '.join(h['others'][:-1])} and {h['others'][-1]}. "
               f"The hospital's own resources include its {h['clinic']} and its financial assistance program, which covered {h['people'] * 3:,} patients last year.")],
        [("h", "Evaluation of Impact"),
         ("p", "This section is the evaluation of the impact of actions taken since the previous CHNA. "
               + " ".join(fill(BANK[s]["past"], h) for s in planned[:3] if BANK[s]["past"]))],
    ]
    if not short:
        pages += [
            [("h", "Appendix A: Survey Instrument"),
             ("lines", ["1. How would you rate your own health?", "2. In the past year, was there a time you needed care and did not get it?",
                        "3. What are the three most important health problems where you live?", "4. Where do you usually go when you are sick?",
                        "5. How far do you travel to see a doctor?"])],
            [("h", "Appendix B: Data Tables"),
             ("table", ["Measure", "2022", "2025"], [["Survey responses", f"{int(h['people'] * 0.8):,}", f"{h['people']:,}"], ["Focus groups held", "3", "4"],
                                                    ["Interviews with partner organisations", "9", "12"]], [300, 92, 92])],
        ]
    return pages


def plan_block(h: dict, plan: tuple) -> tuple:
    subject, hows, partner, resources = plan
    b = BANK[subject]
    body = " ".join(fill(b[how], h, partner) for how in hows) + f" Anticipated impact: {b['impact']}."
    if resources:
        body += f" Resources: {resources}."
    return ("need", b["need"], body)


def is_pages(h: dict, cover: bool = True) -> list[list]:
    blocks = [plan_block(h, p) for p in h["plans"]]
    pages = [[("cover", h["name"], "Implementation Strategy 2026-2028")]] if cover else []
    pages.append([("h", "Implementation Strategy 2026-2028" if not cover else "Introduction"),
                  ("p", f"This implementation strategy responds to the 2025 Community Health Needs Assessment. It describes what {h['name']} will do about each "
                        f"significant health need, the resources it will commit and the organisations it will work with. It was written with {h['dept']} and reviewed "
                        "by the community benefit committee.")])
    for i in range(0, len(blocks), 2):
        pages.append([("h", "Priority strategies")] + blocks[i:i + 2])
    pages.append([("h", "Planned resources"),
                  ("p", "The table lists the main activity for each need, the organisation the hospital will work with, and what the hospital will commit each year."),
                  ("table", ["Need", "Main activity", "Partner", "Each year"],
                   [[BANK[s]["need"], BANK[s]["plan"], partner.removeprefix("the ") or "None", (res.split(" and ")[0].split(" per ")[0].split(" for ")[0].split(" over ")[0] or "Not stated")]
                    for s, _, partner, res in h["plans"]], [118, 212, 110, 62])])
    pages.append([("h", "Needs the hospital will not address")]
                 + [("need", BANK[s]["need"], f"The hospital will not address {BANK[s]['need'].lower()} directly {reason}." if reason
                     else f"The hospital will not address {BANK[s]['need'].lower()} in this cycle.") for s, reason in h["declined"]])
    if h.get("aside"):                                # a plan stated in running text, not under a "Need:" heading like the others
        pages.append([("h", "Other commitments"),
                      ("p", "Two further commitments were made after the committee met. " + " ".join(fill(BANK[s][how], h) for s, how in h["aside"]))])
    pages.append([("h", "Adoption"), ("p", "Adopted by the Board of Trustees on 12 November 2025.")])
    return pages


def system_chna_pages(system: str, members: list[dict]) -> list[list]:
    pages = [
        [("cover", system, "2025 Community Health Needs Assessment")],
        [("h", "Table of Contents"), ("toc", [("Process and Methods", 3), ("Community Input", 4), ("Community Resources", 5)]
                                           + [(m["name"], 6 + 3 * i) for i, m in enumerate(members)])],
        [("h", "Process and Methods"),
         ("p", f"{system} carried out one assessment for all of its hospitals. It used three methods: a community survey, focus groups, and a review of public "
               "data sources. Each hospital has its own section, with its own community and its own needs.")],
        [("h", "Community Input"),
         ("p", "Community input was gathered through a survey, focus groups in each county, and interviews with each public health department. "
               "Survey respondents said the wait for counseling is the hardest part of getting help.")],
        [("h", "Community Resources"),
         ("p", "Existing community resources available across the region include " + ", ".join(sorted({o for m in members for o in m["others"]})) + ".")],
    ]
    for m in members:
        subs = subjects(m)
        pages += [
            [("h", m["name"]),
             ("p", f"The community served by {m['name']} is {m['county']}. " + " ".join(fill(BANK[s]["data"], m) for s in subs[:3]))],
            [("h", "Health Indicators"),
             ("p", f"The table compares {m['county']} with the state."),
             ("table", ["Indicator", m["county"], "State"], [list(BANK[s]["row"]) for s in subs], [300, 92, 92]),
             ("p", " ".join(fill(BANK[s]["heard"], m) for s in subs[:2]))],
            [("h", "Prioritized Health Needs"),
             ("p", f"The committee for {m['county']} ranked the significant health needs. The prioritized needs are:"),
             ("ol", [BANK[s]["need"] for s in subs]),
             ("p", "This section also serves as the evaluation of the impact of actions since the previous CHNA. "
                   + " ".join(fill(BANK[s]["past"], m) for s in subs[:2] if BANK[s]["past"]))],
        ]
    return pages


def plain(blocks: list) -> str:
    """One page as plain text: what a person reading the page would type out."""
    out = []
    for kind, *a in blocks:
        if kind == "cover":
            out += [a[0], a[1]]
        elif kind in ("h", "p"):
            out.append(a[0])
        elif kind == "need":
            out += [f"Need: {a[0]}", a[1]]
        elif kind == "ol":
            out += [f"{n}. {item}" for n, item in enumerate(a[0], start=1)]
        elif kind == "toc":
            out += [f"{label} .......... {page}" for label, page in a[0]]
        elif kind == "table":
            out += [" | ".join(a[0])] + [" | ".join(r) for r in a[1]]
        elif kind == "chart":
            out += [f"[Figure: {a[0]}]"] + [f"{label}: {value}" for label, value in a[1]]
        elif kind == "lines":
            out += a[0]
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------------
# Writing the files
# ---------------------------------------------------------------------------------------------------
W, H, LEFT, RIGHT = 612, 792, 64, 548
INK, MUTED = (0.13, 0.15, 0.19), (0.45, 0.48, 0.53)


def width(text: str, size: float, bold: bool = False) -> float:
    return pymupdf.get_text_length(text, fontname="hebo" if bold else "helv", fontsize=size)


def wrap(text: str, size: float, room: float, bold: bool = False) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and width(trial, size, bold) > room:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


def write_pdf(path: Path, pages: list[list], running: str, color: tuple) -> None:
    doc = pymupdf.open()
    for number, blocks in enumerate(pages, start=1):
        page = doc.new_page(width=W, height=H)
        put = lambda x, y, text, size=10.5, bold=False, ink=INK: page.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv", color=ink)
        y = 84.0
        for kind, *a in blocks:
            if kind == "cover":
                page.draw_rect(pymupdf.Rect(0, 0, W, 300), color=None, fill=color)
                page.draw_rect(pymupdf.Rect(LEFT, 318, LEFT + 70, 322), color=None, fill=color)
                for n, line in enumerate(wrap(a[0], 28, RIGHT - LEFT, True)):
                    put(LEFT, 200 + 34 * n, line, 28, True, (1, 1, 1))
                put(LEFT, 356, a[1], 17, True)
                put(LEFT, 380, "Synthetic sample document. This organisation does not exist.", 9.5, False, MUTED)
                y = 420
            elif kind == "h":
                put(LEFT, y, a[0], 18, True, color)
                page.draw_rect(pymupdf.Rect(LEFT, y + 9, LEFT + 46, y + 11.5), color=None, fill=color)
                y += 40
            elif kind == "p":
                for line in wrap(a[0], 10.5, RIGHT - LEFT):
                    put(LEFT, y, line)
                    y += 15.5
                y += 12
            elif kind == "need":
                put(LEFT, y, f"Need: {a[0]}", 11.5, True)
                y += 17
                for line in wrap(a[1], 10.5, RIGHT - LEFT):
                    put(LEFT, y, line)
                    y += 15.5
                y += 20
            elif kind == "ol":
                for n, item in enumerate(a[0], start=1):
                    put(LEFT + 12, y, f"{n}. {item}", 11)
                    y += 19
                y += 10
            elif kind == "toc":
                for label, target in a[0]:
                    put(LEFT, y, f"{label} .......... {target}")
                    y += 19
            elif kind == "lines":
                for line in a[0]:
                    put(LEFT, y, line)
                    y += 18
            elif kind == "table":
                head, rows, widths = a
                xs = [LEFT]
                for w_ in widths:
                    xs.append(xs[-1] + w_)
                top, row_h = y - 6, 24
                page.draw_rect(pymupdf.Rect(xs[0], top, xs[-1], top + row_h), color=None, fill=(0.93, 0.95, 0.97))
                for r, row in enumerate([head] + rows):
                    for c, cell in enumerate(row):
                        size = 9.2
                        while width(cell, size, r == 0) > widths[c] - 10 and size > 6.4:
                            size -= 0.2
                        put(xs[c] + 5, top + row_h * r + 15.5, cell, size, r == 0)
                for r in range(len(rows) + 2):
                    page.draw_line((xs[0], top + row_h * r), (xs[-1], top + row_h * r), color=(0.62, 0.66, 0.72), width=0.6)
                for x in xs:
                    page.draw_line((x, top), (x, top + row_h * (len(rows) + 1)), color=(0.62, 0.66, 0.72), width=0.6)
                y = top + row_h * (len(rows) + 1) + 30
            elif kind == "chart":
                title, bars = a
                put(LEFT, y, title, 12.5, True)
                base, left, full = y + 300, LEFT + 40, 380
                number_of = lambda v: float(v.replace("%", "").replace(",", ""))
                peak = max(number_of(v) for _, v in bars) * 1.25
                for g in range(11):                       # grid lines and tick marks: this is what marks the page as a chart
                    gy = base - 26 * g
                    page.draw_line((left, gy), (left + full, gy), color=(0.86, 0.88, 0.91), width=0.5)
                    page.draw_line((left - 4, gy), (left, gy), color=INK, width=0.6)
                for t in range(24):
                    page.draw_line((left + full * t / 23, base), (left + full * t / 23, base + 3), color=INK, width=0.5)
                page.draw_line((left, base), (left + full, base), color=INK, width=0.9)
                page.draw_line((left, base), (left, base - 262), color=INK, width=0.9)
                for n, (label, value) in enumerate(bars):
                    x0 = left + 60 + n * 150
                    tall = 260 * number_of(value) / peak
                    page.draw_rect(pymupdf.Rect(x0, base - tall, x0 + 84, base), color=None, fill=color if n == 0 else (0.62, 0.66, 0.72))
                    put(x0 + 42 - width(value, 12, True) / 2, base - tall - 8, value, 12, True)
                    put(x0 + 42 - width(label, 10) / 2, base + 18, label, 10)
                y = base + 50
        if blocks[0][0] != "cover":
            put(LEFT, H - 40, f"{running} - Synthetic sample document - {number}", 8, False, MUTED)
    doc.save(str(path), deflate=True, garbage=3)
    doc.close()


def write_scan(path: Path, source: Path) -> None:
    """The same pages as pictures only, a little grey and slightly turned, the way a scanned report arrives."""
    src, out = pymupdf.open(str(source)), pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=120, colorspace=pymupdf.csGRAY)
        sheet = out.new_page(width=W, height=H)
        sheet.draw_rect(sheet.rect, color=None, fill=(0.955, 0.95, 0.94))
        sheet.insert_image(pymupdf.Rect(10, 6, W - 4, H - 8), stream=pix.tobytes("jpeg", jpg_quality=62))
    out.save(str(path), deflate=True, garbage=3)


def write_word(path: Path, pages: list[list]) -> None:
    import docx
    document = docx.Document()
    for number, blocks in enumerate(pages):
        if number:
            document.add_page_break()
        for kind, *a in blocks:
            if kind == "cover":
                document.add_heading(a[0], 0)
                document.add_paragraph(a[1])
                document.add_paragraph("Synthetic sample document. This organisation does not exist.")
            elif kind == "h":
                document.add_heading(a[0], 1)
            elif kind == "p":
                document.add_paragraph(a[0])
            elif kind == "need":
                document.add_paragraph(f"Need: {a[0]}")
                document.add_paragraph(a[1])
            elif kind == "ol":
                for n, item in enumerate(a[0], start=1):
                    document.add_paragraph(f"{n}. {item}")
            elif kind in ("toc", "lines"):
                for line in (a[0] if kind == "lines" else [f"{label} .......... {target}" for label, target in a[0]]):
                    document.add_paragraph(line)
            elif kind == "table":
                table = document.add_table(rows=1 + len(a[1]), cols=len(a[0]))
                table.style = "Table Grid"
                for r, row in enumerate([a[0]] + a[1]):
                    for c, cell in enumerate(row):
                        table.cell(r, c).text = cell
            elif kind == "chart":
                document.add_paragraph(f"[Figure: {a[0]}]")
                for label, value in a[1]:
                    document.add_paragraph(f"{label}: {value}")
    document.save(str(path))


def write_slides(path: Path, pages: list[list]) -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    deck = Presentation()
    for blocks in pages:
        slide = deck.slides.add_slide(deck.slide_layouts[5])                # a title, and room below it
        title, body = "", []
        for kind, *a in blocks:
            if kind == "cover":
                title, body = a[0], [a[1], "Synthetic sample document. This organisation does not exist."]
            elif kind == "h":
                title = a[0]
            elif kind == "p":
                body.append(a[0])
            elif kind == "need":
                body += [f"Need: {a[0]}", a[1]]
            elif kind == "ol":
                body += [f"{n}. {item}" for n, item in enumerate(a[0], start=1)]
            elif kind in ("toc", "lines"):
                body += a[0] if kind == "lines" else [f"{label} .......... {target}" for label, target in a[0]]
            elif kind == "chart":
                body += [f"[Figure: {a[0]}]"] + [f"{label}: {value}" for label, value in a[1]]
            elif kind == "table":
                shape = slide.shapes.add_table(1 + len(a[1]), len(a[0]), Inches(0.5), Inches(4.3), Inches(9), Inches(0.4 * (1 + len(a[1]))))
                for r, row in enumerate([a[0]] + a[1]):
                    for c, cell in enumerate(row):
                        shape.table.cell(r, c).text = cell
                        shape.table.cell(r, c).text_frame.paragraphs[0].font.size = Pt(11)
        slide.shapes.title.text = title
        box = slide.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(9), Inches(2.6)).text_frame
        box.word_wrap = True
        for n, line in enumerate(body):
            para = box.paragraphs[0] if n == 0 else box.add_paragraph()
            para.text = line
            para.font.size = Pt(13)
    deck.save(str(path))


# ---------------------------------------------------------------------------------------------------
# Form 990, Schedule H, Part I, line 7. Laid out like the form; the figures add up.
# ---------------------------------------------------------------------------------------------------
ROWS_990 = [("a", ["Financial Assistance at cost", "(from Worksheet 1)  ."]), ("b", ["Medicaid (from Worksheet 3,", "column a) ."]),
            ("c", ["Costs of other means-tested", "government programs (from", "Worksheet 3, column b)  ."]),
            ("d", ["Total Financial Assistance and", "Means-Tested Government", "Programs ."]), ("-", ["Other Benefits"]),
            ("e", ["Community health improvement", "services and community benefit", "operations (from Worksheet 4)."]),
            ("f", ["Health professions education", "(from Worksheet 5)  ."]), ("g", ["Subsidized health services (from", "Worksheet 6)   ."]),
            ("h", ["Research (from Worksheet 7)  ."]), ("i", ["Cash and in-kind contributions", "for community benefit (from", "Worksheet 8)   ."]),
            ("j", ["Total. Other Benefits"]), ("k", ["Total. Add lines 7d and 7j"])]


def figures_990(h: dict) -> dict:
    """Total expense, offsetting revenue and net for each row, scaled to the hospital's size."""
    rng = random.Random(h["id"])
    scale = h["beds"] * rng.uniform(26_000, 34_000)
    expense = int(h["beds"] * rng.uniform(1.5, 1.9) * 1_000_000)
    amount = lambda share: int(scale * share / 50) * 50
    rows = {"a": (amount(0.9), 0), "b": (amount(7.4), amount(5.8)), "e": (amount(0.45), amount(0.03)),
            "f": (amount(0.14), 0), "g": (amount(2.3), amount(1.6)), "i": (amount(0.08), 0)}
    rows["d"] = tuple(sum(rows[k][i] for k in "ab") for i in (0, 1))
    rows["j"] = tuple(sum(rows[k][i] for k in "efgi") for i in (0, 1))
    rows["k"] = tuple(rows["d"][i] + rows["j"][i] for i in (0, 1))
    return {"expense": expense, "rows": rows, "activities": {"e": (str(rng.randint(4, 9)), f"{rng.randint(900, 4200):,}"), "g": (str(rng.randint(1, 3)), "")}}


def write_990(path: Path, h: dict) -> None:
    fig = figures_990(h)
    doc = pymupdf.open()
    first = doc.new_page(width=W, height=H)
    for n, (line, size) in enumerate([("Form 990", 22), ("Return of Organization Exempt From Income Tax", 13), (h["system"] or h["name"], 13)]):
        first.insert_text((LEFT, 96 + 30 * n), line, fontsize=size, fontname="hebo" if n == 0 else "helv", color=INK)
    first.insert_text((LEFT, 200), "Synthetic sample document. All figures are invented.", fontsize=9.5, fontname="helv", color=MUTED)
    page = doc.new_page(width=W, height=H)
    put = lambda x, y, text, size=8.2, bold=False: page.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv", color=INK)
    y = 50.0
    for line, size, bold in [("SCHEDULE H", 13, True), ("(Form 990)", 9, False), ("Hospitals", 12, True), ("Part I", 10, True),
                             ("Financial Assistance and Certain Other Community Benefits at Cost", 10, True), ("7", 9, True),
                             ("Financial Assistance and Certain Other Community Benefits at Cost", 9, False)]:
        put(40, y, line, size, bold)
        y += size + 6
    columns = [40, 190, 262, 322, 392, 462, 528, 580]
    heads = [["Financial Assistance and", "Means-Tested", "Government Programs"], ["(a) Number of activities or", "programs (optional)"],
             ["(b) Persons served", "(optional)"], ["(c) Total community", "benefit expense"], ["(d) Direct offsetting", "revenue"],
             ["(e) Net community", "benefit expense"], ["(f) Percent", "of total", "expense"]]
    top = y
    for c, lines in enumerate(heads):
        for n, line in enumerate(lines):
            put(columns[c] + 3, top + 10 + 9 * n, line, 6.2)
    y = top + 40
    page.draw_line((40, top), (580, top), color=INK, width=0.6)
    for letter, label in ROWS_990:
        page.draw_line((40, y - 4), (580, y - 4), color=(0.6, 0.6, 0.6), width=0.4)
        row_top = y
        if letter != "-":
            put(42, y + 7.5, letter, 8.2, True)
        for n, line in enumerate(label):
            put(56 if letter != "-" else 42, y + 8.5 + 9.5 * n, line, 7.6, letter == "-")
        y = row_top + 9.5 * len(label) + 8
        if letter in fig["rows"]:
            total, offset = fig["rows"][letter]
            cells = [*fig["activities"].get(letter, ("", "")), f"{total:,}", f"{offset:,}" if offset else "", f"{total - offset:,}",
                     f"{(total - offset) / fig['expense'] * 100:.3f} %"]
            for c, cell in enumerate(cells, start=1):
                if cell:
                    put(columns[c + 1] - 5 - width(cell, 8.2), y - 5, cell)
    page.draw_line((40, y - 4), (580, y - 4), color=INK, width=0.6)
    for x in columns:
        page.draw_line((x, top), (x, y - 4), color=(0.6, 0.6, 0.6), width=0.4)
    for n, line in enumerate(["8", "Part II", "Community Building Activities"]):
        put(40, y + 16 + 13 * n, line, 9, n == 1)
    doc.save(str(path), deflate=True, garbage=3)


# ---------------------------------------------------------------------------------------------------
def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*"):
        if old.is_file():
            old.unlink()
    readings: dict = {}

    def remember(path: Path, pages: list[list], only_charts: bool) -> None:
        """What each page picture says, for the stand-in, which cannot see."""
        for number, blocks in enumerate(pages, start=1):
            chart = next((b for b in blocks if b[0] == "chart"), None)
            if only_charts and not chart:
                continue
            text = "\n".join([f"[Figure: {chart[1]}]"] + [f"{label}: {value}" for label, value in chart[2]]) if only_charts else plain(blocks)
            readings[hashlib.sha256(pagereader.page_image(path, number)).hexdigest()] = {
                "text": text, "has_table": any(b[0] == "table" for b in blocks), "has_figure": bool(chart)}

    def pdf(name: str, pages: list[list], running: str, color: tuple) -> Path:
        path = OUT / name
        write_pdf(path, pages, running, color)
        remember(path, pages, only_charts=True)
        return path

    files, sets = {}, []

    def entry(name: str, uses: list[tuple[str, str]], note: str, **more) -> dict:
        return {"name": name, "path": name, "sha256": sha(OUT / name), "as": [{"hospital": h, "doc_type": t} for h, t in uses], "note": note, **more}

    def card(h: dict) -> dict:
        return {"id": h["id"], "name": h["name"], "state": h["state"], "setting": h["setting"], "beds": h["beds"], "system_name": h["system"]}

    # 9_901 and 9_907: three PDFs each
    for hid, loaded in (("9_901", True), ("9_907", False)):
        h = BY_ID[hid]
        pdf(f"{hid}_CHNA.pdf", chna_pages(h), f"{h['name']} - 2025 Community Health Needs Assessment", h["color"])
        pdf(f"{hid}_IS.pdf", is_pages(h), f"{h['name']} - Implementation Strategy 2026-2028", h["color"])
        write_990(OUT / f"{hid}_990.pdf", h)
        sets.append({"id": hid, "title": f"{h['name']}: three PDFs", "preloaded": loaded,
                     "description": "A needs assessment with a table and a chart page, an implementation strategy with a budget table, and Form 990.",
                     "hospitals": [card(h)],
                     "files": [entry(f"{hid}_CHNA.pdf", [(hid, "CHNA")], "PDF with a table and a chart page"),
                               entry(f"{hid}_IS.pdf", [(hid, "IS")], "PDF with a budget table"), entry(f"{hid}_990.pdf", [(hid, "990")], "Form 990")]})

    # 9_902: a scanned assessment, a Word strategy
    h = BY_ID["9_902"]
    pages = chna_pages(h, short=True)
    pages = [p for p in pages if p[0][0] != "h" or p[0][1] != "Health Indicators at a Glance"]
    write_pdf(OUT / "_text.pdf", pages, f"{h['name']} - 2025 Community Health Needs Assessment", h["color"])
    write_scan(OUT / "9_902_CHNA.pdf", OUT / "_text.pdf")
    (OUT / "_text.pdf").unlink()
    remember(OUT / "9_902_CHNA.pdf", pages, only_charts=False)
    write_word(OUT / "9_902_IS.docx", is_pages(h))
    write_990(OUT / "9_902_990.pdf", h)
    sets.append({"id": "9_902", "title": f"{h['name']}: a scan and a Word file", "preloaded": True,
                 "description": "The needs assessment is a scan with no text in it, so every page is read from its picture. The strategy is a Word file.",
                 "hospitals": [card(h)],
                 "files": [entry("9_902_CHNA.pdf", [("9_902", "CHNA")], "Scanned PDF: pictures of pages"), entry("9_902_IS.docx", [("9_902", "IS")], "Word file"),
                           entry("9_902_990.pdf", [("9_902", "990")], "Form 990")]})

    # 9_903: a PowerPoint assessment, a PDF strategy
    h = BY_ID["9_903"]
    write_slides(OUT / "9_903_CHNA.pptx", chna_pages(h, short=True))
    pdf("9_903_IS.pdf", is_pages(h), f"{h['name']} - Implementation Strategy 2026-2028", h["color"])
    write_990(OUT / "9_903_990.pdf", h)
    sets.append({"id": "9_903", "title": f"{h['name']}: a PowerPoint file and PDFs", "preloaded": True,
                 "description": "The needs assessment was published as slides. Each slide is read as a page.",
                 "hospitals": [card(h)],
                 "files": [entry("9_903_CHNA.pptx", [("9_903", "CHNA")], "PowerPoint file"), entry("9_903_IS.pdf", [("9_903", "IS")], "PDF with a budget table"),
                           entry("9_903_990.pdf", [("9_903", "990")], "Form 990")]})

    # 9_904 and 9_905: one system report and one Form 990 shared by two hospitals
    a, b = BY_ID["9_904"], BY_ID["9_905"]
    pdf("Lantern_Health_System_CHNA_2025.pdf", system_chna_pages("Lantern Health System", [a, b]), "Lantern Health System - 2025 Community Health Needs Assessment", a["color"])
    for h in (a, b):
        pdf(f"{h['id']}_IS.pdf", is_pages(h), f"{h['name']} - Implementation Strategy 2026-2028", h["color"])
    write_990(OUT / "Lantern_Health_System_990.pdf", a)
    sets.append({"id": "lantern", "title": "Lantern Health System: one report for two hospitals", "preloaded": True,
                 "description": "One needs assessment and one Form 990 cover both hospitals. The files are stored once; each hospital is read from the shared pages and its own section.",
                 "hospitals": [card(a), card(b)],
                 "files": [entry("Lantern_Health_System_CHNA_2025.pdf", [("9_904", "CHNA"), ("9_905", "CHNA")], "Shared by two hospitals"),
                           entry("9_904_IS.pdf", [("9_904", "IS")], "PDF"), entry("9_905_IS.pdf", [("9_905", "IS")], "PDF"),
                           entry("Lantern_Health_System_990.pdf", [("9_904", "990"), ("9_905", "990")], "One filing for the whole system")]})

    # 9_906: one file that holds both documents, fetched from a web address
    h = BY_ID["9_906"]
    pdf("cedar-hollow-chna-and-plan-2025.pdf", chna_pages(h, short=True) + is_pages(h, cover=False), f"{h['name']} - Community Health Needs Assessment and Implementation Strategy", h["color"])
    sets.append({"id": "9_906", "title": f"{h['name']}: one file, fetched from a web address", "preloaded": True,
                 "description": "The assessment and the strategy are in one file, which is split where the strategy begins. No Form 990 was added, so the profile shows it as missing.",
                 "hospitals": [card(h)],
                 "files": [entry("cedar-hollow-chna-and-plan-2025.pdf", [("9_906", "CHNA"), ("9_906", "IS")], "One file filed as both documents",
                                 source="web address", url="https://www.cedarhollow.example/community/chna-and-plan-2025.pdf")]})

    # 9_908: a Word assessment and a PowerPoint strategy
    h = BY_ID["9_908"]
    write_word(OUT / "9_908_CHNA.docx", chna_pages(h, short=True))
    write_slides(OUT / "9_908_IS.pptx", is_pages(h))
    write_990(OUT / "9_908_990.pdf", h)
    sets.append({"id": "9_908", "title": f"{h['name']}: Word and PowerPoint files", "preloaded": False,
                 "description": "A needs assessment in Word and a strategy published as slides, with Form 990.",
                 "hospitals": [card(h)],
                 "files": [entry("9_908_CHNA.docx", [("9_908", "CHNA")], "Word file"), entry("9_908_IS.pptx", [("9_908", "IS")], "PowerPoint file"),
                           entry("9_908_990.pdf", [("9_908", "990")], "Form 990")]})

    # A hand-coded sheet for 9_901, as a human coder might have filled it in: mostly the same as the tool, not entirely.
    h = BY_ID["9_901"]
    sheet = io.StringIO()
    out = csv.writer(sheet)
    out.writerow(["Hospital ID", "Hospital", "Document", "Domain", "Mechanism", "Evidence (quote / paraphrase)", "Location", "Confidence", "Notes"])
    hand = [("CHNA", "Mental Health, Substance Use Disorder, Addiction Services", "Names it a priority", "Ranked first among the prioritized needs", "p. 10", "High"),
            ("CHNA", "Food assistance", "Names it a priority", "Food security is ranked third", "p. 10", "High"),
            ("CHNA", "Childcare Access", "Names it a priority", "Childcare access is ranked fourth", "p. 10", "High"),
            ("CHNA", "Vaccine Access", "Runs it", "Free flu shot clinics at the county fair", "p. 3", "Medium"),
            ("IS", "Mental Health, Substance Use Disorder, Addiction Services", "Runs it", "Will hire two behavioral health counselors", "p. 3", "High"),
            ("IS", "Mental Health, Substance Use Disorder, Addiction Services", "Partners", "Weekly support group with Alder County Public Health", "p. 3", "High"),
            ("IS", "Food assistance", "Funds it", "Screening and same-day referral to the food pantry", "p. 4", "Medium"),
            ("IS", "Childcare Access", "Funds it", "Grant to Little Sprouts Early Learning Center", "p. 4", "High"),
            ("IS", "Housing assistance", "Partners", "Housing left to the Alder Housing Coalition", "p. 6", "Low"),
            ("IS", "Telehealth", "Runs it", "Video visits from the clinic", "p. 3", "Low")]
    for doc_type, domain, mechanism, evidence, location, confidence in hand:
        out.writerow([h["id"], h["name"], doc_type, domain, mechanism, evidence, location, confidence, ""])
    (OUT / "9_901_hand_coded.csv").write_text(sheet.getvalue(), encoding="utf-8", newline="")

    (OUT / "readings.json").write_text(json.dumps(readings, ensure_ascii=False), encoding="utf-8")
    (OUT / "index.json").write_text(json.dumps(sets, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(list(OUT.glob('*')))} files in {OUT}; {len(readings)} page pictures the stand-in can read; {len(sets)} sample folders")


if __name__ == "__main__":
    main()
