# PyMuPDF CLI

A standalone, open-source command-line toolkit for inspecting PDFs, extracting text, finding text coordinates, and permanently redacting selectable text using [PyMuPDF](https://pymupdf.readthedocs.io/).

> **Status:** Early foundation (0.1.0). The CLI runs locally and does not require an account, server, or external storage.

## Features

| Command | Purpose |
| --- | --- |
| `preview` | Open an entire PDF locally, or render one page to a PNG preview. |\n| `inspect` | Show page count, metadata, encrypted status, and per-page dimensions; optional JSON output. |
| `extract` | Extract selectable text to the terminal or a UTF-8 text file. |
| `search` | Find exact text occurrences and report their PDF page coordinates; optional JSON output. |
| `redact` | Permanently remove matching selectable text from a copy of a PDF. |
| `validate` | Check that a PDF opens and report any text values still found. |

**Current boundaries:** Text-based PDFs only. Scanned pages, drawings that resemble text, and text embedded in images are not reliably detected. There is no OCR, no automatic field detection, and no signature-preserving PDF editing. Do not use this project as the sole verification method for sensitive redactions.

## Requirements

- Python **3.11 or newer**
- Windows, macOS, or Linux
- A PDF you have permission to process

## Install

Clone and install in an isolated environment:

```bash
git clone https://github.com/cassius2828/pymupdf-cli.git
cd pymupdf-cli
python -m venv .venv
```

Activate the virtual environment:

**macOS / Linux**

```bash
source .venv/bin/activate
```

**Windows PowerShell**

```powershell
.venv\Scripts\Activate.ps1
```

Install the application:

```bash
python -m pip install --upgrade pip
python -m pip install -e .
```

Verify installation:

```bash
pymupdf-cli --help
pymupdf-cli redact --help
```

You can also run it without relying on the installed shell executable: `python -m pymupdf_cli --help`.

### Developer install

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

## Local workspace (ignored by Git)

Run the CLI from the repository root. The first redaction creates a local
`.workspace/outputs/` folder automatically; rendering page previews creates
`.workspace/previews/`. You may place documents for testing in
`.workspace/inputs/` manually.

```text
pymupdf-cli/
  .workspace/             # Entire folder ignored by Git
    inputs/                # Place your PDFs here (create manually)
    outputs/               # Default redacted PDFs (created automatically)
    previews/              # Generated page image previews
  src/
  tests/
```

**Never commit real PDFs or confidential content.** Everything in
`.workspace/` is excluded through `.gitignore`, including nested folders,
but files previously tracked by Git require `git rm --cached` to stop tracking.

### Preview a PDF

Open the full document in your system's default browser/PDF viewer:

```bash
pymupdf-cli preview .workspace/inputs/example.pdf
```

Render a particular page into `.workspace/previews/` and open the PNG:

```bash
pymupdf-cli preview .workspace/inputs/example.pdf --page 2
```

To generate a preview without opening a viewer:

```bash
pymupdf-cli preview .workspace/inputs/example.pdf --page 1 --no-open
```

This is a local viewing command, not a PDF editor or server. Browser/file
association availability depends on your operating system.

### Save redacted PDFs in the project

`--output` is now optional. By default, redacted files are written to
`.workspace/outputs/<input-name>-redacted.pdf`, creating the directory if needed:

```bash
pymupdf-cli redact .workspace/inputs/example.pdf --text "Example Name"
pymupdf-cli preview .workspace/outputs/example-redacted.pdf
```

Choose a different directory (created automatically):

```bash
pymupdf-cli redact .workspace/inputs/example.pdf --text "Example Name" --output-dir .workspace/finished
```

Or choose an exact destination filename:

```bash
pymupdf-cli redact .workspace/inputs/example.pdf --text "Example Name" --output .workspace/outputs/custom.pdf
```

`--output` and `--output-dir` are mutually exclusive. Existing output PDFs
are protected unless `--overwrite` is supplied. The original PDF is never overwritten.
Custom destinations **outside** `.workspace/` are **not** automatically ignored.

## Quick start

### 1. Inspect a PDF

```bash
pymupdf-cli inspect input.pdf
pymupdf-cli inspect input.pdf --json
```

The JSON output includes metadata, page count, and page dimensions. The CLI does not upload your PDF.

### 2. Extract text

```bash
pymupdf-cli extract input.pdf
pymupdf-cli extract input.pdf --output extracted.txt
```

Extracted text may not preserve the PDF's visual reading order.

### 3. Search for text and coordinates

```bash
pymupdf-cli search input.pdf --text "Example Name"
pymupdf-cli search input.pdf --text "Example Name" --json
```

Coordinates are reported in PDF page points as `[x0, y0, x1, y1]` with PyMuPDF's page coordinate system.

### 4. Redact text

The output path is optional; omission saves to the ignored local workspace folder.\n
```bash
pymupdf-cli redact input.pdf --text "Example Name" --output cleaned.pdf
pymupdf-cli redact input.pdf --text "Example Name" --text "123 Sample Street" --output cleaned.pdf
```

The command searches for each literal string, adds redaction rectangles for text matches, applies PDF redaction, and saves a new, garbage-collected PDF. By default, the redacted areas are filled **white**. Use `--transparent` to avoid adding a colored rectangle; note that the underlying page background may still be white.

```bash
pymupdf-cli redact input.pdf --text "Example Name" --output cleaned.pdf --transparent
```

Safety controls:

- Original file is never overwritten.
- The output path must differ from the input path.
- Existing output files are refused unless `--overwrite` is explicitly supplied.
- If no text matches, the command exits without writing a file unless `--allow-no-matches` is passed.
- For safety, the operation rejects PDFs containing pages with annotations or widget fields. Flatten or remove those separately only if you have authority to do so.
- Text embedded in images or vector graphics is not removed. Embedded files, metadata, previous signatures, comments, and other PDF structures may contain information not checked by this command.
- Matching is based on the underlying PDF text representation. Confirm redactions by rendering and manually reviewing the output.

**Redaction is destructive to matching content in the output.** Keep a secure copy of the original file if needed.

### 5. Validate a PDF

```bash
pymupdf-cli validate cleaned.pdf
pymupdf-cli validate cleaned.pdf --text "Example Name" --text "123 Sample Street"
```

The first form checks readability and basic document structure. The second also tests whether those strings remain extractable. Validation exits with a nonzero status if supplied text values are found, but **a passing check is not proof that sensitive information has been removed from every PDF representation**.

## CLI reference

```
pymupdf-cli [OPTIONS] COMMAND [ARGS]...
```

| Command | Important options |
| --- | --- |
| `preview FILE` | `--page NUMBER`, `--no-open` |\n| `inspect FILE` | `--json` |
| `extract FILE` | `--output PATH` |
| `search FILE` | `--text VALUE` (repeatable), `--json` |
| `redact FILE` | `--text VALUE` (repeatable), `--output PATH`, `--output-dir DIRECTORY`, `--transparent`, `--overwrite`, `--allow-no-matches` |
| `validate FILE` | `--text VALUE` (repeatable) |

Run `pymupdf-cli COMMAND --help` for the authoritative option descriptions.

## Example workflow

```bash
pymupdf-cli inspect example.pdf
pymupdf-cli search example.pdf --text "DEMO NAME"
pymupdf-cli redact example.pdf --text "DEMO NAME" --output example-redacted.pdf
pymupdf-cli validate example-redacted.pdf --text "DEMO NAME"
```

For scripting, each command returns exit code **0 on success** and a **nonzero code on failure**. JSON output is available for `inspect` and `search`.

## Architecture

```text
src/pymupdf_cli/
├── __init__.py         Package version
├── __main__.py         python -m entry point
├── cli.py              Typer CLI and user-facing commands
└── core/
    ├── __init__.py
    └── pdf.py          PyMuPDF operations, validation, preview rendering, and safety checks
tests/
├── conftest.py         Synthetic PDF test fixture
└── test_cli.py         CLI integration tests
.github/workflows/ci.yml
pyproject.toml
```

The CLI has no cloud connections, API, credentials, telemetry, or embedded sample documents. All processing takes place locally, against the paths supplied by the user. The project intentionally uses small, testable modules so additional commands can be added later.

## Limitations and safety

PDFs can store content in multiple ways. A string may be present in selectable text, images, vector paths, annotations, interactive fields, embedded attachments, metadata, or old incremental-save revisions. This first release targets **selectable page text**.

PyMuPDF redaction can also affect text that overlaps the selected rectangle, not just individual characters matching the search. Review layouts carefully. Original PDFs are never modified by this tool, but resulting files may invalidate digital signatures. Never process third-party forms or documents without adequate rights.

For sensitive documents, independently inspect rendered output, extracted text, attachments, annotations, metadata, and any associated workflows before release. No claim of certified sanitization is made.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Feature requests, reproducible bug reports, documentation improvements, and pull requests are welcome.

## License

This repository is licensed under **GNU Affero General Public License v3.0**; see [LICENSE](LICENSE).

[PyMuPDF](https://pymupdf.readthedocs.io/) is a separate dependency licensed by Artifex under AGPL or commercial terms. Review [Artifex's licensing information](https://artifex.com/licensing) before redistributing or incorporating the software into other applications. This README is informational and not legal advice.

## Roadmap ideas

- Input manifests for batch operations and reproducible processing reports
- Explicit page selection and configurable text matching
- Metadata/attachment inspection
- More comprehensive validation and visual diffing
- Optional OCR integration as a separate, opt-in feature
- Packaging and release automation
