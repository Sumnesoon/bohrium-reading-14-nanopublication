# Minimal worked example (EXAMPLE ONLY)

> **This is an illustration of the interface.** The paper text below is a
> synthetic fixture written for this document, not a real publication and not a
> result from any official case. No output in this file may be cited as evidence
> that the skill works on the platform's cases; that evidence is the platform's
> own run.

## Input: `case.json`

```json
{
  "case_id": "example-0001",
  "title": "Synthetic fixture",
  "language": "en",
  "materials": {"paper": "input/paper.pdf"},
  "output_contract": {
    "type": "object",
    "properties": {
      "key_results": {
        "type": "array",
        "description": "atomic empirical claims with claim_ids",
        "items": {"type": "object",
                  "properties": {"claim": {"type": "string"},
                                 "claim_ids": {"type": "array", "items": {"type": "string"}}}}
      },
      "limitations": {"type": "array", "items": {"type": "string"}},
      "evidence": {"type": "array"}
    },
    "required": ["key_results", "limitations", "evidence"]
  }
}
```

The PDF is one page of prose (fixture):

```
MethodM keeps a full KV cache and a small cache. MethodM recovers 52% of
full-attention F1 on the HTML to TSV task for Model-7B. Total memory is not
reduced by MethodM.
```

## Step 1 — ingest instead of parse (the fixture has no real PDF)

`work/ingest.jsonl`:

```json
{"page": 1, "kind": "heading", "text": "Results"}
{"page": 1, "kind": "text", "text": "MethodM recovers 52% of full-attention F1 on the HTML to TSV task for Model-7B."}
{"page": 1, "kind": "text", "text": "Total memory is not reduced by MethodM."}
```

```bash
python scripts/nanopub_tool.py init --case case.json --task task.md \
  --input-dir input --work work --output output
python scripts/nanopub_tool.py ingest --records work/ingest.jsonl --source example --work work
```

## Step 2 — author two atomic assertions

`work/claims_draft.jsonl`:

```json
{"claim_id": "np-c001",
 "text": "MethodM recovers 52% of full-attention F1 on the HTML to TSV task for Model-7B.",
 "subject": {"label": "MethodM", "type": "method"},
 "relation": {"id": "recovers", "surface": "recovers"},
 "object": {"label": "full-attention F1", "type": "metric", "value": "52%"},
 "qualifiers": {"task": "HTML to TSV", "model": "Model-7B"},
 "claim_type": "empirical_result"}
{"claim_id": "np-c002",
 "text": "MethodM does not reduce total memory.",
 "subject": {"label": "MethodM", "type": "method"},
 "relation": {"id": "limits", "surface": "not reduced"},
 "object": {"label": "total memory", "type": "metric"},
 "claim_type": "limitation",
 "polarity": "negative"}
```

Note the split: "keeps a full cache, recovers 52% F1, does not reduce memory" is
three statements, so it becomes separate assertions (one of them, the cache
description, is omitted here for brevity). A bundled version would raise
`compound_predicate` and `contrast_bundled`.

## Step 3 — bind and export

```bash
python scripts/nanopub_tool.py bind --work work --topk 2
python scripts/nanopub_tool.py validate --work work
```

`work/claims.jsonl` (excerpt, EXAMPLE):

```json
{"claim_id": "np-c001",
 "text": "MethodM recovers 52% of full-attention F1 on the HTML to TSV task for Model-7B.",
 "evidence": [{"quote": "MethodM recovers 52% of full-attention F1 on the HTML to TSV task for Model-7B.",
               "page": 1, "char_start": 8, "char_end": 89,
               "support_type": "direct", "verification": "verified",
               "support_check": {"coverage": 1.0, "numbers_matched": ["52%"], "numbers_missing": []},
               "quote_matches_page_text": true, "evidence_kind": "sentence"}],
 "status": "supported",
 "confidence": {"level": "high", "basis": ["direct evidence span with all claim numbers verbatim in the quote"]}}
```

```bash
python scripts/nanopub_tool.py export --work work --output output
```

`output/result.json` (excerpt):

```json
{"key_results": [{"claim": "MethodM recovers 52% of full-attention F1 on HTML to TSV for Model-7B.",
                  "claim_ids": ["np-c001"]}],
 "limitations": ["MethodM does not reduce total memory."],
 "evidence": [{"claim_id": "np-c001", "page": 1, "char_start": 8, "char_end": 89}],
 "case_id": "example-0001",
 "status": "success",
 "claims": [ ... ],
 "uncertainty": {"items": []}}
```

## Step 4 — verify

```bash
python scripts/nanopub_tool.py check --output output --case case.json
# {"output": "output", "claims": 2, "problems": []}
```

## What this example demonstrates and what it does not

Demonstrates: the record shape, the split rule, the contract mapping, the
offset-anchored quote, and the status vocabulary.

Does not demonstrate: extraction quality on a real PDF, binding quality on real
paper prose, or any improvement over a baseline. Those require the platform's
real cases and are measured by the platform, not by this file.
