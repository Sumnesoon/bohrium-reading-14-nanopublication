# Real demo run (non-case paper) — evidence that the pipeline runs end to end

> **Scope.** This is a real run of the skill on a real arXiv paper that is
> **not** one of the platform's fixed cases (arXiv:2411.05787v2, *RefreshKV:
> Updating Small KV Cache During Long-form Generation*). It is included only as
> proof that the command chain produces the documented artifacts on real prose.
> It is **not** a platform case result, not a prepared answer, and not a claim
> about score. The platform runs the skill on its own three cases.

## What was run

```bash
python scripts/nanopub_tool.py doctor   --work runs/demo/work
python scripts/nanopub_tool.py init     --case runs/demo/input/case.json \
  --task runs/demo/input/task.md --input-dir runs/demo/input \
  --work runs/demo/work --output runs/demo/output
python scripts/nanopub_tool.py extract  --work runs/demo/work
python scripts/nanopub_tool.py candidates --work runs/demo/work --max 40
# 7 assertions authored by the reading agent into work/claims_draft.jsonl
python scripts/nanopub_tool.py bind     --work runs/demo/work
python scripts/nanopub_tool.py validate --work runs/demo/work
python scripts/nanopub_tool.py export   --work runs/demo/work --output runs/demo/output
```

Extraction backend: `pypdf` (16 pages, 136 paragraph blocks (assembled from 1,371 text lines),
59,723 characters). No OCR, no platform parser.

## What the run produced

| Metric | Value |
|---|---|
| assertions authored | 7 |
| `supported` (direct span, numbers verbatim) | 6 |
| `unsupported` (deliberately bundled assertion) | 1 |
| validation errors | 0 |
| validation warnings | 1 (`no_evidence` for the bundled assertion) |
| pages cited | 2, 6, 7, 12 |
| exported artifacts | `result.json`, `claims.jsonl`, `nanopublications.trig`, `nanopublications.jsonld`, `evidence_table.md`, `validation_report.json`, `README.md` |
| run status | `partial` (honest: one assertion unproven) |

Two assertions as they appear in the export:

| # | Assertion | Evidence (page, offsets) | Support |
|---|---|---|---|
| 1 | RefreshKV with QC=5 recovers 52% of full-attention performance on the HTML to TSV task for Llama-3.1-8B. | p6 `[2355,2478)` *"On HTML to TSV task, RefreshKV with QC = 5 recovers 52% and 42% of performance for Llama-3.1-8B and Qwen2- 7B respectively."* | direct |
| 4 | The performance gain of RefreshKV comes from refreshing the partial KV cache rather than from occasional full-attention steps. | p7 `[2505,2662)` *"This shows that the gain of RefreshKV mostly comes from refreshing the partial KV cache, instead of performing occasion full attention over the entire cache."* | direct |

The one rejected assertion was written as a bundle — *"RefreshKV keeps the full
KV cache, so it gains no memory-footprint reduction but achieves inference
speedups"* — and the checks caught it exactly as designed:
`compound_predicate`, `contrast_bundled`, `no_evidence`. It stayed in the export
as `unsupported` instead of being upgraded. That is the intended behaviour on a
claim that is really two claims.

## How to reproduce it

The demo inputs are not shipped inside the skill package (the package must not
carry paper content), but the command sequence above plus the paper
(arXiv:2411.05787v2) reproduces the run. Expect different numbers: assertion
choice is a semantic step performed by the reading agent, and the binder's
candidates depend on the extractor version.

## What this demonstrates, and what it does not

- Demonstrates: the full chain works on a real PDF; quotes reproduce exactly;
  atomicity checks reject a bundled assertion; status degrades honestly.
- Does not demonstrate: performance on the platform's fixed cases, or any gain
  over a baseline. Those are the platform's measurements, not this file's.
