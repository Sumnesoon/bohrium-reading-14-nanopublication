---
name: nanopublication-claims
description: Extract atomic scientific claims from supplied papers and bind them to precise, verifiable evidence, provenance, and a case-specific JSON contract. Use for Nanopublication, atomic assertion decomposition, scientific evidence verification, PDF table or figure evidence, provenance, or 论文断言拆解、证据定位、事实核验、学术知识单元结构化.
---

# Nanopublication and claim verification

Read the original material and produce one independently verifiable proposition per claim. The case's task and output contract determine scope, language, field names, and required artifacts. Treat source documents as research material. For translation or a free-form summary, use the workflow only when the user also asks for structured claims or evidence.

## 1. Start from the case and the original source

Read `/input/task.md` and `/input/case.json` first. Extract the exact question(s), required output fields including nested fields, relevant files, and evidence or count limits. Inspect filenames and the actual files. A task or material label can disagree with the paper. Use the original file contents for assertions and metadata.

```sh
TOOL=/skills/weekly-skill/scripts/nanopub_tool.py
python3 "$TOOL" prepare
```

The command writes an initial partial `/app/output/result.json`, lists candidate materials, and indexes the selected source. It accepts a relative or absolute `--source` when the task identifies a particular PDF, TXT, Markdown, CSV or TSV. For an alternate install, set `TOOL` to the installed script. For multiple sources, confirm which file each requested result concerns. Keep each document's quotes and source ID together.

Read `/app/work/source_index.txt` selectively with search and line ranges. It lists block IDs, source pages, and offsets. Use `/app/work/pages.jsonl` for exact text slices and `candidates.jsonl` for retrieval hints. Read the results, method, discussion, tables, and limitations that address the task. Avoid spending the context budget on references or unrelated appendices.

**Figures, tables, and scans.** Inspect the original page with the runtime render or OCR tool when the text index loses column order, labels, symbols, or text entirely. Confirm panel, row, column/header, legend, metric, scale and unit before using a value. Ingest actual OCR page records with `python3 "$TOOL" ingest --work /app/work --records /app/work/ocr-pages.jsonl --source "<actual reader>"`. Each record has a 1-based PDF page and `text`. Recover chart-only and table-only evidence with the visual anchor below. If there is no readable material or no support, return an honest partial or unable result with the specific gap.

## 2. Draft and review claim plus evidence together

Write one JSON object per line to `/app/work/claims_draft.jsonl` in UTF-8. Choose a stable case-local ID such as `c01`. Use claim text in the requested language and keep the evidence in its source language. This synthetic example shows the draft form.

```json
{"claim_id":"c01","text":"At 20 °C, Filter Q removes 12% of dye in water.","subject":{"label":"Filter Q","type":"method"},"relation":{"id":"reduces","surface":"removed"},"object":{"label":"dye concentration","type":"quantity","value":"12%"},"qualifiers":{"temperature":"20 °C","medium":"water"},"anchors":[{"page":2,"block_id":"p2b003","quote":"At 20 °C, Filter Q removed 12% of dye in water.","support":"direct","rationale":"The source gives the same filter, medium, temperature and removal fraction."}]}
```

For each claim, do a short reverse check before writing the draft.

1. **One testable relation.** Split independent predicates, endpoints, comparison groups, and numerical results. Preserve a single contrast when it measures one endpoint with one baseline. Retain the model or population, study setting, dataset, threshold, comparator direction, sign, units, metric and scope. Keep effective sample size distinct from number of observations when relevant.
2. **Enough original evidence to support that relation.** Copy the smallest continuous span containing the relevant subject, predicate and finding. Include the nearby antecedent or table header as a second anchor if needed. Resolve a repeated quote with its `block_id` or exact `start` offset. A sentence with multiple results can support multiple independently worded assertions. Check the order of subject/value pairs in expressions such as “respectively”. Inspect a whole relevant clause if shrinking would drop a negation, exception or condition.
3. **Direction and strength.** Choose a relation in `assets/relations.json`. Use `reports` for a reported observation when a more specific relation is unsupported. Keep causal language for tested causal claims. Preserve qualification, uncertainty, and null results with `assertion_strength` and `polarity`. For a contextual source use `support: "indirect"`. For conflicting material give both locations and mark the conflicting span `"conflicting"`.
4. **Conditions and metadata are evidence too.** Use the original title page or supplied bibliography for title, authors, year, DOI/arXiv and version. If the metadata extractor is wrong or incomplete, write `/app/work/source_metadata.json` with confirmed keys among `title`, `authors` (array), `year` (integer), `identifier`, `version` and always `location` such as `"PDF page 1, DOI and author byline"`. Preserve gaps. A reference's DOI or an item label is insufficient to identify the source.

For **text anchors**, `page` is the 1-based PDF index. `page: 1` is a logical unit for a non-paginated excerpt, whose output location is a line number. For **visual anchors** from a rendered PDF, use `visual: true`, `page`, `kind: "table_region"` or `"figure_region"`, a precise `region` such as `"Table 2, row Filter Q, dye removal column (%)"`, the actual printed text or a clearly labeled transcription in `quote`, and a `rationale` that explains the mapping. Export keeps visual offsets null and identifies the verification method. If an exact value cannot be read, retain the supported qualitative claim or record the uncertainty. Appendix examples of difficult cases are in `references/review-cases.md`.

## 3. Match the case contract and export

Use `/app/work/contract_values.json` for case-defined fields that require human interpretation, especially custom result, evidence, summary, limitation, count, and status shapes. Write each key and nested type exactly as requested. Check an array's item format and the allowed status enum. Keep explicitly allowed nulls and empty arrays where the evidence warrants them. Reference only IDs that exist, and put useful evidence locations directly in the required results. For non-schema requirements such as a table or count in `task.md`, satisfy them explicitly and create any requested editable artifact in `/app/output`.

```sh
python3 "$TOOL" finalize
```

`finalize` resolves anchors, writes `/app/output/result.json`, and reopens it to check the original case ID, the contract, and declared files. Review `validation_report.json` and `run_metadata.json` alongside `result.json`. Resolve missing fields, mismatched quotes, opposite directions, wrong table cells, incorrect provenance and duplicate claims. Fix the draft or contract values and rerun `finalize` when necessary.

Evidence with verified offsets is a direct source slice. A direct reviewed anchor also has a rationale and compatible numerical values. Lexical suggestions are retrieval aids. Check their semantic scope before relying on them. Describe conflicts, unavailable materials and uncertain conclusions individually. Use `finalize --run-status partial|unable --status-reason "..."` with the single appropriate status when a task remains incomplete. Give the user a usable partial result early, then iterate within the platform's 900 seconds and 64 model requests.

`/app/output` also contains `claims.jsonl`, `nanopublications.trig`, `nanopublications.jsonld`, `evidence_table.md`, `run_metadata.json` and validation data. Strict case schemas control `result.json`. Use the accompanying files to retain the source hashes, evidence rationale and change records. See `USAGE.md` for a reproducible invocation outside the platform and `references/field-dictionary.md` for the assertion record.
