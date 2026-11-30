# USAGE — running the skill on a case

This is the operator manual: exact commands, what each one writes, and what to
do when something is missing. It assumes the skill is installed at
`/skills/weekly-skill/nanopublication-claims` (or any directory) and the case is
mounted at `/input`.

```bash
export SKILL_ROOT=/skills/weekly-skill/nanopublication-claims
export TOOL="$SKILL_ROOT/scripts/nanopub_tool.py"
export CASE=/input/case.json
export TASK=/input/task.md
export WORK=/app/work
export OUT=/app/output
```

Requirements: Python 3.8+ standard library. Optional but preferred: `pypdf` or
`pymupdf` for PDF text; without them the built-in extractor is used, and
`doctor` says so. No network access is needed. `nanopub_tool.py` writes no
bytecode and mutates nothing outside `--work`/`--output`.

## 0. One-shot checklist

```bash
python "$TOOL" doctor  --work "$WORK"
python "$TOOL" init    --case "$CASE" --task "$TASK" --input-dir /input --work "$WORK" --output "$OUT"
python "$TOOL" extract --work "$WORK"
python "$TOOL" candidates --work "$WORK" --max 120
#   ... author $WORK/claims_draft.jsonl (see SKILL.md step 4) ...
python "$TOOL" bind     --work "$WORK"
python "$TOOL" validate --work "$WORK"
#   ... write $WORK/contract_values.json, fix errors ...
python "$TOOL" export --work "$WORK" --output "$OUT"
python "$TOOL" check  --output "$OUT" --case "$CASE"
```

A run that stops after `init` still leaves an honest `result.json`
(`status=partial`). A run that stops after `export` always leaves a complete
claim/evidence export, even when some assertions are `unsupported`.

## 1. `doctor` — know your extractor before claiming evidence

```bash
python "$TOOL" doctor --work "$WORK"
```

```
{"python": "3.13.14", "backends": {"pymupdf": "missing", "pypdf": "available",
 "PyPDF2": "missing", "pdftotext": "missing", "builtin": "available"}}
```

`pymupdf` gives the best reading order; `pypdf` is usually sufficient for arXiv
papers; `builtin` handles FlateDecode + ToUnicode CMaps but does not reconstruct
columns; `pdftotext -layout` preserves layout better for two-column tables.
Never describe a run as "text layer" if `builtin`/OCR was actually used -
`input.paper.text_backend` records the truth.

## 2. `init` — read the case, honour the contract

```bash
python "$TOOL" init --case "$CASE" --task "$TASK" --input-dir /input \
  --work "$WORK" --output "$OUT"
```

Writes:

- `work/case_context.json` — case id, title, language, materials, the parsed
  `output_contract` (`properties`, `required`), task excerpt and hashes;
- `work/uncertainty.json` — starts empty;
- `work/run_state.json` — start time and per-stage timestamps;
- `output/result.json` — skeleton with `status=partial` and the missing fields
  listed. Overwritten by `export`.

If `case.json` has no `output_contract`, `required` is empty and `export` keeps
every provided value as-is - say so in `uncertainty`.

## 3. `extract` / `ingest` — acquire text

```bash
# official path: any supported backend
python "$TOOL" extract --work "$WORK" --backend auto

# explicit PDF (multiple materials)
python "$TOOL" extract --work "$WORK" --pdf /input/paper.pdf --backend pypdf

# platform tool / OCR records
python "$TOOL" ingest --records "$WORK/ocr_pages.jsonl" --source dsh-ocr --work "$WORK"
# host parser JSONL with {page,text,kind}
python "$TOOL" extract --work "$WORK" --parser-jsonl /input/parser.jsonl
```

Writes `pages.jsonl`, `blocks.jsonl`, `sections.json`, `extract_report.json` and
`doc_meta.json` (title, authors, year, identifier, version, `pdf_sha256`,
backend). Validate the extraction:

```bash
python - <<'PY'
import json
pages=[json.loads(l) for l in open("work/pages.jsonl")] if False else [json.loads(l) for l in open("/app/work/pages.jsonl")]
print(len(pages), "pages", sum(p["chars"] for p in pages), "chars")
print(pages[0]["text"][:300])
PY
```

If the first page text is empty or garbled, switch backend before doing any
semantic work. Never write claims against text you have not looked at.

## 4. `candidates` — where to look

```bash
python "$TOOL" candidates --work "$WORK" --max 120 --sections "Results,Discussion,Conclusion"
```

`candidates.jsonl` is ranked by result verbs, numbers, causal markers and
captions. Each entry carries `clauses` and `atomicity_flags`, so it also tells you
where a sentence must be split. Section filtering is a substring match on the
detected heading; use it only when the heading tree looks right
(`sections.json`).

## 5. Authoring `claims_draft.jsonl`

One JSON object per line, minimum fields `claim_id`, `text`; recommended
`subject`, `relation`, `object`, `qualifiers`, `claim_type`,
`evidence_hint_page`. See `SKILL.md` §3 step 4 for the split rules and
`examples/minimal_example.md` for a complete worked file.

Practical advice:

- Start from the abstract and the results tables, then add ablations and
  author-stated limitations.
