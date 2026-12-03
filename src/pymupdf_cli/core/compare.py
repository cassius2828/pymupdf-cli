"""Raster-based visual comparison; does not prove redaction completeness."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops, ImageEnhance

from .pdf import PDFError, _open_document


def compare(before: Path, after: Path, output_dir: Path, *, dpi: int = 96) -> dict:
    if before.resolve() == after.resolve():
        raise PDFError("Choose two different PDF paths for comparison.")
    if dpi < 36 or dpi > 200:
        raise PDFError("--dpi must be between 36 and 200.")
    with _open_document(before) as left, _open_document(after) as right:
        count = max(left.page_count, right.page_count)
        if not count:
            raise PDFError("Neither PDF has pages.")
        if left.page_count != right.page_count:
            raise PDFError("PDFs have different page counts; visual comparison is refused.")
        if output_dir.exists() and any(output_dir.iterdir()):
            raise PDFError("Comparison directory is not empty; select a new output directory.")
        output_dir.mkdir(parents=True, exist_ok=True)
        pages = []
        scale = dpi / 72
        for index in range(count):
            images = []
            for doc in (left, right):
                pix = doc[index].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
            a, b = images
            if a.size != b.size:
                raise PDFError(f"Page {index + 1} dimensions differ.")
            diff = ImageChops.difference(a, b)
            changes = sum(1 for pixel in diff.convert("L").getdata() if pixel > 10)
            denominator = a.width * a.height
            highlight = ImageEnhance.Contrast(diff).enhance(3)
            sheet = Image.new("RGB", (a.width * 3, a.height), "white")
            sheet.paste(a, (0, 0))
            sheet.paste(b, (a.width, 0))
            sheet.paste(highlight, (2 * a.width, 0))
            name = f"page-{index + 1:03d}.png"
            sheet.save(output_dir / name)
            # Individual images enable opening/zooming any view independently.
            individual = {
                "original": f"page-{index + 1:03d}-original.png",
                "modified": f"page-{index + 1:03d}-modified.png",
                "difference": f"page-{index + 1:03d}-difference.png",
            }
            for view, image in (
                ("original", a),
                ("modified", b),
                ("difference", highlight),
            ):
                image.save(output_dir / individual[view])
            pages.append({
                "page": index + 1,
                "changed_pixels": changes,
                "changed_percent": round(100 * changes / denominator, 4),
                "comparison_image": name,
                "views": individual,
            })
        report = {
            "schema_version": 1,
            "original": str(before),
            "modified": str(after),
            "original_sha256": hashlib.sha256(before.read_bytes()).hexdigest(),
            "modified_sha256": hashlib.sha256(after.read_bytes()).hexdigest(),
            "dpi": dpi,
            "pixel_threshold": 10,
            "pages": pages,
            "note": "Side-by-side: original, modified, enhanced pixel differences. "
                    "This is visual only; inspect text, metadata, attachments, and OCR separately.",
        }
        (output_dir / "comparison.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        return report
