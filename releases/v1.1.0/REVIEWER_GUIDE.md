# Review a Skill result

1. Open `result.json` alongside the input case. Check the original ID, required fields and nested types. The run's operational status, source hashes and gaps are also in `run_metadata.json`. Read `validation_report.json` for field and evidence issues.
2. Select a claim in `evidence_table.md`. Open its source page or excerpt line. Use the shortest source span that still includes the relevant subject, relation, qualifier, and result. Distinguish a lexical suggestion from a reviewed direct anchor by `selection` and the reviewer rationale.
3. Reproduce an extracted quote with the indexed page's `text[char_start:char_end]` from `work/pages.jsonl`. For `visual_reviewed`, reopen the original PDF page and its named table cell or figure panel. The latter uses null bounds and a precise visual locator.
4. Verify the result against the original figure or sentence. Check the direction, denominator, sign, unit, model order, statistical scope, and any negation. If claims disagree on the same scope, retain both evidence locations and explain the discrepancy explicitly.
5. Read the claim identifiers, source hash and title/byline to verify provenance. Exporters retain known values and report bibliographic gaps. Test JSON parsing and use an RDF parser to inspect named TriG graphs or JSON-LD nodes when consuming linked data.

Run `python3 scripts/self_test.py` for the packaged deterministic smoke checks. See `references/review-cases.md` for a set of synthetic claim and evidence exercises.
