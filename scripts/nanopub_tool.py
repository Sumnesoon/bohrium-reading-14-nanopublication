#!/usr/bin/env python3
"""nanopub_tool.py - build atomic, evidence-bound nanopublications from a paper.

Commands (run ``--help`` for the full surface):

  doctor      capabilities and dependency matrix
  init        read case.json + task.md, create an honest partial deliverable
  extract     PDF -> pages/blocks/sections with character anchors
  ingest      accept text records from a platform PDF/OCR tool instead
  candidates  deterministic candidate assertions with decomposition hints
  bind        bind each drafted assertion to its minimal sufficient evidence
  validate    contract + atomicity + evidence + provenance checks
  export      result.json, claims.jsonl, TriG/JSON-LD nanopublications, tables
  check       re-check a finished output directory
  compare     descriptive baseline-vs-skill comparison (not an official score)
  status      elapsed time and budget view
  record-change / review / request   audit trail helpers

The tool never writes paper content it did not extract.  Any file it cannot
produce honestly is left out and named in ``uncertainty`` instead.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import nanopub_core as core  # noqa: E402
import pdf_text  # noqa: E402

SKILL_NAME = "nanopublication-claims"
VERSION = core.VERSION


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #


def work_paths(work: Path) -> Dict[str, Path]:
    return {
        "work": work,
        "case": work / "case_context.json",
        "pages": work / "pages.jsonl",
        "blocks": work / "blocks.jsonl",
        "sections": work / "sections.json",
        "doc_meta": work / "doc_meta.json",
        "extract": work / "extract_report.json",
        "candidates": work / "candidates.jsonl",
        "draft": work / "claims_draft.jsonl",
        "claims": work / "claims.jsonl",
        "contract_values": work / "contract_values.json",
        "validation": work / "validation_report.json",
        "changes": work / "changes.jsonl",
        "requests": work / "requests.jsonl",
        "reviews": work / "reviews.jsonl",
        "run_state": work / "run_state.json",
        "uncertainty": work / "uncertainty.json",
    }


def load_case(work: Path) -> Dict[str, Any]:
    path = work_paths(work)["case"]
    if not path.exists():
        raise SystemExit("case_context.json missing: run `init` first")
    return core.read_json(path)


def load_doc_meta(work: Path) -> Dict[str, Any]:
    path = work_paths(work)["doc_meta"]
    if path.exists():
        return core.read_json(path)
    return {}


def change(work: Path, event: str, detail: str, files: Optional[Iterable[str]] = None) -> None:
    core.append_jsonl(
        work_paths(work)["changes"],
        {
            "at": core.now_iso(),
            "event": event,
            "detail": detail,
            "files": list(files or []),
            "tool_version": VERSION,
        },
    )


def load_state(work: Path) -> Dict[str, Any]:
    path = work_paths(work)["run_state"]
    if path.exists():
        return core.read_json(path)
    return {"started_at": core.now_iso(), "stages": {}}


def save_state(work: Path, state: Dict[str, Any]) -> None:
    core.write_json(work_paths(work)["run_state"], state)


def mark_stage(work: Path, stage: str, **fields: Any) -> None:
    state = load_state(work)
    state.setdefault("stages", {})[stage] = dict(fields, at=core.now_iso())
    save_state(work, state)


def player(name: str) -> str:
    return str(name)


# --------------------------------------------------------------------------- #
# doctor
# --------------------------------------------------------------------------- #

CHECKS = [
    ("python>=3.8", lambda: sys.version_info >= (3, 8), lambda: sys.version.split()[0]),
]


def capabilities() -> Dict[str, Any]:
    report: Dict[str, Any] = {"skill": SKILL_NAME, "version": VERSION, "python": sys.version.split()[0], "backends": {}}
    for module in ("pymupdf", "pypdf", "PyPDF2"):
        try:
            __import__(module)
            report["backends"][module] = "available"
        except Exception:
            report["backends"][module] = "missing"
    import shutil

    report["backends"]["pdftotext"] = "available" if shutil.which("pdftotext") else "missing"
    report["backends"]["builtin"] = "available"
    report["python_fallback_note"] = "builtin extractor handles FlateDecode and ToUnicode CMaps; no column reconstruction"
    return report


def cmd_doctor(args: argparse.Namespace) -> int:
    report = capabilities()
    if args.work:
        work = Path(args.work)
        work.mkdir(parents=True, exist_ok=True)
        core.write_json(work / "capabilities.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


# --------------------------------------------------------------------------- #
# init
# --------------------------------------------------------------------------- #


def discover_materials(case: Dict[str, Any], input_dir: Path) -> List[str]:
    found: List[str] = []
    materials = case.get("materials") or {}
    for value in materials.values():
        if isinstance(value, str) and value.lower().endswith(".pdf"):
            found.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                if isinstance(item, str) and item.lower().endswith(".pdf"):
                    found.append(item)
    for pattern in ("*.pdf", "**/*.pdf"):
        for path in input_dir.glob(pattern):
            found.append(str(path.relative_to(input_dir).as_posix()))
    seen: List[str] = []
    for item in found:
        if item not in seen:
            seen.append(item)
    return seen


def cmd_init(args: argparse.Namespace) -> int:
    work = Path(args.work)
    output = Path(args.output)
    input_dir = Path(args.input_dir)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)

    case = core.read_json(Path(args.case))
    task_text = ""
    if args.task and Path(args.task).exists():
        task_text = Path(args.task).read_text(encoding="utf-8", errors="replace")

    properties, required, contract = core.contract_fields(case)
    materials = discover_materials(case, input_dir)

    context = {
        "case_id": case.get("case_id") or case.get("id") or Path(args.case).stem,
        "title": case.get("title") or "",
        "language": case.get("language") or "en",
        "materials": case.get("materials") or {},
        "material_files": materials,
        "input_dir": str(input_dir),
        "case_path": str(Path(args.case)),
        "case_sha256": core.sha256_file(Path(args.case)),
        "task_path": str(Path(args.task)) if args.task else "",
        "task_sha256": core.sha256_file(Path(args.task)) if args.task and Path(args.task).exists() else "",
        "task_excerpt": re.sub(r"\s+", " ", task_text)[:2000],
        "output_contract": contract,
        "contract_properties": properties,
        "contract_required": required,
        "initialized_at": core.now_iso(),
    }
    core.write_json(work_paths(work)["case"], context)
    core.write_json(work_paths(work)["uncertainty"], {"items": [], "updated_at": core.now_iso()})
    save_state(work, {"started_at": core.now_iso(), "stages": {"init": {"at": core.now_iso(), "materials": materials}}})

    skeleton = {
        "case_id": context["case_id"],
        "status": "partial",
        "run_status": "partial",
        "status_reason": "initialized only: text extraction, assertion binding and export have not run yet",
        "skill": {"name": SKILL_NAME, "version": VERSION},
        "input": {"case_id": context["case_id"], "case_sha256": context["case_sha256"], "materials": materials},
        "claims": [],
        "evidence": [],
        "sources": [{"kind": "case", "path": str(Path(args.case)), "sha256": context["case_sha256"]}],
        "uncertainty": {"items": ["pipeline not run yet"], "contract_fields_missing": required},
        "artifacts": {"partial_skeleton": True},
        "generated_at": core.now_iso(),
    }
    core.write_json(output / "result.json", skeleton)
    change(work, "init", "case and contract read; honest partial result written", [str(output / "result.json")])
    print(json.dumps({"case_id": context["case_id"], "required_fields": required, "materials": materials}, ensure_ascii=False, indent=2))
    return 0


# --------------------------------------------------------------------------- #
# extract / ingest
# --------------------------------------------------------------------------- #


def resolve_pdf(case_ctx: Dict[str, Any], explicit: Optional[str], input_dir: Path) -> Path:
    if explicit:
        candidate = Path(explicit)
        if candidate.exists():
            return candidate
        alt = input_dir / explicit
        if alt.exists():
            return alt
        raise SystemExit("PDF not found: %s" % explicit)
    for item in case_ctx.get("material_files") or []:
        candidate = input_dir / item
        if candidate.exists():
            return candidate
    raise SystemExit("no PDF found; pass --pdf or check --input-dir")


def cmd_extract(args: argparse.Namespace) -> int:
    work = Path(args.work)
    context = load_case(work)
    input_dir = Path(context.get("input_dir") or ".")
    pdf = resolve_pdf(context, args.pdf, input_dir)

    document = None
    if args.parser_jsonl:
        records = Path(args.parser_jsonl)
        document = pdf_text.ingest_records(records, pdf, work)
        document["meta"]["source"] = "host_parser:%s" % records.name
    if document is None:
        document = pdf_text.extract_pdf(pdf, args.backend)
    pdf_text.save_document(document, work, pdf)
    mark_stage(work, "extract", backend=document["meta"].get("backend"), pages=document["meta"]["pages"], chars=document["meta"]["chars"])
    change(
        work,
        "extract",
        "text extracted with backend %s: %d pages, %d blocks"
        % (document["meta"].get("backend"), document["meta"]["pages"], document["meta"]["blocks"]),
        ["work/pages.jsonl", "work/blocks.jsonl"],
    )
    print(json.dumps(document["meta"], ensure_ascii=False, indent=2))
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    work = Path(args.work)
    context = load_case(work)
    input_dir = Path(context.get("input_dir") or ".")
    pdf = resolve_pdf(context, args.pdf, input_dir)
    document = pdf_text.ingest_records(Path(args.records), pdf, work)
    document["meta"]["source"] = "ingest:%s" % args.source
    pdf_text.save_document(document, work, pdf)
    mark_stage(work, "extract", backend="ingest", pages=document["meta"]["pages"], chars=document["meta"]["chars"])
    change(work, "ingest", "text ingested from %s (%s)" % (args.records, args.source), ["work/pages.jsonl"])
    print(json.dumps(document["meta"], ensure_ascii=False, indent=2))
    return 0


# --------------------------------------------------------------------------- #
# candidates
# --------------------------------------------------------------------------- #

INTEREST_PATTERNS = [
    (r"\b(improve|improves|improved|reduce|reduces|reduced|increase|increases|increased|decrease|decreases|outperform|outperforms|exceed|exceeds|achieve|achieves|reach|reaches|remain|remains|require|requires|yield|yields)\b", 2.0),
    (r"\b\d+(?:\.\d+)?\s*(?:%|x|\u00d7)|\b\d+(?:\.\d+)?\b", 1.5),
    (r"\b(we|our)\b", 0.5),
    (r"\b(because|due to|as a result|therefore|thus|which implies)\b", 1.0),
]


def sentence_interest(text: str) -> float:
    score = 0.0
    for pattern, weight in INTEREST_PATTERNS:
        score += weight * len(re.findall(pattern, text, re.IGNORECASE))
    words = len(text.split())
    if 8 <= words <= 45:
        score += 1.0
    elif words > 60:
        score -= 1.5
    return round(score, 3)


def cmd_candidates(args: argparse.Namespace) -> int:
    work = Path(args.work)
    units = pdf_text.candidate_units(work)
    if not units:
        raise SystemExit("no text units: run `extract` first")

    section_filter = [item.strip().lower() for item in (args.sections or "").split(",") if item.strip()]
    rows: List[Dict[str, Any]] = []
    for unit in units:
        text = unit["text"]
        score = sentence_interest(text)
        if unit["kind"] == "caption":
            score += 1.0
        if score <= 0.5 and not args.include_all:
            continue
        if section_filter and not any(token in (unit["section"] or "").lower() for token in section_filter):
            continue
        clauses = [core.trim_span(text, start, end)[2] for start, end in core.clause_spans(text)]
        candidates = {
            "candidate_id": "cand-%04d" % (len(rows) + 1),
            "unit_id": unit["unit_id"],
            "block_id": unit["block_id"],
            "page": unit["page"],
            "char_start": unit["start"],
            "char_end": unit["end"],
            "section": unit["section"],
            "block_kind": unit["kind"],
            "caption": unit.get("caption"),
            "sentence": text,
            "interest_score": score,
            "numbers": core.number_tokens(text),
            "result_verbs": core.count_result_verbs(text),
            "clause_count": len(clauses),
            "clauses": clauses,
            "decomposition_hint": "split into one assertion per clause" if len(clauses) > 1 else "single proposition",
            "atomicity_flags": core.claim_atomicity_flags(text),
        }
        rows.append(candidates)

    rows.sort(key=lambda row: (-row["interest_score"], row["page"], row["char_start"]))
    if args.max and args.max > 0:
        rows = rows[: args.max]
    core.write_jsonl(work_paths(work)["candidates"], rows)
    mark_stage(work, "candidates", count=len(rows))
    change(work, "candidates", "mined %d candidate spans with decomposition hints" % len(rows), ["work/candidates.jsonl"])
    summary = {
        "candidates": len(rows),
        "pages_covered": len({row["page"] for row in rows}),
        "multi_clause": sum(1 for row in rows if row["clause_count"] > 1),
        "with_numbers": sum(1 for row in rows if row["numbers"]),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


# --------------------------------------------------------------------------- #
# bind
# --------------------------------------------------------------------------- #


def claim_required_terms(claim: Dict[str, Any]) -> List[str]:
    terms: List[str] = []
    terms.extend(core.number_tokens(claim.get("text", "")))
    subject = (claim.get("subject") or {}).get("label") or ""
    obj = claim.get("object") or {}
    obj_label = obj.get("label") if isinstance(obj, dict) else str(obj)
    if obj_label:
        terms.extend([token for token in core.tokens(obj_label) if token.lower() not in core.STOPWORDS][:3])
    if subject:
        terms.extend([token for token in core.tokens(subject) if token.lower() not in core.STOPWORDS][:3])
    seen: List[str] = []
    for term in terms:
        if term and term not in seen:
            seen.append(term)
    return seen


def claim_weights(claim: Dict[str, Any]) -> Dict[str, float]:
    weights: Dict[str, float] = {}
    for token in core.content_tokens(claim.get("text", "")):
        weights[token] = 1.0
    subject = (claim.get("subject") or {}).get("label") or ""
    obj = (claim.get("object") or {}).get("label") or ""
    for label in (subject, obj):
        for token in core.content_tokens(label):
            weights[token] = weights.get(token, 1.0) + 1.2
    surface = ((claim.get("relation") or {}).get("surface") or "")
    for token in core.content_tokens(surface):
        weights[token] = weights.get(token, 1.0) + 0.6
    return weights


def support_assessment(claim: Dict[str, Any], unit: Dict[str, Any], coverage: Dict[str, Any]) -> Tuple[str, str, List[str]]:
    flags: List[str] = []
    relation_words = set(core.content_tokens(((claim.get("relation") or {}).get("surface") or "")))
    quote_tokens = {core.stem(token) for token in core.tokens(unit["text"])}
    relation_present = bool(relation_words & quote_tokens)
    numbers_ok = not coverage["numbers_missing"]
    score = coverage["score"]

    if score >= 0.7 and numbers_ok and relation_present:
        support = "direct"
    elif score >= 0.55:
        support = "indirect"
        if not relation_present:
            flags.append("relation_not_verbatim")
        if not numbers_ok:
            flags.append("number_not_verbatim")
    else:
        support = "insufficient"
        flags.append("evidence_below_threshold")
    return support, ("verified" if support != "insufficient" else "unverified"), flags


def claim_status_from(support: str, coverage: Dict[str, Any], stale: bool) -> str:
    if stale:
        return "unverifiable"
    if support == "direct":
        return "supported"
    if support == "indirect":
        return "partially_supported"
    return "unsupported"


def confidence_block(claim: Dict[str, Any], evidence: List[Dict[str, Any]], flags: List[str]) -> Dict[str, Any]:
    basis: List[str] = []
    level = "low"
    if evidence:
        best = evidence[0]
        if best.get("support_type") == "direct":
            level = "high"
            basis.append("direct evidence span with all claim numbers verbatim in the quote")
        else:
            level = "medium"
            basis.append("evidence span found but %s" % ", ".join(best.get("support_check", {}).get("numbers_missing", []) or ["relation not verbatim"]))
        basis.append("quote is page %s [%s,%s) of the extracted text" % (best.get("page"), best.get("char_start"), best.get("char_end")))
    else:
        basis.append("no evidence span met the binding threshold")
    if flags:
        level = "low" if level == "high" and len(flags) > 1 else level
        basis.append("flags: %s" % ", ".join(sorted(set(flags))))
    return {"level": level, "basis": basis}


def cmd_bind(args: argparse.Namespace) -> int:
    work = Path(args.work)
    context = load_case(work)
    paths = work_paths(work)
    draft_path = Path(args.claims) if args.claims else paths["draft"]
    if not draft_path.exists():
        raise SystemExit("draft claims not found: %s (author claims_draft.jsonl first)" % draft_path)
    draft = core.read_jsonl(draft_path)
    if not draft:
        raise SystemExit("draft claims file is empty")

    pages = pdf_text.page_index(work)
    units = pdf_text.candidate_units(work)
    if not units:
        raise SystemExit("no text units: run `extract` first")
    meta = load_doc_meta(work)
    vocabulary = core.load_vocabulary(HERE.parent / "assets" / "relations.json")

    claims: List[Dict[str, Any]] = []
    for index, raw in enumerate(draft, start=1):
        text = (raw.get("text") or "").strip()
        if not text:
            continue
        claim_id = raw.get("claim_id") or "np-c%03d" % index
        hint_block = raw.get("evidence_hint_block") or ""
        hint_page = raw.get("evidence_hint_page")
        weights = claim_weights(raw)
        scored: List[Tuple[float, Dict[str, Any], Dict[str, Any]]] = []
        for unit in units:
            coverage = core.coverage_weighted(text, unit["text"], weights)
            score = coverage["score"]
            if hint_block and unit["block_id"] == hint_block:
                score += 0.08
            if hint_page and unit["page"] == hint_page:
                score += 0.03
            if coverage["numbers_missing"] and coverage["numbers_matched"]:
                score -= 0.05
            if core.table_like(unit["text"]):
                score -= 0.12
            scored.append((score, unit, coverage))
        scored.sort(key=lambda item: (-item[0], item[1]["page"], item[1]["start"]))
        top = scored[: max(1, args.topk)]

        evidence: List[Dict[str, Any]] = []
        ranked: List[Tuple[Tuple[int, float, int], Dict[str, Any]]] = []
        for score, unit, coverage in top[: max(1, args.topk)]:
            if score < args.min_score:
                continue
            page_text = pages.get(unit["page"], "")
            required = claim_required_terms(raw)
            start, end = core.minimal_span(page_text, unit["start"], unit["end"], required)
            start, end, quote = core.trim_span(page_text, start, end)
            if not quote:
                continue
            quote_coverage = core.coverage_weighted(text, quote, weights)
            judged_unit = dict(unit, text=quote)
            support, verification, flags = support_assessment(raw, judged_unit, quote_coverage)
            rank = ({"direct": 2, "indirect": 1, "insufficient": 0}[support], quote_coverage["score"], -(end - start))
            ranked.append(
                (
                    rank,
                    {
                    "evidence_id": core.stable_id("ev-", claim_id, unit["unit_id"], str(start)),
                    "quote": quote,
                    "page": unit["page"],
                    "char_start": start,
                    "char_end": end,
                    "block_id": unit["block_id"],
                    "unit_id": unit["unit_id"],
                    "section": unit["section"],
                    "location": "%s p.%d [%d,%d)" % (unit["section"] or "unspecified", unit["page"], start, end),
                    "evidence_kind": "table_region" if core.table_like(quote) else ("caption" if unit["kind"] == "caption" else "sentence"),
                    "support_type": support,
                    "verification": verification,
                    "support_check": {
                        "coverage": quote_coverage["score"],
                        "sentence_coverage": coverage["score"],
                        "matched_tokens": len(quote_coverage["matched"]),
                        "missing_tokens": quote_coverage["missing"][:12],
                        "numbers_matched": quote_coverage["numbers_matched"],
                        "numbers_missing": quote_coverage["numbers_missing"],
                    },
                    "quote_matches_page_text": page_text[start:end] == quote,
                    "atomicity_flags": core.claim_atomicity_flags(quote),
                    },
                )
            )
        ranked.sort(key=lambda item: item[0], reverse=True)
        prose = [item for item in ranked if item[1].get("evidence_kind") != "table_region"]
        table_only = [item for item in ranked if item[1].get("evidence_kind") == "table_region"]
        selected = (prose if prose else table_only)[: max(1, args.topk)]
        selected.sort(key=lambda item: item[0], reverse=True)
        evidence = [item[1] for item in selected]
        primary = evidence[0] if evidence else None
        flags: List[str] = []
        flags.extend(flag["code"] for flag in core.claim_atomicity_flags(text))
        if primary is None:
            flags.append("no_evidence")
        elif primary["support_type"] != "direct":
            flags.extend(primary.get("flags", []) if isinstance(primary.get("flags"), list) else [])
            flags.append("indirect_evidence")
        if not core.relation_known(vocabulary, (raw.get("relation") or {}).get("id", "")):
            flags.append("relation_outside_vocabulary")

        paper_id = meta.get("paper_id") or context["case_id"]
        if paper_id in ("paper", "input", "") and meta.get("identifier"):
            paper_id = meta["identifier"].replace(":", "-").replace("/", "-")
        provenance = {
            "paper_id": paper_id,
            "title": meta.get("title") or context.get("title") or "",
            "authors": meta.get("authors") or [],
            "year": meta.get("year"),
            "identifier": meta.get("identifier") or "",
            "version": meta.get("version") or "",
            "pdf_sha256": meta.get("pdf_sha256") or "",
            "page": primary["page"] if primary else None,
            "source": "pdf text layer" if meta.get("backend") in ("pypdf", "pymupdf", "pypdf2", "pdftotext", "builtin") else "external text tool",
        }
        missing = core.provenance_gaps(provenance)
        if missing:
            flags.append("provenance_incomplete:" + ",".join(missing))

        claim = {
            "claim_id": claim_id,
            "text": text,
            "language": raw.get("language") or ("zh" if re.search(r"[\u4e00-\u9fff]", text) else "en"),
            "claim_type": raw.get("claim_type") or "empirical_result",
            "assertion_strength": raw.get("assertion_strength") or "reported",
            "polarity": raw.get("polarity") or "positive",
            "subject": raw.get("subject") or {"label": "", "type": "unspecified"},
            "relation": raw.get("relation") or {"id": "related_to", "surface": ""},
            "object": raw.get("object") or {"label": "", "type": "unspecified"},
            "qualifiers": raw.get("qualifiers") or {},
            "evidence": evidence,
            "provenance": provenance,
            "identifiers": {
                "nanopub_id": "https://w3id.org/nanopub-claims/"
                + core.stable_id("", context["case_id"], claim_id, text)[:16],
                "assertion_id": "urn:claim:" + core.stable_id("", claim_id, text)[:12],
            },
            "confidence": confidence_block(raw, evidence, flags),
            "flags": sorted(set(flags)),
            "status": claim_status_from(primary["support_type"] if primary else "insufficient", primary["support_check"] if primary else {}, not pages),
            "generated_at": core.now_iso(),
        }
        claims.append(claim)

    core.write_jsonl(paths["claims"], claims)
    mark_stage(work, "bind", claims=len(claims), supported=sum(1 for claim in claims if claim["status"] == "supported"))
    change(work, "bind", "bound %d assertions to evidence spans" % len(claims), ["work/claims.jsonl"])
    summary = {
        "claims": len(claims),
        "supported": sum(1 for claim in claims if claim["status"] == "supported"),
        "partially_supported": sum(1 for claim in claims if claim["status"] == "partially_supported"),
        "unsupported": sum(1 for claim in claims if claim["status"] == "unsupported"),
        "flagged": sum(1 for claim in claims if claim["flags"]),
        "pages_with_evidence": len({claim["provenance"].get("page") for claim in claims if claim["provenance"].get("page")}),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


# --------------------------------------------------------------------------- #
# validate
# --------------------------------------------------------------------------- #


def contract_reference_errors(value: Any, claim_ids: set, path: str = "$") -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("claim_ids", "note_ids", "claim_id", "evidence_ids", "evidence_id"):
                references = item if isinstance(item, list) else [item]
                for reference in references:
                    if isinstance(reference, str) and reference and reference not in claim_ids and not reference.startswith("ev-"):
                        errors.append({"path": "%s.%s" % (path, key), "code": "dangling_reference", "detail": "unknown id %r" % reference})
            else:
                errors.extend(contract_reference_errors(item, claim_ids, "%s.%s" % (path, key)))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            errors.extend(contract_reference_errors(item, claim_ids, "%s[%d]" % (path, index)))
    return errors


def build_validation(work: Path) -> Dict[str, Any]:
    context = load_case(work)
    paths = work_paths(work)
    claims = core.read_jsonl(paths["claims"])
    pages = pdf_text.page_index(work)
    meta = load_doc_meta(work)
    vocabulary = core.load_vocabulary(HERE.parent / "assets" / "relations.json")
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    checks: List[Dict[str, Any]] = []

    # 1. Contract presence and schema conformance of provided values.
    properties, required, contract = core.contract_fields(context)
    values_path = paths["contract_values"]
    values = core.read_json(values_path) if values_path.exists() else {}
    if required and not values:
        warnings.append({"code": "contract_values_missing", "detail": "work/contract_values.json absent; export will auto-fill only mechanical fields"})

    missing_fields = [name for name in required if name not in values or values[name] in (None, "", [], {})]
    auto_derivable: List[str] = []
    for name in list(missing_fields):
        schema = (properties or {}).get(name) or {}
        if derive_contract_value(name, schema, context, claims, meta, []) is not None:
            auto_derivable.append(name)
            missing_fields.remove(name)
            warnings.append(
                {
                    "code": "contract_field_auto_derivable",
                    "path": "$." + name,
                    "detail": "not supplied in contract_values.json; export derives it from the claim set",
                }
            )
    for name in missing_fields:
        errors.append({"code": "contract_required", "path": "$." + name, "detail": "required contract field not filled"})
    checks.append({"check": "contract_fields_present", "missing": missing_fields, "required": required, "auto_derivable": auto_derivable})

    probe = dict(values)
    placeholder = {"string": "derived", "array": [], "object": {}, "integer": 0, "number": 0.0, "boolean": False}
    for name in auto_derivable:
        expected = ((properties or {}).get(name) or {}).get("type")
        probe[name] = placeholder.get(expected, "derived") if isinstance(expected, str) else []
    if probe:
        for error in core.validate_schema(probe, contract, "$"):
            if any(error["path"] == "$." + name or error["path"].startswith("$." + name + ".") for name in auto_derivable):
                continue
            target = errors if error["code"] in ("type", "required") else warnings
            target.append(dict(error, code="contract_" + error["code"]))

    claim_ids = {claim["claim_id"] for claim in claims}
    if claims:
        checks.append({"check": "claims_present", "count": len(claims)})
    else:
        errors.append({"code": "no_claims", "detail": "claims.jsonl is empty; nothing to review"})

    # 2. Per-claim structural, evidence and provenance checks.
    duplicates = core.dedupe_flags(claims)
    for claim in claims:
        claim_id = claim.get("claim_id", "?")
        if not claim.get("text"):
            errors.append({"code": "empty_claim_text", "claim_id": claim_id})
        if not (claim.get("subject") or {}).get("label"):
            warnings.append({"code": "subject_missing", "claim_id": claim_id})
        if not (claim.get("object") or {}).get("label"):
            warnings.append({"code": "object_missing", "claim_id": claim_id})
        relation_id = (claim.get("relation") or {}).get("id", "")
        if not core.relation_known(vocabulary, relation_id):
            warnings.append({"code": "relation_outside_vocabulary", "claim_id": claim_id, "detail": relation_id})
        if claim_id in duplicates:
            warnings.append({"code": "duplicate_claim", "claim_id": claim_id, "detail": "near-duplicate of %s" % ", ".join(duplicates[claim_id])})

        evidence_list = claim.get("evidence") or []
        if not evidence_list:
            warnings.append({"code": "no_evidence", "claim_id": claim_id})
            continue
        for evidence in evidence_list:
            page_number = evidence.get("page")
            quote = evidence.get("quote", "")
            if page_number not in pages:
                errors.append({"code": "evidence_page_missing", "claim_id": claim_id, "detail": str(page_number)})
                continue
            page_text = pages[page_number]
            start = evidence.get("char_start")
            end = evidence.get("char_end")
            if not isinstance(start, int) or not isinstance(end, int) or end <= start or end > len(page_text):
                errors.append({"code": "evidence_offsets_invalid", "claim_id": claim_id, "detail": "%s-%s" % (start, end)})
                continue
            if page_text[start:end] != quote:
                errors.append(
                    {
                        "code": "evidence_quote_mismatch",
                        "claim_id": claim_id,
                        "detail": "page text slice differs from quote at p%s[%d,%d)" % (page_number, start, end),
                    }
                )
            if len(quote.split()) < 4:
                warnings.append({"code": "evidence_too_short", "claim_id": claim_id})
            if len(quote.split()) > 90:
                warnings.append({"code": "evidence_not_minimal", "claim_id": claim_id, "detail": "%d words" % len(quote.split())})

        gaps = core.provenance_gaps(claim.get("provenance") or {})
        if gaps:
            warnings.append({"code": "provenance_incomplete", "claim_id": claim_id, "detail": ", ".join(gaps)})
        for flag in core.claim_atomicity_flags(claim.get("text", "")):
            warnings.append({"code": "atomicity_" + flag["code"], "claim_id": claim_id, "detail": flag["detail"]})

    # 2b. Every result number of an assertion must appear in at least one of
    # its evidence spans (the union is what the reviewer can check).
    for claim in claims:
        claim_id = claim.get("claim_id", "?")
        quotes = [evidence.get("quote", "") for evidence in claim.get("evidence") or []]
        if not quotes:
            continue
        quote_numbers = [value for quote in quotes for value in core.number_tokens(quote)]
        unmatched = [
            value
            for value in core.number_tokens(claim.get("text", ""))
            if not any(core.numbers_equivalent(value, other) for other in quote_numbers)
        ]
        if unmatched:
            warnings.append({"code": "number_not_in_any_quote", "claim_id": claim_id, "detail": ", ".join(unmatched)})

    # 3. Contract references must resolve to real claims.
    for error in contract_reference_errors(values, claim_ids):
        warnings.append(dict(error, code="contract_" + error["code"]))

    # 4. Coverage: does the contract's evidence-like content represent the claims?
    covered_pages = {claim["provenance"].get("page") for claim in claims if claim.get("evidence")}
    checks.append({"check": "evidence_pages", "count": len([page for page in covered_pages if page])})
    checks.append(
        {
            "check": "support_mix",
            "direct": sum(1 for claim in claims if claim.get("status") == "supported"),
            "partial": sum(1 for claim in claims if claim.get("status") == "partially_supported"),
            "unsupported": sum(1 for claim in claims if claim.get("status") == "unsupported"),
        }
    )
    if meta.get("backend") in (None, "", "none"):
        warnings.append({"code": "extraction_unavailable", "detail": "no text backend produced content"})

    report = {
        "case_id": context.get("case_id"),
        "generated_at": core.now_iso(),
        "skill": {"name": SKILL_NAME, "version": VERSION},
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "counts": {"errors": len(errors), "warnings": len(warnings), "claims": len(claims)},
    }
    core.write_json(paths["validation"], report)
    return report


def args_skip_contract() -> bool:
    return False


def cmd_validate(args: argparse.Namespace) -> int:
    work = Path(args.work)
    report = build_validation(work)
    mark_stage(work, "validate", errors=report["counts"]["errors"], warnings=report["counts"]["warnings"])
    change(work, "validate", "validation finished with %d errors / %d warnings" % (report["counts"]["errors"], report["counts"]["warnings"]))
    print(json.dumps(report["counts"], ensure_ascii=False, indent=2))
    if args.strict and report["errors"]:
        return 1
    return 0


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #


def derive_contract_value(name: str, schema: Dict[str, Any], context: Dict[str, Any], claims: List[Dict[str, Any]], meta: Dict[str, Any], evidence_index: List[Dict[str, Any]]) -> Any:
    lowered = (name or "").lower()
    description = str((schema or {}).get("description") or "").lower()
    expected = (schema or {}).get("type")

    if lowered in ("case_id", "id"):
        return context.get("case_id")
    if lowered == "status" or lowered == "run_status":
        return "success" if claims else "partial"
    if re.search(r"(count|number|num)_?(of_)?claims?$|^n_claims$", lowered):
        return len(claims)
    if expected == "array":
        if re.search(r"claim|assert|断言|nanopub", description) or lowered in ("claims", "assertions", "key_results", "key_claims"):
            return claims
        if re.search(r"evidence|证据|source|来源", description) or lowered in ("evidence", "sources", "evidence_index"):
            return evidence_index
    if expected == "object" and re.search(r"provenance|metadata|source|paper|来源", lowered + description):
        return meta
    if expected == "string" and re.search(r"paper_id|identifier", lowered):
        return meta.get("identifier") or context.get("case_id")
    return None


def merge_contract(values: Dict[str, Any], context: Dict[str, Any], claims: List[Dict[str, Any]], meta: Dict[str, Any], evidence_index: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[str]]:
    properties, required, _contract = core.contract_fields(context)
    merged: Dict[str, Any] = {}
    derived: List[str] = []
    for name, schema in properties.items():
        if name in values and values[name] not in (None, "", [], {}):
            merged[name] = values[name]
            continue
        candidate = derive_contract_value(name, schema, context, claims, meta, evidence_index)
        if candidate is not None:
            merged[name] = candidate
            derived.append(name)
    for name in values:
        if name not in merged and name not in properties:
            merged[name] = values[name]
    return merged, derived


def output_status(claims: List[Dict[str, Any]], validation: Dict[str, Any], override: str, reason: str) -> Tuple[str, str]:
    if override in ("success", "partial", "unable", "refused"):
        return override, reason or "status supplied by the operator"
    if not claims:
        return "unable", "no assertions could be bound to evidence"
    if validation.get("errors"):
        return "partial", "%d validation errors; see validation_report.json" % len(validation["errors"])
    unsupported = [claim for claim in claims if claim.get("status") == "unsupported"]
    if len(unsupported) == len(claims):
        return "partial", "all assertions lack sufficient evidence"
    if unsupported:
        return "partial", "%d of %d assertions lack sufficient evidence" % (len(unsupported), len(claims))
    return "success", "all assertions bound to page-level evidence"


def cmd_export(args: argparse.Namespace) -> int:
    work = Path(args.work)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    paths = work_paths(work)
    context = load_case(work)
    claims = core.read_jsonl(paths["claims"])
    meta = load_doc_meta(work)
    vocabulary = core.load_vocabulary(HERE.parent / "assets" / "relations.json")
    validation = build_validation(work)

    evidence_index: List[Dict[str, Any]] = []
    for claim in claims:
        for evidence in claim.get("evidence") or []:
            evidence_index.append(dict(evidence, claim_id=claim["claim_id"]))
    evidence_index.sort(key=lambda item: (item.get("page") or 0, item.get("char_start") or 0))

    values = core.read_json(paths["contract_values"]) if paths["contract_values"].exists() else {}
    merged, derived = merge_contract(values, context, claims, meta, evidence_index)
    properties, required, _contract = core.contract_fields(context)
    still_missing = [name for name in required if name not in merged or merged[name] in (None, "", [], {})]

    run_status, status_reason = output_status(claims, validation, args.run_status, args.status_reason)
    if still_missing and run_status == "success":
        run_status, status_reason = "partial", "contract fields not fully filled: %s" % ", ".join(still_missing)

    uncertainty_path = paths["uncertainty"]
    uncertainty = core.read_json(uncertainty_path) if uncertainty_path.exists() else {"items": []}
    uncertainty.setdefault("items", [])
    if args.add_uncertainty:
        uncertainty["items"].extend(args.add_uncertainty)
    if still_missing:
        uncertainty["items"].append("output_contract fields not provided by the operator: %s" % ", ".join(still_missing))
    if derived:
        uncertainty["items"].append("contract fields filled mechanically (claims/metadata passthrough): %s" % ", ".join(derived))
    if any(claim.get("status") == "unsupported" for claim in claims):
        uncertainty["items"].append("some assertions are flagged unsupported; see validation_report.json")
    if validation.get("warnings"):
        uncertainty["items"].append("%d validation warnings remain (see validation_report.json)" % len(validation["warnings"]))
    uncertainty["updated_at"] = core.now_iso()
    uncertainty["items"] = list(dict.fromkeys(uncertainty["items"]))

    result: Dict[str, Any] = {}
    result.update(merged)
    result.update(
        {
            "case_id": context.get("case_id"),
            "status": run_status,
            "run_status": run_status,
            "status_reason": status_reason,
            "skill": {"name": SKILL_NAME, "version": VERSION},
            "generated_at": core.now_iso(),
            "input": {
                "case_id": context.get("case_id"),
                "case_sha256": context.get("case_sha256"),
                "task_sha256": context.get("task_sha256"),
                "materials": context.get("material_files"),
                "paper": {
                    "title": meta.get("title"),
                    "authors": meta.get("authors"),
                    "year": meta.get("year"),
                    "identifier": meta.get("identifier"),
                    "pdf_sha256": meta.get("pdf_sha256"),
                    "pages": meta.get("pages"),
                    "text_backend": meta.get("backend"),
                },
            },
            "claims": claims,
            "evidence": evidence_index,
            "sources": [
                {"kind": "case", "path": str(Path(context.get("case_path", ""))), "sha256": context.get("case_sha256")},
                {"kind": "paper", "identifier": meta.get("identifier"), "pdf_sha256": meta.get("pdf_sha256"), "path": meta.get("pdf_path")},
            ],
            "uncertainty": uncertainty,
            "quality_report": {
                "atomicity": {
                    "claims": len(claims),
                    "flagged": sum(1 for claim in claims if claim.get("flags")),
                    "flags": sorted({flag.split(":")[0] for claim in claims for flag in claim.get("flags") or []}),
                },
                "evidence": {
                    "claims_with_evidence": sum(1 for claim in claims if claim.get("evidence")),
                    "direct": sum(1 for claim in claims if claim.get("status") == "supported"),
                    "partial": sum(1 for claim in claims if claim.get("status") == "partially_supported"),
                    "unsupported": sum(1 for claim in claims if claim.get("status") == "unsupported"),
                    "pages": sorted({claim["provenance"].get("page") for claim in claims if claim["provenance"].get("page")}),
                },
                "provenance": {
                    "paper_id": meta.get("paper_id"),
                    "identifier": meta.get("identifier"),
                    "authors": meta.get("authors"),
                    "year": meta.get("year"),
                    "pdf_sha256": meta.get("pdf_sha256"),
                    "chain": "assertion -> evidence char offsets -> page -> pdf sha256 -> paper identifier",
                },
                "contract": {"required": required, "missing": still_missing, "derived": derived},
                "validation": validation.get("counts"),
            },
            "artifacts": {
                "claims": "claims.jsonl",
                "nanopublications_trig": "nanopublications.trig",
                "nanopublications_jsonld": "nanopublications.jsonld",
                "evidence_table": "evidence_table.md",
                "validation_report": "validation_report.json",
                "run_report": "README.md",
            },
        }
    )

    if not meta.get("paper_id") or meta.get("paper_id") in ("paper", "input"):
        meta = dict(meta)
        meta["paper_id"] = (meta.get("identifier") or context.get("case_id") or "paper").replace(":", "-").replace("/", "-")
    core.write_json(output / "result.json", result)
    core.write_jsonl(output / "claims.jsonl", claims)
    (output / "nanopublications.trig").write_text(core.claims_to_trig(claims, meta, vocabulary), encoding="utf-8")
    core.write_json(output / "nanopublications.jsonld", core.claims_to_jsonld(claims, meta))
    (output / "evidence_table.md").write_text(core.markdown_evidence_table(claims, context.get("language") or "zh"), encoding="utf-8")
    core.write_json(output / "validation_report.json", validation)
    core.write_json(output / "uncertainty.json", uncertainty)
    run_report = render_run_report(context, meta, claims, result, validation)
    (output / "README.md").write_text(run_report, encoding="utf-8")

    mark_stage(work, "export", status=run_status, claims=len(claims), missing=still_missing)
    change(work, "export", "exported result.json (%s), %d claims" % (run_status, len(claims)), sorted(result["artifacts"].values()))
    print(
        json.dumps(
            {
                "status": run_status,
                "claims": len(claims),
                "contract_missing": still_missing,
                "derived": derived,
                "outputs": sorted(result["artifacts"].values()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def render_run_report(context: Dict[str, Any], meta: Dict[str, Any], claims: List[Dict[str, Any]], result: Dict[str, Any], validation: Dict[str, Any]) -> str:
    lines = [
        "# Run report: %s" % (context.get("title") or context.get("case_id")),
        "",
        "- Skill: %s %s" % (SKILL_NAME, VERSION),
        "- Status: **%s** - %s" % (result.get("status"), result.get("status_reason")),
        "- Paper: %s" % (meta.get("identifier") or "(identifier not detected)"),
        "- Authors: %s" % (", ".join(meta.get("authors") or []) or "(not detected)"),
        "- Pages: %s; text backend: %s" % (meta.get("pages"), meta.get("backend")),
        "- Assertions: %d (supported %d, partial %d, unsupported %d)"
        % (
            len(claims),
            sum(1 for claim in claims if claim["status"] == "supported"),
            sum(1 for claim in claims if claim["status"] == "partially_supported"),
            sum(1 for claim in claims if claim["status"] == "unsupported"),
        ),
        "- Validation: %d errors / %d warnings" % (validation["counts"]["errors"], validation["counts"]["warnings"]),
        "",
        "## Files",
        "",
        "| file | content |",
        "|---|---|",
        "| result.json | contract fields plus claims, evidence index, sources, uncertainty |",
        "| claims.jsonl | one assertion per line, with evidence offsets and provenance |",
        "| nanopublications.trig | TriG nanopublications (assertion / provenance / pubinfo graphs) |",
        "| nanopublications.jsonld | same content as JSON-LD |",
        "| evidence_table.md | human-readable assertion -> quote -> page table |",
        "| validation_report.json | every check with its code and detail |",
        "",
        "## How to re-verify one assertion",
        "",
        "1. Open `pages.jsonl`, find the row whose `page` matches the evidence.",
        "2. Slice `text[char_start:char_end]`; it must equal `quote` exactly.",
        "3. Read that page region in the PDF; the numbers in the assertion must appear there.",
        "",
        "The tool derives the slice from the same string it stores, so a mismatch means the file was edited after export.",
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# check
# --------------------------------------------------------------------------- #


def cmd_check(args: argparse.Namespace) -> int:
    output = Path(args.output)
    problems: List[str] = []
    result_path = output / "result.json"
    if not result_path.exists():
        raise SystemExit("result.json missing in %s" % output)
    try:
        result = core.read_json(result_path)
    except Exception as error:
        raise SystemExit("result.json is not valid JSON: %s" % error)
    if not result.get("case_id"):
        problems.append("result.json has no case_id")
    for artifact in (result.get("artifacts") or {}).values():
        if isinstance(artifact, str) and not (output / artifact).exists():
            problems.append("declared artifact missing: %s" % artifact)
    if args.case:
        context = {"output_contract": core.read_json(Path(args.case)).get("output_contract") or {}}
        properties, required, contract = core.contract_fields(context)
        for name in required:
            if name not in result or result[name] in (None, "", [], {}):
                problems.append("contract field missing or empty: %s" % name)
        for error in core.validate_schema(result, contract):
            if error["path"].split(".")[1:2] and error["path"].split(".")[1] in properties:
                problems.append("contract %s at %s: %s" % (error["code"], error["path"], error["detail"]))
    claims = result.get("claims") or []
    for claim in claims:
        if not claim.get("evidence"):
            problems.append("claim without evidence: %s" % claim.get("claim_id"))
        for evidence in claim.get("evidence") or []:
            if not evidence.get("quote"):
                problems.append("empty quote in %s" % claim.get("claim_id"))
    trig = output / "nanopublications.trig"
    if trig.exists():
        body = trig.read_text(encoding="utf-8")
        count = body.count("this:PubInfo")
        if claims and count < len(claims):
            problems.append("TriG holds %d pubinfo graphs for %d claims" % (count, len(claims)))
    print(json.dumps({"output": str(output), "claims": len(claims), "problems": problems}, ensure_ascii=False, indent=2))
    return 1 if problems else 0


# --------------------------------------------------------------------------- #
# compare / status / record-change / review / request
# --------------------------------------------------------------------------- #


def summarize_result(result: Dict[str, Any]) -> Dict[str, Any]:
    claims = result.get("claims") or []
    return {
        "status": result.get("status"),
        "claims": len(claims),
        "with_evidence": sum(1 for claim in claims if claim.get("evidence")),
        "direct": sum(1 for claim in claims if claim.get("status") == "supported"),
        "partial_support": sum(1 for claim in claims if claim.get("status") == "partially_supported"),
        "unsupported": sum(1 for claim in claims if claim.get("status") == "unsupported"),
        "pages_cited": len({evidence.get("page") for claim in claims for evidence in claim.get("evidence") or []}),
        "flags": sum(len(claim.get("flags") or []) for claim in claims),
        "contract_errors": ((result.get("quality_report") or {}).get("validation") or {}).get("errors"),
    }


def cmd_compare(args: argparse.Namespace) -> int:
    baseline = summarize_result(core.read_json(Path(args.baseline_result)))
    skill = summarize_result(core.read_json(Path(args.skill_result)))
    comparison = {
        "note": "Descriptive comparison of two actual result.json files. This is not an official score and no whiteboard is implied.",
        "baseline": baseline,
        "skill": skill,
        "delta": {key: (skill.get(key) or 0) - (baseline.get(key) or 0) for key in skill if isinstance(skill.get(key), (int, float))},
    }
    core.write_json(Path(args.out), comparison)
    print(json.dumps(comparison, ensure_ascii=False, indent=2))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    work = Path(args.work)
    state = load_state(work)
    started = state.get("started_at")
    elapsed = None
    if started:
        try:
            from datetime import datetime

            begin = datetime.fromisoformat(started.replace("Z", "+00:00"))
            elapsed = round((datetime.now(begin.tzinfo) - begin).total_seconds(), 1)
        except Exception:
            elapsed = None
    requests = core.read_jsonl(work_paths(work)["requests"])
    payload = {
        "case": (core.read_json(work_paths(work)["case"]).get("case_id") if work_paths(work)["case"].exists() else None),
        "started_at": started,
        "elapsed_seconds": elapsed,
        "stages": state.get("stages", {}),
        "request_batches": len(requests),
        "budget_note": "platform budget: 64 model requests / 900 s / 16384 tokens per response",
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_record_change(args: argparse.Namespace) -> int:
    change(Path(args.work), args.event, args.detail, args.files)
    print(json.dumps({"recorded": True, "event": args.event}, ensure_ascii=False))
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    work = Path(args.work)
    core.append_jsonl(
        work_paths(work)["reviews"],
        {
            "at": core.now_iso(),
            "target": args.target,
            "code": args.code,
            "reviewer": args.reviewer,
            "rationale": args.rationale,
            "decision": args.decision,
        },
    )
    print(json.dumps({"recorded": True, "target": args.target, "code": args.code}, ensure_ascii=False))
    return 0


def cmd_request(args: argparse.Namespace) -> int:
    work = Path(args.work)
    core.append_jsonl(
        work_paths(work)["requests"],
        {
            "at": core.now_iso(),
            "stage": args.stage,
            "model": args.model,
            "input_tokens": args.input_tokens,
            "output_tokens": args.output_tokens,
            "source": args.source,
            "note": args.note,
        },
    )
    print(json.dumps({"logged": True, "stage": args.stage}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# argparse
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nanopub_tool.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="print capability matrix")
    doctor.add_argument("--work")
    doctor.set_defaults(func=cmd_doctor)

    init = sub.add_parser("init", help="read case/task and write an honest partial result")
    init.add_argument("--case", required=True)
    init.add_argument("--task")
    init.add_argument("--input-dir", required=True)
    init.add_argument("--work", required=True)
    init.add_argument("--output", required=True)
    init.set_defaults(func=cmd_init)

    extract = sub.add_parser("extract", help="extract pages/blocks/sections from a PDF")
    extract.add_argument("--pdf")
    extract.add_argument("--work", required=True)
    extract.add_argument("--backend", default="auto", choices=("auto", "pymupdf", "pypdf", "pypdf2", "pdftotext", "builtin"))
    extract.add_argument("--parser-jsonl", help="host parser JSONL records (page/text/kind)")
    extract.set_defaults(func=cmd_extract)

    ingest = sub.add_parser("ingest", help="build the text model from platform/OCR records")
    ingest.add_argument("--pdf")
    ingest.add_argument("--records", required=True)
    ingest.add_argument("--source", default="platform_tool")
    ingest.add_argument("--work", required=True)
    ingest.set_defaults(func=cmd_ingest)

    candidates = sub.add_parser("candidates", help="mine candidate assertions with decomposition hints")
    candidates.add_argument("--work", required=True)
    candidates.add_argument("--sections", help="comma separated section title filters")
    candidates.add_argument("--max", type=int, default=120)
    candidates.add_argument("--include-all", action="store_true")
    candidates.set_defaults(func=cmd_candidates)

    bind = sub.add_parser("bind", help="bind drafted assertions to minimal evidence spans")
    bind.add_argument("--work", required=True)
    bind.add_argument("--claims", help="draft claims JSONL (default work/claims_draft.jsonl)")
    bind.add_argument("--topk", type=int, default=3)
    bind.add_argument("--min-score", type=float, default=0.5)
    bind.set_defaults(func=cmd_bind)

    validate = sub.add_parser("validate", help="run contract/evidence/provenance checks")
    validate.add_argument("--work", required=True)
    validate.add_argument("--strict", action="store_true")
    validate.set_defaults(func=cmd_validate)

    export = sub.add_parser("export", help="write result.json and nanopublication exports")
    export.add_argument("--work", required=True)
    export.add_argument("--output", required=True)
    export.add_argument("--run-status", choices=("auto", "success", "partial", "unable", "refused"), default="auto")
    export.add_argument("--status-reason", default="")
    export.add_argument("--add-uncertainty", action="append", default=[])
    export.set_defaults(func=cmd_export)

    check = sub.add_parser("check", help="re-check a finished output directory")
    check.add_argument("--output", required=True)
    check.add_argument("--case")
    check.set_defaults(func=cmd_check)

    compare = sub.add_parser("compare", help="descriptive baseline vs skill comparison")
    compare.add_argument("--baseline-result", required=True)
    compare.add_argument("--skill-result", required=True)
    compare.add_argument("--out", required=True)
    compare.set_defaults(func=cmd_compare)

    status = sub.add_parser("status", help="elapsed time and stage view")
    status.add_argument("--work", required=True)
    status.set_defaults(func=cmd_status)

    record = sub.add_parser("record-change", help="append an audited change record")
    record.add_argument("--work", required=True)
    record.add_argument("--event", required=True)
    record.add_argument("--detail", required=True)
    record.add_argument("--files", nargs="*", default=[])
    record.set_defaults(func=cmd_record_change)

    review = sub.add_parser("review", help="record a semantic review decision")
    review.add_argument("--work", required=True)
    review.add_argument("--target", required=True)
    review.add_argument("--code", required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--rationale", required=True)
    review.add_argument("--decision", default="accepted")
    review.set_defaults(func=cmd_review)

    request = sub.add_parser("request", help="log one model request batch")
    request.add_argument("--work", required=True)
    request.add_argument("--stage", required=True)
    request.add_argument("--model", default="unknown")
    request.add_argument("--input-tokens", type=int)
    request.add_argument("--output-tokens", type=int)
    request.add_argument("--source", default="ledger", choices=("ledger", "native", "estimated"))
    request.add_argument("--note", default="")
    request.set_defaults(func=cmd_request)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
