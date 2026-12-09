# The mock platform

The complete tool, with every page and feature of the real platform, running on invented hospitals with a stand-in in place of the AI model. Nothing is sent anywhere and nothing is spent.

It is not a separate program. It is the same server ([`../app/server`](../app/server)) and the same web app ([`../app/web`](../app/web)), started with `CT_PROVIDER=mock`. This folder holds only what makes it a mock: the invented documents, the script that prepares its data, and the script that packs it into one file.

## Open it

| Way | How | What it can do |
|---|---|---|
| One file | Double-click [`platform.html`](platform.html) | Everything, on the invented hospitals and the sample folders. The server runs inside the page. Needs an internet connection when it opens. Changes last until the page is reloaded |
| As a server | `mock\start.bat` (or `./mock/start.sh`), then <http://localhost:8791> | Everything, and it also reads files you drop on it and fetches from the web. Changes are kept. Needs Python and Node |

## What is in it

| | |
|---|---|
| Six hospitals, loaded | A hospital with three PDFs (a table and a chart page); one whose needs assessment is a scan and whose strategy is a Word file; one with a PowerPoint needs assessment; two hospitals that share one system report and one Form 990; one whose single file holds both documents and was fetched from a web address |
| Two sample folders, to add yourself | Three PDFs; a Word file with a PowerPoint file |
| Three people | Ada (administrator), Ben (reviewer) and Cara (second reviewer). Each sees only their own screens. Switch with "Work as" at the bottom of the menu |
| Work already done | Reviews by both people on three hospitals, notes, a second codebook version with one added domain, two hospitals re-coded, one open wording suggestion, one hand-coded sheet, one model comparison, two questions |

## What is simulated

| | In the mock | In the real platform |
|---|---|---|
| Reading and classifying | A stand-in matches each domain's signal words. It rewords about one quote in seven on purpose, so the quote check has something to catch | Claude |
| Reading a page picture | The stand-in cannot see. It knows what the pictures of the sample documents say from a list written when they were made | The vision model |
| Answering a question | The stand-in counts the stored passages that match the domain or mechanism named in the question | The model reads the stored results |
| Cost | Each stand-in call is priced as the live model would be. Shown as an estimate | Real |
| A second model | A second stand-in that misses about one finding in four | Any other Claude model |
| Sign-in | None | Passwords |

Everything else is the real thing: filing, page text, tables, the quote check, scoring, review, the feedback loop, codebook versions, re-coding, the comparison with a hand-coded sheet, agreement between reviewers, results across hospitals, exports, history.

## Rebuild it

```bash
python mock/build/make_samples.py     # the invented documents, in mock/samples/
python mock/build/seed.py             # mock/data/: the real server run on them
python mock/build/build_demo.py       # mock/platform.html
```

`mock/samples/` and `mock/data/` are made by these scripts and are not kept in git.
