#!/usr/bin/env python3
"""Reproduce the skill package checks inside the submission bundle.

The entrypoint of this bundle is not a paper experiment: the artifact under
review is the Skill itself.  ``src/reproduce.py`` therefore:

1. reads ``manifest.json`` (path, byte size and sha256 for every skill file);
2. re-hashes every file and reports integrity drift, if any;
3. runs ``scripts/self_test.py`` (50 dependency-free checks on synthetic
   fixtures) in a temporary directory so the bundle is not mutated;
4. runs ``scripts/check_package.py`` to re-assert the platform resource limits;
5. writes ``results/selfcheck.json`` and streams a human-readable log.

Exit code 0 only when integrity, self-test and package limits all pass.
No network, no third-party packages, no paper content.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    started = time.time()
    checks: dict = {}

    manifest_path = ROOT / "manifest.json"
    if not manifest_path.exists():
        print("FATAL: manifest.json missing at bundle root")
        return 2
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    missing = []
    drifted = []
    verified = 0
    for entry in manifest.get("files", []):
        path = ROOT / entry["path"]
        if not path.exists():
            missing.append(entry["path"])
            continue
        if path.stat().st_size != entry["bytes"] or sha256(path) != entry["sha256"]:
            drifted.append(entry["path"])
        else:
            verified += 1
    checks["integrity"] = {
        "files_verified": verified,
        "missing": missing,
        "drifted": drifted,
        "ok": not missing and not drifted,
    }
    print("integrity: %d files verified, %d missing, %d drifted" % (verified, len(missing), len(drifted)))

    # Self-test runs in a temp copy: the bundle stays byte-identical.
    with tempfile.TemporaryDirectory(prefix="np-reproduce-") as tmp:
        tmp_root = Path(tmp) / "skill"
        tmp_root.mkdir()
        skip_top = {"results", "trace", "src", "__pycache__", ".git"}
        for entry in sorted(ROOT.iterdir()):
            if entry.name in skip_top or entry.suffix in (".pyc", ".zip"):
                continue
            target = tmp_root / entry.name
            if entry.is_dir():
                import shutil

                shutil.copytree(entry, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            elif entry.is_file():
                target.write_bytes(entry.read_bytes())

        self_test = subprocess.run(
            [sys.executable, str(tmp_root / "scripts" / "self_test.py")],
            capture_output=True,
            text=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
        )
        print(self_test.stdout.strip()[-2000:])
        if self_test.stderr.strip():
            print("self_test stderr: %s" % self_test.stderr.strip()[-800:])
        try:
            test_report = json.loads(self_test.stdout)
        except json.JSONDecodeError:
            test_report = {"raw": self_test.stdout[-2000:], "failed": -1}
        checks["self_test"] = {
            "returncode": self_test.returncode,
            "checks": test_report.get("checks"),
            "passed": test_report.get("passed"),
            "failed": test_report.get("failed"),
            "failures": test_report.get("failures", []),
            "ok": self_test.returncode == 0 and test_report.get("failed") == 0,
        }

        package = subprocess.run(
            [sys.executable, str(tmp_root / "scripts" / "check_package.py"), str(tmp_root)],
            capture_output=True,
            text=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
        )
        print(package.stdout.strip()[-2000:])
        try:
            package_report = json.loads(package.stdout)
        except json.JSONDecodeError:
            package_report = {"raw": package.stdout[-2000:], "errors": ["unparsable output"]}
        checks["package_limits"] = {
            "returncode": package.returncode,
            "files": package_report.get("files"),
            "text_files": package_report.get("text_files"),
            "bytes": package_report.get("bytes"),
            "errors": package_report.get("errors", []),
            "ok": package.returncode == 0,
        }

    wall = round(time.time() - started, 2)
    ok = all(section.get("ok") for section in checks.values())
    report = {
        "skill": manifest.get("skill"),
        "version": manifest.get("version"),
        "python": sys.version.split()[0],
        "ran_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started)),
        "wall_time_s": wall,
        "ok": ok,
        "checks": checks,
        "note": "Deterministic package/regression check of the Skill itself. No paper content and no official case output is produced by this entrypoint.",
    }
    (RESULTS / "selfcheck.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    skill_manifest = {
        "generated_at_utc": report["ran_at"],
        "skill": manifest.get("skill"),
        "version": manifest.get("version"),
        "counts": manifest.get("counts"),
        "limits": manifest.get("limits"),
        "files": [{"path": entry["path"], "bytes": entry["bytes"], "sha256": entry["sha256"]} for entry in manifest.get("files", [])],
        "integrity": checks["integrity"],
    }
    (RESULTS / "skill_manifest.json").write_text(json.dumps(skill_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("wrote results/selfcheck.json (ok=%s) and results/skill_manifest.json in %.2fs" % (ok, wall))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
