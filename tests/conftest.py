"""Self-contained PDF fixtures; no third-party documents committed."""

from pathlib import Path

import pymupdf
import pytest


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    path = tmp_path / "sample.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 100), "Example Name")
        page.insert_text((50, 130), "Keep this sentence.")
        doc.save(path)
    return path
