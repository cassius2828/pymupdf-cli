"""Local-only FastAPI server. Paths never leave the configured workspace.

Web dependencies are optional: install with pip install -e ".[web]".
No network listeners beyond 127.0.0.1 are supported by the CLI launcher.
"""
from __future__ import annotations

import secrets
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from pymupdf_cli.core import batch, compare, pdf
from pymupdf_cli.core.highlights import highlight_matches

MAX_UPLOAD = 40 * 1024 * 1024
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".json": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".png": "image/png",
}


class Operation(BaseModel):
    operation: str
    file: str
    other_file: str | None = None
    terms: list[str] = Field(default_factory=list, max_length=50)
    pages: str = "all"
    match_mode: str = "literal"
    case_sensitive: bool = False
    transparent: bool = True
    output_name: str | None = None


def create_app(workspace: Path | None = None) -> FastAPI:
    root = (workspace or Path.cwd() / ".workspace").resolve()
    for name in ("inputs", "outputs", "previews", "reports", "comparisons"):
        (root / name).mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    app = FastAPI(title="PyMuPDF Local", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.workspace = root

    def resolve_file(name: str, allowed: tuple[str, ...] = ("inputs", "outputs")) -> Path:
        if not name or "\\" in name:
            raise HTTPException(400, "Invalid file path.")
        target = (root / name).resolve()
        if not any(target.is_relative_to(root / folder) for folder in allowed):
            raise HTTPException(403, "This file is outside an allowed workspace folder.")
        if not target.is_file() or target.suffix.lower() != ".pdf":
            raise HTTPException(404, "PDF not found.")
        return target

    def rel(path: Path) -> str:
        return path.resolve().relative_to(root).as_posix()

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # Reject cross-origin browser requests, including localhost DNS rebinding.
        host = request.headers.get("host", "").split(":")[0].lower()
        if host not in ("127.0.0.1", "localhost", "testserver"):
            return JSONResponse({"detail": "Local access only."}, status_code=403)
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") not in (
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            f"http://127.0.0.1:{request.url.port or 80}",
            f"http://localhost:{request.url.port or 80}",
            "http://testserver",
        ):
            return JSONResponse({"detail": "Cross-origin requests are blocked."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' blob: data:; frame-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'self'; object-src 'none'"
        )
        return response

    def csrf(value: str | None) -> None:
        if not value or not secrets.compare_digest(value, token):
            raise HTTPException(403, "Invalid session token. Reload the page.")

    @app.get("/", response_class=HTMLResponse)
    async def index():
        file = Path(__file__).parent / "static" / "index.html"
        html = file.read_text(encoding="utf-8").replace("__CSRF_TOKEN__", token)
        return HTMLResponse(html)

    @app.get("/assets/{filename}")
    async def assets(filename: str):
        if filename not in ("app.js", "styles.css"):
            raise HTTPException(404, "Asset not found.")
        return FileResponse(Path(__file__).parent / "static" / filename)

    @app.get("/api/files")
    async def files():
        result = []
        for folder in ("inputs", "outputs"):
            kind = "original" if folder == "inputs" else "modified"
            for path in sorted((root / folder).glob("*.pdf"), key=lambda item: item.name.lower()):
                if not path.is_file() or not path.resolve().is_relative_to(root / folder):
                    continue
                result.append({
                    "path": rel(path), "name": path.name,
                    "folder": folder, "kind": kind, "size": path.stat().st_size,
                })
        return {"files": result}

    @app.get("/api/file/{folder}/{filename}")
    async def view_pdf(folder: str, filename: str):
        if folder not in ("inputs", "outputs"):
            raise HTTPException(404, "File not found.")
        path = resolve_file(f"{folder}/{filename}")
        return FileResponse(path, media_type="application/pdf", headers={
            "Content-Disposition": f'inline; filename="{path.name}"',
            "X-Content-Type-Options": "nosniff",
        })

    @app.delete("/api/file/{folder}/{filename}")
    async def delete_pdf(
        folder: str,
        filename: str,
        x_local_token: str | None = Header(default=None),
    ):
        """Delete exactly one saved PDF from the local inputs/outputs folders."""
        csrf(x_local_token)
        if folder not in ("inputs", "outputs"):
            raise HTTPException(404, "File not found.")
        # Restrict deletion to a direct, non-symlink PDF within the workspace.
        if (not filename or filename in (".", "..")
                or Path(filename).name != filename or "\\" in filename
                or not filename.lower().endswith(".pdf")):
            raise HTTPException(400, "Invalid PDF filename.")
        path = root / folder / filename
        if path.is_symlink():
            raise HTTPException(403, "Cannot delete a symbolic link.")
        if not path.is_file():
            raise HTTPException(404, "PDF not found.")
        try:
            path.unlink()
        except OSError as exc:
            raise HTTPException(409, f"Could not delete PDF: {exc}") from exc
        return {"deleted": rel(path)}

    @app.post("/api/upload")
    async def upload(
        file: Annotated[UploadFile, File()], x_local_token: str | None = Header(default=None),
    ):
        csrf(x_local_token)
        if not file.filename or Path(file.filename).suffix.lower() != ".pdf":
            raise HTTPException(400, "Upload a PDF file.")
        # Browser filenames are not trusted, even on localhost.
        filename = Path(file.filename.replace("\\", "/")).name
        # Categorize newly imported PDFs on disk, without duplicating existing prefixes.
        filename = filename if filename.lower().startswith("original_") else f"original_{filename}"
        destination = root / "inputs" / filename
        if destination.exists():
            raise HTTPException(409, "File already exists. Rename it before uploading.")
        staging = root / "inputs" / f".{uuid.uuid4().hex}.upload"
        length = 0
        try:
            with staging.open("xb") as handle:
                while chunk := await file.read(1024 * 1024):
                    length += len(chunk)
                    if length > MAX_UPLOAD:
                        raise HTTPException(413, "File exceeds the 40 MB upload limit.")
                    handle.write(chunk)
            if not staging.read_bytes()[:5] == b"%PDF-":
                raise HTTPException(400, "Invalid PDF signature.")
            pdf.inspect(staging)
            staging.rename(destination)
        except (pdf.PDFError, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            staging.unlink(missing_ok=True)
            await file.close()
        return {"path": rel(destination)}

    @app.post("/api/operate")
    async def operate(request: Operation, x_local_token: str | None = Header(default=None)):
        csrf(x_local_token)
        operation = request.operation
        if operation not in {"inspect", "extract", "search", "redact", "validate", "compare"}:
            raise HTTPException(400, "Unsupported operation.")
        source = resolve_file(request.file)
        opts = {
            "pages": request.pages,
            "mode": request.match_mode,
            "case_sensitive": request.case_sensitive,
        }
        try:
            if operation == "inspect":
                return {"result": pdf.inspect(source)}
            if operation == "extract":
                extracted = pdf.extract(source)
                return {"result": {"text": extracted[:150000], "truncated": len(extracted) > 150000}}
            if operation == "search":
                matches = pdf.search(source, request.terms, **opts)
                preview_url = None
                if matches:
                    filename = f"highlight-{uuid.uuid4().hex}.pdf"
                    target = root / "previews" / filename
                    highlight_matches(source, target, matches)
                    preview_url = f"/api/highlight/{filename}"
                return {"result": {
                    "matches": matches,
                    "highlighted_preview": preview_url,
                    "note": "Orange outlines show selectable-text matches. This preview is not a redacted PDF.",
                }}
            if operation == "validate":
                return {"result": pdf.validate(source, request.terms, audit=True, **opts)}
            if operation == "redact":
                if not request.terms:
                    raise pdf.PDFError("Enter at least one string to redact.")
                if request.output_name:
                    filename = request.output_name
                else:
                    basename = source.stem
                    if basename.lower().startswith("original_"):
                        basename = basename[len("original_"):]
                    elif basename.lower().startswith("modified_"):
                        basename = basename[len("modified_"):]
                    filename = f"{basename}-redacted.pdf"
                if (Path(filename).name != filename or filename in (".", "..")
                        or not filename.lower().endswith(".pdf")):
                    raise pdf.PDFError("Output must be a plain .pdf filename, not a path.")
                if not filename.lower().startswith("modified_"):
                    filename = f"modified_{filename}"
                destination = root / "outputs" / filename
                # Exclusive output behavior: never overwrite from the web interface.
                count = pdf.redact(
                    source, destination, request.terms, **opts,
                    transparent=request.transparent, overwrite=False,
                )
                audit = pdf.validate(destination, request.terms, audit=True, **opts)
                return {"result": {
                    "output": rel(destination), "redacted_rectangles": count, "validation": audit,
                }}
            if not request.other_file:
                raise pdf.PDFError("Choose a second PDF for visual comparison.")
            other = resolve_file(request.other_file)
            dest = root / "comparisons" / uuid.uuid4().hex
            report = compare.compare(source, other, dest)
            return {"result": {
                "report": report,
                "images": [f"/api/comparison/{dest.name}/{item['comparison_image']}"
                           for item in report["pages"]],
                "views": [
                    {
                        "page": item["page"],
                        "changed_percent": item["changed_percent"],
                        "images": {
                            name: f"/api/comparison/{dest.name}/{filename}"
                            for name, filename in item["views"].items()
                        },
                    }
                    for item in report["pages"]
                ],
            }}
        except (pdf.PDFError, OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/highlight/{filename}")
    async def highlighted_preview(filename: str):
        if not filename.startswith("highlight-") or not filename.endswith(".pdf"):
            raise HTTPException(404, "Preview not found.")
        identifier = filename[len("highlight-"):-len(".pdf")]
        if len(identifier) != 32 or any(ch not in "0123456789abcdef" for ch in identifier):
            raise HTTPException(404, "Preview not found.")
        target = (root / "previews" / filename).resolve()
        if not target.is_relative_to(root / "previews") or not target.is_file():
            raise HTTPException(404, "Preview not found.")
        return FileResponse(target, media_type="application/pdf",
                            headers={"Content-Disposition": 'inline; filename="search-preview.pdf"'})

    @app.get("/api/comparison/{job}/{image}")
    async def comparison_image(job: str, image: str):
        if not (len(job) == 32 and all(char in "0123456789abcdef" for char in job)):
            raise HTTPException(404, "Comparison not found.")
        import re
        if not re.fullmatch(
            r"page-[0-9]{3}(?:-(?:original|modified|difference))?[.]png", image
        ):
            raise HTTPException(404, "Comparison not found.")
        path = root / "comparisons" / job / image
        if not path.is_file() or not path.resolve().is_relative_to(root / "comparisons"):
            raise HTTPException(404, "Comparison not found.")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/manifests")
    async def manifests():
        return {"manifests": sorted(
            path.name for path in root.glob("*.json") if path.is_file()
        )}

    @app.post("/api/batch/{filename}")
    async def execute_batch(filename: str, x_local_token: str | None = Header(default=None)):
        csrf(x_local_token)
        if Path(filename).name != filename or not filename.endswith(".json"):
            raise HTTPException(400, "Invalid manifest filename.")
        manifest = root / filename
        if not manifest.is_file():
            raise HTTPException(404, "Manifest not found.")
        # Restrict input/output paths to workspace, even in manually authored manifests.
        import json
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            for job in data.get("jobs", []):
                for field, folder in (("input", "inputs"), ("output", "outputs")):
                    if field in job:
                        target = (root / job[field]).resolve()
                        if not target.is_relative_to(root / folder):
                            raise pdf.PDFError(
                                f"Batch {field} paths must stay inside .workspace/{folder}/."
                            )
            report = batch.run_manifest(
                manifest, report_path=root / "reports" / f"{uuid.uuid4().hex}.json"
            )
        except (ValueError, KeyError, TypeError, OSError, pdf.PDFError) as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"result": report}

    return app
