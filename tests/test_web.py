"""Local-only web application integration tests using synthetic PDFs."""
import io
import json

import pymupdf
from fastapi.testclient import TestClient

from pymupdf_cli.web.server import create_app


def client(tmp_path):
    workspace = tmp_path / ".workspace"
    app = create_app(workspace)
    browser = TestClient(app)
    response = browser.get("/")
    assert response.status_code == 200
    # Server-side session key is embedded in the HTML page.
    from html.parser import HTMLParser

    class MetaParser(HTMLParser):
        value = None

        def handle_starttag(self, tag, attrs):
            data = dict(attrs)
            if tag == "meta" and data.get("name") == "local-token":
                self.value = data["content"]

    parser = MetaParser()
    parser.feed(response.text)
    return browser, workspace, {"X-Local-Token": parser.value}


def make_pdf():
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 60), "Example Name")
        return doc.tobytes()


def test_home_and_assets(tmp_path):
    browser, _, _ = client(tmp_path)
    assert browser.get("/assets/styles.css").status_code == 200
    assert browser.get("/assets/app.js").status_code == 200
    assert browser.get("/api/files").json() == {"files": []}


def test_upload_redact_and_preview(tmp_path):
    browser, workspace, headers = client(tmp_path)
    payload = make_pdf()
    response = browser.post(
        "/api/upload", files={"file": ("sample.pdf", io.BytesIO(payload), "application/pdf")},
        headers=headers
    )
    assert response.status_code == 200, response.text
    assert (workspace / "inputs" / "sample.pdf").exists()
    assert browser.get("/api/file/inputs/sample.pdf").status_code == 200
    request = {
        "operation": "redact", "file": "inputs/sample.pdf", "terms": ["Example Name"],
        "pages": "all"
    }
    modified = browser.post("/api/operate", json=request, headers=headers)
    assert modified.status_code == 200, modified.text
    result = modified.json()["result"]
    assert result["output"] == "outputs/sample-redacted.pdf"
    assert result["validation"]["valid"]
    assert browser.get("/api/file/outputs/sample-redacted.pdf").status_code == 200
    with pymupdf.open(workspace / "inputs" / "sample.pdf") as original:
        assert "Example Name" in original[0].get_text()


def test_post_requires_session_token(tmp_path):
    browser, _, _ = client(tmp_path)
    response = browser.post(
        "/api/operate", json={"operation": "inspect", "file": "inputs/test.pdf"}
    )
    assert response.status_code == 403


def test_rejects_path_traversal_and_wrong_origin(tmp_path):
    browser, _, headers = client(tmp_path)
    traversal = browser.post(
        "/api/operate",
        json={"operation": "inspect", "file": "../outside.pdf"},
        headers=headers,
    )
    assert traversal.status_code == 403
    crossed = browser.post(
        "/api/upload",
        files={"file": ("bad.pdf", b"not pdf", "application/pdf")},
        headers={**headers, "Origin": "https://example.org"},
    )
    assert crossed.status_code == 403


def test_rejects_bad_file_and_existing_output(tmp_path):
    browser, workspace, headers = client(tmp_path)
    bad = browser.post(
        "/api/upload", files={"file": ("bad.pdf", b"not a pdf", "application/pdf")},
        headers=headers,
    )
    assert bad.status_code == 400
    assert not (workspace / "inputs" / "bad.pdf").exists()
    browser.post(
        "/api/upload",
        files={"file": ("sample.pdf", make_pdf(), "application/pdf")}, headers=headers,
    )
    task = {"operation": "redact", "file": "inputs/sample.pdf", "terms": ["Example Name"]}
    assert browser.post("/api/operate", json=task, headers=headers).status_code == 200
    assert browser.post("/api/operate", json=task, headers=headers).status_code == 400


def test_compare_and_inspect(tmp_path):
    browser, _, headers = client(tmp_path)
    browser.post(
        "/api/upload",
        files={"file": ("sample.pdf", make_pdf(), "application/pdf")},
        headers=headers
    )
    info = browser.post(
        "/api/operate", json={"operation": "inspect", "file": "inputs/sample.pdf"},
        headers=headers
    )
    assert info.status_code == 200
    assert info.json()["result"]["page_count"] == 1
    browser.post(
        "/api/operate",
        json={"operation": "redact", "file": "inputs/sample.pdf", "terms": ["Example Name"]},
        headers=headers
    )
    diff = browser.post(
        "/api/operate",
        json={
            "operation": "compare", "file": "inputs/sample.pdf",
            "other_file": "outputs/sample-redacted.pdf"
        },
        headers=headers
    )
    assert diff.status_code == 200, diff.text
    image = diff.json()["result"]["images"][0]
    assert browser.get(image).status_code == 200
