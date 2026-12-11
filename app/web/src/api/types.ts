// Shapes of the data this tool reads. They mirror what the Python pipeline writes
// (pipeline/commonthread/pipeline.py -> run_packet, spec.py -> export, cost.py).

export type Decision = 'KEEP' | 'SKIP'
export interface Page { no: number; decision: Decision; reason: string; words: number; text: string
  /** Set when the strategy begins part-way down this page of a file that holds both documents. */
  part?: string
  /** The cheap first reading found nothing to classify on this page, so it was not sent to the main model. */
  gated?: boolean }
export interface Anatomy {
  pages: number
  core: { start: number; end: number }
  appendix: { start: number | null; method: string; label: string }
  appendix_pages: number
}
export interface Doc {
  file: string; doc_type: 'CHNA' | 'IS' | '990'; anatomy: Anatomy; pages: Page[]
  /** Set by the server: the stored file, whether it has page pictures, and what was read from each page. */
  file_id: number; original: string; kind: string; has_images: boolean
  page_info: Record<string, { needs: string | null; ocr: boolean; tables: number }>
}

export interface Finding {
  id: string; doc_type: string; page: number | null; domain: string; mechanism: string; quote: string
  speaker: string; inferred: boolean; confidence: number; note: string
  check: 'exact' | 'normalised' | 'tolerant' | 'wrong_page' | 'not_found'
  found_page: number | null; flags: string[]; score: number; threshold: number
  route: 'accept' | 'review'; audit: boolean; reasons: string[]
  final: 'accepted' | 'rejected' | 'pending'; reviewed: boolean; decision?: string; review_note?: string
  held_out?: boolean; meaning_supported?: boolean | null; meaning_reason?: string; model: string
  meaning?: string; fit?: string; against?: string; score_why?: string   // the AI's reason for its score, and how the score was reached
  /** A name for the passage that stays the same after a recompute; decisions and notes are saved under it. */
  key: string
  /** Where the quote sits on the page picture: boxes as fractions of the page (x0, y0, x1, y1). */
  boxes?: number[][]
  ocr?: boolean; reviewer?: string
  /** The quote is a few words, not a sentence. `above` is the heading it sits under on the page. */
  label_only?: boolean; above?: string
  /** The kind of activity, from the codebook's activity types; "none" for a named priority. */
  activity?: string
  /** A need the community voiced that the hospital did not adopt, kept in a category of its own. */
  voiced?: boolean
  /** The decision was made on an identical passage elsewhere and applied here. */
  copied?: { hospital_id: string; hospital: string; doc_type: string; page: number | null; key: string }
  /** The last reading before a person: with text from a neighbouring page, or by the strongest model. */
  second_look?: { model: string; strong: boolean; supported: boolean; confidence: number; reason: string; pages_before: number[]; page_after: number | null; heading: string }
  /** What accepted it, when a second look did: "a stronger model" or "the neighbouring page". */
  settled_by?: string
  /** A stronger model argued against the code, and the first model answered. */
  argued?: { model: string; verdict: 'stands' | 'should_be' | 'wrong'; argument: string; suggest?: { domain: string; mechanism: string } | null
    reply?: 'keep' | 'change' | 'withdraw'; reply_reason?: string; was?: { domain: string; mechanism: string } }
  /** The passage is classified by a person from scratch: "open" until they have, "done" after. */
  /** In the blind check: shown without the AI's label until a person classifies it. */
  blind?: 'open' | 'done'
  /** Turned down by the AI, then classified as a finding by a person in the blind check. */
  rescued?: boolean
  via?: string
}

export type ThreadStatus = 'connected' | 'no_resources' | 'not_addressed_reason' | 'not_addressed_no_reason' | 'no_strategy'
export interface Thread {
  rank: number; label: string; status: ThreadStatus
  named: { page: number; quote: string }
  planned: { page: number; actions: string[]; partners: string[] } | null
  resourced: { amount: string; quote: string; page: number } | null
  declined: { page: number; reason: string; reason_type?: string } | null
  /** How a need with no plan was checked before it was reported, or how its plan was found on that check. */
  gap_check?: { result: 'confirmed' | 'found' | 'declined_found' | 'no_document'; how?: 'script' | 'model'; pages?: number[]; searched?: number; quote?: string }
}
export interface PriorAction { need: string; action: string; result: string; page: number; measured: boolean; still_priority: string }

export interface Line7Row {
  line: string; label: string; activities: number | null; persons_served: number | null
  total_expense: number | null; offsetting_revenue: number | null; net_expense: number | null
  percent: number | null; certain: boolean; blank: boolean
}
export interface ScheduleH {
  page: number | null; rows: Line7Row[]; reconciles: boolean; needs_review: boolean
  checks: { line: string; expected: number; found: number; ok: boolean }[]; missing_rows: string[]
  /** Part II, community building activities: rows 1 to 9 and the total, row 10. */
  part2?: { page: number | null; found: boolean; reconciles: boolean; needs_review: boolean
    rows: { line: string; label: string; total_expense: number | null; offsetting_revenue: number | null; net_expense: number | null; percent: number | null; blank: boolean }[] }
  /** Part III: bad debt and Medicare amounts. */
  part3?: { page: number | null; found: boolean; needs_review: boolean; checks: { medicare?: boolean | null; bad_debt?: boolean | null }
    lines: { line: string; label: string; amount: number }[] }
}
export interface CheckItem { id: string; cite: string; label: string; found: boolean; page?: number | null; detail?: string }
export interface Candidate {
  /** change: an existing domain covers it, and `addition` goes into what counts there. new: no domain covers it. */
  kind?: 'change' | 'new'; existing_domain?: string; addition?: string
 
  name: string; definition: string; why_no_code_fits: string; support: number
  passages: { id: string; doc_type: string; page: number; text: string }[]
}

