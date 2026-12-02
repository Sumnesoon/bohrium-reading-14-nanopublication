# Evidence anchors

Collect the evidence and the assertion together. Select the smallest piece of the original source that still supports the assertion and its conditions. Use more than one anchor when a result depends on an earlier definition, a second page, or a table header.

## Text evidence

- Supply the physical PDF page index, starting at 1, and the readable original wording in `quote`. For TXT, Markdown, CSV and TSV, use `page: 1` and locate the input in the resulting line coordinate. Add `block_id` or `start` when wording is repeated.
- The resolver first tries an exact match. It tolerates common PDF whitespace, ligature and dash changes when the match remains unique. It stores the recovered source slice and half-open `char_start` and `char_end`. Offsets apply to the specific extraction backend and are checked against `work/pages.jsonl`.
- Reproduce a text quote by selecting its page and slicing `text[char_start:char_end]`. Reopen the original source to check the asserted subject, comparison, qualifier and relationship.
- Label a direct, contextual, insufficient, or conflicting citation with `support`. Direct anchors require a short rationale for why that evidence supports this exact relation. A conflict is retained and lowers claim support. A numerical value that is missing or uses a different numeric unit triggers review. Lexical ranking provides suggestions when a reader omits anchors.

## Visual evidence

Inspect the rendered original and record the actual PDF page, panel or table, row and column labels, and scale or units. Specify `visual: true`, `kind: "table_region"` or `"figure_region"`, a `region` and a rationale. Use the actual printed value or identify a checked transcription. Offsets are null and `verification` is `visual_reviewed`. A plotted estimate needs its uncertainty or a qualitative claim with the relevant direction. A caption is also a separate text anchor when it carries relevant scope.

## Scans and provenance

OCR records carry the actual extractor and 1-based PDF pages. Compare suspect OCR readings with the rendered source. Confirm bibliographic metadata where available. Source SHA-256, stable claim identifiers, and the evidence location make it possible to recheck a result against the same original.
