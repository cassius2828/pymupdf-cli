"""Page selection and text search helpers (no OCR).

Default literal mode delegates to PyMuPDF for cross-line matching. Regex and
case-sensitive matching work within individual text lines using character bboxes.
"""
from __future__ import annotations

import re
from collections.abc import Sequence

import pymupdf


class MatchError(ValueError):
    """Invalid search configuration."""


def pages_from_spec(spec: str | None, count: int) -> list[int]:
    if spec is None or spec.strip().lower() == "all":
        return list(range(count))
    chosen: set[int] = set()
    for item in spec.split(","):
        token = item.strip()
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", token)
        if not match:
            raise MatchError(f"Invalid page selection {token!r}; use 1,3-5.")
        start, end = int(match.group(1)), int(match.group(2) or match.group(1))
        if start < 1 or end < start or end > count:
            raise MatchError(f"Page {token!r} outside the 1-{count} page range.")
        chosen.update(range(start - 1, end))
    if not chosen:
        raise MatchError("Page selection cannot be empty.")
    return sorted(chosen)


def find_on_page(
    page: pymupdf.Page,
    terms: Sequence[str],
    *,
    mode: str = "literal",
    case_sensitive: bool = False,
) -> list[dict]:
    if mode not in ("literal", "regex"):
        raise MatchError("Match mode must be 'literal' or 'regex'.")
    if not terms or any(not isinstance(t, str) or not t.strip() for t in terms):
        raise MatchError("Supply one or more nonempty --text strings.")
    matches: list[dict] = []
    for term in dict.fromkeys(terms):
        if mode == "literal" and not case_sensitive:
            for rect in page.search_for(term):
                matches.append({"text": term, "rect": [float(n) for n in rect]})
            continue
        try:
            expression = re.compile(
                re.escape(term) if mode == "literal" else term,
                0 if case_sensitive else re.IGNORECASE,
            )
        except re.error as exc:
            raise MatchError(f"Invalid regular expression {term!r}: {exc}") from exc
        raw = page.get_text("rawdict")
        for block in raw["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                chars = [
                    ch
                    for span in line.get("spans", [])
                    for ch in span.get("chars", [])
                ]
                source = "".join(ch["c"] for ch in chars)
                for found in expression.finditer(source):
                    if found.start() == found.end():
                        continue
                    selection = chars[found.start(): found.end()]
                    rect = pymupdf.Rect(selection[0]["bbox"])
                    for char in selection[1:]:
                        rect |= pymupdf.Rect(char["bbox"])
                    matches.append({"text": term, "rect": list(rect)})
    return matches
