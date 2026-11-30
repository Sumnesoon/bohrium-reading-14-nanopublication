# Evidence anchors and the verification procedure

## What an anchor is

An anchor is a half-open character range into one page's **extracted text**:

```
page: 7          (1-based, physical PDF page as counted by the extractor)
char_start: 2505
char_end: 2662
quote: text[2505:2662]
```

It is not a bounding box, not a printed page number, and not a paragraph
number. Those are not recoverable from a text layer without layout analysis, so
the skill does not claim them. What it *does* claim is exactly reproducible:
open `work/pages.jsonl`, take the row whose `page` matches, slice the string, and
compare with `quote`. The exporter and `validate` both perform that comparison;
`evidence_quote_mismatch` is an error precisely because it means the record and
the text have diverged.

## Why character offsets instead of "Section 4.2"

Section titles are ambiguous (two "Results" sections, appendices renumbered,
journal vs arXiv layout). Character offsets survive re-extraction of the same
PDF, title normalisation, and translation of the assertion. Section titles are
still recorded as a secondary, human-friendly locator in `section` and
`location`.

## Block and page model

`work/blocks.jsonl` builds the page text from line blocks:

- consecutive body lines are joined into one paragraph with a single space, and
  a word hyphenated across a line break is re-joined (`compute-` + `intensive`
  -> `computeintensive` is *not* done: the hyphen is removed only when the next
  line starts with a lowercase letter, which is the standard typographic cue);
- headings, captions and table rows stay as separate blocks;
- every block stores `start`/`end` into the page text, so a quote can always be
  attributed to `p<page>b<NNN>`.

`work/pages.jsonl` is the single source of truth for text. If an operator edits
it, every anchor becomes suspect - that is why `validate` re-checks rather than
trusting the file format.

## Minimal sufficient span

"Minimal" is defined operationally, not aesthetically:

1. split the matched sentence into clause spans (`;`, `, and`, `while`,
   `whereas`, `but`, ...);
2. pick the smallest clause that contains every required term: the claim's
   numbers, plus up to three content tokens of subject and object;
3. if no single clause contains them, widen over contiguous clause windows;
4. if even the full sentence does not contain them, keep the full sentence and
   mark the evidence `insufficient` - never delete a number to make a quote fit.

The result is a span that a human can read as a sentence fragment and that
carries the whole assertion. Spans shorter than 4 words or longer than 90 words
are warned about (`evidence_too_short`, `evidence_not_minimal`).

## Direct vs indirect vs insufficient

| support_type | Condition | Reviewer action |
|---|---|---|
| `direct` | weighted coverage >= 0.70 on the minimised quote, all claim numbers verbatim, relation surface present | spot-check the quote |
| `indirect` | coverage >= 0.55 but a number or the relation wording is missing, or the claim is an inference | read the surrounding sentence; consider `assertion_strength: inferred` |
| `insufficient` | below threshold | the assertion is unproven by this span; find another span or downgrade/remove the claim |

The threshold is a review trigger, not a truth oracle. A correct claim can be
`indirect` because the paper phrases it with a synonym; the honest response is
to record that, not to lower the threshold.

## Captions, tables, figures

- A caption is a legitimate anchor for a claim about what the figure shows;
  `evidence_kind: caption` and the caption text are quoted as usual.
- A table flattens into a long run of numbers. The binder detects it
  (`table_like`: >= 25% numeric tokens or >= 6 numbers with few stopwords),
  down-ranks it, prefers prose when both exist, and labels it
  `table_region` when used. A `table_region` quote is evidence for a *value*,
  not a sentence, so the record must say so in `uncertainty` and a visual check of
  the rendered page is the honest next step.
- A value read only from a figure is not anchored by text. Do not assert it as
  `direct`; if the case demands it, assert the caption's statement instead.

## OCR and scanned PDFs

If `extract` returns zero characters, the PDF has no text layer. Options, in
order of quality: platform `pdf-text-tool` records -> local OCR ->
`status=unable`. Whatever path is used must be recorded: `ingest --source` names
the tool, and `result.json.sources` plus `input.paper.text_backend` carry it
through. OCR introduces character errors; anchors remain valid for the *OCR
text*, which is why the text backend is part of the provenance chain rather than
a footnote.

## Re-verifying a full export in five steps

```bash
python - <<'PY'
import json
pages = {r["page"]: r["text"] for r in map(json.loads, open("work/pages.jsonl"))}
claims = [json.loads(l) for l in open("output/claims.jsonl")]
for c in claims:
    for e in c["evidence"]:
        assert pages[e["page"]][e["char_start"]:e["char_end"]] == e["quote"], c["claim_id"]
print("all quotes reproduce")
PY
```

Then open the PDF page, read the quoted region, and confirm the assertion's
subject, relation and number against the sentence. If a quote reproduces but the
assertion over-reads it, the defect is in the claim text, not in the anchor -
which is exactly the distinction the export is designed to make visible.
