# Common Thread

Common Thread reads a nonprofit hospital's three community benefit documents and turns them into structured, checked findings and a report:

- the **Community Health Needs Assessment** (CHNA): what the community needs,
- the **Implementation Strategy** (IS): what the hospital will do about it,
- **Form 990, Schedule H**: what the hospital spent.

The AI (Claude) tags every useful passage against an agreed codebook, with the exact sentence as evidence. Scripts and a second AI check every tag. People review what the AI is unsure of, together with a blind sample that tests the AI fairly. Their corrections teach the next run, but only after a test shows they help. Everything accepted becomes a hospital profile, a comparison across hospitals and a report in the structure of the sample AHA report, for one hospital or for all of them.

The pipeline and platform were built by Kushagra Mishra and Dev Chaliha for the AHA community benefit project.

**This repository holds the mock version:** the complete platform, with a stand-in in place of the AI model. Nothing is sent anywhere and nothing is spent.

## Documentation

| Document | What it covers |
|---|---|
| [`FEATURES.md`](FEATURES.md) | Every feature, area by area: what it does, who uses it, where it is, and every setting with its default |
| [`docs/flowchart.html`](docs/flowchart.html) | The interactive end-to-end flowchart, with each step explained in full. Download it and open it in a browser |
| [`mock/README.md`](mock/README.md) | What the mock contains, what it simulates and how it is rebuilt |

## How it works

![The end-to-end flowchart of Common Thread](docs/flowchart.png)

Solid boxes always happen. Dashed boxes are settings, each marked with its default: **ON**, **OFF**, **CHOICE** (pick an option; the default is shown) or **ALWAYS** (built in). Shaded boxes are done by a person. The orange loop shows that corrections wait for a test before the next run uses them.

1. **Set up.** An administrator adds people with their roles, the spending cap and alerts.
2. **Upload.** The three documents of each hospital: files, a folder or a web address.
3. **Read every page.** Text and tables are taken out, and scans and chart pages are read from their pictures. Contents pages, data appendices and blank pages are left out.
4. **Read the tax form.** Schedule H Parts I to III are read by a script, with no AI, and checked against the form's own totals.
5. **Test waiting feedback.** New corrections are tested on held-out passages before the AI is given them.
6. **Tag each passage.** The AI gives the topic (domain), how the hospital is involved (mechanism), the exact sentence with its page, and a score.
7. **Suggest codebook changes.** For passages no code fits, the AI reads the whole codebook and suggests a change to an existing code or a new code. An administrator decides.
8. **Check.** The quote must be on its page and a second AI must agree. Optional checks: read again with the neighbouring page, an AI that argues against the tag, the strongest model, and a search of the plan before a gap is reported.
9. **Review.** Passages that passed and are sure are accepted. The rest go to a reviewer, mixed with blind-check passages that show no AI answer.
10. **Second review.** Chosen passages go to a second reviewer, who decides them blind. Agreement is measured with Cohen's kappa.
11. **Learn.** Corrections become examples and move each topic's bar. Every change is in a change log where it can be edited, deleted or undone.
12. **Results.** A profile of each hospital, a comparison across hospitals, search, and an audit of every action and its cost.
13. **Report.** One hospital or all of them. The tool computes every number, the AI writes the text around them, and the report downloads as Word or PDF.

## Open the mock

| Way | How | Needs |
|---|---|---|
| **One file** | Download [`mock/platform.html`](mock/platform.html) and double-click it. It takes about ten seconds to start | A browser and an internet connection when it opens. Changes last until the page is reloaded |
| **As a server** | Run `mock\start.bat` (Windows) or `./mock/start.sh`, then open <http://localhost:8791> | Python 3.10 or later and Node.js. The first start builds the web app and the sample data. Changes are kept |

The mock has three people. Switch between them with **Work as** at the bottom of the menu:

- **Ada**, the administrator, sees everything and changes the settings.
- **Ben**, a reviewer, sees Review, the Codebook and Search.
- **Cara**, the second reviewer, sees only the passages chosen for her, and the Codebook.

The first three hospitals are real: Sanford Westbrook Medical Center, Hoag Memorial Hospital Presbyterian and Henderson Health Care Services. They show the results of a real run of Claude, from their page text and pictures (no original files). The other hospitals and their documents are invented. A **Walkthrough** button explains every page.

## The repository

```
README.md            this page
FEATURES.md          every feature and setting, explained
docs/
  flowchart.html     the interactive end-to-end flowchart, with every step explained
  flowchart.png      the same chart as a picture
pipeline/            the pipeline: a Python package with no dependencies
  commonthread/      the stages, the model gateway, the stand-in and the Claude adapter
  config/            the codebook, the settings and the cost model
  samples/           one invented hospital, as text, for the pipeline's own tests
  tests/             76 tests, no network
app/                 the platform
  server/            the server: routes, database, runs, review, feedback checker, report
  web/               the web app (React, TypeScript, Vite)
  tests/             31 tests, run with the stand-in
mock/                the mock platform
  platform.html      the whole mock in one file
  start.bat, .sh     the mock as a server, on port 8791
  build/             the scripts that write the sample documents, prepare the data and pack platform.html
  real/              the three real hospitals shown first: page text, page pictures and results
```

The mock is not a separate program. It is the same server and web app as the version that runs with Claude, started with the stand-in (`CT_PROVIDER=mock`). A feature in one is in the other.

## Build and test

```bash
cd pipeline && python -m pytest -q && cd ..         # 76 tests, free
pip install -r app/server/requirements.txt
python -m pytest app/tests -q                       # 31 tests, free
cd app/web && npm install && npm run build && cd ../..
python mock/build/make_samples.py                   # the invented documents, in mock/samples/
python mock/build/seed.py                           # mock/data/: the server run on them with the stand-in
python mock/build/build_demo.py                     # mock/platform.html
```

## Privacy

No keys, passwords or original hospital files are in this repository. The version that runs with Claude reads its key from the environment or from a private file on the server, and both are kept out of git. Its database, documents and page pictures stay on the computer that runs it.
