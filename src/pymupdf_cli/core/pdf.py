"""Core local PDF operations.

Only selectable PDF page text is searched and redacted. Images, attachments, metadata,
and other representations require separate inspection.
"""

from __future__ import annotations

from collections.abc import Sequence
import hashlib
from pathlib import Path

import pymupdf


class PDFError(Exception):
    """A user-facing PDF processing or validation error."""


def _open_document(path: Path) -> pymupdf.Document:
    if not path.is_file():
        raise PDFError(f"Input file does not exist: {path}")
    try:
        document = pymupdf.open(path)
    except (RuntimeError, ValueError, OSError) as exc:
        raise PDFError(f"Cannot open PDF: {exc}") from exc
    if not document.is_pdf:
        document.close()
        raise PDFError("Input is not a PDF.")
    if document.needs_pass:
        document.close()
        raise PDFError("Password-protected PDFs are not supported.")
    return document


def _check_terms(terms: Sequence[str]) -> list[str]:
    unique = list(dict.fromkeys(terms))
    if not unique or any(not term.strip() for term in unique):
        raise PDFError("Provide at least one non-empty --text value.")
    return unique


def inspect(path: Path) -> dict:
    with _open_document(path) as doc:
        return {
            "file": str(path),
            "page_count": doc.page_count,
            "is_encrypted": bool(doc.is_encrypted),
            "metadata": dict(doc.metadata or {}),
            "pages": [
                {
                    "number": number + 1,
                    "width": round(page.rect.width, 2),
                    "height": round(page.rect.height, 2),
                    "annotations": sum(1 for _ in (page.annots() or ())),
                    "widgets": sum(1 for _ in (page.widgets() or ())),
                }
                for number, page in enumerate(doc)
            ],
        }


def extract(path: Path) -> str:
    with _open_document(path) as doc:
        return "\n\n".join(page.get_text("text", sort=True) for page in doc)


def search(path: Path, terms: Sequence[str]) -> list[dict]:
    terms = _check_terms(terms)
    matches: list[dict] = []
    with _open_document(path) as doc:
        for page_number, page in enumerate(doc, start=1):
            for term in terms:
                try:
                    rects = page.search_for(term)
                except (ValueError, RuntimeError) as exc:
                    raise PDFError(f"Unable to search for {term!r}: {exc}") from exc
                for rect in rects:
                    matches.append({
                        "page": page_number,
                        "text": term,
                        "rect": [round(value, 2) for value in rect],
                    })
    return matches


def redact(
    input_path: Path,
    output_path: Path,
    terms: Sequence[str],
    *,
    transparent: bool = False,
    overwrite: bool = False,
    allow_no_matches: bool = False,
) -> int:
    terms = _check_terms(terms)
    if input_path.resolve() == output_path.resolve():
        raise PDFError("Output must differ from input; overwriting originals is prohibited.")
    if output_path.exists() and not overwrite:
        raise PDFError("Output already exists; pass --overwrite to replace it.")
    if not output_path.parent.is_dir():
        raise PDFError(f"Output directory does not exist: {output_path.parent}")

    with _open_document(input_path) as doc:
        # Annotated and interactive PDFs need a separate, explicit handling policy.
        for page_number, page in enumerate(doc, start=1):
            if next(iter(page.annots() or ()), None) is not None:
                raise PDFError(f"Page {page_number} has annotations; redaction refused.")
            if next(iter(page.widgets() or ()), None) is not None:
                raise PDFError(f"Page {page_number} has form widgets; redaction refused.")

        count = 0
        for page in doc:
            rectangles = []
            for term in terms:
                try:
                    rectangles.extend(page.search_for(term))
                except (ValueError, RuntimeError) as exc:
                    raise PDFError(f"Unable to search for {term!r}: {exc}") from exc
            # Match rectangles may overlap; PyMuPDF handles their union.
            for rect in rectangles:
                page.add_redact_annot(
                    rect, fill=False if transparent else (1, 1, 1), cross_out=False
                )
            if rectangles:
                count += len(rectangles)
                # Leave images and vector artwork alone; remove intersecting page text.
                page.apply_redactions(images=0, graphics=0, text=0)

        if count == 0 and not allow_no_matches:
            raise PDFError("No matching selectable text found. No output was written.")

        # Full rewrite with garbage collection, not incremental save.
        try:
            doc.save(output_path, garbage=4, deflate=True)
        except (RuntimeError, ValueError, OSError) as exc:
            raise PDFError(f"Cannot write output PDF: {exc}") from exc
    return count


def validate(path: Path, terms: Sequence[str]) -> dict:
    with _open_document(path) as doc:
        issues: list[str] = []
        if doc.page_count == 0:
            issues.append("PDF has no pages.")
        for page_number, page in enumerate(doc, start=1):
            try:
                page.get_text("text")
            except (RuntimeError, ValueError) as exc:
                issues.append(f"Page {page_number} cannot be read: {exc}")
        page_count = doc.page_count
    residual = search(path, terms) if terms else []
    if residual:
        issues.append(f"Found {len(residual)} residual selectable-text match(es).")
    return {
        "file": str(path),
        "valid": not issues,
        "page_count": page_count,
        "issues": issues,
        "remaining_matches": residual,
    }


def render_page(path: Path, page_number: int, directory: Path) -> Path:
    """Render one PDF page to an ignored local PNG preview."""
    with _open_document(path) as doc:
        if page_number < 1 or page_number > doc.page_count:
            raise PDFError(
                f"Page {page_number} is out of range for this {doc.page_count}-page PDF."
            )
        # Hash the absolute path to avoid collisions between same-name PDFs.
        key = hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()[:12]
        target = directory / f"{path.stem}-{key}-page-{page_number}.png"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            pixmap = doc[page_number - 1].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5))
            pixmap.save(str(target))
        except (RuntimeError, ValueError, OSError) as exc:
            raise PDFError(f"Unable to render preview: {exc}") from exc
        return target
