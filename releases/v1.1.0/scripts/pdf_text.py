#!/usr/bin/env python3
"""PDF text acquisition with honest provenance.

The skill never assumes a pre-extracted answer layer.  It tries, in order:

1. ``ingest`` records produced by a platform tool (the DSH ``pdf-text-tool``,
   an OCR pass, or a host parser JSONL);
2. ``pymupdf`` / ``pypdf`` / ``PyPDF2`` if importable;
3. the ``pdftotext`` binary;
4. a small built-in extractor (FlateDecode + text operators + ToUnicode CMaps).

Whichever backend is used is recorded, together with its warnings, in
``work/doc_meta.json``; a downstream reviewer can therefore tell text-layer
extraction from OCR recovery.  No bounding boxes, printed page numbers or font
sizes are invented - only page text and character offsets are claimed.
"""

from __future__ import annotations

import sys as _sys
_sys.dont_write_bytecode = True  # keep the package free of __pycache__

import json
import re
import shutil
import subprocess
import sys
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from nanopub_core import (
    normalize_text,
    read_json,
    read_jsonl,
    sha256_file,
    write_json,
    write_jsonl,
)

HEADING_NAMES = [
    "abstract", "introduction", "related work", "background", "method", "methods",
    "methodology", "approach", "experiments", "experiment", "experimental setup",
    "setup", "results", "result", "analysis", "ablation", "ablations",
    "discussion", "conclusion", "conclusions", "limitations", "future work",
    "references", "appendix", "acknowledgements", "acknowledgments",
    "evaluation", "implementation details", "related works", "preliminaries",
]

_NUMBERED_HEADING = re.compile(
    r"^(?P<number>\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(?P<title>[A-Z][A-Za-z0-9 ,:\-/&()'\u2019]{2,80})$"
)
_LETTER_HEADING = re.compile(r"^(?P<letter>[A-Z])(?:\.\d{1,2})?\.?\s+(?P<title>[A-Z][A-Za-z0-9 ,:\-/&()'\u2019]{2,80})$")
_CAPTION_RE = re.compile(r"^(?P<kind>Figure|Fig\.|Table|Algorithm|Listing)\s*(?P<number>\d+[a-zA-Z]?)\s*[:.]", re.IGNORECASE)


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def heading_level(line: str) -> Optional[Tuple[int, str]]:
    """Return ``(level, title)`` when ``line`` looks like a section heading."""
    text = _clean_line(line)
    if not text or len(text) > 90:
        return None
    if text.endswith(".") and not text.lower().startswith(("abstract", "introduction")):
        return None
    lowered = text.lower()
    if lowered in HEADING_NAMES:
        return (1, text)
    numbered = _NUMBERED_HEADING.match(text)
    if numbered:
        depth = numbered.group("number").count(".") + 1
        title = numbered.group("title").strip()
        if title.lower().rstrip(".") in HEADING_NAMES or depth <= 3:
            return (depth, "%s %s" % (numbered.group("number"), title))
    for name in HEADING_NAMES:
        if lowered.startswith(name + " ") and len(text.split()) <= 8:
            return (1, text)
    lettered = _LETTER_HEADING.match(text)
    if lettered and text.lower().startswith(("appendix", "a ", "b ", "c ")):
        return (1, text)
    return None


def _is_caption(text: str) -> bool:
    return bool(_CAPTION_RE.match(_clean_line(text)))


def caption_ref(text: str) -> Optional[Dict[str, str]]:
    match = _CAPTION_RE.match(_clean_line(text))
    if not match:
        return None
    return {"kind": match.group("kind").lower().replace("fig.", "figure"), "number": match.group("number")}


