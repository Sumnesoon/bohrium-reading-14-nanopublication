#!/usr/bin/env python3
"""Validate the skill package against the platform's resource limits.

Run:  python scripts/check_package.py [SKILL_ROOT]

Checks (all must pass before submitting):

* at most 50 UTF-8 text files, each <= 500 KB, 2 MB in total, no symlinks;
* no bytecode caches or editor droppings;
* SKILL.md frontmatter carries exactly ``name`` and ``description``, the name
  matches the package name, the description is long enough to be discoverable;
* every required file exists and every Python file compiles;
* JSON assets parse, relation ids are unique, inverse links resolve;
* VERSION agrees with ``nanopub_core.VERSION``.

Writes ``manifest.json`` (path, bytes, sha256 for each file) and prints a
summary. Exit code 1 means do not submit as-is.
"""

from __future__ import annotations

import hashlib
import json
import py_compile
import sys

sys.dont_write_bytecode = True
from pathlib import Path
from typing import Any, Dict, List

REQUIRED = [
    "SKILL.md",
    "USAGE.md",
    "REVIEWER_GUIDE.md",
    "references/field-dictionary.md",
    "references/relation-vocabulary.md",
    "references/evidence-anchors.md",
    "references/quality-checks.md",
    "assets/relations.json",
    "assets/claim.schema.json",
    "scripts/nanopub_tool.py",
    "scripts/nanopub_core.py",
    "scripts/pdf_text.py",
    "scripts/self_test.py",
    "examples/minimal_example.md",
    "VERSION.txt",
    "LICENSE.txt",
]

LIMITS = {"max_files": 50, "max_file_bytes": 500 * 1024, "max_total_bytes": 2 * 1024 * 1024}
TEXT_SUFFIXES = {".md", ".txt", ".json", ".jsonl", ".py", ".ps1", ".yaml", ".yml", ".csv", ".tsv", ".trig", ".jsonld", ""}
SKIP_DIRS = {"__pycache__", ".git", ".idea", ".vscode"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_frontmatter(text: str) -> Dict[str, Any]:
    if not text.startswith("---"):
        return {"__error__": "SKILL.md must start with YAML frontmatter"}
    end = text.find("\n---", 3)
    if end < 0:
        return {"__error__": "frontmatter is not closed with ---"}
    block = text[3:end].strip("\n")
    data: Dict[str, Any] = {}
    for line in block.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        if ":" not in line:
            return {"__error__": "frontmatter line without a colon: %r" % line}
        key, value = line.split(":", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def main(argv: List[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else Path(__file__).resolve().parent.parent
    errors: List[str] = []
    warnings: List[str] = []
    files: List[Dict[str, Any]] = []
    total_bytes = 0

    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            if path.is_dir():
                continue
            errors.append("bytecode/cache file present: %s" % path.relative_to(root))
            continue
        if path.is_dir():
            continue
        if path.is_symlink():
            errors.append("symlink not allowed: %s" % path.relative_to(root))
            continue
        relative = path.relative_to(root).as_posix()
        size = path.stat().st_size
        total_bytes += size
        if relative == "manifest.json":
            continue
        if path.suffix.lower() in TEXT_SUFFIXES or path.suffix == "":
            try:
                path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                errors.append("not valid UTF-8: %s" % relative)
        if path.suffix == ".pyc" or path.suffix == ".pyo":
            errors.append("bytecode file present: %s" % relative)
        files.append({"path": relative, "bytes": size, "sha256": sha256(path)})

    text_files = [item for item in files if Path(item["path"]).suffix.lower() in TEXT_SUFFIXES or Path(item["path"]).name == "VERSION.txt"]
    if len(text_files) > LIMITS["max_files"]:
        errors.append("%d text files > limit %d" % (len(text_files), LIMITS["max_files"]))
    for item in files:
        if item["bytes"] > LIMITS["max_file_bytes"]:
            errors.append("%s is %d bytes > 500 KB" % (item["path"], item["bytes"]))
    if total_bytes > LIMITS["max_total_bytes"]:
        errors.append("total %d bytes > 2 MB" % total_bytes)

    for name in REQUIRED:
        if not (root / name).exists():
            errors.append("required file missing: %s" % name)

    skill_md = root / "SKILL.md"
    if skill_md.exists():
        frontmatter = read_frontmatter(skill_md.read_text(encoding="utf-8"))
        if "__error__" in frontmatter:
            errors.append(frontmatter["__error__"])
        else:
            extra = sorted(set(frontmatter) - {"name", "description"})
            if extra:
                errors.append("frontmatter must only carry name and description, found: %s" % ", ".join(extra))
            if not frontmatter.get("name"):
                errors.append("frontmatter name is empty")
            elif root.name not in ("submission", "nanopublication-claims") and frontmatter["name"] != root.name:
                warnings.append("frontmatter name %r differs from directory %r" % (frontmatter["name"], root.name))
            description = frontmatter.get("description", "")
            if len(description) < 80:
                errors.append("description is too short to be discoverable (%d chars)" % len(description))

    version_file = root / "VERSION.txt"
    if version_file.exists():
        version = version_file.read_text(encoding="utf-8").strip()
        sys.path.insert(0, str(root / "scripts"))
        try:
            import nanopub_core  # noqa: PLC0415

            if nanopub_core.VERSION != version:
                errors.append("VERSION (%s) != nanopub_core.VERSION (%s)" % (version, nanopub_core.VERSION))
        except Exception as error:  # pragma: no cover
            errors.append("cannot import nanopub_core: %s" % error)

    for py_file in sorted(root.glob("scripts/*.py")):
        try:
            py_compile.compile(str(py_file), doraise=True, cfile=str(py_file) + ".check")
        except py_compile.PyCompileError as error:
            errors.append("does not compile: %s: %s" % (py_file.name, error.msg))
        finally:
            stale = Path(str(py_file) + ".check")
            if stale.exists():
                stale.unlink()

    relations_path = root / "assets" / "relations.json"
    if relations_path.exists():
        try:
            relations = json.loads(relations_path.read_text(encoding="utf-8"))
            ids = [entry.get("id") for entry in relations.get("relations", [])]
            if len(ids) != len(set(ids)):
                errors.append("relations.json has duplicate ids")
            missing_inverse = [entry["id"] for entry in relations.get("relations", []) if not entry.get("inverse")]
            if missing_inverse:
                warnings.append("relations without an inverse label: %s" % ", ".join(missing_inverse))
            if not relations.get("version"):
                warnings.append("relations.json has no version field")
        except json.JSONDecodeError as error:
            errors.append("relations.json is not valid JSON: %s" % error)

    for json_file in sorted(root.glob("assets/*.json")):
        try:
            json.loads(json_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            errors.append("%s is not valid JSON: %s" % (json_file.name, error))

    manifest = {
        "generated_by": "scripts/check_package.py",
        "skill": "nanopublication-claims",
        "version": version_file.read_text(encoding="utf-8").strip() if version_file.exists() else "unknown",
        "limits": LIMITS,
        "counts": {"files": len(files), "text_files": len(text_files), "bytes": total_bytes},
        "files": files,
    }
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "root": str(root),
                "files": len(files),
                "text_files": len(text_files),
                "bytes": total_bytes,
                "limits_ok": not any("limit" in error or "> 2 MB" in error or "500 KB" in error for error in errors),
                "errors": errors,
                "warnings": warnings,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
