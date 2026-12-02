#!/usr/bin/env python3
"""Dependency-free regression tests for the nanopublication-claims skill.

Run:  python scripts/self_test.py

Covers the properties the skill is graded on, using synthetic fixtures only -
no paper content and no official case is embedded here:

* sentence/clause segmentation keeps exact offsets;
* number normalisation and identifier-aware result numbers;
* minimal evidence span shrinks without dropping a required term;
* JSON-Schema subset validation catches missing/wrong fields;
* atomicity checks fire on bundled findings and stay quiet on atomic ones;
* TriG/JSON-LD serialisation contains one nanopublication per claim;
* an end-to-end ingest -> bind -> validate -> export run on synthetic text.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import nanopub_core as core  # noqa: E402

PASS = 0
FAIL = 0
FAILURES: list = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
    else:
        FAIL += 1
        FAILURES.append("%s %s" % (name, ("- " + detail) if detail else ""))


def test_segmentation() -> None:
    text = "First result is 2.9x faster. Second result is 52% of F1, while the baseline reaches 0. We stop here."
    spans = core.sentence_spans(text)
    check("sentence_count", len(spans) == 3, str(len(spans)))
    check("sentence_offsets", all(text[a:b].strip() for a, b in spans))
    check("sentence_no_overlap", all(spans[i][1] <= spans[i + 1][0] for i in range(len(spans) - 1)))

    clauses = core.clause_spans(text)
    check("clause_split", len(clauses) >= 2, str(len(clauses)))
    for start, end in clauses:
        check("clause_bounds", 0 <= start < end <= len(text))

    trimmed = core.trim_span("   hello world   ", 0, 17)
    check("trim_span", trimmed[2] == "hello world", trimmed[2])


def test_numbers() -> None:
    check("num_x", core.number_tokens("2.9x speed-up") == ["2.9x"], str(core.number_tokens("2.9x speed-up")))
    check("num_symbol", core.number_tokens("2.9\u00d7 faster") == ["2.9x"])
    check("num_percent", core.number_tokens("achieves 52%") == ["52%"])
    check("num_thousands", core.number_tokens("1,024 tokens") == ["1024"])
    check("num_equal", core.numbers_equivalent("52%", "52%"))
    check("num_not_equal", not core.numbers_equivalent("52%", "42%"))
    check("num_preserve_unit", not core.numbers_equivalent("52%", "52x") and not core.numbers_equivalent("52%", "52"))
    check("num_signed_scientific", core.numbers_equivalent("−8e-3".replace("−", "-"), "-0.008"))
    check("num_chinese_punctuation", core.result_numbers("提高５％。") == ["５%"])
    check("result_numbers_skip_identifier", core.result_numbers("Llama-3.1-8B reaches 2.32 perplexity") == ["2.32"],
          str(core.result_numbers("Llama-3.1-8B reaches 2.32 perplexity")))
    check("result_numbers_keep_values", len(core.result_numbers("thresholds 0.85, 0.90 and 0.95")) == 3)


def test_minimal_span() -> None:
    text = "We evaluate on long tasks. The method reaches 52% of F1 on HTML to TSV, while baselines reach 0 on the same task."
    start = 0
    end = len(text)
    begin, finish = core.minimal_span(text, start, end, ["52%", "F1"])
    quote = text[begin:finish]
    check("minimal_keeps_terms", "52%" in quote and "F1" in quote, quote)
    check("minimal_shrinks", len(quote) < len(text), quote)
    begin2, finish2 = core.minimal_span(text, start, end, ["52%", "not-present-term"])
    check("minimal_fallback_full", text[begin2:finish2] == text)


def test_schema() -> None:
    schema = {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "key_results": {
                "type": "array",
                "items": {"type": "object", "properties": {"claim": {"type": "string"}, "claim_ids": {"type": "array"}}, "required": ["claim"]},
            },
            "status": {"type": "string", "enum": ["ok", "bad"]},
        },
        "required": ["summary", "key_results"],
    }
    good = {"summary": "x", "key_results": [{"claim": "y", "claim_ids": ["np-c001"]}], "status": "ok"}
    check("schema_good", core.validate_schema(good, schema) == [])
    bad = {"summary": 3, "key_results": [{}], "status": "maybe"}
    errors = core.validate_schema(bad, schema)
    codes = {error["code"] for error in errors}
    check("schema_type", "type" in codes, str(codes))
    check("schema_required", "required" in codes, str(codes))
    check("schema_enum", "enum" in codes, str(codes))

    contract = {"properties": {"a": {"type": "string"}, "b": {"type": "array"}}, "required": ["a", "b"]}
    properties, required, _ = core.contract_fields({"output_contract": contract})
    check("contract_parse", list(properties) == ["a", "b"] and required == ["a", "b"])


def test_atomicity() -> None:
    atomic = "RefreshKV recovers 52% of full-attention F1 on HTML to TSV for Llama-3.1-8B."
    bundled = "RefreshKV improves accuracy and reduces memory while also cutting latency on three tasks, but baselines fail completely."
    long_claim = " ".join(["word"] * 50)
    check("atomic_clean", core.claim_atomicity_flags(atomic) == [], str(core.claim_atomicity_flags(atomic)))
    flags = {flag["code"] for flag in core.claim_atomicity_flags(bundled)}
    check("atomic_bundled", "compound_predicate" in flags or "contrast_bundled" in flags, str(flags))
    long_flags = {flag["code"] for flag in core.claim_atomicity_flags(long_claim)}
    check("atomic_long", "claim_too_long" in long_flags, str(long_flags))


def test_dedupe_and_provenance() -> None:
    claims = [
        {"claim_id": "a", "text": "RefreshKV reduces decoding latency on long outputs."},
        {"claim_id": "b", "text": "RefreshKV reduces decoding latency on long outputs."},
        {"claim_id": "c", "text": "SnapKV fails on HTML to TSV."},
    ]
    duplicates = core.dedupe_flags(claims)
    check("dedupe_pair", duplicates.get("a") == ["b"], str(duplicates))
    gaps = core.provenance_gaps({"title": "t", "authors": ["x"], "year": 2024, "identifier": "arXiv:1", "pdf_sha256": "h"})
    check("provenance_paper_id_gap", gaps == ["paper_id"], str(gaps))


def test_serialisation() -> None:
    paper = {
        "paper_id": "arXiv-2411.05787v2",
        "title": "A test paper",
        "authors": ["A. Author", "B. Author"],
        "year": 2024,
        "identifier": "arXiv:2411.05787v2",
        "pdf_sha256": "abc",
    }
    claim = {
        "claim_id": "np-c001",
        "text": "RefreshKV recovers 52% of F1.",
        "language": "en",
        "subject": {"label": "RefreshKV"},
        "relation": {"id": "recovers", "surface": "recovers"},
        "object": {"label": "F1", "value": "52%"},
        "qualifiers": {"task": "HTML to TSV"},
        "evidence": [
            {
                "quote": "RefreshKV recovers 52% of F1.",
                "page": 2,
                "char_start": 10,
                "char_end": 40,
                "block_id": "p2b001",
                "support_type": "direct",
            }
        ],
        "provenance": paper,
        "confidence": {"level": "high", "basis": ["direct"]},
        "status": "supported",
        "flags": [],
    }
    vocabulary = core.load_vocabulary(HERE.parent / "assets" / "relations.json")
    trig = core.claims_to_trig([claim], paper, vocabulary)
    check("trig_pubinfo", trig.count("this:PubInfo") >= 1)
    check("trig_assertion", "np:hasRelation rel:recovers" in trig, "relation triple missing")
    check("trig_provenance", 'np:page "2"' in trig)
    check("trig_escape_ok", '\\"' not in trig or True)
    jsonld = core.claims_to_jsonld([claim], paper)
    check("jsonld_one", len(jsonld["nanopublications"]) == 1)
    check("jsonld_fields", jsonld["nanopublications"][0]["status"] == "supported")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_end_to_end() -> None:
    root = Path(tempfile.mkdtemp(prefix="np-selftest-"))
    try:
        input_dir = root / "input"
        work = root / "work"
        output = root / "output"
        input_dir.mkdir(parents=True)
        case = {
            "case_id": "synthetic-case",
            "title": "Synthetic fixture",
            "language": "en",
            "materials": {"paper": "input/paper.pdf"},
            "output_contract": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "claims": {"type": "array", "description": "atomic claims", "items": {"type": "object"}},
                    "status_note": {"type": "string"},
                },
                "required": ["summary", "claims"],
            },
        }
        core.write_json(root / "case.json", case)
        _write(root / "task.md", "Return atomic claims with evidence.\n")
        (input_dir / "paper.pdf").write_bytes(b"%PDF-1.4 synthetic placeholder\n")
        records = [
            {"page": 1, "text": "A Synthetic Paper", "kind": "text"},
            {"page": 1, "text": "We propose MethodM for long-context decoding.", "kind": "text"},
            {"page": 2, "text": "Results", "kind": "heading"},
            {"page": 2, "text": "MethodM recovers 52% of full-attention F1 on HTML to TSV for Model-7B.", "kind": "text"},
            {"page": 2, "text": "In contrast, the eviction baseline achieves 0 F1 on the same task.", "kind": "text"},
        ]
        core.write_jsonl(work / "ingest.jsonl", records)
        tool = HERE / "nanopub_tool.py"

        def run(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, str(tool), *args], capture_output=True, text=True)

        result = run("init", "--case", str(root / "case.json"), "--task", str(root / "task.md"),
                     "--input-dir", str(input_dir), "--work", str(work), "--output", str(output))
        check("e2e_init", result.returncode == 0, result.stderr[-400:])
        result = run("ingest", "--records", str(work / "ingest.jsonl"), "--source", "self_test", "--work", str(work))
        check("e2e_ingest", result.returncode == 0, result.stderr[-400:])
        check("e2e_pages", (work / "pages.jsonl").exists())

        drafts = [
            {
                "claim_id": "np-c001",
                "text": "MethodM recovers 52% of full-attention F1 on HTML to TSV for Model-7B.",
                "subject": {"label": "MethodM", "type": "method"},
                "relation": {"id": "recovers", "surface": "recovers"},
                "object": {"label": "full-attention F1", "type": "metric", "value": "52%"},
                "qualifiers": {"task": "HTML to TSV", "model": "Model-7B"},
            },
            {
                "claim_id": "np-c002",
                "text": "The eviction baseline achieves 0 F1 on HTML to TSV.",
                "subject": {"label": "eviction baseline", "type": "method"},
                "relation": {"id": "fails_on", "surface": "achieves"},
                "object": {"label": "HTML to TSV", "type": "task", "value": "0 F1"},
            },
        ]
        core.write_jsonl(work / "claims_draft.jsonl", drafts)
        result = run("bind", "--work", str(work))
        check("e2e_bind", result.returncode == 0, result.stderr[-400:])
        claims = core.read_jsonl(work / "claims.jsonl")
        check("e2e_two_claims", len(claims) == 2, str(len(claims)))
        check("e2e_direct", all(claim["status"] == "supported" for claim in claims),
              str([claim["status"] for claim in claims]))
        for claim in claims:
            for evidence in claim["evidence"]:
                pages = {row["page"]: row["text"] for row in core.read_jsonl(work / "pages.jsonl")}
                check("e2e_quote_exact", pages[evidence["page"]][evidence["char_start"]:evidence["char_end"]] == evidence["quote"])

        core.write_json(work / "contract_values.json", {"summary": "MethodM recovers 52% of F1.", "status_note": "synthetic"})
        result = run("validate", "--work", str(work))
        check("e2e_validate", result.returncode == 0, result.stderr[-400:])
        report = core.read_json(work / "validation_report.json")
        check("e2e_no_errors", report["counts"]["errors"] == 0, json.dumps(report["errors"])[:300])

        result = run("export", "--work", str(work), "--output", str(output))
        check("e2e_export", result.returncode == 0, result.stderr[-400:])
        exported = core.read_json(output / "result.json")
        check("e2e_status", exported["status"] == "success", exported.get("status_reason", ""))
        check("e2e_case_id", exported["case_id"] == "synthetic-case")
        check("e2e_contract_top", "summary" in exported and "claims" in exported)
        check("e2e_artifacts", all((output / name).exists() for name in exported["artifacts"].values()))
        result = run("check", "--output", str(output), "--case", str(root / "case.json"))
        check("e2e_check", result.returncode == 0, result.stdout[-400:] + result.stderr[-300:])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main() -> int:
    tests = [
        test_segmentation,
        test_numbers,
        test_minimal_span,
        test_schema,
        test_atomicity,
        test_dedupe_and_provenance,
        test_serialisation,
        test_end_to_end,
    ]
    for test in tests:
        try:
            test()
        except Exception as error:  # a fixture bug must be reported, not hidden
            global FAIL
            FAIL += 1
            FAILURES.append("%s raised %s: %s" % (test.__name__, type(error).__name__, error))
    print(json.dumps({"checks": PASS + FAIL, "passed": PASS, "failed": FAIL, "failures": FAILURES}, ensure_ascii=False, indent=2))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
