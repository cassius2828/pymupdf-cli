# Contributing

Thanks for improving PyMuPDF CLI. This project welcomes bug reports, documentation fixes, tests, and small focused features.

## Development

1. Fork and clone the repository.
2. Use Python 3.11 or newer and create a virtual environment.
3. Install with `python -m pip install -e ".[dev]"`.
4. Run `python -m pytest`, `python -m ruff check .`, and `python -m ruff format --check .`.
5. Open a pull request describing the change, its risks, and any manual verification.

Use generated or redistributable sample PDFs in tests. Do not commit personal, confidential, copyrighted third-party forms without authorization, credentials, or production data.

## Design principles

- Keep the CLI usable locally without network access.
- Keep PDF behavior in the `core` package and CLI presentation in `cli.py`.
- Refuse dangerous mutations by default, especially input overwrites.
- Document PDF limitations rather than claiming perfect sanitization.
- Add tests for successful commands and safety failures.
- Respect the AGPL v3 license and upstream PyMuPDF obligations.

## Reporting security issues

Please do not post sensitive example documents in public issues. Report the problem with a synthetic reproduction when possible.
