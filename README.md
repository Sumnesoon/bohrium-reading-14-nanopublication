# 阅读14｜Nanopublication — `nanopublication-claims` (Skill submission)

Challenge: `product-arena-09-0e8befd4` (Harbor skill-authoring task, human review).

This bundle contains an Agent-callable **Skill** that turns a research paper PDF
into **atomic, evidence-bound nanopublications** and exports them in machine-readable
form. It is a skill submission: it contains no prepared answers and no output for the
platform's fixed cases — the platform installs the skill at
`/skills/weekly-skill` and runs it on its own three cases.

## What the skill does

For a conclusion such as *"RefreshKV with QC=5 recovers 52% of full-attention F1 on
HTML to TSV for Llama-3.1-8B"* it produces one assertion record with:

- **granularity** — one proposition per record (subject / relation / object /
  qualifiers), with deterministic atomicity checks that reject bundled findings;
- **evidence** — the minimal clause that carries the assertion, quoted verbatim,
  with page and half-open character offsets that reproduce from the extracted text;
- **provenance** — title, authors, year, identifier, version, `pdf_sha256`, page;
- **machine-readable export** — `result.json` (the case's `output_contract` fields +
  `case_id` + claims + evidence + uncertainty), `claims.jsonl`, TriG and JSON-LD
  nanopublications (head / assertion / provenance / pubinfo graphs).

## Package download and review shortcuts

- `dist/submission-package.zip` — the exact ARM bundle uploaded to the Playground
  platform for attempt `129468` (34 entries, `ready`, completeness 1.0).
- `docs/SUBMISSION-REPORT-zh.md` — Chinese submission report (deliverables, mechanism,
  evidence, self-check results, honest boundaries).
- `harbor-submission/` — the exact ARM bundle submitted through the Playground CLI to the
  Harbor evaluation worker (attempt `129862`), the exported DSH session trace used as the
  trajectory, and the submission receipt.
- `docs/demo-run/` — outputs of a real run on a **non-case** paper (arXiv:2411.05787v2),
  included only as evidence that the chain works end to end.
- Platform challenge: <https://play.bohrium.com/challenge/product-arena-09-0e8befd4>

## Layout

| Path | Content |
|---|---|
| `SKILL.md` | the skill: when to use it, the 7-step operating procedure, split rules, failure matrix, honesty rules |
| `USAGE.md` | operator manual with copy-paste commands and troubleshooting |
| `REVIEWER_GUIDE.md` | five-minute audit path |
| `references/` | field dictionary, relation vocabulary guidance, anchor format, quality-check catalogue |
| `assets/` | 30-entry controlled relation vocabulary, claim JSON Schema, contract-values template |
| `examples/` | worked minimal example (clearly marked) and a real demo run on a non-case paper |
| `scripts/` | `nanopub_tool.py` (CLI), `nanopub_core.py`, `pdf_text.py`, `self_test.py`, `check_package.py` |
| `manifest.json` | path, bytes and sha256 of every skill file |
| `src/reproduce.py` | bundle entrypoint: verify hashes, run the 50-check suite, re-assert package limits |
| `results/` | `selfcheck.json`, `skill_manifest.json`, `run.log` from the entrypoint run |
| `trace/trace.jsonl` | typed trace of the entrypoint run |
| `characterization.json` | operating envelope and failure modes of the skill |

## Reproduce the bundle checks

```bash
python src/reproduce.py        # integrity + self_test + package limits -> results/selfcheck.json
python scripts/self_test.py    # 50 dependency-free checks on synthetic fixtures
python scripts/check_package.py .   # resource limits + frontmatter + JSON + compile
```

Requirements: Python 3.8+ standard library only. `pypdf`/`pymupdf` are optional and
auto-detected; without them a built-in FlateDecode + ToUnicode extractor is used.

## Use the skill on a case

```bash
python scripts/nanopub_tool.py doctor  --work /app/work
python scripts/nanopub_tool.py init    --case /input/case.json --task /input/task.md \
    --input-dir /input --work /app/work --output /app/output
python scripts/nanopub_tool.py extract --work /app/work
python scripts/nanopub_tool.py candidates --work /app/work --max 120
# author /app/work/claims_draft.jsonl (the semantic step; rules in SKILL.md §3)
python scripts/nanopub_tool.py bind     --work /app/work
python scripts/nanopub_tool.py validate --work /app/work
# fill /app/work/contract_values.json from the case contract
python scripts/nanopub_tool.py export --work /app/work --output /app/output
python scripts/nanopub_tool.py check  --output /app/output --case /input/case.json
```

## Honest boundaries

- No official case output is included; the demo run in `examples/demo_run.md` is a
  real run on a different paper and is labelled as such.
- `characterization.json` has an empty `deviations_from_paper`: this is not a
  numerical reproduction of a paper, so no paper target values are claimed.
- Figures/table-only values are flagged for visual verification; scanned PDFs
  require an OCR pass or platform text records, otherwise the run reports
  `partial`/`unable` instead of guessing.
- Public repository: see `GITHUB_URL.txt`.

License: MIT (see `LICENSE`). Version: see `VERSION`.
