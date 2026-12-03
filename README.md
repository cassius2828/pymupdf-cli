# PyMuPDF CLI

A standalone, open-source command-line utility with an optional localhost UI for PDF inspection, text extraction, configurable search/redaction, batch processing, and visual comparison. Uses [PyMuPDF](https://pymupdf.readthedocs.io/) locally; no account, web server, or cloud integration is required.

**Status:** Early release. The tool works with selectable PDF text; it does **not** offer OCR, automated field detection, or a guarantee of complete sensitive-data sanitization.

## Features

| Command | Description |
| --- | --- |
| `web` | Launch an optional local browser UI on port 8000. |\n| `preview` | Open a PDF or render an individual page to PNG. |
| `inspect` | Inspect document metadata, attachments, images, annotations, forms and dimensions. |
| `extract` | Extract selectable text. |
| `search` | Locate matching text, report page number and coordinates. |
| `redact` | Permanently redact matching page text to a separate PDF. |
| `validate` | Check readability, residual search terms, and hidden-content warnings. |
| `batch` | Apply multiple redaction jobs from JSON and write an audit report. |
| `compare` | Render original, modified, and pixel differences side by side. |

## Installation

Requires Python **3.11+** on Windows, macOS, or Linux.

```bash
git clone https://github.com/cassius2828/pymupdf-cli.git
cd pymupdf-cli
python -m venv .venv
```

Activate your environment:

- **Windows PowerShell:** `.venv\Scripts\Activate.ps1`
- **macOS/Linux:** `source .venv/bin/activate`

Install:

```bash
python -m pip install -e .
pymupdf-cli --help
```

For development, use `python -m pip install -e ".[dev]"`. Alternative entry point: `python -m pymupdf_cli`.


## Local browser UI (optional)

The CLI remains fully functional. Install optional web dependencies once:

```powershell
python -m pip install -e ".[web,dev]"
pymupdf-cli web
```

Open **http://127.0.0.1:8000** in your browser. Use `pymupdf-cli web --port 8080` for another local port. Exit with **Ctrl+C**.

The desktop browser layout has **three main panels**: Operations (left), Review results (middle), and a large, independent PDF preview (right). At desktop widths the first two panels together occupy half of the working area while the preview takes the other half and fills the available viewport height. On narrower screens the preview moves beneath the controls. Selecting a document updates the preview without replacing processing results, and comparisons display their images in the preview panel.

### Original and modified document filtering

Files are stored **on your local filesystem**, not in browser localStorage. The
sidebar has **All / Originals / Modified** filters, and the file list identifies
each document's category. Imported PDFs are saved as
`.workspace/inputs/original_<filename>.pdf`; new redacted PDFs are saved as
`.workspace/outputs/modified_<filename>-redacted.pdf`. For example, importing
`contract.pdf` saves `original_contract.pdf` and redacting it produces
`modified_contract-redacted.pdf`. Custom output filenames also receive
`modified_` unless already prefixed. Existing output files are never overwritten
by the web interface.

**Backward compatibility:** Files already present under `.workspace/inputs/`
or `.workspace/outputs/` retain their existing names. The filter categorizes
legacy files by their folder, so previously processed PDFs remain accessible.
The CLI's existing filename conventions are unchanged.

The web studio offers:
- A file list and local PDF upload (maximum 40 MB) into `.workspace/inputs/` with an `original_` prefix.
- **Delete saved PDFs:** Use the × control beside an original or modified document in the sidebar, then confirm the permanent deletion. The action removes that one PDF from `.workspace/inputs/` or `.workspace/outputs/` on your computer, not merely from the browser list. Deleting a modified PDF does not delete the original, and vice versa. The operation requires the same local session token used for uploads; it cannot access files outside the document directories. This is permanent (not a recycle-bin move), so keep backups of important originals.
- In-browser PDF preview and operation dropdown: **Redact, Search, Inspect, Extract, Validate, Compare, Batch**.
- **Search highlights:** Find Text draws orange rectangular outlines around each match in a temporary, local-only PDF preview (including matches across selected pages). Use **Show original** to remove the outlines from the viewer. The original PDF is never modified and highlighted previews are not saved as modified outputs.
- Multiple text inputs, page ranges, literal/regex matching, case sensitivity, and redaction options. **Transparent redaction is checked by default**; uncheck it to use a white fill.
- In **Text to match**, pressing **Enter** after a non-empty value automatically creates the next text field and focuses it. Enter in an empty field does nothing; use **Run operation** to process.
- Generated PDFs under `.workspace/outputs/` with a `modified_` prefix, preview and residual-match validation.
- Comparison images and batch reports under the ignored workspace. In Compare mode, each **Original / Modified / Difference** view is independently clickable to expand into a large dialog with adjustable zoom (50–300%), an open-image link, and Escape/close support.

Batch mode reads JSON manifests placed directly in `.workspace/`. When `transparent` is omitted from a job, it defaults to `true`; specify `false` for a white fill. All browser-accessible documents and batch paths are limited to designated workspace folders; use the CLI for files elsewhere. Existing output filenames are never overwritten from the browser. Reload the page to refresh the session token after restarting the server.

**Security:** The launcher binds to `127.0.0.1` only, validates upload signatures and file locations, requires a random session token for modifying requests, and rejects cross-origin browser requests. This is intended for use by one local user on a trusted computer, not deployment to a public server or shared LAN. Do **not** expose the server using port forwarding, a reverse proxy, tunnels, or a remote hosting provider. There is no multi-user authentication. Treat PDFs as untrusted documents, and only upload files you have permission to process.

## Local workspace and privacy

Working PDFs are not committed to Git. The entire `.workspace/` directory is excluded by `.gitignore`.

```text
pymupdf-cli/
  .workspace/                     # ignored, never commit
    inputs/                        # original PDFs (create manually)
    outputs/                       # generated PDFs
    previews/                      # page PNGs
    reports/                       # batch JSON audit reports
    comparisons/                   # side-by-side PNGs and JSON diff reports
  examples/batch-manifest.json     # safe template only
  src/pymupdf_cli/                 # program source
  tests/                           # synthetic tests
```

Place an input PDF in `.workspace/inputs/` and run commands from the repository root.

### Preview a PDF

```bash
pymupdf-cli preview .workspace/inputs/example.pdf
pymupdf-cli preview .workspace/inputs/example.pdf --page 1
pymupdf-cli preview .workspace/inputs/example.pdf --page 2 --no-open
```

With `--page`, a PNG is generated under `.workspace/previews/`. Without it, the original PDF is opened with a system-configured viewer.

### Inspect metadata, images, attachments and interactive structures

```bash
pymupdf-cli inspect .workspace/inputs/example.pdf
pymupdf-cli inspect .workspace/inputs/example.pdf --json
```

`--json` includes the PDF metadata dictionary, embedded attachment names/sizes (not attachment contents), image counts, annotation counts, widget counts, and page dimensions. Be careful sharing inspection output because metadata and filenames can contain personal information.

### Text search with pages and matching rules

```bash
pymupdf-cli search .workspace/inputs/example.pdf --text "Example Name"
pymupdf-cli search .workspace/inputs/example.pdf --text "Example Name" --pages "1,3-5" --json
pymupdf-cli search .workspace/inputs/example.pdf --text "Example Name" --case-sensitive
pymupdf-cli search .workspace/inputs/example.pdf --text "Example\\s+Name" --match-mode regex
```

- `--pages all` (default) or one-based selections like `1,3-5`.
- `--match-mode literal` (default) or `regex`.
- Default literal mode uses PyMuPDF's `search_for`, which handles common case-insensitive matches and may match across line boundaries.
- `--case-sensitive` uses exact character-case matching.
- Regex and case-sensitive modes match **within a single text line**; cross-line matches are not supported.
- `--text` can be repeated. Search results contain bounding boxes in PDF points.
- This is **not OCR** and cannot find strings stored solely as images or vector outlines.
- Always inspect matches visually, particularly for broad regex patterns.

### Redact and save new PDFs

The input is never modified. By default the output is saved to `.workspace/outputs/<filename>-redacted.pdf`:

```bash
pymupdf-cli redact .workspace/inputs/example.pdf --text "Example Name"
pymupdf-cli redact .workspace/inputs/example.pdf --text "Example Name" --pages "2,4"
pymupdf-cli redact .workspace/inputs/example.pdf --text "Example\\s+Name" --match-mode regex
```

Select an output location:

```bash
pymupdf-cli redact example.pdf --text "Example Name" --output-dir .workspace/processed
pymupdf-cli redact example.pdf --text "Example Name" --output .workspace/outputs/custom.pdf
```

Useful options:

- `--pages`, `--case-sensitive`, `--match-mode regex`: choose where and how to match.
- `--transparent` (default): leave the redacted region without a white fill. Use `--white-fill` to apply a white patch instead.
- `--overwrite`: replace an existing **output** file, never the input.
- `--allow-no-matches`: write the output even when nothing matched.

Redaction removes selectable text intersecting the matched bounding boxes. Depending on proximity, adjacent text can be affected. By default, **no white fill** is added over the redacted region (transparent redaction). You can opt into a white rectangle via the web checkbox or the CLI `--white-fill` flag. PDFs with interactive fields or annotations are refused to avoid silently incomplete cleanup. Embedded images, attachment payloads, metadata, signatures, and vector content are **not** comprehensively sanitized.

### Validate the output

```bash
pymupdf-cli validate .workspace/outputs/example-redacted.pdf --text "Example Name"
pymupdf-cli validate .workspace/outputs/example-redacted.pdf --text "Example Name" --audit --json
```

- Checks that the PDF opens, that page text can be extracted, and that requested text patterns are no longer found.
- `--audit` flags image content, annotations, form widgets, attachments and metadata for manual review.
- Residual matches produce exit code **2**. Auditing warnings are informational; they do **not** guarantee safe disclosure.
- `--pages`, `--match-mode`, and `--case-sensitive` also work with validation.

### Batch processing with JSON manifests

See [examples/batch-manifest.json](examples/batch-manifest.json). Paths in a manifest are resolved **relative to the manifest's directory**. Omit `output` to use `.workspace/outputs/<input>-redacted.pdf` relative to the current working directory.

A minimal manifest (e.g. `.workspace/my-batch.json`):

```json
{
  "version": 1,
  "jobs": [
    {
      "input": "inputs/example.pdf",
      "output": "outputs/example-clean.pdf",
      "text": ["Example Name", "123 Sample Street"],
      "pages": "1,3",
      "match_mode": "literal",
      "case_sensitive": false,
      "transparent": true
    },
    {
      "input": "inputs/second.pdf",
      "text": ["Example"],
      "pages": "all"
    }
  ]
}
```

Execute:

```bash
pymupdf-cli batch .workspace/my-batch.json
pymupdf-cli batch .workspace/my-batch.json --report .workspace/reports/custom.json
```

The report is saved by default as `.workspace/reports/<manifest-name>-report.json` and contains:
- Manifest SHA-256, PyMuPDF version, UTC run timestamps.
- Per-job input and output paths, SHA-256 hashes, selected pages, match mode and counts.
- Redaction counts, validation findings, warnings, individual status, and overall pass/fail.
- No literal redaction text values (to minimize accidental disclosure in logs).

Failed jobs are reported without aborting the entire batch. A batch containing any failed job exits **2**. Invalid manifests or an existing report without `--overwrite` exit **1**. `--overwrite` permits replacing previous outputs and report files. For repeatable runs, preserve the manifest, input hashes, tool version and report. Timestamps differ between runs; PDF serialization also may vary between software versions.

**Caution:** Reports contain paths, fingerprints, and potential metadata warnings. The manifest contains actual target text. Keep both inside the Git-ignored workspace or another protected directory.

### Compare original and modified PDFs visually

```bash
pymupdf-cli compare .workspace/inputs/example.pdf .workspace/outputs/example-redacted.pdf
pymupdf-cli compare before.pdf after.pdf --output-dir .workspace/comparisons/manual --dpi 120
```

Generates `page-001.png`, `page-002.png`, etc. Each composite image shows **original | modified | enhanced pixel differences**. Each page also creates three separately viewable PNGs (`-original.png`, `-modified.png`, `-difference.png`). In the localhost UI, click any of the three thumbnails to expand that specific view; use the zoom control to inspect it closely. A `comparison.json` report includes input SHA-256 hashes and changed-pixel percentages. Output directories must be new or empty, preventing accidental loss of an existing comparison report.

This is a *visual* comparison, not a secure content audit. Pixel differences are estimated at the selected DPI using a brightness threshold; rendering can differ slightly between PDFs. Documents with different page counts or page render sizes are rejected.

### End-to-end example

```bash
pymupdf-cli inspect .workspace/inputs/example.pdf --json
pymupdf-cli search .workspace/inputs/example.pdf --text "Example Name" --pages 1
pymupdf-cli redact .workspace/inputs/example.pdf --text "Example Name" --pages 1
pymupdf-cli validate .workspace/outputs/example-redacted.pdf --text "Example Name" --audit
pymupdf-cli compare .workspace/inputs/example.pdf .workspace/outputs/example-redacted.pdf
pymupdf-cli preview .workspace/outputs/example-redacted.pdf
```

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

CI runs tests and Ruff on supported Python versions. Tests generate synthetic PDF files and do not require external documents.

## Safety, limitations, and licensing

This project only targets **selectable page text**. PDF data may also appear in images, outlines, embedded files, annotations, forms, metadata, incremental-save revisions, and digital signatures. Successful text validation or a clean visual diff is **not** proof that a file is safe to disclose. Manually review original and modified files, including page appearance, metadata and attachments. Redactions may affect intersecting nearby characters. Keep originals securely, and process only documents you are entitled to modify.

The optional browser interface uses the same standalone PDF processing functions as the CLI. All input files and generated artifacts stay on the local machine.\n\nThe project is licensed under **GNU Affero General Public License v3.0**; see [LICENSE](LICENSE). PyMuPDF is a separate dependency released by Artifex under AGPL or commercial terms; see [Artifex licensing](https://artifex.com/licensing). Evaluate applicable terms for your intended use. No legal assurance is provided.

For contributions, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Future ideas

- Optional OCR and image-aware redaction.
- Richer comparison review reports and configurable audit policies.
- Signed release artifacts and packaging automation.
