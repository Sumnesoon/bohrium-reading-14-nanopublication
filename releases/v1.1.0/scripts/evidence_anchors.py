"""Resolve reader-selected evidence to source text or recorded visual regions."""

import re
import unicodedata

import nanopub_core as core


_DASHES = str.maketrans("‐‑‒–—−", "------")


def _fold_with_offsets(text):
    folded = []
    starts = []
    ends = []
    for index, char in enumerate(text):
        for normalized in unicodedata.normalize("NFKC", char).translate(_DASHES):
            if normalized.isspace():
                if not folded:
                    continue
                if folded[-1] == " ":
                    ends[-1] = index + 1
                    continue
                normalized = " "
            folded.append(normalized)
            starts.append(index)
            ends.append(index + 1)
    return "".join(folded), starts, ends


def _find_unique(text, quote):
    exact = list(re.finditer(re.escape(quote), text))
    if len(exact) == 1:
        return exact[0].span()
    if exact:
        return None
    folded, starts, ends = _fold_with_offsets(text)
    needle = _fold_with_offsets(quote)[0].strip()
    matches = list(re.finditer(re.escape(needle), folded)) if needle else []
    if len(matches) != 1:
        return None
    start, end = matches[0].span()
    return starts[start], ends[end - 1]


def document_location(page, start, text, meta):
    if meta.get("source_format") in ("txt", "md", "csv", "tsv"):
        return "line %d" % (text.count("\n", 0, start) + 1)
    return "PDF page %d" % page


def resolve(raw, claim_id, pages, blocks, meta):
    evidence = []
    problems = []
    seen = set()
    requested = raw.get("anchors")
    if not isinstance(requested, list) or not requested:
        return [], ["anchors_invalid"]
    numeric_values = core.result_numbers(raw["text"])
    numeric_values.extend(core.result_numbers((raw.get("object") or {}).get("value") or ""))
    for index, anchor in enumerate(requested, 1):
        if not isinstance(anchor, dict):
            problems.append(f"anchor_{index}_invalid")
            continue
        page = anchor.get("page")
        snippet = anchor.get("quote")
        rationale = anchor.get("rationale")
        region = anchor.get("region") or ""
        kind = anchor.get("kind") or "sentence"
        block = blocks.get(anchor.get("block_id"))
        if (type(page) is not int or page < 1 or not isinstance(snippet, str)
                or not snippet.strip() or kind not in ("sentence", "caption", "table_region", "figure_region")
                or not isinstance(region, str) or (block and block["page"] != page)):
            problems.append(f"anchor_{index}_invalid")
            continue
        snippet = snippet.strip()
        original = pages.get(page, "")
        visual = anchor.get("visual") is True
        if visual:
            if (meta.get("source_format") != "pdf" or page > (meta.get("pages") or 0)
                    or not region.strip() or kind not in ("table_region", "figure_region")
                    or not isinstance(rationale, str) or not rationale.strip()):
                problems.append(f"anchor_{index}_visual_location_required")
                continue
            start = end = None
            quote = snippet
            location = f"PDF page {page}, {region}"
        else:
            if not original or ("block_id" in anchor and not block):
                problems.append(f"anchor_{index}_page_or_block_missing")
                continue
            low, high = (block["start"], block["end"]) if block else (0, len(original))
            offset = anchor.get("start")
            if type(offset) is int and low <= offset and offset + len(snippet) <= high and original.startswith(snippet, offset):
                start, end = offset, offset + len(snippet)
            else:
                span = _find_unique(original[low:high], snippet)
                if span is None:
                    problems.append(f"anchor_{index}_quote_missing_or_ambiguous")
                    continue
                start, end = (low + position for position in span)
            quote = original[start:end]
            if not block:
                block = next((record for record in blocks.values() if record["page"] == page
                              and record["start"] <= start < end <= record["end"]), None)
            location = document_location(page, start, original, meta)
            if region:
                location += ", " + region
            location += f" [{start},{end})"
        key = page, start, end, region, quote
        if key in seen:
            continue
        seen.add(key)
        support = anchor.get("support", "indirect")
        if support not in ("direct", "indirect", "insufficient", "conflicting"):
            support = "indirect"
        evidence.append({
            "evidence_id": core.stable_id("ev-", claim_id, str(page), str(start), region, quote),
            "quote": quote, "page": page, "char_start": start, "char_end": end,
            "block_id": block["block_id"] if block else "", "section": block.get("section", "") if block else "",
            "region": region, "location": location, "evidence_kind": kind, "support_type": support,
            "verification": "visual_reviewed" if visual else "verified",
            "quote_matches_page_text": not visual, "selection": "reviewed_anchor",
            "rationale": rationale.strip() if isinstance(rationale, str) else "",
        })

    observed = [number for item in evidence if item["support_type"] in ("direct", "indirect")
                for number in core.result_numbers(item["quote"])]
    missing = [value for value in dict.fromkeys(numeric_values)
               if not any(core.numbers_equivalent(value, other) for other in observed)]
    if missing:
        problems.append("number_not_in_reviewed_evidence")
    for item in evidence:
        if item["support_type"] == "direct" and (missing or not item["rationale"]):
            item["support_type"] = "indirect"
            if not item["rationale"]:
                problems.append("direct_anchor_rationale_missing")
        item["support_check"] = {"numbers_missing": missing}
    order = {"direct": 0, "indirect": 1, "conflicting": 2, "insufficient": 3}
    evidence.sort(key=lambda item: order[item["support_type"]])
    return evidence, problems
