# Quality checks: ids, criteria, remedies

Every check is deterministic: it can be re-run on the same files and yields the
same result. None of them judges whether the science is right; they judge whether
the nanopublication is *checkable*. Errors block export; warnings are decisions
that must be either fixed or recorded with `nanopub_tool.py review`.

## Atomicity (拆得细)

| id | Level | Criterion | Remedy |
|---|---|---|---|
| `claim_too_long` | warning | more than 45 words in `text` | split at the contrast/causal boundary |
| `compound_predicate` | warning | two or more result verbs (`improves`, `reduces`, `achieves`, ...) | one assertion per result |
| `multi_clause` | warning | three or more clause spans in `text` | split; keep one clause per assertion |
| `contrast_bundled` | warning | `while`, `whereas`, `but` joining two findings | assert each side separately |
| `many_numbers` | warning | four or more result values in one assertion (model identifiers such as `Llama-3.1-8B` excluded) | keep one number per assertion unless the numbers form one comparison |
| `hedged` | warning | `may`, `might`, `suggests`, `likely`, ... in `text` | set `assertion_strength: hedged` and keep the hedge in the quote |

Rationale: an assertion that bundles two findings cannot be marked true or false
as a unit, which is the whole point of the exercise. The flags are heuristics -
a reviewer may accept one with a rationale (`review --code ...`), but the decision
is then on the record.

## Evidence alignment (对得上)

| id | Level | Criterion | Remedy |
|---|---|---|---|
| `evidence_below_threshold` | flag | weighted coverage < 0.55 after minimisation | find a better span, or downgrade/remove the claim |
| `number_not_in_any_quote` | warning | a number in `text` appears in none of the claim's quotes | the number is unproven: quote the sentence that reports it |
| `relation_not_verbatim` | flag | the relation's surface wording does not occur in the quote | check the paper's phrasing; use the `surface` the paper actually used |
| `evidence_quote_mismatch` | **error** | `page_text[start:end] != quote` | re-run `bind`; the text or the record was edited |
| `evidence_offsets_invalid` | **error** | offsets outside the page, or `end <= start` | re-run `bind` |
| `evidence_page_missing` | **error** | evidence page not in `pages.jsonl` | re-run `extract` |
| `evidence_too_short` | warning | quote shorter than 4 words | widen to the clause |
| `evidence_not_minimal` | warning | quote longer than 90 words | shrink to the clause that carries the assertion |
| `no_evidence` | warning | claim has no span above threshold | honest `unsupported`, or delete the claim |
| `conflicting_evidence` | flag | two quotes disagree on the same value | attach both, explain in `uncertainty` |
| `table_region_evidence` | flag (informational) | evidence comes from a flattened table | state that a visual check is required |

## Relation and structure

| id | Level | Criterion | Remedy |
|---|---|---|---|
| `relation_outside_vocabulary` | warning | `relation.id` not in `assets/relations.json` | map to the closest controlled relation or extend the vocabulary with an inverse |
| `subject_missing` / `object_missing` | warning | empty `subject.label` / `object.label` | name the entity; pronouns are not entities |
| `duplicate_claim` | warning | Jaccard similarity >= 0.85 with another claim | merge or delete; duplicates usually mean one claim was written twice with different qualifiers |
| `contract_dangling_reference` | warning | a contract field references a `claim_id` that does not exist | fix the reference or add the claim |

## Provenance (追得回)

| id | Level | Criterion | Remedy |
|---|---|---|---|
| `provenance_incomplete` | warning + flag | any of `title`, `authors`, `year`, `identifier`, `pdf_sha256` empty | fill from the PDF's first page/metadata or state it in `uncertainty`; never fabricate a DOI |
| `extraction_unavailable` | warning | text backend produced nothing | OCR path or `status=unable` |
| `contract_values_missing` | warning | no `contract_values.json` | fill the required contract fields |

## Contract and export (读得懂)

| id | Level | Criterion | Remedy |
|---|---|---|---|
| `contract_required` | **error** | a required contract field is absent or empty | fill it honestly; if impossible, export `partial` and name the field |
| `contract_type` | **error** | wrong JSON type against the contract schema | fix the value type |
| `contract_enum` / `contract_pattern` / `contract_minLength` | warning | value outside the declared constraint | adjust the value |
| `contract_unexpected` | warning | extra field where `additionalProperties: false` | remove it |
| `no_claims` | **error** | zero assertions | the run failed semantically; export `unable` with the reason |
| `declared artifact missing` | **error** (`check`) | `artifacts` names a file that is not there | re-run `export` |

## Status decision table

| Condition | `result.json.status` |
|---|---|
| every required contract field filled, zero validation errors, every claim `supported` or `partially_supported` | `success` |
| zero errors but an unsupported claim, missing contract field, or accepted warnings | `partial` |
| no text / no claims / contract impossible | `unable` |
| the task itself is out of scope (e.g. asks for an answer with no material) | `refused` |

`success` is a statement about the *deliverable*, not about the paper. A paper
can be wrong while the nanopublication is `success`.

## How the checks map to the four grading questions

| Question | Primary checks | Evidence a reviewer can inspect |
|---|---|---|
| 拆得细 | atomicity family | `flags` per claim, one proposition per record |
| 对得上 | evidence family | `quote == page_text[char_start:char_end]`, coverage, numbers |
| 追得回 | provenance family | `pdf_sha256`, identifier, page, TriG provenance graph |
| 读得懂 | contract family | `result.json` contract validation, `claims.jsonl`, TriG/JSON-LD |
