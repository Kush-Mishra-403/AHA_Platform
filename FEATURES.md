# Common Thread: every feature, explained

This document explains everything the platform does, area by area, in the order of the menu. For each area it says what the feature does, who uses it and where it is. Every setting is listed with its default in [Every setting](#every-setting), and the end-to-end flow is drawn in [`docs/flowchart.html`](docs/flowchart.html).

## Contents

1. [The documents and the codebook](#1-the-documents-and-the-codebook)
2. [People and roles](#2-people-and-roles)
3. [The layout](#3-the-layout)
4. [Upload and runs](#4-upload-and-runs)
5. [Reading the pages](#5-reading-the-pages)
6. [Form 990, Schedule H](#6-form-990-schedule-h)
7. [Classification](#7-classification)
8. [Checks before anything is accepted](#8-checks-before-anything-is-accepted)
9. [Review](#9-review)
10. [Second review and reviewer agreement](#10-second-review-and-reviewer-agreement)
11. [Human feedback loop](#11-human-feedback-loop)
12. [Codebook](#12-codebook)
13. [Hospital profile](#13-hospital-profile)
14. [Across hospitals](#14-across-hospitals)
15. [Report](#15-report)
16. [Search](#16-search)
17. [Document audit](#17-document-audit)
18. [Settings](#18-settings)
19. [Every setting](#every-setting)
20. [Built-in safeguards](#built-in-safeguards)
21. [The pipeline underneath](#the-pipeline-underneath)
22. [The mock and the version that runs with Claude](#the-mock-and-the-version-that-runs-with-claude)
23. [Words used](#words-used)

---

## 1. The documents and the codebook

**Three documents per hospital.**

| Document | Short name | What it says |
|---|---|---|
| Community Health Needs Assessment | CHNA, the needs report | The community's biggest health needs, written every three years |
| Implementation Strategy | IS, the action plan | What the hospital will do about each need, with whom and with what resources |
| Form 990, Schedule H | the tax form | What the hospital spent on community benefit |

**The codebook** is the team's agreed list of topics. It has 24 need codes (domains), each with a definition, what counts, what does not, and search words. Four more codes proposed by the pilot analysis are kept at the end and marked as proposals. Each passage also gets a mechanism, which says how the hospital is involved: **runs it**, **partners**, **funds it**, or **names it a priority**. Where the hospital acts, it gets an activity type: education, screening, treatment, financial assistance, grants or advocacy. A **coding policy** records the team's decisions on hard cases and is given to the AI with every page.

## 2. People and roles

Each person signs in with their own account and sees only what their role needs. The server refuses anything outside a person's role, so hiding a menu item is not the only protection.

| Role | What they see and do |
|---|---|
| **Administrator** | Everything, including the History log of every action, changing settings, sending a test alert, managing people and removing a hospital |
| **Reviewer** | Every tab except History: uploads and runs, review, the feedback loop, the codebook and its AI suggestions, results, the report, search with Ask the data, costs and model comparison. Settings and People can be read but not changed |
| **Second reviewer** | Only Second review, which holds the passages chosen for them, decided blind, and the codebook to read. They know they are the second reviewer |

Administrators add people, change roles and remove people under Settings, People. A removed person's decisions stay in the history. In the mock, **Work as** at the bottom of the menu switches between Ada (administrator), Ben (reviewer) and Cara (second reviewer).

## 3. The layout

Eleven menu items in three groups:

- **The work:** Upload and runs, Classification, Review, Human feedback loop, Codebook.
- **The results:** Hospital profile, Across hospitals, Report, Search.
- **Running it:** Document audit, Settings.

An item with several parts shows one row of tabs at the top, and every tab has its own address. A **Walkthrough** button explains every page.

## 4. Upload and runs

*Who: administrator or reviewer. Where: Upload and runs.*

- **Upload starts the run.** Drop files or whole folders. Each file is filed to its hospital and document type by its name, for example `9_901_CHNA.pdf`.
- **Kinds of file.** PDF, Word, PowerPoint, plain text and saved web pages, up to 80 MB each.
- **Fetch from a web address.** Give a direct link to a document.
- **Stored once.** The same file filed in two places is stored and read once.
- **One file, two documents.** A file that holds both the needs assessment and the action plan is split where the action plan begins.
- **One report, several hospitals.** A health system's shared report keeps the shared pages, plus each hospital's own section.
- **Stop, resume, repeat.** A run cut off by a restart resumes where it stopped. Its saved answers make a second pass almost free.
- **Start the run by itself** (setting, on by default). When it is off, a run waits until someone presses Run.
- **Sample folders** (mock only). Invented documents you can add yourself to see a run from the start.

## 5. Reading the pages

*Who: the computer. Where: Hospital profile, Document contents.*

- **Text, tables, scans and charts.** The text layer of each page is read first. A page is read from its picture only when needed: a scan, a chart page with little text, or a table the text loses.
- **Pages left out.** Contents pages, appendices of data tables and blank pages are set aside, so the AI reads only pages that can hold a finding. The page map shows what each page is and why a page was left out.
- **Read a page from its picture** (setting, default "when needed"). The other options are "also every chart page" and "never".
- **A cheap first reading** (setting, off by default). The cheapest model (Haiku) looks at each page first, and pages with nothing to classify are skipped by the main model. It saves a little, but a useful page can be skipped.
- **Federal content checklist.** Document contents also shows which of the ten parts listed in federal rule 26 CFR 1.501(r)-3 were found in the needs report and the action plan. It reports what was found in the text and is not a judgement about compliance.

## 6. Form 990, Schedule H

*Who: the computer, no AI. Where: Hospital profile, Reported spending.*

Three tables are read by a script, never guessed by the AI, because the form's layout is fixed:

| Table | What it holds | How it is checked |
|---|---|---|
| Part I, line 7 | Community benefit spending by category: financial assistance, Medicaid shortfall, community health improvement, health professions education, research, cash and in-kind contributions, and their subtotals | The rows must add up to the subtotals printed on the form |
| Part II | Community building: physical improvements and housing, economic development, coalition building and so on | The rows must add up to the total row |
| Part III | Bad debt and the Medicare shortfall | The Medicare shortfall must equal line 5 less line 6 |

Rows left blank on the form stay blank. A table that does not add up is flagged, never used quietly. Older results get Parts II and III read from their stored pages, with no new run.

## 7. Classification

*Who: the AI. Where: Classification.*

- **Priorities first.** Each document is read as a whole for its own list of priority needs. Every page is then classified knowing that list.
- **Each passage gets** a domain, a mechanism, an activity type where the hospital acts, the exact sentence as evidence with its page, and a score for how sure the AI is.
- **Scores come from meaning, not matching words.** The AI first says in one sentence what the passage means, judges how well that meaning fits the purpose of the code (core, edge or outside), reads the mechanism from the relationship described, and weighs the strongest reading against it. Anchors from 1.0 (unmistakable) to 0.0 (certainly not) define each part of the range, and any value between is allowed.
- **Why this score.** Under every AI score, on Classification and in Review, the passage shows its reason: what it means, its fit to the code, the strongest doubt, and how the score was reached (for example, the AI's confidence, times 0.9 for an inferred mechanism, against the bar, so accepted or sent to a person). This is shown whether the passage was accepted automatically or sent to a person. It is hidden in the blind check.
- **Who is speaking.** A resident's remark quoted in the report is not taken as the hospital's own priority.
- **What the AI is given.** The codebook, the coding policy, and worked examples from people's past decisions that have passed the feedback test (see [section 11](#11-human-feedback-loop)).
- **The passage table.** Every passage, with its score, its outcome and the page it came from. Thumbs up or thumbs down confirms or corrects an automatic passage from the table.
- **The model** (setting, default Claude Sonnet 5.5). Haiku is the cheapest and Opus the strongest.
- **Send runs as a batch** (setting, off by default). All the classifying calls of a run go in one batch at half price, answered within a day.
- **A need the community voices but the hospital does not adopt** (setting, default "left out"). The other options keep it in its own category or count it as a priority.

## 8. Checks before anything is accepted

*Who: the computer and the AI. Where: Settings, Runs and Review.*

**Always on:**

- **The quote check.** A script looks for every quoted sentence on the page it came from. A quote that is not there is not trusted and goes to a person.
- **A second reading.** A second, cheaper AI checks that the sentence really supports the domain and mechanism given.
- **Label rule and duplicates.** A heading or label alone is not a finding. Identical passages are merged.

**Switchable:**

| Check | Default | What it does | Cost |
|---|---|---|---|
| Read again with the neighbouring page | On | A doubtful passage is read again with the page before and after it, where its context often is | A little |
| A checker that argues against the code | Off | The strongest model argues against risky tags. The first model then keeps, changes or withdraws its answer | The most: about three times a normal run with all checks on |
| Read with the strongest model | Off | Opus reads again any passage that failed a check. Not offered when Opus already classifies | More |
| Check a gap before reporting it | On | Before the tool says a need has no plan, the whole action plan is searched for it | A little |

**Passed and sure?** A passage that passed every check, with a score above its domain's bar, is accepted with no person needed. Every domain starts with the same bar (0.6). Each domain's bar then moves with people's decisions, aiming for about 95 in 100 accepted passages being right. Everything else goes to a person.

**Passages the AI turns down are kept.** Passages scored below the minimum, or withdrawn after an argument, are kept with their quotes when the quote is really on its page. They are called "AI rejected" and the blind check tests them.

## 9. Review

*Who: reviewer or administrator. Where: Review.*

- **One review list.** What the AI was unsure of, each passage on its original page with the quote marked, mixed with the blind-check passages. There is no separate tab for the blind check.
- **Decide.** Accept, reject, or correct the domain or the mechanism, with a note.
- **The blind check** (setting, on by default). A random share of the passages the AI accepted (the audit share, 5% by default) and the same share of those it rejected (at least one per hospital) appear as "Classify this passage", without the AI's label, score or reasons. The reviewer is not told which kind a passage is, so the AI is measured fairly. A rejected passage that the reviewer calls a finding joins the results. When the switch is off, the audit sample is shown with the AI's answer.
- **An audit share that follows the audits** (setting, on by default). Domains whose audits keep coming back clean are checked less. Domains where an audit found an error are checked more.
- **One decision for identical passages** (setting, on by default). A decision is copied to the same words in the same hospital and in its sister hospitals, so nobody decides the same sentence twice.
- **Notes, and To discuss.** Flag a passage for the team. The To discuss tab collects them.
- **Send to the second reviewer.** Possible only after a decision. It can be taken back until the second reviewer has decided.

## 10. Second review and reviewer agreement

*Who: second reviewer, and the administrator or reviewer. Where: Second review, and Review, Reviewer agreement.*

- **Second review.** The second reviewer has their own screen. It holds only the passages sent to them, across all hospitals, each on its page, with neither the first decision nor the AI's answer.
- **Two ways a passage is chosen.** A first reviewer sends it after deciding it. Or an administrator sends a random share (5%, 10%, 20% or 50%; 10% by default) of everything decided, for one hospital or all of them.
- **Reviewer agreement** (administrator or reviewer). Compares the codes the two people chose (domain and mechanism, or "not a finding"), with Cohen's kappa overall and by domain, and shows how many passages are still waiting.

## 11. Human feedback loop

*Who: the computer, and the administrator or reviewer. Where: Human feedback loop.*

**How the loop works.** Review decisions become worked examples the AI is shown. Each domain gets its own score bar from the decisions. Wording people write goes into the instructions, shown line by line with where it came from. One decided passage in five is **held out**: it is never used for teaching, so it can be used to measure the AI fairly.

**The feedback checker** (setting, on by default). A bad correction could teach the AI the wrong thing, so new decisions wait ("Waiting for the check") instead of reaching the AI at once.

- **When it acts:** at the start of the next run, only if decisions are waiting, or when an administrator presses the button.
- **What it does:** up to 12 held-out passages are classified twice, once with only the trusted feedback and once with the waiting feedback added. Both are scored against what people decided.
- **The verdict:**

| Result | What happens |
|---|---|
| The new feedback does at least as well (within one passage in twenty) | It is merged and the run uses it |
| It does worse | It is held back. An administrator can use it anyway, or delete the change that caused it in the change log |
| Fewer than 4 held-out passages to test on | The test cannot judge, so the feedback is merged with a note saying so |

Every test is recorded. Each one costs a few cents. When the switch is off, every decision reaches the AI at once, untested.

**Change log.** Every change feedback has made to what the AI is given, newest first. Each row says where it acts: one field of one code, shown before and after, or the worked examples and bar of one domain.

- **Edit** changes only that part: new wording for that field, or a new verdict for that decision.
- **Delete** takes only that part out. A review decision stops being given to the AI and stays in the results. "Give it again" puts it back.
- **Restore original** puts back the codebook as the team wrote it, and stops giving the AI the lessons from review made so far. Nothing is deleted, and it can be undone.

**Checks on the method.** Why passages go to a person, where two models agree and disagree, the audit share of each domain, the feedback checker's tests, and what the blind check found: how often the reviewer chose the AI's code on accepted passages, and how often they found a finding the AI had turned down.

## 12. Codebook

*Who: administrator or reviewer to change it, second reviewer to read it. Where: Codebook.*

| Tab | What it holds |
|---|---|
| **Current codebook** | Edit in place, add a domain, and try new wording on real pages before saving. Each save is a new version. A mark shows each domain that differs from the original |
| **Original codebook** | The codebook as the team wrote it, read-only, marked where the current one differs |
| **AI suggestions** (administrator or reviewer) | Suggestions in two groups kept apart, described below |
| **Versions** (administrator or reviewer) | Every version, what changed and who saved it. Re-code only the hospitals you select, reading only the pages a change touches |
| **Coding policy** | The team's decisions about hard cases, given to the AI with every page |

**How AI suggestions are made.** Passages that no code fits are grouped. The AI is given the **complete codebook**: every definition, and what counts and what does not. It must say, for each group, whether it is a change to a named existing code or a new code. No fuzzy matching on names is used.

- **Changes to existing codes:** subjects an existing code already covers (accepting adds a sentence to what counts there, and no new code is made), wording drafted from rejected passages, and definitions two models read differently.
- **New codes:** only for subjects no code covers, each with the reason the closest codes do not fit.

Nothing changes until an administrator accepts a suggestion. Accepting one makes a new codebook version.

## 13. Hospital profile

*Who: administrator or reviewer. Where: Hospital profile.*

| Tab | What it shows |
|---|---|
| **Needs and plans** | Each need the hospital names, followed to its plan, its partners and its stated resources, or marked as a gap or as declined with the reason |
| **Since the last assessment** | What the hospital reports it did since its previous assessment |
| **Reported spending** | Schedule H Parts I to III, with the checks against the form's totals |
| **Community voice and shared text** | Needs only the community voiced, and text shared with sister hospitals in the same system |
| **Document contents** | The page map of each document, and the federal content checklist |
| **Codes applied** | The coding sheet, and an optional comparison with a sheet coded by hand |

A one-page printable summary is also available for each hospital.

## 14. Across hospitals

*Who: administrator or reviewer. Where: Across hospitals.*

- **Domains and hospitals.** A map, and the table of codes by hospital.
- **Other measures.** Why needs are declined, actions since the last assessment, needs only the community voiced, and text shared within a health system.
- **Report figures.** The figures used in the report, each with its data as CSV.

## 15. Report

*Who: administrator or reviewer, with the AI writing the text. Where: Report.*

- **One hospital or all of them,** narrowed to a state or a setting if wanted.
- **The depth of the sample AHA report:**
  - a cover with five key findings, an at-a-glance table and an executive summary,
  - numbered sections. For one hospital there is a subsection for every prioritised need, with its pages, planned actions, partners, resources and result. For all hospitals there is a subsection for each leading domain, with example passages,
  - the full Schedule H line 7 table with shaded subtotal rows, a chart of where the money goes, and Parts II and III,
  - the codes and classifications applied, and a comparison with the other hospitals,
  - reliability, limitations and discussion,
  - appendices: the codebook, every accepted passage with its page, and the definition of every measure.
- **Numbers by the tool, text by the AI.** Every table, count and figure is computed from the accepted passages. The AI (Claude Sonnet 5.5) writes only the text around them and is told never to count. The text is kept with the date it was written. A report costs a few cents.
- **Download Word, or print and save as PDF.** Both come from the same blocks the page shows.

## 16. Search

*Who: administrator and reviewer. Where: Search.*

- **Search passages.** Find any classified passage by words, domain, mechanism or hospital.
- **Ask the data** (administrator or reviewer). Ask a question in words. The AI answers from the stored results and shows the table and quotes it used.

## 17. Document audit

*Who: administrator only. Where: Document audit (History).*

- **History.** Every action, by whom and when.
- **Costs.** Spending by task, hospital and day, and an estimate for the whole sample.
- **Compare models.** Run two models, or the same model again, on the same pages and compare what they found.

## 18. Settings

*Who: administrator to change, reviewer to read. Where: Settings.*

| Tab | What it holds |
|---|---|
| **Runs** | Start the run by itself, the model, reading pages from pictures, community-only needs, and the gap check |
| **Review** | The checks before review, one decision for identical passages, the audit share, the feedback checker and the blind check |
| **Cost saving** | Batch runs, the cheap first reading, and the spending cap |
| **Alerts** | Slack and email alerts, with a separate list of people for each kind of email |
| **People** | Accounts and roles |

---

## Every setting

The default is what a new installation starts with.

| Setting | Settings tab | Default | What it does | Cost |
|---|---|---|---|---|
| Start the run by itself | Runs | On | A hospital's run starts as soon as its documents are in | None |
| The model that classifies every page | Runs | Claude Sonnet 5.5 | Haiku (cheapest), Sonnet or Opus (strongest) | Haiku less, Opus more |
| Read a page from its picture | Runs | When needed | When needed, also every chart page, or never | "Every chart page" costs more |
| A need the community voices and the hospital does not adopt | Runs | Left out | Left out, its own category, or counted as a priority | None |
| Check a gap before reporting it | Runs | On | The action plan is searched before a need is called unplanned | A little |
| Read again with the neighbouring page | Review | On | A doubtful passage is read with the page before and after | A little |
| Read with the strongest model | Review | Off | Opus reads again any passage that failed a check | More |
| A checker that argues against the code | Review | Off | The strongest model argues against risky tags | The most |
| One decision for identical passages | Review | On | A decision is copied to identical words in the same or a sister hospital | None |
| An audit share that follows the audits | Review | On | Clean domains are audited less, domains with errors more | None |
| The blind check | Review | On | Accepted and rejected passages reviewed without the AI's answer | People's time |
| Test new feedback before the AI uses it | Review | On | The feedback checker | A few cents a test |
| Send runs as a batch | Cost saving | Off | Half price, answered within a day | Saves about half of classifying |
| A cheap first reading of every page | Cost saving | Off | The cheapest model skips pages with nothing to classify | Saves a little |
| Spending cap | Cost saving | None | A total the tool will not spend past. A call that could go over is refused | Protects the budget |
| Alerts by Slack or email | Alerts | Not set up | A failed run, or a run stopped by the cap, always goes to the people chosen for problem alerts | None |
| Run finished and pending review | Alerts | Off | Tells the chosen people a run is done and lists what a reviewer needs to do: classify and give feedback, check the AI's codebook suggestions, and raise anything unclear | None |
| Admin tasks after a run | Alerts | Off | A separate email for administrators: codebook suggestions, Schedule H mismatches, gaps, the 501(r) checklist, held-back feedback, second review and the report | None |
| Random share for the second reviewer | Review, Reviewer agreement (a button) | 10% | Sends a random share of decided passages to the second reviewer | People's time |

## Built-in safeguards

These cannot be switched off:

- Every quote is checked against its page, and a second AI reads every tag again.
- Schedule H is read by script and checked against the form's own totals.
- The AI cannot invent a domain. The allowed values come from the codebook.
- One decided passage in five is held out and never used for teaching.
- Every change from feedback is logged and can be edited, deleted or undone.
- Codebook changes happen only when an administrator accepts them, and the original codebook is always kept.
- Report numbers are computed by the tool, never by the AI.
- The server checks every request against the person's role.
- The spending cap is checked before every call, and an unchanged request is never paid for twice.

## The pipeline underneath

The pipeline is a Python package in `pipeline/commonthread`, standard library only. It runs in fourteen stages:

| Group | Stages |
|---|---|
| Prepare | Intake and registry; text layer and page reading; document anatomy (appendices, the needs/plan split, each hospital's section); page prechecks |
| Extract | CHNA track (needs); IS track (strategies); Schedule H track (dollars) |
| Check and decide | Verify (quotes and second reading); confidence and routing |
| Learn | Human review; learning loop; codebook loop |
| Deliver | Link need to strategy to resources; record and outputs |

Around the stages:

- **Model gateway.** One interface for every provider. A stage asks for a task, and the settings decide which provider and model answer. Adding another provider (OpenRouter, a university gateway or a local model) means one file: copy `providers/template_provider.py`, fill in one method, and route a task to it in `config/settings.json`.
- **Budget guard.** It estimates every call before it is sent and stops before the cap would be passed.
- **Saved answers.** A fingerprint of each request is its key, so an unchanged request is served from disk and never paid for twice.
- **Batches and repeat runs.** Classifying calls can be sent together at half price. A page can be classified several times to see which findings hold.
- **Run manifest.** The codebook, prompt and model versions of every run, the pages sent and skipped, the tokens and the dollars.
- **Cost saving built in.** Pages with nothing to code never reach a model, appendices are left out, text is sent instead of page images, Schedule H needs no model, instructions and the codebook are cached, and a codebook change re-codes only the pages that mention the changed domain.

## The mock and the version that runs with Claude

The mock is the same server and web app, started with a stand-in in place of Claude.

| | In the mock | With Claude |
|---|---|---|
| Classifying | A stand-in matches each domain's signal words. It rewords about one quote in seven on purpose, so the quote check has something to catch | Claude |
| Reading page pictures | The stand-in uses a list written when the sample documents were made | The vision model |
| Ask the data | The stand-in counts the stored passages that match the question | The model reads the stored results |
| Cost | Each call is priced as the live model would be, shown as an estimate | Real |
| A second model | A second stand-in that misses about one finding in four | Any other Claude model |
| Sign-in | None. Switch people with Work as | Passwords |

Everything else is the real thing: filing, page text, tables, the quote check, scoring, review, the blind check, second review, the feedback checker, the change log, codebook versions, re-coding, agreement between reviewers, results, the report, exports and history.

## Words used

| Word | Meaning |
|---|---|
| CHNA | Community Health Needs Assessment, the needs report |
| IS | Implementation Strategy, the action plan |
| Schedule H | The community benefit section of Form 990 |
| Domain | A topic in the codebook, such as food assistance or housing |
| Mechanism | How the hospital is involved: runs it, partners, funds it, or names it a priority |
| Score and bar | The AI's score for how sure it is, and the score a domain needs before a passage is accepted with no person |
| Audit share | The small random share of accepted passages a person still checks (5% by default) |
| AI rejected | Passages the AI scored too low or withdrew, whose sentence is really on its page |
| Blind check | Accepted and rejected passages shown to a reviewer without the AI's answer |
| Held-out passages | One decided passage in five, never used to teach the AI, so it can be used to test it |
| Feedback checker | The step that tests new corrections on held-out passages before the AI is given them |
| Change log | Every change feedback has made, where each can be edited, deleted or undone |
| Second review | A second, blind decision on chosen passages |
| Cohen's kappa | How far two reviewers agree beyond chance: 1 is full agreement, 0 is chance |
