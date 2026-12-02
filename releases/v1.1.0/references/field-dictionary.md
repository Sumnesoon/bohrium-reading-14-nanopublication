# Field dictionary for the assertion record

One assertion is one JSON object; `claims.jsonl` holds one per line. Fields are
stable across releases; new fields are additive and always optional unless
marked **required**. Types use JSON names (`string`, `array`, `object`,
`integer`, `boolean`).

## Identity

| Field | Type | Required | Meaning |
|---|---|---|---|
| `claim_id` | string | yes | Stable local id, `np-cNNN`. Referenced by the case contract and by `evidence[].claim_id`. |
| `text` | string | yes | The assertion as a single checkable sentence, in the paper's language or the case language. No pronouns, no bundled findings. |
| `language` | string | yes | BCP-47-ish tag: `en`, `zh`. |
| `claim_type` | enum | yes | `empirical_result`, `comparative`, `methodological`, `definitional`, `ablation`, `limitation`, `background`. Describes the *kind of statement*, not its strength. |
| `assertion_strength` | enum | yes | `reported` (the paper states it), `inferred` (derived by the reader, must be flagged), `hedged` (the paper hedges: may/suggest). |
| `polarity` | enum | yes | `positive`, `negative`, `neutral`. Direction of the finding, not of the wording. |
| `generated_at` | string | yes | ISO-8601 UTC timestamp of the binding run. |

## Assertion body

| Field | Type | Required | Meaning |
|---|---|---|---|
| `subject.label` | string | yes | The entity doing/being-evaluated. A named method, model, dataset, metric, phenomenon. Never "it"/"this". |
| `subject.type` | enum | yes | `method`, `model`, `system`, `dataset`, `metric`, `phenomenon`, `theory`, `task`, `setting`, `component`, `result`, `claim`. |
| `relation.id` | string | yes | Exactly one id from `assets/relations.json`. |
| `relation.surface` | string | no | The paper's own wording (`outperforms`, `recovers`, `降低`). Used by the binder to find direct support. |
| `object.label` | string | yes | The entity acted on / compared against / produced. |
| `object.type` | enum | yes | Same vocabulary as `subject.type`, plus `value`, `quantity`, `limitation`. |
| `object.value` | string | no | The reported number with its unit: `52%`, `2.32`, `2.9x`, `0 F1`. Never move a number into `text` only. |
| `object.comparator` | enum | no | `higher`, `lower`, `equal`, `versus`, `none`. |
| `qualifiers` | object | yes (may be empty) | Scope that makes the assertion true: `model`, `dataset`, `metric`, `task`, `context`, `budget`, `training`, `condition`, `notes`. Keep the paper's units as written. |

## Evidence

`evidence` is an array; `evidence[0]` is the primary span and is what
`status` and `confidence` are computed from. Two to three spans are useful when
the paper repeats a result in prose and in a table.

| Field | Type | Required | Meaning |
|---|---|---|---|
| `evidence[].evidence_id` | string | yes | Stable id derived from claim, unit and offset. |
| `evidence[].quote` | string | yes | A verbatim source slice or a checked visual transcription. |
| `evidence[].page` | integer | yes | 1-based physical PDF page, or logical unit 1 for an excerpt. |
| `evidence[].char_start` / `char_end` | integer or null | yes | Half-open offsets into the canonical extraction. Visual transcriptions use null. |
| `evidence[].block_id` | string | yes | `p<page>b<NNN>` block that contains the span. |
| `evidence[].section` | string | no | Section title in effect for the block. Empty when the heading was not detected. |
| `evidence[].location` | string | yes | Human-readable: `Results p.7 [2505,2662)`. |
| `evidence[].evidence_kind` | enum | yes | `sentence`, `caption`, `table_region`, `figure_region`. |
| `evidence[].support_type` | enum | yes | `direct`, `indirect`, `insufficient`, `conflicting`. |
| `evidence[].verification` | enum | yes | `verified` for a verified text anchor, `visual_reviewed` for a recorded review of the original, or `unverified`. |
| `evidence[].support_check.coverage` | number | no | Weighted lexical coverage reported for a retrieval suggestion, 0–1. |
| `evidence[].support_check.sentence_coverage` | number | no | Coverage against the full sentence the span came from. |
| `evidence[].support_check.numbers_matched` | array | no | Equivalent numbers found in a retrieval suggestion. |
| `evidence[].support_check.numbers_missing` | array | yes | Claim numbers absent from the quote - these are why a claim is only partial. |
| `evidence[].quote_matches_page_text` | boolean | yes | True when the slice re-derived from `pages.jsonl` equals `quote`. |

