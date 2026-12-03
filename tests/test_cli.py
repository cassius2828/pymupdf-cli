"""CLI integration tests against synthetic PDFs."""

import json

import pymupdf
from typer.testing import CliRunner

from pymupdf_cli.cli import app

runner = CliRunner()


def test_inspect(sample_pdf):
    result = runner.invoke(app, ["inspect", str(sample_pdf), "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["page_count"] == 1


def test_extract(sample_pdf):
    result = runner.invoke(app, ["extract", str(sample_pdf)])
    assert result.exit_code == 0, result.output
    assert "Example Name" in result.output


def test_search(sample_pdf):
    result = runner.invoke(app, ["search", str(sample_pdf), "--text", "Example Name", "--json"])
    assert result.exit_code == 0, result.output
    matches = json.loads(result.output)
    assert len(matches) == 1
    assert matches[0]["page"] == 1


def test_redact_removes_text_and_preserves_original(sample_pdf, tmp_path):
    target = tmp_path / "clean.pdf"
    result = runner.invoke(
        app,
        ["redact", str(sample_pdf), "--text", "Example Name", "--output", str(target)],
    )
    assert result.exit_code == 0, result.output
    with pymupdf.open(target) as doc:
        text = doc[0].get_text()
        assert "Example Name" not in text
        assert "Keep this sentence." in text
    with pymupdf.open(sample_pdf) as doc:
        assert "Example Name" in doc[0].get_text()


def test_redact_refuses_input_overwrite(sample_pdf):
    result = runner.invoke(
        app, ["redact", str(sample_pdf), "--text", "Example Name", "--output", str(sample_pdf)]
    )
    assert result.exit_code != 0


def test_redact_requires_matches(sample_pdf, tmp_path):
    target = tmp_path / "missing.pdf"
    result = runner.invoke(
        app, ["redact", str(sample_pdf), "--text", "Not present", "--output", str(target)]
    )
    assert result.exit_code != 0
    assert not target.exists()


def test_validate_detects_residual_text(sample_pdf, tmp_path):
    cleaned = tmp_path / "clean.pdf"
    assert runner.invoke(
        app, ["redact", str(sample_pdf), "--text", "Example Name", "--output", str(cleaned)]
    ).exit_code == 0
    passed = runner.invoke(app, ["validate", str(cleaned), "--text", "Example Name"])
    failed = runner.invoke(app, ["validate", str(sample_pdf), "--text", "Example Name"])
    assert passed.exit_code == 0
    assert failed.exit_code == 2