def _block_kind(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return "empty"
    if caption_ref(stripped):
        return "caption"
    if heading_level(stripped):
        return "heading"
    return "text"


# --------------------------------------------------------------------------- #
# Page assembly
# --------------------------------------------------------------------------- #


def build_document(pages: List[Dict[str, Any]], source: str, warnings: Optional[List[str]] = None) -> Dict[str, Any]:
    """Build page/block/section records from ``[{page, blocks: [text, ...]}]``.

    Offsets always point into the assembled page text, so
    ``page_text[start:end]`` reproduces the quote exactly.
    """
    pages_rows: List[Dict[str, Any]] = []
    blocks_rows: List[Dict[str, Any]] = []
    sections: List[Dict[str, Any]] = []
    current_section: Optional[Dict[str, Any]] = None

    for page_entry in pages:
        number = int(page_entry["page"])
        texts = [str(block).replace("\r\n", "\n") for block in page_entry.get("blocks") or []]
        texts = [block for block in texts if block.strip()]
        assembled: List[Dict[str, Any]] = []

        def flush_into_paragraph(block_text: str) -> None:
            kind = _block_kind(block_text)
            if assembled and kind == "text" and assembled[-1]["kind"] == "text":
                previous = assembled[-1]
                if previous["text"].endswith("-") and block_text[:1].islower():
                    # Re-join a word hyphenated across a line break.
                    previous["text"] = previous["text"][:-1] + block_text
                else:
                    previous["text"] = previous["text"] + " " + block_text
                previous["lines"] += 1
                previous["source_lines"].append(block_text)
            else:
                entry: Dict[str, Any] = {"text": block_text, "kind": kind, "lines": 1, "source_lines": [block_text]}
                if kind == "caption":
                    reference = caption_ref(block_text)
                    if reference:
                        entry["caption"] = reference
                assembled.append(entry)

        for block in texts:
            flush_into_paragraph(block.strip("\n"))

        page_parts: List[str] = []
        cursor = 0
        page_blocks: List[Dict[str, Any]] = []
        for index, entry in enumerate(assembled):
            block_id = "p%db%03d" % (number, index + 1)
            cleaned = entry["text"]
            start = cursor
            page_parts.append(cleaned)
            cursor += len(cleaned)
            end = cursor
            page_parts.append("\n")
            cursor += 1
            record = {
                "block_id": block_id,
                "page": number,
                "index": index + 1,
                "start": start,
                "end": end,
                "text": cleaned,
                "kind": entry["kind"],
                "lines": entry["lines"],
                "source_lines": entry.get("source_lines", [cleaned]),
            }
            if entry.get("caption"):
                record["caption"] = entry["caption"]
            page_blocks.append(record)
        page_text = "".join(page_parts)

        # Section assignment: headings open sections, captions/text inherit the
        # last one.  Nothing is inferred across pages except the running section.
        for block in page_blocks:
            if block["kind"] == "heading":
                result = heading_level(block["text"])
                if result:
                    level, title = result
                    current_section = {
                        "section_id": "sec-%04d" % (len(sections) + 1),
                        "title": title,
                        "level": level,
                        "page": number,
                        "block_id": block["block_id"],
                        "start": block["start"],
                    }
                    sections.append(current_section)
            block["section"] = current_section["title"] if current_section else ""
            block["section_id"] = current_section["section_id"] if current_section else ""

        pages_rows.append({"page": number, "text": page_text, "chars": len(page_text), "blocks": len(page_blocks)})
        blocks_rows.extend(page_blocks)

    meta = {
        "source": source,
        "warnings": warnings or [],
        "pages": len(pages_rows),
        "blocks": len(blocks_rows),
        "chars": sum(row["chars"] for row in pages_rows),
        "sections": len(sections),
        "generated_at_utc": __import__("nanopub_core").now_iso(),
    }
    return {"pages": pages_rows, "blocks": blocks_rows, "sections": sections, "meta": meta}


# --------------------------------------------------------------------------- #
# Backends
# --------------------------------------------------------------------------- #


def _backend_pypdf(pdf_path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    from pypdf import PdfReader  # type: ignore

    reader = PdfReader(str(pdf_path))
    pages = []
    warnings: List[str] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as error:  # pragma: no cover - library specific
            warnings.append("page %d text extraction failed: %s" % (index, error))
            text = ""
        blocks = [line for line in text.split("\n") if line.strip()]
        pages.append({"page": index, "blocks": blocks})
    return pages, warnings


def _backend_pymupdf(pdf_path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    import fitz  # type: ignore

    document = fitz.open(str(pdf_path))
    pages = []
    warnings: List[str] = []
    for index in range(document.page_count):
        page = document.load_page(index)
        blocks = [block[4] for block in page.get_text("blocks") if block[4].strip()]
        pages.append({"page": index + 1, "blocks": blocks})
    return pages, warnings


def _backend_pdftotext(pdf_path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    binary = shutil.which("pdftotext")
    if not binary:
        raise RuntimeError("pdftotext not on PATH")
    out_txt = pdf_path.with_suffix(".pdftotext.txt")
    proc = subprocess.run([binary, "-layout", str(pdf_path), str(out_txt)], capture_output=True)
    if proc.returncode != 0 or not out_txt.exists():
        raise RuntimeError("pdftotext failed: %s" % proc.stderr.decode("utf-8", "replace")[:400])
    raw = out_txt.read_text(encoding="utf-8", errors="replace")
    pages = []
    for index, chunk in enumerate(raw.split("\f"), start=1):
        blocks = [line for line in chunk.split("\n") if line.strip()]
        pages.append({"page": index, "blocks": blocks})
    return pages, []


def _backend_builtin(pdf_path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Minimal text extractor: FlateDecode streams, Tj/TJ text operators.

    It understands ToUnicode CMaps so CID-keyed papers come out readable.  It
    intentionally does not reconstruct columns or tables; the warning list says
    so, and the reviewer can re-run with a stronger backend.
    """
    raw = pdf_path.read_bytes()
    warnings = ["builtin extractor: no column/table reconstruction"]
    objects: Dict[int, bytes] = {}
    for match in re.finditer(rb"(\d+)\s+(\d+)\s+obj(.*?)endobj", raw, re.DOTALL):
        objects[int(match.group(1))] = match.group(3)

    def stream_of(body: bytes) -> Optional[bytes]:
        marker = body.find(b"stream")
        if marker < 0:
            return None
        start = marker + len(b"stream")
        if body[start:start + 2] == b"\r\n":
            start += 2
        elif body[start:start + 1] in (b"\n", b"\r"):
            start += 1
        end = body.rfind(b"endstream")
        if end < 0:
            return None
        data = body[start:end]
        if b"FlateDecode" in body[:marker]:
            try:
                data = zlib.decompress(data)
            except zlib.error:
                try:
                    data = zlib.decompress(data.strip())
                except zlib.error:
                    return None
        return data

    # Collect page objects in document order via the /Pages tree when possible.
    page_bodies: List[bytes] = []
    pages_root = re.search(rb"/Type\s*/Pages(?!\w)", raw)
    kids = re.findall(rb"/Type\s*/Page(?!s)(?!\w)", raw)
    if kids:
        for match in re.finditer(rb"(\d+)\s+(\d+)\s+obj\s*(<<.*?/Type\s*/Page(?!s)(?!\w).*?>>)\s*(?:stream|endobj)", raw, re.DOTALL):
            page_bodies.append(match.group(3))
    if not page_bodies:
        page_bodies = [body for body in objects.values() if re.search(rb"/Type\s*/Page(?!s)(?!\w)", body)]

    # Global ToUnicode map (good enough for single-font papers; multi-font
    # papers fall back to the literal bytes).
    tounicode: Dict[int, str] = {}
    for body in objects.values():
        if b"/ToUnicode" in body:
            continue
    for match in re.finditer(rb"/ToUnicode\s+(\d+)\s+0\s+R", raw):
        target = int(match.group(1))
        body = objects.get(target)
        if not body:
            continue
        data = stream_of(body)
        if not data:
            continue
        tounicode.update(_parse_cmap(data))

    def decode_text(data: bytes) -> str:
        pieces: List[str] = []
        for text_match in re.finditer(rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>", data):
            token = text_match.group(0)
            if token.startswith(b"<"):
                hexdigits = re.sub(rb"\s+", b"", token[1:-1])
                if len(hexdigits) % 2:
                    hexdigits += b"0"
                sequence = bytes.fromhex(hexdigits.decode("ascii"))
            else:
                sequence = _unescape_pdf_string(token[1:-1])
            for byte in sequence:
                pieces.append(tounicode.get(byte, chr(byte) if 32 <= byte < 127 else ""))
        return "".join(pieces)

    pages = []
    for index, body in enumerate(page_bodies, start=1):
        contents = infer_contents(body, objects, stream_of)
        text = "\n".join(decode_text(chunk) for chunk in contents)
        blocks = [line for line in text.split("\n") if line.strip()]
        pages.append({"page": index, "blocks": blocks})
    if not pages:
        warnings.append("builtin extractor found no page objects")
    return pages, warnings


def _unescape_pdf_string(data: bytes) -> bytes:
    out = bytearray()
    index = 0
    while index < len(data):
        byte = data[index]
        if byte == 0x5C and index + 1 < len(data):
            nxt = data[index + 1]
            mapping = {0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}
            if nxt in mapping:
                out.append(mapping[nxt])
                index += 2
                continue
            if 0x30 <= nxt <= 0x37:
                octal = data[index + 1:index + 4]
                digits = b""
                for char in octal:
                    if 0x30 <= char <= 0x37:
                        digits += bytes([char])
                    else:
                        break
                out.append(int(digits, 8) & 0xFF)
                index += 1 + len(digits)
                continue
            if nxt in (0x0A, 0x0D):
                index += 2
                continue
            out.append(nxt)
            index += 2
            continue
        out.append(byte)
        index += 1
    return bytes(out)


def _parse_cmap(data: bytes) -> Dict[int, str]:
    mapping: Dict[int, str] = {}
    for match in re.finditer(rb"beginbfchar(.*?)endbfchar", data, re.DOTALL):
        for pair in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", match.group(1)):
            source = int(pair.group(1), 16)
            target = bytes.fromhex(pair.group(2).decode("ascii"))
            mapping[source] = target.decode("utf-16-be", "ignore")
    for match in re.finditer(rb"beginbfrange(.*?)endbfrange", data, re.DOTALL):
        for entry in re.finditer(
            rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[(.*?)\])",
            match.group(1),
            re.DOTALL,
        ):
            start = int(entry.group(1), 16)
            end = int(entry.group(2), 16)
            if entry.group(3):
                base = bytes.fromhex(entry.group(3).decode("ascii"))
                base_char = base.decode("utf-16-be", "ignore")
                if base_char:
                    for offset in range(0, min(end - start, 400) + 1):
                        mapping[start + offset] = chr(ord(base_char[-1]) + offset)
            elif entry.group(4):
                targets = re.findall(rb"<([0-9A-Fa-f]+)>", entry.group(4))
                for offset, target in enumerate(targets):
                    mapping[start + offset] = bytes.fromhex(target.decode("ascii")).decode("utf-16-be", "ignore")
    return mapping


def infer_contents(page_body: bytes, objects: Dict[int, bytes], stream_of) -> List[bytes]:
    contents: List[bytes] = []
    direct = re.search(rb"/Contents\s+(\d+)\s+0\s+R", page_body)
    if direct:
        body = objects.get(int(direct.group(1)))
        if body:
            data = stream_of(body)
            if data:
                contents.append(data)
    else:
        array = re.search(rb"/Contents\s*\[(.*?)\]", page_body, re.DOTALL)
        if array:
            for reference in re.finditer(rb"(\d+)\s+0\s+R", array.group(1)):
                body = objects.get(int(reference.group(1)))
                if body:
                    data = stream_of(body)
                    if data:
                        contents.append(data)
    return contents


BACKENDS = {
    "pymupdf": _backend_pymupdf,
    "pypdf": _backend_pypdf,
    "pypdf2": None,
    "pdftotext": _backend_pdftotext,
    "builtin": _backend_builtin,
}


def _load_pypdf2(pdf_path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    from PyPDF2 import PdfReader  # type: ignore

    reader = PdfReader(str(pdf_path))
    pages = []
    warnings: List[str] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as error:  # pragma: no cover
            warnings.append("page %d text extraction failed: %s" % (index, error))
            text = ""
        blocks = [line for line in text.split("\n") if line.strip()]
        pages.append({"page": index, "blocks": blocks})
    return pages, warnings


def extract_pdf(pdf_path: Path, backend: str = "auto") -> Dict[str, Any]:
    """Run one backend (or the first that works) and return the document model."""
    order = [backend] if backend != "auto" else ["pymupdf", "pypdf", "pypdf2", "pdftotext", "builtin"]
    attempts: List[Dict[str, str]] = []
    empty_pages = []
    for name in order:
        try:
            if name == "pypdf2":
                pages, warnings = _load_pypdf2(pdf_path)
            else:
                pages, warnings = BACKENDS[name](pdf_path)  # type: ignore[misc]
        except Exception as error:
            attempts.append({"backend": name, "status": "failed", "detail": "%s: %s" % (type(error).__name__, error)})
            continue
        if not any(page.get("blocks") for page in pages):
            if len(pages) > len(empty_pages):
                empty_pages = pages
            attempts.append({"backend": name, "status": "empty", "detail": "no text layer recovered"})
            continue
        document = build_document(pages, source="pdf:" + name, warnings=warnings)
        document["meta"]["backend"] = name
        document["meta"]["backend_attempts"] = attempts + [{"backend": name, "status": "ok", "detail": ""}]
        return document
    document = build_document(empty_pages, source="unavailable", warnings=["no PDF text backend produced text"])
    document["meta"]["backend"] = "none"
    document["meta"]["backend_attempts"] = attempts
    return document


def extract_text_file(path: Path) -> Dict[str, Any]:
    """Index a supplied UTF-8 excerpt or table as logical lines, preserving offsets."""
    text = path.read_text(encoding="utf-8-sig")
    blocks = []
    offset = 0
    section = ""
    for line_number, line in enumerate(text.splitlines(keepends=True), 1):
        content = line.rstrip("\r\n")
        if content.strip():
            kind = _block_kind(content)
            if kind == "heading":
                section = content.strip("# ")
            blocks.append({"page": 1, "block_id": f"line-{line_number}", "start": offset,
                           "end": offset + len(content), "text": content, "kind": kind,
                           "section": section, "source_lines": [content]})
        offset += len(line)
    return {"pages": [{"page": 1, "text": text, "chars": len(text), "blocks": len(blocks)}],
            "blocks": blocks, "sections": [],
            "meta": {"backend": "text", "source": "original UTF-8 text", "pages": 1,
                     "blocks": len(blocks), "chars": len(text), "warnings": []}}


# --------------------------------------------------------------------------- #
# Metadata
# --------------------------------------------------------------------------- #

_ARXIV_RE = re.compile(r"arXiv:\s*(\d{4}\.\d{4,5})(v\d+)?", re.IGNORECASE)
_ARXIV_URL_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.IGNORECASE)
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


def detect_metadata(pages: List[Dict[str, Any]], blocks: List[Dict[str, Any]], pdf_path: Path) -> Dict[str, Any]:
    first_page_text = " ".join(row["text"] for row in pages[:1])
    all_text = " ".join(row["text"] for row in pages[:2])

    identifier = ""
    version = ""
    arxiv = _ARXIV_RE.search(first_page_text) or _ARXIV_URL_RE.search(first_page_text)
    if arxiv:
        identifier = "arXiv:%s%s" % (arxiv.group(1), arxiv.group(2) or "")
        version = (arxiv.group(2) or "").lstrip("v")
    if not identifier:
        doi = _DOI_RE.search(first_page_text)
        if doi:
            identifier = "DOI:%s" % doi.group(0)

    year = None
    if arxiv:
        prefix = arxiv.group(1)[:2]
        year = 2000 + int(prefix) if int(prefix) < 90 else 1900 + int(prefix)
    else:
        years = [int(match.group(0)) for match in _YEAR_RE.finditer(first_page_text)]
        years = [value for value in years if 1990 <= value <= 2100]
        year = max(years) if years else None

    lines: List[str] = []
    for block in blocks:
        if block["page"] != 1:
            continue
        for line in block.get("source_lines") or [block["text"]]:
            if line.strip():
                lines.append(line.strip())
        if len(lines) > 30:
            break

    title = ""
    title_index = -1
    for index, candidate in enumerate(lines[:16]):
        if _is_affiliation_line(candidate) or _is_author_line(candidate):
            continue
        if _is_title_like(candidate) and not _is_author_line(candidate):
            title = candidate
            title_index = index
            break

    authors: List[str] = []
    if title_index >= 0:
        for candidate in lines[title_index + 1: title_index + 6]:
            if candidate == title or _is_affiliation_line(candidate):
                continue
            if _looks_like_names(candidate):
                authors = _split_authors(candidate)
                if authors:
                    break

    return {
        "paper_id": pdf_path.stem,
        "title": title,
        "authors": authors,
        "year": year,
        "identifier": identifier,
        "version": version,
        "pdf_path": pdf_path.name,
        "pdf_sha256": sha256_file(pdf_path),
        "pages": len(pages),
        "extracted_chars": sum(row["chars"] for row in pages),
        "metadata_source": "first-page heuristics",
        "warnings": [warning for warning in ["authors not detected; fill manually"] if title and not authors],
    }


_TITLE_STOPWORDS = {
    "arxiv", "doi", "preprint", "copyright", "proceedings", "conference",
    "abstract", "keywords", "introduction", "university", "department",
    "institute", "laboratory", "school", "college", "faculty", "email",
}


def _is_title_like(text: str) -> bool:
    cleaned = normalize_text(text)
    if not cleaned:
        return False
    lowered = cleaned.lower()
    if any(marker in lowered for marker in ("arxiv", "doi:", "http://", "https://", "copyright", "\u00a9")):
        return False
    if any(marker in lowered for marker in ("@", "university", "department", "institute", "laboratory", "abstract", "keywords")):
        return False
    if caption_ref(cleaned) or heading_level(cleaned):
        return False
    if not (12 <= len(cleaned) <= 220):
        return False
    words = cleaned.split()
    if not (2 <= len(words) <= 24):
        return False
    # A title usually has a colon or a high proportion of capitalised words.
    if ":" in cleaned:
        return True
    capitalised = sum(1 for word in words if word[:1].isupper())
    return capitalised >= max(2, int(0.45 * len(words)))


def _is_affiliation_line(text: str) -> bool:
    lowered = normalize_text(text).lower()
    return any(
        marker in lowered
        for marker in ("university", "department", "institute", "laboratory", "school", "college", "research", "@", "inc.", "corp")
    )


def _looks_like_names(text: str) -> bool:
    cleaned = normalize_text(text)
    if "@" in cleaned or len(cleaned) > 200:
        return False
    words = [word for word in re.split(r"[\s,]+", cleaned) if word]
    if len(words) < 2:
        return False
    name_words = [word for word in words if word[:1].isupper() or re.search(r"\d|\*|\u2020", word)]
    return len(name_words) >= max(2, int(0.7 * len(words)))


def _is_author_line(text: str) -> bool:
    """True for a byline: several capitalised names with commas, digits or 'and'."""
    cleaned = normalize_text(text)
    if "@" in cleaned or _is_affiliation_line(cleaned):
        return False
    if len(cleaned) > 160 or len(cleaned.split()) > 30:
        return False
    has_separator = ("," in cleaned) or bool(re.search(r"\band\b", cleaned)) or bool(re.search(r"\d|\*|\u2020|\u2021", cleaned))
    return has_separator and _looks_like_names(cleaned)


def _split_authors(text: str) -> List[str]:
    cleaned = re.sub(r"[\*\u2020\u2021\u00b9\u00b2\u00b3\d]", " ", text)
    cleaned = re.sub(r"\s+and\s+", ", ", cleaned)
    parts = [re.sub(r"\s+", " ", part).strip(" ,;") for part in cleaned.split(",")]
    out = []
    for part in parts:
        # Drop footnote markers of any codepoint and any non-name character.
        part = re.sub(r"[^\w\s.'\-]", " ", part)
        part = re.sub(r"\s+", " ", part).strip(" .'-")
        if not part:
            continue
        words = part.split()
        if 1 <= len(words) <= 4 and part[:1].isupper() and not any(char in part.lower() for char in ("@", "university", "department")):
            out.append(part)
    return out


# --------------------------------------------------------------------------- #
# Ingest from platform tool records
# --------------------------------------------------------------------------- #


def ingest_records(records_path: Path, pdf_path: Optional[Path], work: Path) -> Dict[str, Any]:
    """Build the document model from platform/OCR records.

    Accepted shapes per line: ``{"page": 1, "text": "..."}`` for whole pages, or
    ``{"page": 1, "text": "...", "kind": "text"}`` for blocks.  A ``kind`` of
    ``page`` (or absent ``kind`` with multi-sentence long text) is treated as a
    page block list split on newlines.
    """
    rows = []
    with open(records_path, "r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    if not rows:
        raise SystemExit("no records parsed from %s" % records_path)

    by_page: Dict[int, List[str]] = {}
    whole_pages: Dict[int, str] = {}
    for row in rows:
        page = int(row.get("page") or row.get("page_number") or 0)
        text = row.get("text") or row.get("content") or ""
        if not text.strip():
            continue
        kind = (row.get("kind") or "").lower()
        if kind in ("page", "page_text") or (not kind and len(text) > 800 and "\n" in text):
            whole_pages[page] = whole_pages.get(page, "") + ("\n" if page in whole_pages else "") + text
        else:
            by_page.setdefault(page, []).append(text)

    pages: List[Dict[str, Any]] = []
    for page in sorted(set(whole_pages) | set(by_page)):
        if page in whole_pages:
            blocks = [line for line in whole_pages[page].split("\n") if line.strip()]
            blocks.extend(by_page.get(page, []))
        else:
            blocks = by_page[page]
        pages.append({"page": page, "blocks": blocks})

    document = build_document(pages, source="ingest:%s" % records_path.name, warnings=["text supplied by an external tool"])
    document["meta"]["backend"] = "ingest"
    if pdf_path and pdf_path.exists():
        document["meta"]["pdf_sha256"] = sha256_file(pdf_path)
    return document


def save_document(document: Dict[str, Any], work: Path, pdf_path: Path) -> None:
    write_jsonl(work / "pages.jsonl", document["pages"])
    write_jsonl(work / "blocks.jsonl", document["blocks"])
    write_json(work / "sections.json", {"sections": document["sections"], "source": document["meta"]["source"]})
    meta = detect_metadata(document["pages"], document["blocks"], pdf_path) if pdf_path.exists() else {}
    document["meta"].update({"pdf": pdf_path.name})
    if meta:
        source_format = pdf_path.suffix.lstrip(".").lower()
        meta.update({"source_file": pdf_path.name, "source_format": source_format,
                     "source_sha256": meta["pdf_sha256"]})
        if source_format != "pdf":
            meta["pdf_sha256"] = ""
        meta.update({"backend": document["meta"].get("backend"), "warnings": meta.get("warnings", []) + document["meta"].get("warnings", [])})
        write_json(work / "doc_meta.json", meta)
    write_json(work / "extract_report.json", document["meta"])


def load_pages(work: Path) -> List[Dict[str, Any]]:
    return [row for row in read_jsonl(work / "pages.jsonl")]


def load_blocks(work: Path) -> List[Dict[str, Any]]:
    return [row for row in read_jsonl(work / "blocks.jsonl")]


def page_index(work: Path) -> Dict[int, str]:
    return {int(row["page"]): row["text"] for row in load_pages(work)}


def candidate_units(work: Path) -> List[Dict[str, Any]]:
    """Sentence units with absolute page offsets, ready for evidence binding."""
    units: List[Dict[str, Any]] = []
    pages = load_pages(work)
    blocks = load_blocks(work)
    page_text = {int(row["page"]): row["text"] for row in pages}
    for block in blocks:
        if block["kind"] in ("empty",):
            continue
        text = page_text[block["page"]]
        block_start = int(block["start"])
        block_end = int(block["end"])
        fragment = text[block_start:block_end]
        for start, end in __import__("nanopub_core").sentence_spans(fragment):
            absolute_start = block_start + start
            absolute_end = block_start + end
            quote = text[absolute_start:absolute_end]
            units.append(
                {
                    "unit_id": "%s:%d" % (block["block_id"], absolute_start),
                    "block_id": block["block_id"],
                    "page": block["page"],
                    "start": absolute_start,
                    "end": absolute_end,
                    "text": quote,
                    "kind": block["kind"],
                    "section": block.get("section", ""),
                    "caption": block.get("caption"),
                }
            )
    return units


def main(argv: Optional[List[str]] = None) -> int:  # pragma: no cover - thin CLI
    import argparse

    parser = argparse.ArgumentParser(description="Extract text from a PDF and print a summary")
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--backend", default="auto")
    args = parser.parse_args(argv)

    pdf_path = Path(args.pdf)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    document = extract_pdf(pdf_path, args.backend)
    save_document(document, work, pdf_path)
    print(json.dumps(document["meta"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
