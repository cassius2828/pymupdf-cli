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


def test_redact_default_workspace_output(sample_pdf, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["redact", str(sample_pdf), "--text", "Example Name"])
    assert result.exit_code == 0, result.output
    target = tmp_path / ".workspace" / "outputs" / "sample-redacted.pdf"
    assert target.exists()
    with pymupdf.open(target) as doc:
        assert "Example Name" not in doc[0].get_text()
    assert sample_pdf.exists()


def test_redact_custom_output_directory(sample_pdf, tmp_path):
    target_dir = tmp_path / "nested" / "redacted"
    result = runner.invoke(
        app,
        ["redact", str(sample_pdf), "--text", "Example Name", "--output-dir", str(target_dir)],
    )
    assert result.exit_code == 0, result.output
    assert (target_dir / "sample-redacted.pdf").exists()


def test_redact_rejects_conflicting_destinations(sample_pdf, tmp_path):
    result = runner.invoke(
        app,
        [
            "redact", str(sample_pdf), "--text", "Example Name",
            "--output", str(tmp_path / "one.pdf"),
            "--output-dir", str(tmp_path / "other"),
        ],
    )
    assert result.exit_code != 0


def test_preview_renders_local_png(sample_pdf, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["preview", str(sample_pdf), "--page", "1", "--no-open"])
    assert result.exit_code == 0, result.output
    previews = list((tmp_path / ".workspace" / "previews").glob("*.png"))
    assert len(previews) == 1
    assert previews[0].stat().st_size > 0


def test_preview_no_open_pdf(sample_pdf):
    result = runner.invoke(app, ["preview", str(sample_pdf), "--no-open"])
    assert result.exit_code == 0, result.output
    assert "Preview:" in result.output


def test_preview_rejects_out_of_range_page(sample_pdf, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["preview", str(sample_pdf), "--page", "9", "--no-open"])
    assert result.exit_code != 0


def test_redact_white_fill_override(sample_pdf, tmp_path):
    """The CLI still supports opting into a solid white redaction fill."""
    target = tmp_path / "white-fill.pdf"
    result = runner.invoke(
        app,
        ["redact", str(sample_pdf), "--text", "Example Name",
         "--output", str(target), "--white-fill"],
    )
    assert result.exit_code == 0, result.output
    with pymupdf.open(target) as document:
        assert "Example Name" not in document[0].get_text()
