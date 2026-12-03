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
    for view in ("original", "modified", "difference"):
        isolated = diff.json()["result"]["views"][0]["images"][view]
        assert browser.get(isolated).status_code == 200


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


def test_search_highlights_matches_without_modifying_original(tmp_path):
    browser, workspace, headers = client(tmp_path)
    upload = browser.post(
        "/api/upload",
        files={"file": ("example.pdf", make_pdf(), "application/pdf")},
        headers=headers,
    )
    assert upload.status_code == 200, upload.text
    original = workspace / "inputs" / "original_example.pdf"
    before = original.read_bytes()
    response = browser.post(
        "/api/operate",
        json={
            "operation": "search",
            "file": "inputs/original_example.pdf",
            "terms": ["Example Name"],
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    results = response.json()["result"]
    assert len(results["matches"]) == 1
    url = results["highlighted_preview"]
    assert url.startswith("/api/highlight/highlight-")
    preview = browser.get(url)
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("application/pdf")
    with pymupdf.open(stream=preview.content, filetype="pdf") as document:
        assert "Example Name" in document[0].get_text()
        assert document[0].get_drawings()  # Orange rectangle is actually drawn in copy.
    assert original.read_bytes() == before
    assert not list((workspace / "outputs").glob("*.pdf"))
    assert list((workspace / "previews").glob("highlight-*.pdf"))


def test_search_with_no_matches_does_not_create_highlight_pdf(tmp_path):
    browser, workspace, headers = client(tmp_path)
    browser.post("/api/upload", files={"file": ("example.pdf", make_pdf(), "application/pdf")}, headers=headers)
    result = browser.post(
        "/api/operate",
        json={"operation": "search", "file": "inputs/original_example.pdf",
              "terms": ["Not present"]},
        headers=headers,
    )
    assert result.status_code == 200, result.text
    assert result.json()["result"]["matches"] == []
    assert result.json()["result"]["highlighted_preview"] is None
    assert not list((workspace / "previews").glob("highlight-*.pdf"))


def test_highlight_preview_route_rejects_untrusted_paths(tmp_path):
    browser, _, _ = client(tmp_path)
    assert browser.get("/api/highlight/highlight-not-a-uuid.pdf").status_code == 404


def test_delete_saved_original_pdf_and_refresh_listing(tmp_path):
    browser, workspace, headers = client(tmp_path)
    response = browser.post(
        "/api/upload", files={"file": ("demo.pdf", make_pdf(), "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    target = workspace / "inputs" / "original_demo.pdf"
    assert target.exists()
    deleted = browser.delete("/api/file/inputs/original_demo.pdf", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == "inputs/original_demo.pdf"
    assert not target.exists()
    assert browser.get("/api/files").json()["files"] == []


def test_delete_requires_token_and_preserves_file(tmp_path):
    browser, workspace, _ = client(tmp_path)
    target = workspace / "outputs" / "modified_test.pdf"
    target.write_bytes(make_pdf())
    response = browser.delete("/api/file/outputs/modified_test.pdf")
    assert response.status_code == 403
    assert target.exists()


def test_delete_modified_does_not_delete_original(tmp_path):
    browser, workspace, headers = client(tmp_path)
    browser.post(
        "/api/upload", files={"file": ("demo.pdf", make_pdf(), "application/pdf")},
        headers=headers,
    )
    original = workspace / "inputs" / "original_demo.pdf"
    modified = workspace / "outputs" / "modified_demo.pdf"
    modified.write_bytes(make_pdf())
    response = browser.delete("/api/file/outputs/modified_demo.pdf", headers=headers)
    assert response.status_code == 200, response.text
    assert original.exists()
    assert not modified.exists()


def test_delete_refuses_workspace_escape_and_unknown_folder(tmp_path):
    browser, workspace, headers = client(tmp_path)
    outside = tmp_path / "not-in-workspace.pdf"
    outside.write_bytes(make_pdf())
    unknown = browser.delete("/api/file/reports/data.pdf", headers=headers)
    assert unknown.status_code == 404
    traversal = browser.delete("/api/file/inputs/%2E%2E%2F%2E%2E%2Fnot-in-workspace.pdf", headers=headers)
    assert traversal.status_code in (400, 403, 404)
    assert outside.exists()
    assert not list((workspace / "inputs").glob("*.pdf"))


def test_delete_symlink_is_refused(tmp_path):
    browser, workspace, headers = client(tmp_path)
    original = workspace / "inputs" / "original_target.pdf"
    original.write_bytes(make_pdf())
    linked = workspace / "inputs" / "linked.pdf"
    linked.symlink_to(original)
    attempt = browser.delete("/api/file/inputs/linked.pdf", headers=headers)
    assert attempt.status_code == 403
    assert original.is_file()
    assert linked.is_symlink()
