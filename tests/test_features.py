"""Synthetic PDF tests for the expanded CLI."""
import json

import pymupdf
from typer.testing import CliRunner

from pymupdf_cli.cli import app
from pymupdf_cli.core.matching import pages_from_spec

runner = CliRunner()


def make_pdf(path, pages=2, with_attachment=False):
    with pymupdf.open() as doc:
        for index in range(pages):
            page = doc.new_page()
            page.insert_text((50, 100), "Example Name")
            page.insert_text((50, 130), f"Keep page {index + 1}")
        doc.set_metadata({"title": "Test metadata"})
        if with_attachment:
            doc.embfile_add("example.txt", b"attached data", filename="example.txt")
        doc.save(path)
    return path


def test_page_parser():
    assert pages_from_spec("1,3-4", 4) == [0, 2, 3]


def test_page_scoped_redaction(tmp_path):
    original = make_pdf(tmp_path / "original.pdf")
    result = tmp_path / "redacted.pdf"
    invocation = runner.invoke(
        app, ["redact", str(original), "--pages", "2", "--text", "Example Name",
              "--output", str(result)]
    )
    assert invocation.exit_code == 0, invocation.output
    with pymupdf.open(result) as doc:
        assert "Example Name" in doc[0].get_text()
        assert "Example Name" not in doc[1].get_text()


def test_case_sensitive_regex(tmp_path):
    source = make_pdf(tmp_path / "input.pdf", pages=1)
    found = runner.invoke(
        app, ["search", str(source), "--text", r"Example\s+Name",
              "--match-mode", "regex", "--case-sensitive", "--json"]
    )
    assert found.exit_code == 0, found.output
    assert len(json.loads(found.output)) == 1


def test_metadata_and_attachments(tmp_path):
    source = make_pdf(tmp_path / "with-attachment.pdf", pages=1, with_attachment=True)
    result = runner.invoke(app, ["inspect", str(source), "--json"])
    assert result.exit_code == 0, result.output
    doc = json.loads(result.output)
    assert doc["metadata"]["title"] == "Test metadata"
    assert doc["attachment_count"] == 1


def test_audit_warnings(tmp_path):
    source = make_pdf(tmp_path / "with-attachment.pdf", pages=1, with_attachment=True)
    result = runner.invoke(app, ["validate", str(source), "--audit", "--json"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["valid"]
    assert any("attachment" in text for text in report["warnings"])


def test_batch_reports_hashes_and_residuals(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = make_pdf(tmp_path / "input.pdf", pages=1)
    manifest = tmp_path / "batch.json"
    manifest.write_text(json.dumps({
        "version": 1,
        "jobs": [{"input": source.name, "text": ["Example Name"]}]
    }), encoding="utf-8")
    result = runner.invoke(app, ["batch", str(manifest)])
    assert result.exit_code == 0, result.output
    data = json.loads(
        (tmp_path / ".workspace/reports/batch-report.json").read_text(encoding="utf-8")
    )
    assert data["passed"]
    assert data["jobs"][0]["matches_before"] == 1
    assert data["jobs"][0]["residual_matches"] == 0
    assert len(data["jobs"][0]["output_sha256"]) == 64
    assert (tmp_path / ".workspace/outputs/input-redacted.pdf").exists()


def test_visual_comparison(tmp_path):
    original = make_pdf(tmp_path / "original.pdf", pages=1)
    changed = tmp_path / "changed.pdf"
    assert runner.invoke(
        app, ["redact", str(original), "--text", "Example Name",
              "--output", str(changed)]
    ).exit_code == 0
    result = runner.invoke(
        app, ["compare", str(original), str(changed),
              "--output-dir", str(tmp_path / "diffs")]
    )
    assert result.exit_code == 0, result.output
    info = json.loads((tmp_path / "diffs/comparison.json").read_text())
    assert info["pages"][0]["changed_pixels"] > 0
    assert (tmp_path / "diffs/page-001.png").is_file()
    for view in ("original", "modified", "difference"):
        assert (tmp_path / f"diffs/page-001-{view}.png").is_file()
        assert info["pages"][0]["views"][view] == f"page-001-{view}.png"
