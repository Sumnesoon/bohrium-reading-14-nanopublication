# Reviewer guide — audit a run in five minutes

This skill's claim is narrow and testable: **every assertion is one proposition,
every assertion carries a verbatim quote, every quote has a page and character
range that reproduces from the extracted text, and the whole set exports as
machine-readable JSON plus TriG nanopublications.** Here is how to check that
claim without reading the implementation.

## 1. Look at the run status first (30 s)

Open `output/result.json`:

- `status`: `success` / `partial` / `unable` / `refused`
- `status_reason`: one sentence why
- `quality_report.contract.missing`: fields that could not be filled honestly
- `uncertainty.items`: what you must not assume

A `partial` with a precise reason is a working run. A `success` on a paper the
skill does not have text for is a defect.

## 2. Verify one quote by hand (90 s)

Pick any claim from `output/evidence_table.md` and run:

```python
import json
pages = {row["page"]: row["text"] for row in map(json.loads, open("/app/work/pages.jsonl"))}
claim = [json.loads(line) for line in open("/app/output/claims.jsonl") if json.loads(line)["claim_id"] == "np-c001"][0]
for evidence in claim["evidence"]:
    slice_ = pages[evidence["page"]][evidence["char_start"]:evidence["char_end"]]
    print(slice_ == evidence["quote"], evidence["page"], slice_[:160])
```

`True` means the anchor reproduces exactly. Then open that page of the PDF and
read the same region: the assertion's subject, relation and number must be
visible there. Two failure modes are distinguishable on purpose:

- quote reproduces but the assertion over-reads it -> a claim-text defect,
  visible in `flags` / `confidence.basis`;
- quote does not reproduce -> `evidence_quote_mismatch`, an export defect.

## 3. Check granularity, not volume (60 s)

`output/evidence_table.md` lists each assertion and its quote. Ask:

- Does any row state two findings? (`compound_predicate`, `contrast_bundled`
  should have caught it; a reviewer may disagree with a heuristic.)
- Does any row hide the conditions (model, dataset, budget) instead of putting
  them in `qualifiers`?
- Would a reader be able to mark each row true/false without reading the paper?
- Are the paper's own limitations present as assertions, not as reviewer
  commentary?

Density guidance: 6-20 assertions for a typical paper. Thirty assertions from a
four-page paper usually means fragments, not findings.

## 4. Check traceability (45 s)

From `null`:

- `claim.provenance.identifier` -> find the arXiv/DOI page;
- `claim.provenance.pdf_sha256` -> match the PDF you were given;
- `claim.provenance.page` + evidence offsets -> the exact region;
- `claim.identifiers.nanopub_id` -> stable across runs for the same paper and
  claim text.

If `provenance_incomplete` is flagged, the run says so rather than guessing -
that is the correct behaviour for a PDF whose authors could not be parsed.

## 5. Check machine readability (45 s)

```bash
python -c "import json;json.load(open('/app/output/result.json'));print('result ok')"
python -c "
import json
for line in open('/app/output/claims.jsonl'): json.loads(line)
print('claims ok')"
head -20 /app/output/nanopublications.trig
python -c "import json;d=json.load(open('/app/output/nanopublications.jsonld'));print(len(d['nanopublications']),'nanopublications')"
```

The TriG splits each nanopublication into head / assertion / provenance /
pubinfo graphs, so the assertion can be read without trusting the annotations.
The `claims.jsonl` schema is documented in `references/field-dictionary.md`; it
does not change between cases.

## 6. Check the failure honesty (30 s)

Look for these in a hard case (scanned PDF, missing metadata, table-only values):

- `input.paper.text_backend` names what actually produced the text;
- `uncertainty.items` names undetected metadata, table-only values and accepted
  warnings;
- `unsupported` claims exist instead of being quietly upgraded;
- `status` degrades to `partial`/`unable` with a reason.

A run that never uses `partial` on hard material is suspicious, not strong.

## What this skill deliberately does not do

- It does not grade the paper's science; `status` is about evidence, not truth.
- It does not claim bounding boxes, printed page numbers or font sizes - a text
  layer cannot support those claims.
- It does not merge assertions across papers; a nanopublication set is per paper.
- It does not score itself. `compare` prints descriptive counts for two real
  `result.json` files and says explicitly that it is not an official score.

## Reproducing the package checks

```bash
python scripts/check_package.py .     # limits, frontmatter, JSON, compile
python scripts/self_test.py           # 50 dependency-free checks
```

The self-test builds synthetic fixtures only; it contains no paper content and
no official case answers.
