"""Local PDF processing, selectable text redaction, and document inspection."""
from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path

import pymupdf

from .matching import MatchError, find_on_page, pages_from_spec


class PDFError(Exception):
    """Human-readable PDF processing error."""


def _open_document(path: Path) -> pymupdf.Document:
    if not path.is_file():
        raise PDFError(f"Input file does not exist: {path}")
    try:
        doc = pymupdf.open(path)
    except (RuntimeError, ValueError, OSError) as exc:
        raise PDFError(f"Cannot open PDF: {exc}") from exc
    if not doc.is_pdf:
        doc.close()
        raise PDFError("Input is not a PDF.")
    if doc.needs_pass:
        doc.close()
        raise PDFError("Password-protected PDFs are unsupported.")
    return doc


def _selected(spec: str | None, count: int) -> list[int]:
    try:
        return pages_from_spec(spec, count)
    except MatchError as exc:
        raise PDFError(str(exc)) from exc


def _find(page: pymupdf.Page, terms: Sequence[str], mode: str, case_sensitive: bool) -> list[dict]:
    try:
        return find_on_page(page, terms, mode=mode, case_sensitive=case_sensitive)
    except (MatchError, ValueError, RuntimeError) as exc:
        raise PDFError(f"Unable to find text: {exc}") from exc


def inspect(path: Path) -> dict:
    with _open_document(path) as doc:
        attachments = []
        for index in range(doc.embfile_count()):
            info = doc.embfile_info(index)
            attachments.append({
                "name": info.get("name", ""),
                "filename": info.get("filename", ""),
                "size": info.get("size", 0),
                "length": info.get("length", 0),
                "description": info.get("desc", ""),
            })
        return {
            "file": str(path),
            "page_count": doc.page_count,
            "is_encrypted": bool(doc.is_encrypted),
            "metadata": dict(doc.metadata or {}),
            "attachments": attachments,
            "attachment_count": len(attachments),
            "pages": [
                {
                    "number": i + 1,
                    "width": round(page.rect.width, 2),
                    "height": round(page.rect.height, 2),
                    "annotations": sum(1 for _ in (page.annots() or ())),
                    "widgets": sum(1 for _ in (page.widgets() or ())),
                    "images": len(page.get_images(full=True)),
                }
                for i, page in enumerate(doc)
            ],
        }


def extract(path: Path) -> str:
    with _open_document(path) as doc:
        return "\n\n".join(page.get_text("text", sort=True) for page in doc)


def search(
    path: Path,
    terms: Sequence[str],
    *,
    pages: str | None = None,
    mode: str = "literal",
    case_sensitive: bool = False,
) -> list[dict]:
    found: list[dict] = []
    with _open_document(path) as doc:
        for index in _selected(pages, doc.page_count):
            page = doc[index]
            for match in _find(page, terms, mode, case_sensitive):
                found.append({
                    "page": index + 1,
                    "text": match["text"],
                    "rect": [round(n, 2) for n in match["rect"]],
                })
    return found


def redact(
    input_path: Path,
    output_path: Path,
    terms: Sequence[str],
    *,
    pages: str | None = None,
    mode: str = "literal",
    case_sensitive: bool = False,
    transparent: bool = False,
    overwrite: bool = False,
    allow_no_matches: bool = False,
) -> int:
    if input_path.resolve() == output_path.resolve():
        raise PDFError("Output must differ from input; overwriting originals is prohibited.")
    if output_path.exists() and not overwrite:
        raise PDFError("Output already exists; use --overwrite to replace it.")
    if not output_path.parent.is_dir():
        raise PDFError(f"Output directory does not exist: {output_path.parent}")
    with _open_document(input_path) as doc:
        selected = _selected(pages, doc.page_count)
        # Check all pages: annotations and widgets may carry hidden information.
        for index, page in enumerate(doc):
            if next(iter(page.annots() or ()), None) is not None:
                raise PDFError(f"Page {index + 1} has annotations; redaction refused.")
            if next(iter(page.widgets() or ()), None) is not None:
                raise PDFError(f"Page {index + 1} has widgets; redaction refused.")
        count = 0
        for index in selected:
            page = doc[index]
            matches = _find(page, terms, mode, case_sensitive)
            for match in matches:
                page.add_redact_annot(
                    pymupdf.Rect(match["rect"]),
                    fill=False if transparent else (1, 1, 1),
                    cross_out=False,
                )
            if matches:
                count += len(matches)
                page.apply_redactions(images=0, graphics=0, text=0)
        if not count and not allow_no_matches:
            raise PDFError("No matching selectable text found. No output was written.")
        try:
            doc.save(output_path, garbage=4, deflate=True)
        except (RuntimeError, ValueError, OSError) as exc:
            raise PDFError(f"Unable to save PDF: {exc}") from exc
    return count


def validate(
    path: Path,
    terms: Sequence[str],
    *,
    pages: str | None = None,
    mode: str = "literal",
    case_sensitive: bool = False,
    audit: bool = False,
) -> dict:
    with _open_document(path) as doc:
        issues: list[str] = []
        warnings: list[str] = []
        count = doc.page_count
        if not count:
            issues.append("PDF has no pages.")
        selected = _selected(pages, count)
        for index, page in enumerate(doc):
            try:
                page.get_text("text")
            except (RuntimeError, ValueError) as exc:
                issues.append(f"Page {index + 1}: unreadable page text ({exc}).")
            if audit:
                if page.get_images(full=True):
                    warnings.append(f"Page {index + 1} contains images (not OCR-scanned).")
                if next(iter(page.annots() or ()), None):
                    warnings.append(f"Page {index + 1} contains annotations.")
                if next(iter(page.widgets() or ()), None):
                    warnings.append(f"Page {index + 1} contains form fields.")
        if audit:
            if doc.embfile_count():
                warnings.append(f"PDF contains {doc.embfile_count()} embedded attachment(s).")
            if any(value for value in (doc.metadata or {}).values()):
                warnings.append("PDF contains metadata; review manually.")
        residual: list[dict] = []
        if terms:
            for index in selected:
                for match in _find(doc[index], terms, mode, case_sensitive):
                    residual.append({
                        "page": index + 1,
                        "text": match["text"],
                        "rect": [round(n, 2) for n in match["rect"]],
                    })
        if residual:
            issues.append(f"Found {len(residual)} remaining selectable-text match(es).")
    return {
        "file": str(path),
        "valid": not issues,
        "page_count": count,
        "issues": issues,
        "warnings": warnings,
        "remaining_matches": residual,
    }


def render_page(path: Path, page_number: int, directory: Path) -> Path:
    with _open_document(path) as doc:
        if page_number < 1 or page_number > doc.page_count:
            raise PDFError(f"Page {page_number} is outside 1-{doc.page_count}.")
        key = hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()[:12]
        target = directory / f"{path.stem}-{key}-page-{page_number}.png"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            doc[page_number - 1].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).save(
                str(target)
            )
        except (RuntimeError, ValueError, OSError) as exc:
            raise PDFError(f"Unable to render preview: {exc}") from exc
    return target
