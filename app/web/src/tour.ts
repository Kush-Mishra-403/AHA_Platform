// The walkthrough of the live version: one chapter per page. A stop's target is a data-tour id on that page.
// Pages that depend on a hospital show an empty state until one has been run; the tour says so.
import type { TourChapter } from './components/Tour'

export const TOUR: TourChapter[] = [
  {
    name: 'Start', route: null, stops: [
      { target: null, title: 'A walkthrough of the live tool',
        body: ['This version is live: it reads the documents you upload with a real AI model, saves everything to a database, and shows nothing that was not produced by a run.',
          'Use Next and Back, or the arrow keys. Jump to any page with the list at the bottom. Press Esc to leave.'] },
      { target: 'nav', fixed: true, title: 'The menu', body: ['Four groups, in the order you would use them.'],
        points: [['The work', 'Upload, classification, review, the feedback loop and the codebook'],
          ['The results', 'The coding sheet, one hospital\'s profile, all hospitals together, figures, search and questions'],
          ['The team', 'How far reviewers agree, what to discuss, and the history of every action'],
          ['Running it', 'Costs, comparing models, and settings']] },
      { target: 'topbar', fixed: true, title: 'The top bar',
        body: ['The hospital that is open is chosen here, and every page shows that hospital. A blue pill appears while a run is in progress. The amount spent on model calls so far is always shown; select it to see the detail.'] },
    ],
  },
  {
    name: 'Overview', route: '/', stops: [
      { target: 'home-glance', title: 'Everything so far', body: ['Totals across every hospital: how many are run, how many passages were classified, how many were accepted automatically, how many wait for a person, and what has been spent.'] },
      { target: 'home-hospitals', title: 'Hospitals', body: ['One row for each hospital, with its documents, the state of its run, and its counts. "Older codebook" means the definitions have changed since it was run. Open one to work on it.'] },
    ],
  },
  {
    name: 'Upload and runs', route: '/upload', stops: [
      { target: 'up-drop', title: 'Upload starts the run',
        body: ['Drop a folder or choose files. Each file is filed under its hospital and its kind, and the run starts by itself. The same file uploaded twice is stored once.',
          'PDF, Word, PowerPoint, text and saved web pages are read. A scanned page, or a page that is mostly a chart, is read from its picture by a vision model.'] },
      { target: 'up-web', title: 'From a web address', body: ['Paste the address of a report, or of the page that links to it. A page is searched for PDF links, and you pick the one to fetch.'] },
      { target: 'up-hospitals', title: 'Hospitals and their runs',
        body: ['Each card is a hospital: its files, what was read from each, and its run. While a run is going you see the stage, the page count and the cost so far, and you can stop it. A stopped or failed run can be started again and pays only for what it had not reached.',
          'Details sets the name, state, setting, beds and health system, which the pages on all hospitals use. Sister hospitals are the ones with the same health system.',
          'When runs are set to go as a batch, a run sends its pages together at half price, waits for the answers, and then finishes by itself.'] },
      { target: 'up-pilot', title: 'A pilot across the sample groups',
        body: ['Draws a few hospitals at random from every sample group and runs only those, so a test is not skewed to one kind of hospital. The same draw always picks the same hospitals.'] },
      { target: 'up-legend', title: 'Every page', body: ['Below the cards, each page of the open hospital\'s documents is a square: read, read from its picture, skipped, or left out. Select one to see what the tool read beside the page as published.'] },
    ],
  },
  {
    name: 'Classification', route: '/classification', stops: [
      { target: 'cls-numbers', title: 'The four numbers', body: ['Passages classified, accepted automatically, sent to a person, and quotes that are not in the document.'] },
      { target: 'cls-how', title: 'How a passage is decided', body: ['The AI first reads the whole document for the hospital\'s priorities, then classifies page by page. A script checks every quote, doubtful passages get a second reading, and one score decides.'] },
      { target: 'cls-table', title: 'Every classified passage', body: ['One row for each passage, with its domain, mechanism, score and outcome. Filter by outcome or domain.'] },
      { target: 'cls-detail', title: 'On the original page', body: ['Select a row to see how it was decided and the original page, exactly as published, with the quoted lines marked on it. "Text as read" shows the words the tool worked from.',
        'Each passage also carries the kind of activity it describes, and any later reading: with the neighbouring page, by a stronger model, or by a checker that argued against the code.'] },
      { target: 'cls-thumbs', title: 'Thumbs up, thumbs down', body: ['Say whether a classification is right. Thumbs up confirms it. Thumbs down asks what it should have been and why. Either way the answer is saved as a decision and becomes an example the AI is shown on the next run.'] },
    ],
  },
  {
    name: 'Second review', route: '/second', stops: [
      { target: 'second-queue', title: 'Only the chosen passages', body: ['Each passage here was decided by a first reviewer and sent for a second look. Nothing else from the tool is shown.'] },
      { target: 'second-panel', title: 'Classify it yourself', body: ['The first decision and the answer of the AI are hidden on purpose. Choose the domain and how the hospital is involved, or say it is not a finding. The two decisions are compared on the Reviewer agreement page, which the administrator sees.'] },
    ],
  },
  {
    name: 'Review', route: '/review', stops: [
      { target: 'review-head', title: 'Review', body: ['The passages the AI was unsure of. "Second review (blind)" lets another person decide the same passages without seeing the first decision, to measure agreement.'] },
      { target: 'review-queue', title: 'The queue', body: ['Worst first. Decided passages stay in the list, dimmed, so a decision can be changed.'] },
      { target: 'review-panel', title: 'One passage', body: ['What the AI claims, the quote, why it is here, and the original page with the quote marked.'] },
      { target: 'review-decide', title: 'Deciding', body: ['Accept, reject, or correct the domain or the mechanism. Keys A and R decide; J and K move. Every decision is saved for everyone, recorded in the history, and becomes an example for the next run.',
        'A decision is also applied to a passage with exactly the same words and code in the same hospital or a sister hospital. Some passages arrive with no answer from the AI: a random share of what it accepted and of what it rejected. You classify them yourself.'] },
      { target: 'review-notes', title: 'Notes', body: ['Write a note to save with a decision, or flag the passage for the team. Flagged passages are listed on the To discuss tab.'] },
    ],
  },
  {
    name: 'Reviewer agreement', route: '/review/agreement', stops: [
      { target: 'agree-head', title: 'How far two people agree', body: ['For passages two reviewers decided independently: the share they agree on, and Cohen\'s kappa, overall and by domain, with the passages where they differ.'] },
    ],
  },
  {
    name: 'To discuss', route: '/review/discuss', stops: [
      { target: 'discuss-head', title: 'The team\'s list', body: ['Passages a reviewer flagged, with their note. Settle each one and mark it discussed.'] },
    ],
  },
  {
    name: 'Human feedback loop', route: '/feedback', stops: [
      { target: 'page-tabs', title: 'Three tabs', body: ['Human feedback has three tabs.'],
        points: [['How the loop works', 'What review teaches the next run, and the exact instructions the AI is given'],
          ['Change log', 'Every change feedback has made to what the AI is given, newest first, with the one part it acts on. Edit or delete a single change, or restore the original codebook. Nothing is lost: a deleted review decision stays in the results'],
          ['Checks on the method', 'Why passages go to a person, what reviewers found where two models agreed or disagreed, what the blind check found on accepted and rejected passages, and the audit share of each domain']] },
      { target: 'learn-three', title: 'Three things improve the next run', body: ['Examples from review, a bar for each domain, and wording people write into the codebook. The model itself is not retrained.'] },
      { target: 'learn-prompt', title: 'What the AI is given', body: ['The full instructions, line by line. The coloured edge shows the source: fixed rules, the starting definitions, definitions people changed or added, and examples from review. This is where feedback reaches the AI.'] },
      { target: 'learn-thresholds', title: 'This hospital', body: ['What review has shown for the open hospital: decisions by domain, and whether a bar has moved.'] },
    ],
  },
  {
    name: 'Codebook', route: '/codebook', stops: [
      { target: 'code-domains', title: 'Every domain, editable',
        body: ['The whole codebook in one list. Edit opens the definition, what counts, what does not, and the words that signal it. "Add a domain" writes a new one.',
          'Kept changes wait in a bar at the top until you save them together as a new version. From then on the AI is given the new wording.'],
        demo: { label: 'Open the first definition', click: '[data-tour~="code-domains"] [aria-label^="Edit "]', reset: '[data-tour~="code-domains"] .editor .btn:last-of-type' } },
      { target: 'code-domains', title: 'Try it first, and learn from review',
        body: ['In the editor, "Try it on real pages first" classifies a few pages with your draft and shows which passages it gains and loses, before anything is saved.',
          'The "From review" column counts decisions in each domain. With two or more rejections, "Suggest wording" has the AI draft one sentence that would have prevented them, for you to accept, edit or dismiss.'] },
      { target: 'code-suggest', title: 'New domains the AI suggests', body: ['Passages no domain covers, grouped and named. Add one as a domain, then edit it like any other.',
        'Above it, when two models keep disagreeing in a domain, the domain is listed with a button that drafts a clearer sentence for its definition.'] },
      { target: 'code-activities', title: 'Activity types', body: ['The second classification in the codebook: what kind of activity a passage describes. Education, screening, treatment, financial assistance, grants or advocacy.'] },
      { target: 'code-recode', title: 'Hospitals coded under an older version', body: ['Saving a version changes nothing already produced. Here you choose which hospitals to bring up to date. Only the pages that mention a changed domain are read again, and the cost is shown first.'] },
    ],
  },
  {
    name: 'Hospital profile', route: '/hospital', stops: [
      { target: 'hosp-threads', title: 'Do the dots connect?', body: ['Each need the hospital prioritised, followed to a plan and to stated resources. Select a dot to read the words behind it. The one-page summary button makes a printable page.'] },
      { target: 'page-tabs', title: 'The tabs of one hospital', body: ['Six tabs, each about the hospital chosen at the top. A gap is searched for in the strategy before the profile reports it, and the profile says how it was checked.'],
        points: [['Needs and plans', 'Each need followed to its plan and resources, and the accepted passages by domain'],
          ['Since the last assessment', 'What the hospital says it did since its previous needs assessment, each action checked on its page'],
          ['Reported spending', 'Form 990, Schedule H, Part I, line 7, read by script and checked against the form\'s own totals'],
          ['Community voice and shared text', 'Needs residents raised that the hospital did not adopt, and how much of the documents is word for word in a sister hospital\'s'],
          ['Document contents', 'The parts of each document, found and checked'],
          ['Codes applied', 'The coding sheet for the hospital, and the comparison with a sheet coded by hand']] },
    ],
  },
  {
    name: 'Document contents', route: '/hospital/contents', stops: [
      { target: 'con-chna', title: 'What each document contains', body: ['The parts a needs assessment and a strategy are expected to have, where each was found, and what the tool uses it for. A missing part explains a gap in the profile.'] },
    ],
  },
  {
    name: 'Codes applied', route: '/hospital/codes', stops: [
      { target: 'codes-table', title: 'The coding sheet', body: ['One line for each document, domain and mechanism, merged from the accepted passages, with evidence, location and confidence.'] },
      { target: 'codes-export', title: 'Exports', body: ['This hospital or every hospital, as CSV in the nine columns of the team\'s pilot sheet, with a tenth for the activity type.'] },
      { target: 'codes-human', title: 'Compare with human coding', body: ['Optional. Upload a hand-coded sheet for this hospital and see, line by line, where the tool has the same domain and mechanism, the same domain only, or nothing.'] },
    ],
  },
  {
    name: 'Across hospitals', route: '/across', stops: [
      { target: 'page-tabs', title: 'Three tabs', body: ['"Domains and hospitals" is the table of codes. "Report figures" has the figures for the report. "Other measures" has what the codes do not show: why hospitals decline a need, what they report having done since the last assessment, needs only the community voiced, and text shared within a health system.'] },
      { target: 'across-map', title: 'Where the hospitals are', body: ['One square for each state, darker with more hospitals. Select a state to narrow the page.'] },
      { target: 'across-matrix', title: 'Domain by hospital', body: ['Each cell follows one domain in one hospital: named as a need, in the strategy, and whether the hospital acts. The last columns count needs with no plan. Select a cell to read its passages.'] },
    ],
  },
  {
    name: 'Report figures', route: '/across/figures', stops: [
      { target: 'report-head', title: 'Figures for the report', body: ['Five figures drawn from accepted passages. Each has its numbers as CSV, each bar opens the passages behind it, and the page prints cleanly.'] },
      { target: 'fig-1', title: 'Need and plan', body: ['The share of hospitals naming each domain as a need beside the share planning for it. The gap between the two bars is the finding.'] },
    ],
  },
  {
    name: 'Report', route: '/report', stops: [
      { target: 'report-scope', title: 'One hospital, or all of them', body: ['Choose a single hospital, or all hospitals together, narrowed to a state or a setting if you like. Download it in Word, or print it or save it as a PDF.'] },
      { target: 'report-write', title: 'Text written from the numbers', body: ['The AI writes the key findings, the summary and each section from the numbers in this report and nothing else. The text is kept, with the date it was written, until you write it again.'] },
      { target: 'report-doc', title: 'The document', body: ['A cover with key findings, an executive summary, ten numbered sections and appendices, in the order of the sample AHA report. Every table and figure is drawn from accepted passages; a one-hospital report lists every passage with its page.'] },
    ],
  },
  {
    name: 'Search passages', route: '/search', stops: [
      { target: 'search-box', title: 'Search every passage', body: ['Search by word across all hospitals and narrow by domain, mechanism, hospital, document or outcome. Use it to find quotes for the report.'] },
    ],
  },
  {
    name: 'Ask the data', route: '/search/ask', stops: [
      { target: 'ask-box', title: 'Ask in plain words', body: ['The AI answers from the stored results of every hospital, shows the table it used and the quotes behind it, and says so when the data cannot answer. Each question costs a few cents.'] },
    ],
  },
  {
    name: 'History', route: '/audit', stops: [
      { target: 'history-list', title: 'Who did what, and when', body: ['Every upload, run, decision, note and codebook change, with the person and the time. It can be filtered and exported.'] },
    ],
  },
  {
    name: 'Costs', route: '/audit/costs', stops: [
      { target: 'costs-numbers', title: 'What it costs', body: ['Total spent, the measured cost of one hospital and of one page, and what the whole sample would cost at that rate.'] },
      { target: 'costs-task', title: 'Where the money goes', body: ['By task, by hospital and by day.'] },
    ],
  },
  {
    name: 'Compare models', route: '/audit/models', stops: [
      { target: 'models-tabs', title: 'Two comparisons', body: ['"Two models" classifies the same pages with another model. "The same model again" classifies them again with the same one, to see which findings appear every time and which come and go. Neither runs by itself.'] },
      { target: 'models-start', title: 'A second model on the same pages', body: ['Classify a sample of this hospital\'s pages with another model. The result shows what both found and what only one found, and the cost. The hospital\'s own results are not changed.'] },
    ],
  },
  {
    name: 'Settings', route: '/settings', stops: [
      { target: 'set-runs', title: 'Runs', body: ['Whether uploads start a run by themselves, which model classifies every page, when a page is read from its picture, and what to do with a need the community voices but the hospital does not adopt.'] },
      { target: 'page-tabs', title: 'The tabs', body: ['Runs: this tab. Review: what happens to a doubtful passage before a person sees it, and how review works. Cost saving: batch runs at half price, a cheap first reading of every page, and an optional spending cap, each with what it saves and what it risks. Alerts: a Slack channel or an email list for failed runs. People: who can sign in. Each option says what it does and what it costs.'] },
    ],
  },
  {
    name: 'End', route: null, stops: [
      { target: null, title: 'That is every page', body: ['Close the tour and start with Upload and runs. "Explain this page" on any page restarts the tour there.'] },
    ],
  }
]
