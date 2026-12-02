#!/usr/bin/env python3
"""Core primitives for the nanopublication-claims skill.

This module is deliberately dependency-free (standard library only) so that the
same code runs in a fresh container, on a reviewer laptop, and in CI.  It owns:

* document blocks and their character anchors (page text offsets);
* sentence / clause segmentation that keeps offsets into the page text;
* lexical scoring used to bind an assertion to its *minimal sufficient* span;
* the controlled relation vocabulary loader;
* JSON-Schema (subset) validation for whatever ``output_contract`` a case ships;
* reproducible quality checks for atomicity, evidence sufficiency and provenance;
* serialisers: result.json helpers, TriG nanopublications and JSON-LD.

Nothing here invents paper content.  Every quote is produced by slicing the
extracted page text, so a reviewer can re-derive it byte for byte.
"""

from __future__ import annotations

import sys as _sys
_sys.dont_write_bytecode = True  # keep the package free of __pycache__

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from decimal import Decimal, InvalidOperation
from urllib.parse import quote
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

VERSION = "1.1.0"

# --------------------------------------------------------------------------- #
# I/O helpers
# --------------------------------------------------------------------------- #


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=False)
        handle.write("\n")
    tmp.replace(path)


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not path.exists():
        return rows
    with open(path, "r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                # A truncated tail must not destroy the rest of the ledger.
                continue
    return rows


def write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def append_jsonl(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_id(prefix: str, *parts: str, width: int = 12) -> str:
    joined = "\x1f".join(parts)
    return prefix + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:width]


# --------------------------------------------------------------------------- #
# Text normalisation, tokens and numbers
# --------------------------------------------------------------------------- #


def normalize_text(text: str) -> str:
    """Fold ligatures, unify dashes/quotes and collapse whitespace.

    The *length* of the result is not guaranteed to equal the input length, so
    this function is only ever used for comparison, never for offsets.
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = (
        text.replace("\u2010", "-")
        .replace("\u2011", "-")
        .replace("\u2012", "-")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2212", "-")
        .replace("\u00a0", " ")
        .replace("\ufb01", "fi")
        .replace("\ufb02", "fl")
    )
    return re.sub(r"\s+", " ", text).strip()


STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "with", "by", "from",
    "and", "or", "but", "as", "is", "are", "was", "were", "be", "been", "being",
    "this", "that", "these", "those", "it", "its", "their", "our", "we", "they",
    "than", "then", "which", "who", "whom", "whose", "where", "when", "while",
    "also", "can", "could", "may", "might", "must", "should", "would", "will",
    "have", "has", "had", "do", "does", "did", "not", "no", "such", "into",
    "over", "under", "between", "among", "about", "both", "each", "per", "via",
    "however", "thus", "therefore", "more", "most", "less", "least", "very",
    "only", "all", "any", "some", "other", "same", "we", "us", "you", "i",
}

# Light stemming: enough to align "reduces/reduced/reduction" style variants
# without pulling in a stemmer dependency.
_SUFFIXES = ("ations", "ation", "ings", "ing", "edly", "ed", "ies", "es", "s")


def stem(token: str) -> str:
    token = token.lower()
    for suffix in _SUFFIXES:
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            base = token[: -len(suffix)]
            if suffix == "ies":
                base += "y"
            return base
    return token


_WORD_RE = re.compile(r"[A-Za-z\u00c0-\u024f][A-Za-z0-9\-\u00c0-\u024f]*|\d+(?:[.,]\d+)*%?|[\u3040-\u30ff\u3400-\u9fff]|\u00d7")


def tokens(text: str) -> List[str]:
    return _WORD_RE.findall(text or "")


def content_tokens(text: str) -> List[str]:
    return [stem(tok) for tok in tokens(text) if tok.lower() not in STOPWORDS and not _is_punct_token(tok)]


def _is_punct_token(token: str) -> bool:
    return all(unicodedata.category(char).startswith("P") for char in token)


_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9.])([+\-\u2212]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
    r"(?:[eE][+\-\u2212]?\d+)?)"
    r"(?:\s*(%|％|×|(?:billion|million|thousand|[xkmb])(?![A-Za-z0-9])))?",
    re.IGNORECASE,
)
_NUMBER_SUFFIX = {"％": "%", "×": "x", "billion": "b", "million": "m", "thousand": "k"}


def _number_token(match: re.Match) -> str:
    value = match.group(1).replace(",", "").replace("−", "-")
    suffix = (match.group(2) or "").lower()
    return value + _NUMBER_SUFFIX.get(suffix, suffix)


def number_tokens(text: str) -> List[str]:
    """Numeric values with their unit suffix, normalised for comparison.

    ``2.9x``, ``2.9 x``, ``2.9\u00d7`` all become ``2.9x``; ``52%`` stays ``52%``.
    A bare ``2.9`` also becomes ``2.9``.  Units that change meaning (k/m/b) are
    kept because a claim about 8B parameters is not supported by a quote about 8.
    """
    return [_number_token(match) for match in _NUM_RE.finditer(text or "")]


_IDENT_SPAN = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)+\b")


def result_numbers(text: str) -> List[str]:
    """Numbers that report a result, excluding numbers inside model identifiers.

    ``Llama-3.1-8B`` contributes no result number, while ``52%`` and ``0.85`` do.
    Used by the atomicity checks only, never by evidence matching.
    """
    text = text or ""
    spans = [match.span() for match in _IDENT_SPAN.finditer(text)]
    out: List[str] = []
    for match in _NUM_RE.finditer(text):
        if any(start <= match.start() and match.end() <= end for start, end in spans):
            continue
        out.append(_number_token(match))
    return out


def numbers_equivalent(left: str, right: str) -> bool:
    if left == right:
        return True
    left_unit = left[-1:] if left[-1:] in {"%", "x", "k", "m", "b"} else ""
    right_unit = right[-1:] if right[-1:] in {"%", "x", "k", "m", "b"} else ""
    if left_unit != right_unit:
        return False
    try:
        return Decimal(left[:-1] if left_unit else left) == Decimal(right[:-1] if right_unit else right)
    except InvalidOperation:
        return False


# --------------------------------------------------------------------------- #
# Segmentation with offsets
# --------------------------------------------------------------------------- #

_ABBREVIATIONS = {
    "e.g", "i.e", "et al", "fig", "figs", "eq", "eqs", "sec", "secs", "tab",
    "vs", "cf", "resp", "approx", "no", "mr", "ms", "dr", "prof", "inc", "ltd",
    "v1", "v2", "v3", "al", "etc",
}
_SENT_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[\"\u2018\u201c])|(?<=[。！？])(?=[^。！？])")


def sentence_spans(text: str) -> List[Tuple[int, int]]:
    """Sentence spans as offsets into ``text``; never returns an empty span."""
    spans: List[Tuple[int, int]] = []
    start = 0
    for match in _SENT_BOUNDARY.finditer(text):
        boundary = match.start()
        prefix = text[start:boundary]
        tail = prefix.rstrip()
        last_word = re.split(r"[\s(]", tail)[-1].lower().strip(".,;:()[]") if tail else ""
        if last_word in _ABBREVIATIONS or re.fullmatch(r"(?:[a-z]\.)+[a-z]?", last_word or ""):
            continue
        if len(tail) < 3:
            continue
        spans.append((start, boundary))
        start = match.end()
    if start < len(text):
        spans.append((start, len(text)))
    cleaned: List[Tuple[int, int]] = []
    for begin, end in spans:
        while begin < end and text[begin].isspace():
            begin += 1
        while end > begin and text[end - 1].isspace():
            end -= 1
        if end > begin:
            cleaned.append((begin, end))
    return cleaned


_CLAUSE_MARKERS = re.compile(
    r";\s+|,\s+(?:and|but|while|whereas|although|though|which|that|so that|yet)\s+"
    r"|\s+(?:whereas|while|although|though)\s+|\s+but\s+|\s+and\s+(?=[a-z]+\s+(?:by|from|to|with|on|in)\b)"
    r"|；|，(?=但|而|同时|此外)",
    re.IGNORECASE,
)


def clause_spans(text: str, start: int = 0, end: Optional[int] = None) -> List[Tuple[int, int]]:
    """Clause spans inside ``text[start:end]`` (absolute offsets)."""
    end = len(text) if end is None else end
    chunk = text[start:end]
    spans: List[Tuple[int, int]] = []
    cursor = 0
    for match in _CLAUSE_MARKERS.finditer(chunk):
        if match.start() <= cursor:
            continue
        spans.append((start + cursor, start + match.start()))
        cursor = match.end()
    if cursor < len(chunk):
        spans.append((start + cursor, start + end - start))
    out: List[Tuple[int, int]] = []
    for begin, finish in spans:
        while begin < finish and text[begin].isspace():
            begin += 1
        while finish > begin and text[finish - 1].isspace():
            finish -= 1
        if finish > begin:
            out.append((begin, finish))
    return out


def trim_span(text: str, start: int, end: int) -> Tuple[int, int, str]:
    """Trim a span to non-space boundaries and return ``(start, end, quote)``."""
    start = max(0, min(start, len(text)))
    end = max(start, min(end, len(text)))
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end, text[start:end]


# --------------------------------------------------------------------------- #
# Lexical binding
# --------------------------------------------------------------------------- #

# Small, explicit, reviewable expansion map.  It only ever *scores*; a quote is
# still required to contain the literal numbers/entities of the assertion.
SYNONYMS = {
    "reduce": {"decrease", "lower", "cut", "drop", "shrink"},
    "increase": {"improve", "raise", "grow", "boost", "higher"},
    "improve": {"better", "outperform", "exceed", "surpass", "gain"},
    "outperform": {"better", "exceed", "surpass", "improv"},
    "method": {"approach", "model", "framework", "system", "technique"},
    "dataset": {"benchmark", "corpus", "data"},
    "limitation": {"limitation", "weakness", "drawback", "constraint"},
    "require": {"need", "demand"},
    "achieve": {"reach", "attain", "obtain", "yield"},
    "memory": {"ram", "gpu memory", "footprint"},
    "latency": {"time", "runtime", "delay", "speed"},
}


def expand(token: str) -> set:
    base = stem(token)
    out = {base}
    for key, values in SYNONYMS.items():
        if base == stem(key):
            out.update(stem(value) for value in values)
        elif base in {stem(value) for value in values}:
            out.add(stem(key))
    return out


def _token_multiset(text: str) -> Dict[str, int]:
    bag: Dict[str, int] = {}
    for token in content_tokens(text):
        bag[token] = bag.get(token, 0) + 1
    return bag


def table_like(text: str) -> bool:
    """Heuristic: is this span a flattened table rather than prose?

    Tables survive text extraction as long runs of numbers and short tokens.
    They are legitimate evidence but cannot be quoted as a minimal sentence, so
    the binder down-ranks them and labels them ``table_region``.
    """
    words = tokens(text)
    if len(words) < 8:
        return False
    numeric = sum(1 for word in words if re.fullmatch(r"[\d.,%\-]+", word))
    stopword_ratio = sum(1 for word in words if word.lower() in STOPWORDS) / float(len(words))
    return numeric / float(len(words)) >= 0.25 or (numeric >= 6 and stopword_ratio < 0.12)


def coverage_weighted(claim_text: str, quote_text: str, weights: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    """Weighted content-token coverage of ``claim_text`` by ``quote_text``.

    Numbers and identifiers weigh more; the function reports exactly which
    claim tokens are missing so a reviewer can see why a span was rejected.
    """
    claim_numbers = result_numbers(claim_text)
    quote_numbers = result_numbers(quote_text)
    claim_tokens = content_tokens(claim_text)
    quote_set: set = set()
    for token in tokens(quote_text):
        quote_set |= expand(token)

    if not claim_tokens:
        claim_tokens = [token.lower() for token in tokens(claim_text)]

    matched: List[str] = []
    missing: List[str] = []
    total = 0.0
    earned = 0.0
    for token in claim_tokens:
        weight = (weights or {}).get(token, 1.0)
        total += weight
        if expand(token) & quote_set:
            earned += weight
            matched.append(token)
        else:
            missing.append(token)

    numbers_matched = []
    numbers_missing = []
    for value in dict.fromkeys(claim_numbers):
        if any(numbers_equivalent(value, other) for other in quote_numbers):
            numbers_matched.append(value)
        else:
            numbers_missing.append(value)

    # Numbers are load bearing: a claim with an unmatched number cannot be
    # called directly supported, whatever the lexical overlap says.
    score = (earned / total) if total else 0.0
    if claim_numbers:
        number_score = len(numbers_matched) / len(set(claim_numbers))
        score = 0.65 * score + 0.35 * number_score
    return {
        "score": round(score, 4),
        "matched": matched,
        "missing": missing,
        "numbers_matched": numbers_matched,
        "numbers_missing": numbers_missing,
        "claim_token_count": len(claim_tokens),
        "quote_token_count": len(content_tokens(quote_text)),
    }


def minimal_span(text: str, start: int, end: int, required_terms: Sequence[str]) -> Tuple[int, int]:
    """Shrink ``text[start:end]`` to the smallest fragment that keeps the terms.

    Candidates are clause spans first (smallest viable clause), then contiguous
    windows of clauses when one clause cannot carry every required term.  When
    no window carries them the full sentence is returned - the caller records
    that as insufficient evidence rather than silently dropping the proof.
    """
    spans = clause_spans(text, start, end) or [trim_span(text, start, end)[:2]]

    def carries(begin: int, finish: int) -> bool:
        fragment = text[begin:finish].lower()
        return all(str(term).lower() in fragment for term in required_terms)

    viable = [span for span in spans if carries(span[0], span[1])]
    if viable:
        best = min(viable, key=lambda span: span[1] - span[0])
        return trim_span(text, best[0], best[1])[:2]
    for width in range(2, len(spans) + 1):
        for offset in range(0, len(spans) - width + 1):
            begin = spans[offset][0]
            finish = spans[offset + width - 1][1]
            if carries(begin, finish):
                return trim_span(text, begin, finish)[:2]
    return trim_span(text, start, end)[:2]


# --------------------------------------------------------------------------- #
# Controlled relation vocabulary
# --------------------------------------------------------------------------- #


def load_vocabulary(path: Optional[Path]) -> Dict[str, Any]:
    if path and Path(path).exists():
        data = read_json(Path(path))
    else:
        data = {"relations": [], "version": "unavailable"}
    relations = {}
    for entry in data.get("relations", []):
        if isinstance(entry, dict) and entry.get("id"):
            relations[entry["id"]] = entry
    data["by_id"] = relations
    return data


def relation_known(vocabulary: Dict[str, Any], relation_id: str) -> bool:
    by_id = vocabulary.get("by_id", {})
    return relation_id in by_id


# --------------------------------------------------------------------------- #
# JSON Schema subset validation
# --------------------------------------------------------------------------- #


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def validate_schema(value: Any, schema: Optional[Dict[str, Any]], path: str = "$") -> List[Dict[str, str]]:
    """Validate against the JSON-Schema subset that case contracts use.

    Unknown keywords are ignored on purpose: contracts evolve and the skill must
    never fail a case because it met ``format`` or ``examples``.
    """
    errors: List[Dict[str, str]] = []
    if not isinstance(schema, dict):
        return errors

    expected = schema.get("type")
    if isinstance(expected, list):
        if not any(_type_ok(value, item) for item in expected):
            errors.append({"path": path, "code": "type", "detail": "expected one of %s" % expected})
            return errors
    elif isinstance(expected, str) and expected and not _type_ok(value, expected):
        errors.append({"path": path, "code": "type", "detail": "expected %s" % expected})
        return errors

    if "const" in schema and value != schema["const"]:
        errors.append({"path": path, "code": "const", "detail": "expected %r" % (schema["const"],)})
    enum = schema.get("enum")
    if isinstance(enum, list) and value not in enum:
        errors.append({"path": path, "code": "enum", "detail": "not in %r" % (enum,)})

    if isinstance(value, dict):
        for name in schema.get("required", []) or []:
            if name not in value:
                errors.append({"path": "%s.%s" % (path, name), "code": "required", "detail": "missing required field"})
        properties = schema.get("properties") or {}
        for name, subschema in properties.items():
            if name in value:
                errors.extend(validate_schema(value[name], subschema, "%s.%s" % (path, name)))
        if schema.get("additionalProperties") is False:
            for name in value:
                if name not in properties:
                    errors.append({"path": "%s.%s" % (path, name), "code": "unexpected", "detail": "field not in contract"})
        elif isinstance(schema.get("additionalProperties"), dict):
            for name in value:
                if name not in properties:
                    errors.extend(validate_schema(value[name], schema["additionalProperties"], "%s.%s" % (path, name)))

    if isinstance(value, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                errors.extend(validate_schema(item, items, "%s[%d]" % (path, index)))

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append({"path": path, "code": "minLength", "detail": "too short"})
        pattern = schema.get("pattern")
        if isinstance(pattern, str):
            try:
                if not re.search(pattern, value):
                    errors.append({"path": path, "code": "pattern", "detail": "does not match %r" % pattern})
            except re.error:
                pass

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append({"path": path, "code": "minimum", "detail": "below minimum"})
        if "maximum" in schema and value > schema["maximum"]:
            errors.append({"path": path, "code": "maximum", "detail": "above maximum"})

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append({"path": path, "code": "minItems", "detail": "too few items"})
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append({"path": path, "code": "maxItems", "detail": "too many items"})

    return errors


def contract_fields(case: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str], Dict[str, Any]]:
    """Return ``(properties, required, schema)`` for a case's output contract."""
    contract = case.get("output_contract") or case.get("output_schema") or {}
    if not isinstance(contract, dict):
        return {}, [], {}
    properties = contract.get("properties") or {}
    required = contract.get("required", [])
    return properties, list(required), contract


# --------------------------------------------------------------------------- #
# Claim quality checks (each check is deterministic and explained)
# --------------------------------------------------------------------------- #

RESULT_VERBS = {
    "improve", "improves", "improved", "outperform", "outperforms", "exceed", "exceeds",
    "reduce", "reduces", "reduced", "increase", "increases", "increased", "decrease",
    "decreases", "achieve", "achieves", "reaches", "reach", "remain", "remains",
    "require", "requires", "yield", "yields", "obtain", "obtains", "show", "shows",
    "demonstrate", "demonstrates", "report", "reports", "enable", "enables",
    "match", "matches", "surpass", "surpasses", "drop", "drops", "gain", "gains",
    "cost", "costs", "keep", "keeps", "retain", "retains", "eliminate", "eliminates",
}

HEDGE_WORDS = {
    "may", "might", "could", "suggest", "suggests", "likely", "possibly", "appears",
    "seems", "indicate", "indicates", "potentially", "presumably", "should",
}

BROAD_MARKERS = {"and", "while", "whereas", "but", "also", "in addition", "furthermore"}


def count_result_verbs(text: str) -> int:
    return sum(1 for token in tokens(text) if token.lower() in RESULT_VERBS)


def claim_atomicity_flags(text: str) -> List[Dict[str, str]]:
    """Deterministic signals that a claim is not a single checkable proposition."""
    flags: List[Dict[str, str]] = []
    lowered = text.lower()
    words = tokens(text)
    if len(words) > 45:
        flags.append({"code": "claim_too_long", "detail": "%d words: split into separate assertions" % len(words)})
    if count_result_verbs(text) >= 2:
        flags.append({"code": "compound_predicate", "detail": "two result predicates in one assertion"})
    if len(clause_spans(text)) >= 3:
        flags.append({"code": "multi_clause", "detail": "%d clauses detected" % len(clause_spans(text))})
    if re.search(r"\b(while|whereas|but)\b", lowered):
        flags.append({"code": "contrast_bundled", "detail": "contrast joins two findings; assert each side separately"})
    result_values = result_numbers(text)
    if len(result_values) >= 4:
        flags.append({"code": "many_numbers", "detail": "%d result values in one assertion: %s" % (len(result_values), ", ".join(result_values))})
    if any(word in HEDGE_WORDS for word in words):
        flags.append({"code": "hedged", "detail": "hedged strength must come from the quote, not from the assertion"})
    return flags


def provenance_gaps(provenance: Dict[str, Any]) -> List[str]:
    required = ("paper_id", "title", "authors", "year", "identifier")
    missing = []
    for key in required:
        value = (provenance or {}).get(key)
        if value in (None, "", [], {}):
            missing.append(key)
    if not (provenance.get("source_sha256") or provenance.get("pdf_sha256")):
        missing.append("source_sha256")
    return missing


def claim_similarity(left: str, right: str) -> float:
    left_tokens = set(content_tokens(left))
    right_tokens = set(content_tokens(right))
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def dedupe_flags(claims: Sequence[Dict[str, Any]], threshold: float = 0.85) -> Dict[str, List[str]]:
    duplicates: Dict[str, List[str]] = {}
    for index, claim in enumerate(claims):
        for other in claims[index + 1:]:
            if (claim.get("polarity") != other.get("polarity") or
                    claim.get("qualifiers", {}) != other.get("qualifiers", {}) or
                    claim.get("relation", {}).get("id") != other.get("relation", {}).get("id") or
                    result_numbers(claim.get("text", "")) != result_numbers(other.get("text", ""))):
                continue
            if claim_similarity(claim.get("text", ""), other.get("text", "")) >= threshold:
                duplicates.setdefault(claim["claim_id"], []).append(other["claim_id"])
                duplicates.setdefault(other["claim_id"], []).append(claim["claim_id"])
    return duplicates


# --------------------------------------------------------------------------- #
# Serialisation: nanopublications
# --------------------------------------------------------------------------- #

NP_NS = "http://www.nanopub.org/nschema#"
PROV_NS = "http://www.w3.org/ns/prov#"
PAV_NS = "http://purl.org/pav/"
DCT_NS = "http://purl.org/dc/terms/"
SKOS_NS = "http://www.w3.org/2004/02/skos/core#"


def _trig_escape(value: str) -> str:
    return json.dumps(str(value), ensure_ascii=False)[1:-1]


def _claim_uri(claim: Dict[str, Any]) -> str:
    ident = claim.get("identifiers", {}).get("nanopub_id")
    if ident:
        return ident
    return "https://w3id.org/nanopub-claims/%s" % quote(claim.get("claim_id", "unknown"), safe="")


def claim_to_nanopub(claim: Dict[str, Any], paper: Dict[str, Any], vocabulary: Dict[str, Any]) -> str:
    """Render one claim as a TriG nanopublication (assertion/provenance/pubinfo).

    The graph split follows the nanopublication guidelines so that downstream
    tools can read the assertion alone, without trusting the annotations.
    """
    uri = _claim_uri(claim)
    nanopub = "<%s>" % uri
    paper_iri = "urn:paper:" + quote(str(paper.get("paper_id") or "unknown"), safe="")
    language = claim.get("language") or ""
    language_tag = "@" + language if re.fullmatch(r"[A-Za-z]+(?:-[A-Za-z0-9]+)*", language) else ""

    relation_id = (claim.get("relation") or {}).get("id", "related_to")
    relation_id = relation_id if re.fullmatch(r"[a-z][a-z0-9_]*", relation_id) else "related_to"
    subject = (claim.get("subject") or {}).get("label") or "unspecified"
    objects = claim.get("object") or {}
    object_label = objects.get("label") if isinstance(objects, dict) else str(objects)
    if isinstance(objects, dict) and objects.get("value"):
        object_label = "%s (%s)" % (object_label, objects["value"]) if object_label else str(objects["value"])

    lines = [
        "@prefix np: <%s> ." % NP_NS,
        "@prefix prov: <%s> ." % PROV_NS,
        "@prefix pav: <%s> ." % PAV_NS,
        "@prefix dct: <%s> ." % DCT_NS,
        "@prefix rel: <%s> ." % "https://w3id.org/nanopub-claims/relation/",
        "@prefix this: <%s> ." % (uri + "#"),
        "",
        "this:Head {",
        "  %s a np:Nanopublication ;" % nanopub,
        "    np:hasAssertion this:Assertion ;",
        "    np:hasProvenance this:Provenance ;",
        "    np:hasPublicationInfo this:PubInfo .",
        "}",
        "",
        "this:Assertion {",
        "  this:assertion a np:Assertion ;",
        '    np:hasSubject "%s" ;' % _trig_escape(subject),
        "    np:hasRelation rel:%s ;" % _trig_escape(relation_id),
        '    np:hasObject "%s" .' % _trig_escape(object_label or ""),
        '  this:assertion dct:description "%s"%s .' % (_trig_escape(claim.get("text", "")), language_tag),
    ]
    qualifiers = claim.get("qualifiers") or {}
    for name, value in qualifiers.items():
        if value in (None, "", []):
            continue
        lines.append('  this:assertion rel:qualifiedBy "%s=%s" .' % (_trig_escape(name), _trig_escape(str(value))))
    lines.append("}")
    lines.append("")
    lines.append("this:Provenance {")

    evidence_list = claim.get("evidence") or []
    for index, evidence in enumerate(evidence_list, start=1):
        node = "this:evidence_%d" % index
        lines.append("  %s a prov:Entity ;" % node)
        lines.append('    prov:value "%s" ;' % _trig_escape(evidence.get("quote", "")))
        lines.append("    np:hasEvidenceLocation this:location_%d ." % index)
        lines.append('  this:location_%d a np:EvidenceLocation ;' % index)
        lines.append('    dct:isPartOf <%s> ;' % paper_iri)
        lines.append('    np:page "%s" ;' % _trig_escape(str(evidence.get("page", ""))))
        if evidence.get("char_start") is not None:
            lines.append('    np:charStart "%s" ;' % _trig_escape(str(evidence["char_start"])))
            lines.append('    np:charEnd "%s" ;' % _trig_escape(str(evidence["char_end"])))
        lines.append('    np:location "%s" ;' % _trig_escape(evidence.get("location", "")))
        lines.append('    np:block "%s" ;' % _trig_escape(str(evidence.get("block_id", ""))))
        lines.append('    np:supportType "%s" .' % _trig_escape(evidence.get("support_type", "direct")))
        lines.append("  this:assertion prov:wasDerivedFrom %s ." % node)
    lines.append('  this:assertion prov:wasGeneratedBy <urn:skill:nanopublication-claims:%s> .' % VERSION)
    lines.append("}")
    lines.append("")
    lines.append("this:PubInfo {")
    lines.append('  %s prov:generatedAtTime "%s"^^<http://www.w3.org/2001/XMLSchema#dateTime> ;'
                 % (nanopub, _trig_escape(claim.get("generated_at") or now_iso())))
    lines.append('    pav:createdBy <https://w3id.org/skills/nanopublication-claims> ;')
    lines.append('    pav:createdWith "nanopublication-claims/%s" ;' % VERSION)
    lines.append('    pav:version "%s" .' % VERSION)
    lines.append('  this:provenance dct:source <%s> ;' % paper_iri)
    lines.append('    dct:title "%s" ;' % _trig_escape(paper.get("title", "")))
    lines.append('    dct:creator "%s" ;' % _trig_escape(", ".join(paper.get("authors") or []) or "unknown"))
    lines.append('    dct:issued "%s" ;' % _trig_escape(str(paper.get("year", ""))))
    lines.append('    dct:identifier "%s" ;' % _trig_escape(str(paper.get("identifier", ""))))
    lines.append('    np:pdfSha256 "%s" .' % _trig_escape(str(paper.get("pdf_sha256", ""))))
    lines.append("}")
    return "\n".join(lines) + "\n"


def claims_to_trig(claims: Sequence[Dict[str, Any]], paper: Dict[str, Any], vocabulary: Dict[str, Any]) -> str:
    header = [
        "# Nanopublication set generated by nanopublication-claims %s" % VERSION,
        "# paper: %s" % paper.get("identifier", "unknown"),
        "# claims: %d" % len(claims),
        "",
    ]
    unique = {_claim_uri(claim): claim for claim in claims}
    body = [claim_to_nanopub(claim, paper, vocabulary) for claim in unique.values()]
    return "\n".join(header) + "\n".join(body)


def claims_to_jsonld(claims: Sequence[Dict[str, Any]], paper: Dict[str, Any]) -> Dict[str, Any]:
    context = {
        "@vocab": "https://w3id.org/nanopub-claims/field/",
        "nanopublications": "@graph",
        "np": NP_NS,
        "prov": PROV_NS,
        "dct": DCT_NS,
        "pav": PAV_NS,
        "claim": "https://w3id.org/nanopub-claims/claim/",
        "assertion": "np:hasAssertion",
        "text": "dct:description",
        "page": "np:page",
        "charStart": "np:charStart",
        "charEnd": "np:charEnd",
        "quote": "prov:value",
    }
    items = []
    for claim in claims:
        items.append(
            {
                "@id": _claim_uri(claim),
                "@type": "np:Nanopublication",
                "claim_id": claim.get("claim_id"),
                "text": claim.get("text"),
                "language": claim.get("language"),
                "subject": (claim.get("subject") or {}).get("label"),
                "relation": (claim.get("relation") or {}).get("id"),
                "object": (claim.get("object") or {}).get("label"),
                "qualifiers": claim.get("qualifiers") or {},
                "evidence": [
                    {
                        "@type": "prov:Entity",
                        "quote": evidence.get("quote"),
                        "page": evidence.get("page"),
                        "charStart": evidence.get("char_start"),
                        "charEnd": evidence.get("char_end"),
                        "block": evidence.get("block_id"),
                        "support_type": evidence.get("support_type"),
                        "location": evidence.get("location"),
                        "rationale": evidence.get("rationale"),
                        "verification": evidence.get("verification"),
                    }
                    for evidence in (claim.get("evidence") or [])
                ],
                "provenance": {
                    "paper": paper.get("identifier"),
                    "title": paper.get("title"),
                    "authors": paper.get("authors"),
                    "year": paper.get("year"),
                    "pdf_sha256": paper.get("pdf_sha256"),
                    "source_sha256": paper.get("source_sha256") or paper.get("pdf_sha256"),
                },
                "confidence": claim.get("confidence"),
                "status": claim.get("status"),
                "flags": claim.get("flags") or [],
            }
        )
    return {"@context": context, "paper": paper, "nanopublications": items}


# --------------------------------------------------------------------------- #
# Markdown rendering for human review
# --------------------------------------------------------------------------- #


def markdown_evidence_table(claims: Sequence[Dict[str, Any]], lang: str = "zh") -> str:
    zh = lang == "zh"
    lines = [
        "# " + ("断言与证据对照表" if zh else "Assertion / evidence table"),
        "",
        ("每条断言给出：主体、关系、客体、最小证据片段与页码/字符区间。字符区间指该页抽取文本中的偏移，可逐字复核。" if zh else
         "Each assertion lists subject, relation, object, the minimal evidence span, and its page/character offsets into the extracted page text."),
        "",
        "| # | " + ("断言" if zh else "Assertion") + " | " + ("关系" if zh else "Relation") + " | " + ("页码" if zh else "Page") + " | " + ("支撑状态" if zh else "Support") + " |",
        "|---|---|---|---|---|",
    ]
    for index, claim in enumerate(claims, start=1):
        subject = (claim.get("subject") or {}).get("label", "")
        obj = (claim.get("object") or {}).get("label", "")
        relation = (claim.get("relation") or {}).get("id", "")
        pages = ",".join(
            str(number)
            for number in sorted(
                {int(evidence.get("page")) for evidence in claim.get("evidence") or [] if isinstance(evidence.get("page"), int)}
            )
        )
        text = str(claim.get("text", "")).replace("|", "\\|")
        lines.append(
            "| %d | %s | %s: %s -> %s | %s | %s |"
            % (index, text, subject, relation, obj, pages, claim.get("status", ""))
        )
        for evidence in claim.get("evidence") or []:
            lines.append(
                "| | > %s | | %s | %s |"
                % (
                    " ".join(str(evidence.get("quote", "")).splitlines()).replace("|", "\\|"),
                    str(evidence.get("location", "")).replace("|", "\\|"),
                    evidence.get("support_type", ""),
                )
            )
    return "\n".join(lines) + "\n"