## Provenance

| Field | Type | Required | Meaning |
|---|---|---|---|
| `provenance.paper_id` | string | yes | Stable paper key: identifier with `:`/`/` replaced, else case id. |
| `provenance.title` | string | yes | Title as detected from page 1 (or supplied by the case). |
| `provenance.authors` | array | yes | Author names as printed. Empty list is allowed only with a `provenance_incomplete` flag. |
| `provenance.year` | integer | yes | Publication year inferred from the arXiv id or the first page. |
| `provenance.identifier` | string | yes | `arXiv:2411.05787v2`, `DOI:10.1145/...` or empty with a flag. |
| `provenance.version` | string | no | arXiv/preprint version when present. |
| `provenance.pdf_sha256` | string | yes | SHA-256 of the input PDF. An excerpt uses `source_sha256` for its input hash. |
| `provenance.page` | integer | no | Page of the primary evidence. |
| `provenance.source` | string | yes | Actual extraction backend, or `unavailable` if unobserved. |

## Identifiers and confidence

| Field | Type | Required | Meaning |
|---|---|---|---|
| `identifiers.nanopub_id` | string | yes | Deterministic URI derived from source, scoped assertion and its evidence. |
| `identifiers.assertion_id` | string | yes | `urn:claim:<hash>`; the assertion node inside the nanopublication. |
| `confidence.level` | enum | yes | `high` for a reviewed direct anchor with complete provenance, `medium` for a lexical match or caveat, `low` for an unusable anchor or conflict. Interpret the recorded basis alongside the level. |
| `confidence.basis` | array | yes | Human-readable reasons, each tied to something checkable (offsets, matched numbers, flags). |

## Status and flags

| Field | Type | Meaning |
|---|---|---|
| `status` | enum | `supported`, `partially_supported`, `unsupported`, `unverifiable`. Describes evidence sufficiency, **not** the paper's correctness. |
| `flags` | array of strings | Quality signals. Flags with a colon carry a payload, e.g. `provenance_incomplete:authors`. |

Flag ids currently emitted: `claim_too_long`, `compound_predicate`,
`multi_clause`, `contrast_bundled`, `many_numbers`, `hedged`,
`relation_outside_vocabulary`, `indirect_evidence`, `no_evidence`,
`number_not_in_any_quote` (warning only), `provenance_incomplete:<fields>`,
`duplicate_claim` (warning only), `table_region_evidence` (informational).

## Run-level fields (`result.json`)

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | From the case file; the platform checks it. |
| `status` / `run_status` | enum | `success`, `partial`, `unable`, `refused`. Same value in both keys for compatibility. |
| `status_reason` | string | One sentence: why this status, what is missing. |
| `input` | object | Case hash, material list, paper metadata, text backend. |
| `claims` | array | Full assertion records. |
| `evidence` | array | Flat evidence index sorted by page then offset, each with `claim_id`. |
| `sources` | array | Case file hash, paper identifier and PDF hash. |
| `uncertainty` | object | `items`: array of things a reviewer must not assume. |
| `quality_report` | object | Atomicity, evidence, provenance, contract and validation summaries. |
| `artifacts` | object | File names relative to the output directory. |
