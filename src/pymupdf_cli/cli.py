"""Typer CLI exposing local PyMuPDF operations."""

from __future__ import annotations

import json
import webbrowser
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from .core import pdf

app = typer.Typer(
    name="pymupdf-cli",
    help="Standalone PDF inspection, extraction, search, and text redaction.",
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
    """Inspect PDF metadata and page structure."""
    try:
        result = pdf.inspect(file)
        if as_json:
            typer.echo(json.dumps(result, indent=2))
        else:
            console.print(f"File: {result['file']}")
            console.print(f"Pages: {result['page_count']}")
            for page in result["pages"]:
                console.print(
                    f"  Page {page['number']}: {page['width']} x {page['height']} pt "
                    f"({page['annotations']} annotations; {page['widgets']} widgets)"
                )
    except pdf.PDFError as exc:
        _die(exc)


@app.command()
def extract(
    file: Annotated[Path, typer.Argument(help="PDF to extract selectable text from.")],
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Optional UTF-8 text output path.")
    ] = None,
) -> None:
    """Extract selectable PDF text."""
    try:
        result = pdf.extract(file)
        if output is None:
            typer.echo(result)
        else:
            if file.resolve() == output.resolve():
                raise pdf.PDFError("Refusing to overwrite input PDF.")
            if output.exists():
                raise pdf.PDFError("Text output already exists.")
            output.write_text(result, encoding="utf-8")
            console.print(f"Wrote extracted text to {output}")
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command()
def search(
    file: Annotated[Path, typer.Argument(help="PDF to search.")],
    text: Annotated[list[str], typer.Option("--text", "-t", help="Literal text to find.")] = [],
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
) -> None:
    """Find selectable text and its page coordinates."""
    try:
        matches = pdf.search(file, text)
        if as_json:
            typer.echo(json.dumps(matches, indent=2))
        else:
            for match in matches:
                console.print(
                    f"Page {match['page']}: {match['text']!r} at {match['rect']}"
                )
            console.print(f"Found {len(matches)} match(es).")
    except pdf.PDFError as exc:
        _die(exc)


@app.command()
def redact(
    file: Annotated[Path, typer.Argument(help="Input PDF.")],
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Explicit output PDF path (optional)."),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            help="Directory for generated PDFs; defaults to .workspace/outputs/.",
        ),
    ] = None,
    text: Annotated[list[str], typer.Option("--text", "-t", help="Text to remove.")] = [],
    transparent: Annotated[
        bool, typer.Option("--transparent", help="Avoid adding a white fill rectangle.")
    ] = False,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace an existing OUTPUT (never input).")
    ] = False,
    allow_no_matches: Annotated[
        bool, typer.Option("--allow-no-matches", help="Write a copy if no text matched.")
    ] = False,
) -> None:
    """Permanently redact matching selectable page text into a new PDF."""
    try:
        if output is not None and output_dir is not None:
            raise pdf.PDFError("Choose --output or --output-dir, not both.")
        if output is None:
            destination = output_dir if output_dir is not None else Path.cwd() / ".workspace" / "outputs"
            output = destination / f"{file.stem}-redacted.pdf"
        if file.resolve() == output.resolve():
            raise pdf.PDFError("Output cannot overwrite the input PDF.")
        if output.exists() and not overwrite:
            raise pdf.PDFError("Output already exists; pass --overwrite to replace it.")
        if not file.is_file():
            raise pdf.PDFError(f"Input file does not exist: {file}")
        output.parent.mkdir(parents=True, exist_ok=True)
        count = pdf.redact(
            file, output, text,
            transparent=transparent,
            overwrite=overwrite,
            allow_no_matches=allow_no_matches,
        )
        console.print(f"Redacted {count} match rectangle(s) into {output}")
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command()
def preview(
    file: Annotated[Path, typer.Argument(help="PDF to preview.")],
    page: Annotated[
        int | None, typer.Option("--page", help="Render a specific 1-based page as PNG.")
    ] = None,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Prepare the preview without launching a viewer.")
    ] = False,
) -> None:
    """Open the PDF in your browser, or render an individual page as an image."""
    try:
        if page is None:
            # Validate before invoking a user's browser or default PDF viewer.
            pdf.inspect(file)
            preview_path = file.resolve()
        else:
            if page < 1:
                raise pdf.PDFError("--page must be 1 or greater.")
            preview_path = pdf.render_page(
                file,
                page,
                Path.cwd() / ".workspace" / "previews",
            )

        console.print(f"Preview: {preview_path}")
        if not no_open:
            if not webbrowser.open(preview_path.as_uri()):
                console.print(
                    "[yellow]No viewer opened automatically. "
                    "Open the path above in a PDF/image viewer.[/yellow]"
                )
    except (pdf.PDFError, OSError) as exc:
        _die(exc)


@app.command()
def validate(
    file: Annotated[Path, typer.Argument(help="PDF to validate.")],
    text: Annotated[
        list[str], typer.Option("--text", "-t", help="Text that must not remain.")
    ] = [],
) -> None:
    """Check PDF readability and search for specified residual page text."""
    try:
        result = pdf.validate(file, text)
        if result["valid"]:
            console.print(f"PDF opens successfully ({result['page_count']} pages).")
            console.print("No supplied text values remain in selectable page text.")
        else:
            for issue in result["issues"]:
                errors.print(f"[red]{issue}[/red]")
            raise typer.Exit(code=2)
    except pdf.PDFError as exc:
        _die(exc)
