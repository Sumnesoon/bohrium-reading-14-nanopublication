# Using nanopublication-claims

Requires Python 3.8+ and the supplied Skill files. The core pipeline uses the standard library. For PDF text recovery it tries the available PyMuPDF, pypdf, PyPDF2, pdftotext and built-in backends. In the platform, use the preinstalled PDF and OCR tools for image pages or complex layouts. With a local Python environment, `python -m pip install pypdf` enables the portable PDF backend. TXT, Markdown, CSV and TSV inputs are read as UTF-8.

## Setup

Use a fresh work directory per input case. Outside the platform, give the input, work and output paths explicitly. This example assumes a case manifest, task file and paper in the chosen input directory.

```sh
TOOL=/path/to/installed-skill/scripts/nanopub_tool.py
INPUT=/path/to/case
WORK=/path/to/work
OUT=/path/to/output

python3 "$TOOL" prepare --case "$INPUT/case.json" --task "$INPUT/task.md" \
  --input-dir "$INPUT" --work "$WORK" --output "$OUT" --source "$INPUT/paper.pdf"
```

Read `case.json`, `task.md` and the selected source. The indexes in the work directory report PDF page numbers or excerpt line numbers. Use `claims_draft.jsonl` for reader-authored atomic claims and reviewed anchors, and `contract_values.json` for the requested JSON fields. The minimal worked example is in `examples/minimal_example.md`. Use `references/review-cases.md` as a checklist for ambiguous sentence structures and evidence types.

```sh
python3 "$TOOL" finalize --work "$WORK" --output "$OUT"
python3 "$TOOL" check --output "$OUT" --case "$INPUT/case.json"
```

- `result.json` holds the exact case output fields and the original identifier. For a strict contract, additional run information is available in `run_metadata.json`.
- `validation_report.json` lists contract, evidence, and provenance findings. A failing check identifies where to revise the draft or output fields. Compare a suspect excerpt with its original page image as well as the text index.
- `claims.jsonl`, RDF files and the review table expose the assertion, qualifiers, source identifiers and evidence links.
- The text anchor records exact offsets in the canonical extraction. A visual anchor identifies a rendered original page and row/column/panel, with source offsets absent. Evidence support and the verification method are separate fields.
- `finalize --run-status unable --status-reason "The PDF is unavailable"` records an unavailable source. Use `partial` and describe gaps when some results are available.

## Low-level tools

`prepare` combines initialization, extraction and candidate indexing. `finalize` combines binding, export and rechecking. Run `--help` for the available flags. `ingest` accepts a UTF-8 JSONL produced from actual OCR or a PDF reading tool. For each row use `page` (1-based PDF index) and `text`. A visual table transcribed from the rendered page uses a visual anchor and a precise region. Run `bind --work "$WORK"` separately to obtain generated evidence IDs before composing custom contract fields. Run `validate --work "$WORK"` for an intermediate repair pass.

Paper metadata is inferred from the first page and should be confirmed. Record a known title, authors, year, identifier or version in `source_metadata.json` together with the actual location. The PDF/file hash is computed locally from the supplied material. Cover incomplete metadata and source conflicts in the final uncertainty fields.

## Maintenance

The runtime entrypoint and the model's extraction procedure are described in `SKILL.md`. The JSON claim schema and vocabulary are in `assets/`. Run `python -B scripts/self_test.py` after changing parsing, scoring or export. Recheck with a strict case schema, a source containing a compound finding, and a missing or image-only source before a release.