export interface Run {
  hospital: { id: string; name: string; city: string; state: string; stratum: string; beds: number; synthetic?: boolean }
  synthetic: boolean
  documents: Doc[]
  findings: Finding[]
  findings_before_review: Finding[]
  /** AI-rejected passages in the blind check, without the AI's label. */
  blind_rejected: { key: string; doc_type: string; page: number | null; found_page: number | null; quote: string; boxes?: number[][]; check: string; blind: 'open' | 'done'; domain: string; mechanism: string }[]
  combined_file: string
  notes: { id: number; finding_key: string; text: string; discuss: number; resolved: number; by_name: string; at: number }[]
  /** Passages about a need or an activity that no code covered. They feed the suggested codes. */
  uncovered: { id: string; doc_type: string; page: number; text: string }[]
  threads: Thread[]
  thread_summary: Record<string, number>
  schedule_h: ScheduleH | null
  checklist: { chna: CheckItem[]; is: CheckItem[] }
  /** One line per document, domain and mechanism, merged from the accepted findings. */
  codes_applied: { doc_type: string; domain: string; mechanism: string; evidence: string[]; pages: number[]; location: string; confidence: 'High' | 'Medium' | 'Low'; findings: number; notes: string; activities?: string[] }[]
  /** What the needs assessment says the hospital did since the last one. */
  prior_actions?: PriorAction[]
  /** Needs the community voiced that the hospital did not adopt. */
  community_voiced?: { doc_type: string; page: number; domain: string; quote: string }[]
  /** Findings the first model withdrew when a stronger model argued against them. */
  withdrawn?: { doc_type: string; page: number; domain: string; mechanism: string; quote: string; argued: NonNullable<Finding['argued']> }[]
  gated_pages?: number
  gaps_observed: { theme: string; evidence: string[]; why: string; suggestion: string }[]
  /** The instructions the model is given on the next run: rules, definitions, reviewed examples. */
  prompt: { system: string; quote_word_limit: number }
  dropped_low_confidence: number
  learning: {
    examples: Record<string, { quote: string; mechanism: string; accepted: boolean; note: string }[]>
    thresholds: Record<string, number>
    metrics: { findings: number; sent_to_review: number; review_rate: number; reviewed: number; held_out: number; held_out_precision: number | null; by_domain: Record<string, { reviewed: number; accepted: number; precision: number }> }
    review_before: number; review_after: number
  }
  codebook: { version: number; candidates: Candidate[]; next_version: number | null; recode: { candidate: string; cues: string[]; pages: Record<string, number[]>; pages_to_recode: number; pages_kept: number } | null }
  ledger: { task: string; model: string; calls: number; saved_hits: number; input_tokens: number; cached_tokens: number; output_tokens: number; usd: number }[]
  manifest: { pipeline_version: string; codebook_version: number; mode: string; layers: Record<string, boolean>; routing: Record<string, { provider: string; model: string; effort: string; batch: boolean }>; reviewer: string; run_at: string; live?: { cap_usd: number; spent_this_run: number; spent_usd_all_runs: number }
    features?: Record<string, boolean | string>; inputs?: { batch?: boolean } }
}

export interface Stage {
  id: string; n: number; lane: string; kind: 'script' | 'model' | 'human'; status: 'runs' | 'adapter'
  name: string; module: string; layer: string | null; asks: string; purpose: string
  inputs: string[]; outputs: string[]; rules: string[]; handles: string[]; savings: string[]
}
export interface Spec {
  lanes: { id: string; name: string; blurb: string; plain: string }[]
  stages: Stage[]
  control: { name: string; module: string; purpose: string; parts: { name: string; note: string }[] }
  savings: { id: string; name: string; note: string }[]
  edges: { from: string; to: string; loop: boolean }[]
}

export interface Codebook {
  version: number; note: string; source: string
  domains: { id: string; name: string; definition: string; include: string; exclude: string; cues: string[]; source?: string
    /** The definition in each mechanism, the search terms, and, for a code that does not have every mechanism, the ones it has. */
    by_mechanism?: Record<string, string>; search_terms?: string[]; mechanisms?: string[] }[]
  activities?: { id: string; name: string; definition: string; examples: string[] }[]
  mechanisms: { id: string; name: string; definition: string; evidence: string; not: string; cues: string[]; pilot_name?: string }[]
  policy: string[]
}

export interface ModelPrice { name: string; input: number; output: number; cache_read: number; note: string }
export interface Pass { id: string; name: string; month: string; pages: number; model: string; batch: boolean; note: string }
export interface CostModel {
  as_of: string; price_source: string
  models: Record<string, ModelPrice>
  batch_discount: number
  corpus: Record<string, any>
  examples: { id: string; label: string; stratum: string; chna_pages: number; chna_core_pages: number; is_pages: number; form990_pages: number; raw_pages: number; raw_words: number; core_pages: number; core_words: number; note?: string }[]
  assumptions: { tokens_per_word: number; share_of_pages_kept: number; per_page_call: { fresh_input_tokens: number; cached_tokens: number; output_tokens: number }; per_document_call: { output_tokens: number }; documents_per_hospital: number }
  passes: Pass[]
  other_costs: { id: string; name: string; month: string; usd: number }[]
  contingency: number
  budget: { monthly_usd: number; months: string[] }
}
export interface Settings {
  mode: string; layers: Record<string, boolean>
  providers: Record<string, Record<string, unknown>>
  routing: Record<string, { provider: string; model: string; effort: string; batch: boolean }>
  budget: { allow_paid_calls: boolean; monthly_usd: number; hard_stop: boolean }
  review: { auto_accept_threshold: number; audit_sample_rate: number; target_precision: number; held_out_share: number; quote_word_limit: number }
}
