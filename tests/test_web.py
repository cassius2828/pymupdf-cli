"""Local-only web application integration tests using synthetic PDFs."""
import io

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
    assert (workspace / "inputs" / "original_sample.pdf").exists()
    assert browser.get("/api/file/inputs/original_sample.pdf").status_code == 200
    request = {
        "operation": "redact", "file": "inputs/original_sample.pdf", "terms": ["Example Name"],
        "pages": "all"
    }
    modified = browser.post("/api/operate", json=request, headers=headers)
    assert modified.status_code == 200, modified.text
    result = modified.json()["result"]
    assert result["output"] == "outputs/modified_sample-redacted.pdf"
    assert result["validation"]["valid"]
    assert browser.get("/api/file/outputs/modified_sample-redacted.pdf").status_code == 200
    with pymupdf.open(workspace / "inputs" / "original_sample.pdf") as original:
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
    assert not (workspace / "inputs" / "original_bad.pdf").exists()
    browser.post(
        "/api/upload",
        files={"file": ("sample.pdf", make_pdf(), "application/pdf")}, headers=headers,
    )
    task = {"operation": "redact", "file": "inputs/original_sample.pdf", "terms": ["Example Name"]}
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
        "/api/operate", json={"operation": "inspect", "file": "inputs/original_sample.pdf"},
        headers=headers
    )
    assert info.status_code == 200
    assert info.json()["result"]["page_count"] == 1
    browser.post(
        "/api/operate",
        json={"operation": "redact", "file": "inputs/original_sample.pdf", "terms": ["Example Name"]},
        headers=headers
    )
    diff = browser.post(
        "/api/operate",
        json={
            "operation": "compare", "file": "inputs/original_sample.pdf",
            "other_file": "outputs/modified_sample-redacted.pdf"
        },
        headers=headers
    )
    assert diff.status_code == 200, diff.text
    image = diff.json()["result"]["images"][0]
    assert browser.get(image).status_code == 200


def test_file_listing_categories_and_saved_prefixes(tmp_path):
    browser, workspace, headers = client(tmp_path)
    first = browser.post(
        "/api/upload", files={"file": ("demo.pdf", make_pdf(), "application/pdf")},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    assert first.json()["path"] == "inputs/original_demo.pdf"
    operation = browser.post(
        "/api/operate",
        json={
            "operation": "redact", "file": "inputs/original_demo.pdf",
            "terms": ["Example Name"],
        },
        headers=headers,
    )
    assert operation.status_code == 200, operation.text
    assert operation.json()["result"]["output"] == "outputs/modified_demo-redacted.pdf"
    listing = browser.get("/api/files").json()["files"]
    assert {(item["kind"], item["name"]) for item in listing} == {
        ("original", "original_demo.pdf"),
        ("modified", "modified_demo-redacted.pdf"),
    }
    assert (workspace / "outputs" / "modified_demo-redacted.pdf").exists()
    assert "file-filter" in browser.get("/").text


def test_custom_output_name_gets_modified_prefix(tmp_path):
    browser, _, headers = client(tmp_path)
    browser.post(
        "/api/upload", files={"file": ("original_demo.pdf", make_pdf(), "application/pdf")},
        headers=headers,
    )
    created = browser.post(
        "/api/operate",
        json={
            "operation": "redact", "file": "inputs/original_demo.pdf",
            "terms": ["Example Name"], "output_name": "custom.pdf",
        },
        headers=headers,
    )
    assert created.status_code == 200, created.text
    assert created.json()["result"]["output"] == "outputs/modified_custom.pdf"


def test_existing_legacy_filenames_stay_unchanged(tmp_path):
    browser, workspace, _ = client(tmp_path)
    (workspace / "inputs" / "legacy.pdf").write_bytes(make_pdf())
    (workspace / "outputs" / "legacy-redacted.pdf").write_bytes(make_pdf())
    found = browser.get("/api/files").json()["files"]
    assert {(i["name"], i["kind"]) for i in found} == {
        ("legacy.pdf", "original"), ("legacy-redacted.pdf", "modified")
    }
    assert (workspace / "inputs" / "legacy.pdf").exists()
    assert (workspace / "outputs" / "legacy-redacted.pdf").exists()


def test_transparent_is_web_default(tmp_path):
    browser, _, _ = client(tmp_path)
    assert 'id="transparent" type="checkbox" checked' in browser.get("/").text
    from pymupdf_cli.web.server import Operation

    assert Operation(operation="redact", file="inputs/test.pdf").transparent is True
    assert Operation(operation="redact", file="inputs/test.pdf", transparent=False).transparent is False
