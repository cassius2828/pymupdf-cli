"""Typer command-line interface for local PDF processing."""
from __future__ import annotations

import json
import webbrowser
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from .core import batch, compare, pdf

app = typer.Typer(
    name="pymupdf-cli",
    help="Local PDF inspection, search, redaction, preview and batch operations.",
    no_args_is_help=True,
)
console = Console()
errors = Console(stderr=True)


def _die(exc: Exception) -> None:
    errors.print(f"[red]Error:[/red] {exc}")
    raise typer.Exit(code=1) from exc


@app.command()
def inspect(
    file: Annotated[Path, typer.Argument(help="PDF to inspect.")],
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
) -> None:
    """Inspect PDF metadata, attachments, annotations, widgets, and images."""
    try:
        info = pdf.inspect(file)
        if as_json:
            typer.echo(json.dumps(info, indent=2))
            return
        console.print(f"File: {info['file']}")
        console.print(f"Pages: {info['page_count']}")
        console.print(f"Attachments: {info['attachment_count']}")
        for name, value in info["metadata"].items():
            if value:
                console.print(f"  Metadata {name}: {value}")
        for item in info["attachments"]:
            console.print(f"  Attachment: {item['filename'] or item['name']} ({item['size']} bytes)")
        for page in info["pages"]:
            console.print(
                f"  Page {page['number']}: {page['width']} x {page['height']} pt; "
                f"{page['images']} images; {page['annotations']} annotations; "
                f"{page['widgets']} widgets"
            )
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command()
def extract(
    file: Annotated[Path, typer.Argument(help="PDF to extract text from.")],
    output: Annotated[Path | None, typer.Option("--output", "-o")] = None,
) -> None:
    """Extract selectable page text."""
    try:
        content = pdf.extract(file)
        if output is None:
            typer.echo(content)
        else:
            if file.resolve() == output.resolve():
                raise pdf.PDFError("Cannot replace the input PDF.")
            if output.exists():
                raise pdf.PDFError("Text output already exists.")
            output.write_text(content, encoding="utf-8")
            console.print(f"Text saved: {output}")
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command()
def search(
    file: Annotated[Path, typer.Argument(help="PDF to search.")],
    text: Annotated[list[str] | None, typer.Option("--text", "-t")] = None,
    pages: Annotated[str, typer.Option("--pages", help="1-based selection e.g. 1,3-5.")] = "all",
    match_mode: Annotated[
        str, typer.Option("--match-mode", help="'literal' or 'regex' (line-oriented).")
    ] = "literal",
    case_sensitive: Annotated[bool, typer.Option("--case-sensitive")] = False,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Locate selectable text with coordinates and optional matching rules."""
    try:
        found = pdf.search(
            file, text or [], pages=pages, mode=match_mode, case_sensitive=case_sensitive
        )
        if as_json:
            typer.echo(json.dumps(found, indent=2))
        else:
            for item in found:
                console.print(f"Page {item['page']}: {item['text']!r} at {item['rect']}")
            console.print(f"Found {len(found)} match(es).")
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command()
def redact(
    file: Annotated[Path, typer.Argument(help="Input PDF.")],
    output: Annotated[Path | None, typer.Option("--output", "-o")] = None,
    output_dir: Annotated[Path | None, typer.Option("--output-dir")] = None,
    text: Annotated[list[str] | None, typer.Option("--text", "-t")] = None,
    pages: Annotated[str, typer.Option("--pages", help="1-based selection e.g. 1,3-5.")] = "all",
    match_mode: Annotated[str, typer.Option("--match-mode")] = "literal",
    case_sensitive: Annotated[bool, typer.Option("--case-sensitive")] = False,
    transparent: Annotated[
        bool, typer.Option("--transparent/--white-fill", help="Default: no fill; use --white-fill for a white patch.")
    ] = True,
    overwrite: Annotated[bool, typer.Option("--overwrite")] = False,
    allow_no_matches: Annotated[bool, typer.Option("--allow-no-matches")] = False,
) -> None:
    """Redact matching page text into a new, separate PDF."""
    try:
        if output and output_dir:
            raise pdf.PDFError("Choose --output or --output-dir, not both.")
        if output is None:
            directory = output_dir or Path.cwd() / ".workspace" / "outputs"
            output = directory / f"{file.stem}-redacted.pdf"
        if not file.is_file():
            raise pdf.PDFError(f"Input file does not exist: {file}")
        if file.resolve() == output.resolve():
            raise pdf.PDFError("Refusing to overwrite the input PDF.")
        if output.exists() and not overwrite:
            raise pdf.PDFError("Output exists; pass --overwrite to replace it.")
        output.parent.mkdir(parents=True, exist_ok=True)
        count = pdf.redact(
            file, output, text or [], pages=pages, mode=match_mode,
            case_sensitive=case_sensitive, transparent=transparent,
            overwrite=overwrite, allow_no_matches=allow_no_matches
        )
        console.print(f"Redacted {count} rectangle(s) into {output}")
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command()
def preview(
    file: Annotated[Path, typer.Argument(help="PDF to preview.")],
    page: Annotated[int | None, typer.Option("--page")] = None,
    no_open: Annotated[bool, typer.Option("--no-open")] = False,
) -> None:
    """Open the PDF or render one page to a PNG preview."""
    try:
        if page is None:
            pdf.inspect(file)
            preview_path = file.resolve()
        else:
            preview_path = pdf.render_page(
                file, page, Path.cwd() / ".workspace" / "previews"
            )
        console.print(f"Preview: {preview_path}")
        if not no_open and not webbrowser.open(preview_path.as_uri()):
            console.print("Open the printed path manually in your PDF/image viewer.")
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command()
def validate(
    file: Annotated[Path, typer.Argument(help="PDF to validate.")],
    text: Annotated[list[str] | None, typer.Option("--text", "-t")] = None,
    pages: Annotated[str, typer.Option("--pages")] = "all",
    match_mode: Annotated[str, typer.Option("--match-mode")] = "literal",
    case_sensitive: Annotated[bool, typer.Option("--case-sensitive")] = False,
    audit: Annotated[bool, typer.Option("--audit", help="Warn about metadata/hidden content.")] = False,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Check PDF readability, residual text, and optionally hidden-content warnings."""
    try:
        result = pdf.validate(
            file, text or [], pages=pages, mode=match_mode,
            case_sensitive=case_sensitive, audit=audit
        )
        if as_json:
            typer.echo(json.dumps(result, indent=2))
        else:
            for warning in result["warnings"]:
                console.print(f"[yellow]Warning: {warning}[/yellow]")
            for issue in result["issues"]:
                errors.print(f"[red]{issue}[/red]")
            if result["valid"]:
                console.print(f"PDF checked: {result['page_count']} pages; no residual text matches.")
        if not result["valid"]:
            raise typer.Exit(code=2)
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command("batch")
def batch_command(
    manifest: Annotated[Path, typer.Argument(help="JSON manifest, version 1.")],
    report: Annotated[Path | None, typer.Option("--report", help="Report JSON path.")] = None,
    overwrite: Annotated[bool, typer.Option("--overwrite")] = False,
) -> None:
    """Redact multiple PDFs and write a processing report with SHA-256 hashes."""
    try:
        result = batch.run_manifest(manifest, report_path=report, overwrite=overwrite)
        console.print(f"Batch report: {result['report_path']}")
        for job in result["jobs"]:
            console.print(f"  {job['status']}: {job['output']}")
        if not result["passed"]:
            raise typer.Exit(code=2)
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command("compare")
def compare_command(
    before: Annotated[Path, typer.Argument(help="Original PDF.")],
    after: Annotated[Path, typer.Argument(help="Modified PDF.")],
    output_dir: Annotated[
        Path | None, typer.Option("--output-dir", help="Empty directory for PNGs and report.")
    ] = None,
    dpi: Annotated[int, typer.Option("--dpi", help="Rendering resolution, 36-200.")] = 96,
) -> None:
    """Render side-by-side original, modified, and pixel-difference images."""
    try:
        destination = output_dir or Path.cwd() / ".workspace" / "comparisons" / (
            f"{before.stem}-vs-{after.stem}"
        )
        result = compare.compare(before, after, destination, dpi=dpi)
        console.print(f"Compared {len(result['pages'])} pages: {destination}")
        for item in result["pages"]:
            console.print(f"  Page {item['page']}: {item['changed_percent']}% pixels differ")
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command("web")
def web_command(
    port: Annotated[int, typer.Option("--port", help="Local server port.")] = 8000,
) -> None:
    """Launch the optional local-only PDF browser interface."""
    if not 1024 <= port <= 65535:
        _die(ValueError("Choose a port between 1024 and 65535."))
    try:
        import uvicorn

        from .web.server import create_app
    except ImportError:
        _die(
            RuntimeError(
                'Web dependencies missing. Run: python -m pip install -e ".[web]"'
            )
        )
    console.print(f"Local PDF Studio: http://127.0.0.1:{port}")
    console.print("Press Ctrl+C to stop. This interface is only reachable from this computer.")
    uvicorn.run(create_app(), host="127.0.0.1", port=port, access_log=False)
