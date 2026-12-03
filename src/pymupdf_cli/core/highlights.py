"""Transient PDF previews with visible outlines around selectable text matches."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pymupdf

from .pdf import PDFError, _open_document


def highlight_matches(source: Path, destination: Path, matches: Sequence[dict]) -> None:
    """Write a copy of the source with orange, non-redacting match outlines.

    The input is never changed. This is only a visual search aid, not a
    modified/redacted output. Preview files are stored in the ignored workspace.
    """
    if source.resolve() == destination.resolve():
        raise PDFError("Refusing to overwrite the source PDF with a preview.")
    if destination.exists():
        raise PDFError("Preview destination already exists.")
    if len(matches) > 2000:
        raise PDFError("Too many search matches to highlight (limit: 2000).")
    try:
        with _open_document(source) as doc:
            for match in matches:
                page_number = match["page"]
                if not isinstance(page_number, int) or not 1 <= page_number <= doc.page_count:
                    raise PDFError("Invalid page number in match results.")
                rect = pymupdf.Rect(match["rect"])
                if not rect.is_valid or rect.is_infinite or rect.is_empty:
                    raise PDFError("Invalid match rectangle.")
                page = doc[page_number - 1]
                page.draw_rect(
                    rect,
                    color=(1, 0.43, 0.05),
                    width=1.7,
                    overlay=True,
                )
            doc.save(destination, garbage=4, deflate=True)
    except (RuntimeError, ValueError, OSError, KeyError, TypeError) as exc:
        destination.unlink(missing_ok=True)
        raise PDFError(f"Unable to create highlighted preview: {exc}") from exc
