"""Batch redaction from a local JSON manifest with per-job audit reports.

Paths are resolved relative to the manifest directory. The report omits
literal search terms to avoid introducing them into an additional artifact.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pymupdf

from . import pdf


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_manifest(
    manifest: Path,
    *,
    report_path: Path | None = None,
    overwrite: bool = False,
) -> dict:
    if not manifest.is_file():
        raise pdf.PDFError(f"Manifest does not exist: {manifest}")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise pdf.PDFError(f"Cannot read manifest JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != 1:
        raise pdf.PDFError("Manifest must be an object with version: 1.")
    jobs = data.get("jobs")
    if not isinstance(jobs, list) or not jobs:
        raise pdf.PDFError("Manifest must contain a nonempty jobs array.")
    base = manifest.resolve().parent
    if report_path is None:
        report_path = Path.cwd() / ".workspace" / "reports" / f"{manifest.stem}-report.json"
    report_path = report_path.resolve()
    if report_path.exists() and not overwrite:
        raise pdf.PDFError("Report already exists; pass --overwrite to replace it.")
    planned: set[Path] = set()
    parsed = []
    for number, job in enumerate(jobs, start=1):
        if not isinstance(job, dict):
            raise pdf.PDFError(f"Job {number} must be a JSON object.")
        source = job.get("input")
        terms = job.get("text")
        if not isinstance(source, str) or not source:
            raise pdf.PDFError(f"Job {number}: input must be a path string.")
        if not isinstance(terms, list) or not terms or not all(
            isinstance(term, str) and term.strip() for term in terms
        ):
            raise pdf.PDFError(f"Job {number}: text must be a nonempty string array.")
        input_path = (base / source).resolve()
        destination = job.get("output")
        if destination is not None and (not isinstance(destination, str) or not destination):
            raise pdf.PDFError(f"Job {number}: output must be a path string.")
        output_path = (
            (base / destination).resolve() if destination
            else (Path.cwd() / ".workspace" / "outputs"
                  / f"{input_path.stem}-redacted.pdf").resolve()
        )
        if output_path in planned or output_path == report_path:
            raise pdf.PDFError(f"Job {number}: duplicate output path.")
        planned.add(output_path)
        pages = job.get("pages", "all")
        mode = job.get("match_mode", "literal")
        case_sensitive = job.get("case_sensitive", False)
        transparent = job.get("transparent", False)
        if not isinstance(pages, str) or mode not in ("literal", "regex"):
            raise pdf.PDFError(f"Job {number}: invalid pages or match_mode.")
        if not isinstance(case_sensitive, bool) or not isinstance(transparent, bool):
            raise pdf.PDFError(f"Job {number}: case_sensitive and transparent must be boolean.")
        parsed.append({
            "input": input_path, "output": output_path, "text": terms,
            "pages": pages, "mode": mode, "case_sensitive": case_sensitive,
            "transparent": transparent,
        })
    started = datetime.now(timezone.utc).isoformat()
    records = []
    for job in parsed:
        item = {
            "input": str(job["input"]), "output": str(job["output"]),
            "pages": job["pages"], "match_mode": job["mode"],
            "case_sensitive": job["case_sensitive"], "term_count": len(job["text"]),
        }
        try:
            item["input_sha256"] = _sha256(job["input"])
            before_matches = pdf.search(
                job["input"], job["text"], pages=job["pages"],
                mode=job["mode"], case_sensitive=job["case_sensitive"]
            )
            item["matches_before"] = len(before_matches)
            job["output"].parent.mkdir(parents=True, exist_ok=True)
            item["redacted_rectangles"] = pdf.redact(
                job["input"], job["output"], job["text"],
                pages=job["pages"], mode=job["mode"],
                case_sensitive=job["case_sensitive"],
                transparent=job["transparent"], overwrite=overwrite,
            )
            item["output_sha256"] = _sha256(job["output"])
            check = pdf.validate(
                job["output"], job["text"], pages=job["pages"],
                mode=job["mode"], case_sensitive=job["case_sensitive"], audit=True
            )
            item["residual_matches"] = len(check["remaining_matches"])
            item["warnings"] = check["warnings"]
            item["status"] = "success" if check["valid"] else "failed_validation"
            if check["issues"]:
                item["errors"] = check["issues"]
        except (pdf.PDFError, OSError, ValueError, RuntimeError) as exc:
            item["status"] = "error"
            item["errors"] = [str(exc)]
        records.append(item)
    report = {
        "schema_version": 1,
        "manifest_sha256": _sha256(manifest),
        "tool": "pymupdf-cli",
        "pymupdf_version": getattr(pymupdf, "VersionBind", "unknown"),
        "started_utc": started,
        "completed_utc": datetime.now(timezone.utc).isoformat(),
        "jobs": records,
        "passed": all(item["status"] == "success" for item in records),
        "warning": "Only selectable text was checked. Manual visual and metadata review required.",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["report_path"] = str(report_path)
    return report