- 6-20 assertions for a typical paper; each should be something a reader could
  mark true/false without reading the rest of the paper.
- Put every scope condition (model, dataset, context, budget, metric) into
  `qualifiers`. Dropped conditions are the most common cause of a claim that
  looks right but is not supported.
- Prefer the paper's own wording in `relation.surface`; the binder uses it to
  find direct support.

## 6. `bind` — evidence, offsets, status

```bash
python "$TOOL" bind --work "$WORK" --topk 3 --min-score 0.5
```

For every draft it writes a full record into `work/claims.jsonl`. Read the
summary (`supported/partially_supported/unsupported/flagged`) and inspect:

```bash
python - <<'PY'
import json
for line in open("/app/work/claims.jsonl"):
    c = json.loads(line)
    print(c["claim_id"], c["status"], c["flags"])
    for e in c["evidence"][:1]:
        print("   p%s[%s,%s) %s" % (e["page"], e["char_start"], e["char_end"], e["quote"][:120]))
PY
```

Interpreting `status`:

- `supported`: quote reproduces, covers the assertion, carries its number and
  the relation wording. Spot-check, do not re-read the paper.
- `partially_supported`: right neighbourhood, missing a number or the relation
  wording. Either find a better sentence (add `evidence_hint_page`), reword the
  assertion to what the paper supports, or keep it flagged.
- `unsupported`: no span above threshold. Usually the assertion bundles two
  findings or over-generalises; split it or drop it.

## 7. `validate` — contract + evidence + provenance

```bash
python "$TOOL" validate --work "$WORK"          # exit 0, warnings allowed
python "$TOOL" validate --work "$WORK" --strict # exit 1 on errors
```

`validation_report.json` has `errors[]`, `warnings[]`, `checks[]`, `counts`.
Fix every error. For each warning either fix it or record the decision:

```bash
python "$TOOL" review --work "$WORK" --target np-c006 --code atomicity_many_numbers \
  --reviewer "reading agent" --rationale "three thresholds are one comparison"
```

## 8. Filling the contract

Write `work/contract_values.json` keyed by the contract's property names. Example
contract and values:

```json
{"type":"object","properties":{
  "summary":{"type":"string"},
  "key_results":{"type":"array","items":{"type":"object","properties":{"claim":{"type":"string"},"claim_ids":{"type":"array","items":{"type":"string"}}}}},
  "limitations":{"type":"array","items":{"type":"string"}},
  "evidence":{"type":"array"}},
 "required":["summary","key_results","limitations","evidence"]}
```

```json
{"summary": "...",
 "key_results": [{"claim": "...", "claim_ids": ["np-c001"]}],
 "limitations": ["..."],
 "evidence": [{"claim_id": "np-c001", "page": 6, "quote": "..."}]}
```

Rules:

- `claim_ids` must reference ids that exist in `claims.jsonl`,
  otherwise `contract_dangling_reference`.
- A free-text field (`summary`, `interpretation`) may summarise the claims, but
  it must not introduce facts absent from the claim set.
- If a required field cannot be filled honestly, leave it out: `export` sets
  `status=partial` and names the field in `uncertainty`.

## 9. `export` and `check`

```bash
python "$TOOL" export --work "$WORK" --output "$OUT"
python "$TOOL" check  --output "$OUT" --case "$CASE"
```

`export` merges contract values at the top level of `result.json` and writes
`claims.jsonl`, `nanopublications.trig`, `nanopublications.jsonld`,
`evidence_table.md`, `validation_report.json`, `uncertainty.json` and
`README.md`. Useful flags:

- `--run-status success|partial|unable|refused` — override the automatic status
  with a reason (`--status-reason`); use only when you know better than the
  checks.
- `--add-uncertainty "..."` — append a reviewer note to `uncertainty.items`.

`check` is a second, independent pass over the output directory: JSON validity,
contract completeness, declared artifacts, evidence presence, TriG graph count.
Exit code 1 means the export is not deliverable as-is.

## 10. Auditing the run

```bash
python "$TOOL" status --work "$WORK"      # elapsed time, stages, request batches
python "$TOOL" compare --baseline-result base/result.json \
                       --skill-result "$OUT/result.json" --out comparison.json
```

`compare` prints descriptive counts (claims, direct support, pages cited, flags)
for two real `result.json` files. It is not an official score and does not imply
a whiteboard.

## 11. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `case_context.json missing` | `init` not run in this work dir | run `init`, or point `--work` at the right directory |
| `no PDF found` | materials paths are relative to a different directory | pass `--pdf /input/x.pdf` |
| `extract` reports 0 pages | encrypted or image-only PDF | decrypt first, or OCR + `ingest` |
| claim text in another language than the paper | case language vs source language | assertions follow the paper; translate only if the contract asks for it, and keep the quote in the source language |
| `evidence_quote_mismatch` after edits | `pages.jsonl` changed after `bind` | re-run `bind` |
| `contract_required` persists | value genuinely unavailable | export `partial`, list the field in `uncertainty` |
| `check` says artifact missing | old export in the output dir | re-run `export` into the same directory (files are overwritten) |
