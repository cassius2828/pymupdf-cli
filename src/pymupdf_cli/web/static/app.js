(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const token = document.querySelector('meta[name="local-token"]').content;
  const state = { files: [], chosen: "", filter: "all" };
  const escapeHTML = (text) => String(text).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);
  const setNotice = (message, kind = "") => {
    $("notice").className = "notice " + kind;
    $("notice").textContent = message;
  };
  const resultPre = (obj) => {
    const pre = document.createElement("pre");
    pre.textContent = typeof obj === "string" ? obj : JSON.stringify(obj, null, 2);
    $("results").replaceChildren(pre);
  };
  const endpoint = async (url, options = {}) => {
    const response = await fetch(url, options);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "Request failed.");
    return body;
  };
  const filenameURL = (path) => {
    const parts = path.split("/");
    return "/api/file/" + parts.map(encodeURIComponent).join("/");
  };
  const pdfPreview = (path, highlightedUrl = null, firstPage = 1) => {
    const view = $("pdf-view");
    view.replaceChildren();
    const frame = document.createElement("iframe");
    frame.className = "pdf-frame";
    frame.title = highlightedUrl ? "PDF preview with highlighted search matches" : "PDF document preview";
    frame.src = highlightedUrl ? highlightedUrl + "#page=" + firstPage : filenameURL(path);
    view.append(frame);
    $("pdf-open").href = highlightedUrl || filenameURL(path);
    $("pdf-open").hidden = false;
    $("clear-highlights").hidden = !highlightedUrl;
    $("highlight-legend").hidden = !highlightedUrl;
  };
  const expandComparison = (url, label, page) => {
    const dialog = $("comparison-dialog");
    const image = $("comparison-expanded-image");
    $("comparison-expanded-title").textContent = "Page " + page + " — " + label;
    image.src = url;
    image.alt = label + " on page " + page;
    $("comparison-open-image").href = url;
    $("comparison-zoom").value = "100";
    image.style.width = "100%";
    dialog.showModal();
  };
  const clearPdfPreview = () => {
    const view = $("pdf-view");
    view.replaceChildren();
    const empty = document.createElement("div");
    empty.className = "pdf-empty";
    empty.textContent = "Select a document to preview.";
    view.append(empty);
    $("pdf-open").hidden = true;
    $("clear-highlights").hidden = true;
    $("highlight-legend").hidden = true;
  };
  const comparisonPreview = (pages) => {
    const view = $("pdf-view");
    view.replaceChildren();
    $("pdf-open").hidden = true;
    $("clear-highlights").hidden = true;
    $("highlight-legend").hidden = true;
    const scroll = document.createElement("div");
    scroll.className = "comparison-scroll";
    const labels = { original: "Original", modified: "Modified", difference: "Difference" };
    for (const page of pages) {
      const title = document.createElement("div");
      title.className = "comparison-page-title";
      title.textContent = "Page " + page.page + " · " + page.changed_percent + "% pixels changed";
      scroll.append(title);
      const grid = document.createElement("div");
      grid.className = "comparison-grid";
      for (const [type, label] of Object.entries(labels)) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "comparison-tile";
        button.setAttribute("aria-label", "Expand " + label.toLowerCase() + " page " + page.page);
        const caption = document.createElement("span");
        caption.className = "comparison-tile-caption";
        caption.textContent = label + " · Click to expand ↗";
        const image = document.createElement("img");
        image.src = page.images[type];
        image.alt = label + " document preview, page " + page.page;
        image.loading = "lazy";
        button.append(caption, image);
        button.addEventListener("click", () => expandComparison(page.images[type], label, page.page));
        grid.append(button);
      }
      scroll.append(grid);
    }
    view.append(scroll);
  };
  const renderFiles = () => {
    const list = $("files");
    list.replaceChildren();
    const filtered = state.files.filter(
      (item) => state.filter === "all" || item.kind === state.filter
    );
    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "placeholder";
      empty.textContent = state.files.length
        ? "No " + state.filter + " PDFs in this workspace."
        : "No PDFs yet. Add an original below.";
      list.append(empty);
    }
    for (const item of filtered) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "file-item" + (item.path === state.chosen ? " selected" : "");
      const icon = document.createElement("span");
      icon.className = "file-icon";
      icon.textContent = "▤";
      const meta = document.createElement("span");
      meta.className = "meta";
      const strong = document.createElement("strong");
      strong.textContent = item.name;
      const small = document.createElement("small");
      small.textContent = item.kind + " · " + (item.size / 1024).toFixed(1) + " KB";
      meta.append(strong, small);
      const remove = document.createElement("button");
      // The sidebar card is a button; keep deletion as a sibling action (not a nested button).
      remove.type = "button";
      remove.className = "file-delete";
      remove.textContent = "×";
      remove.title = "Delete " + item.name;
      remove.setAttribute("aria-label", "Delete " + item.name);
      remove.addEventListener("click", async (event) => {
        event.stopPropagation();
        const label = item.kind === "original" ? "original" : "modified";
        if (!window.confirm(
          "Permanently delete this " + label + " PDF from your computer?\\n\\n" +
          item.name + "\\n\\nThis cannot be undone."
        )) return;
        remove.disabled = true;
        try {
          // Stop displaying the document before unlinking it on Windows.
          if (state.chosen === item.path) {
            clearPdfPreview();
            state.chosen = "";
            $("file").value = "";
          }
          if ($("other").value === item.path) $("other").value = "";
          await endpoint(filenameURL(item.path), {
            method: "DELETE", headers: { "X-Local-Token": token }
          });
          await populateFiles();
          setNotice("Deleted " + item.name + " from your local workspace.", "success");
        } catch (error) {
          await populateFiles().catch(() => {});
          setNotice(error.message || "Could not delete document.", "error");
        }
      });
      const row = document.createElement("div");
      row.className = "file-row";
      row.append(button, remove);
      button.append(icon, meta);
      button.addEventListener("click", () => {
        $("file").value = item.path;
        state.chosen = item.path;
        renderFiles();
        pdfPreview(item.path);
        setNotice("Selected " + item.name + ". Choose an operation to review results.");
      });
      list.append(row);
    }
    document.querySelectorAll(".file-filter").forEach((button) => {
      const active = button.dataset.filter === state.filter;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
  };
  const populateFiles = async () => {
    const data = await endpoint("/api/files");
    state.files = data.files;
    const previous = state.chosen || $("file").value;
    for (const id of ["file", "other"]) {
      const select = $(id);
      const saved = id === "file" ? previous : select.value;
      select.replaceChildren(new Option("Choose a PDF", ""));
      for (const item of state.files) {
        select.add(new Option(item.path, item.path));
      }
      if (state.files.some(item => item.path === saved)) select.value = saved;
    }
    state.chosen = $("file").value;
    renderFiles();

  };
  const operationChanged = () => {
    const op = $("operation").value;
    $("terms-wrap").hidden = !["redact", "search", "validate"].includes(op);
    $("other-wrap").hidden = op !== "compare";
    $("batch-wrap").hidden = op !== "batch";
    $("file").disabled = op === "batch";
    $("advanced").hidden = ["inspect", "extract", "compare", "batch"].includes(op);
    $("output-wrap").hidden = op !== "redact";
    $("transparent-wrap").hidden = op !== "redact";
    $("operation-hint").textContent = op === "redact"
      ? "Original remains unchanged. Existing output filenames are protected."
      : op === "batch" ? "Batch jobs use .workspace/ JSON manifests."
      : "Processing runs entirely on this computer.";
  };
  const addTerm = (value = "") => {
    const row = document.createElement("div");
    row.className = "term-row";
    const input = document.createElement("input");
    input.className = "term";
    input.placeholder = "Enter a word or phrase";
    input.setAttribute("aria-label", "Text to match");
    input.value = value;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "term-remove";
    remove.textContent = "×";
    remove.title = "Remove string";
    remove.setAttribute("aria-label", "Remove string");
    remove.addEventListener("click", () => {
      if ($("term-list").children.length > 1) row.remove();
      else input.value = "";
    });
    row.append(input, remove);
    $("term-list").append(row);
    input.focus();
  };
  const submit = async () => {
    const op = $("operation").value;
    if (op !== "batch" && !$("file").value) {
      setNotice("Choose a PDF first.", "error");
      return;
    }
    $("run").disabled = true;
    setNotice("Working on your PDF locally…");
    try {
      if (op === "batch") {
        const manifest = $("manifest").value;
        if (!manifest) throw new Error("Select a JSON manifest from .workspace/.");
        const response = await endpoint("/api/batch/" + encodeURIComponent(manifest), {
          method: "POST", headers: { "X-Local-Token": token }
        });
        resultPre(response.result);
        setNotice(response.result.passed ? "Batch finished successfully." : "Batch finished with errors.",
          response.result.passed ? "success" : "error");
        await populateFiles();
        return;
      }
      const payload = {
        operation: op, file: $("file").value, other_file: $("other").value || null,
        terms: [...document.querySelectorAll(".term")].map(item => item.value).filter(Boolean),
        pages: $("pages").value.trim() || "all", match_mode: $("match-mode").value,
        case_sensitive: $("case-sensitive").checked,
        transparent: $("transparent").checked,
        output_name: $("output").value.trim() || null
      };
      const response = await endpoint("/api/operate", {
        method: "POST", headers: { "Content-Type": "application/json", "X-Local-Token": token },
        body: JSON.stringify(payload)
      });
      const result = response.result;
      if (op === "redact") {
        state.chosen = result.output;
        await populateFiles();
        pdfPreview(result.output);
        resultPre({
          output: result.output,
          redacted_rectangles: result.redacted_rectangles,
          validation: result.validation
        });
        setNotice("Saved " + result.redacted_rectangles + " redaction rectangle(s). Review the result.",
          result.validation.valid ? "success" : "error");
      } else if (op === "compare") {
        comparisonPreview(result.views);
        resultPre(result.report);
        setNotice("Comparison generated in .workspace/comparisons/.", "success");
      } else if (op === "search") {
        resultPre(result);
        if (result.highlighted_preview && result.matches.length) {
          pdfPreview(payload.file, result.highlighted_preview, result.matches[0].page);
          setNotice("Found " + result.matches.length + " match(es). Orange boxes show where text was found.", "success");
        } else {
          pdfPreview(payload.file);
          setNotice("No matches found. Showing the original PDF.");
        }
      } else {
        resultPre(result);
        setNotice("Operation completed.", "success");
      }
    } catch (error) {
      setNotice(error.message || "Operation failed.", "error");
    } finally {
      $("run").disabled = false;
    }
  };
  document.querySelectorAll(".file-filter").forEach((button) => {
    button.addEventListener("click", () => {
      state.filter = button.dataset.filter;
      renderFiles();
    });
  });
  $("comparison-dialog-close").addEventListener("click", () => {
    $("comparison-dialog").close();
  });
  $("comparison-dialog").addEventListener("click", (event) => {
    if (event.target === $("comparison-dialog")) $("comparison-dialog").close();
  });
  $("comparison-zoom").addEventListener("input", (event) => {
    $("comparison-expanded-image").style.width = event.target.value + "%";
    $("comparison-zoom-value").textContent = event.target.value + "%";
  });
  $("clear-highlights").addEventListener("click", () => {
    const source = $("file").value;
    if (source) {
      pdfPreview(source);
      setNotice("Showing the unchanged original PDF.");
    }
  });
  $("refresh").addEventListener("click", async () => {
    try { await populateFiles(); setNotice("File list refreshed."); }
    catch (error) { setNotice(error.message, "error"); }
  });
  $("file").addEventListener("change", (event) => {
    state.chosen = event.target.value;
    renderFiles();
    if (state.chosen) { pdfPreview(state.chosen); setNotice("Document selected. Run an operation to see results."); }
  });
  $("upload").addEventListener("change", async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const body = new FormData();
      body.append("file", file);
      const result = await endpoint("/api/upload", {
        method: "POST", headers: { "X-Local-Token": token }, body
      });
      state.chosen = result.path;
      await populateFiles();
      pdfPreview(result.path);
      setNotice("PDF added to your local workspace.", "success");
    } catch (error) { setNotice(error.message, "error"); }
    event.target.value = "";
  });
  // Enter advances to a fresh text field instead of triggering processing.
  // Delegate from the list so this works for both initial and newly added inputs.
  $("term-list").addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.isComposing || !event.target.matches("input.term")) {
      return;
    }
    event.preventDefault();
    if (!event.target.value.trim()) return;
    const inputs = [...$("term-list").querySelectorAll("input.term")];
    const position = inputs.indexOf(event.target);
    const next = inputs[position + 1];
    if (next) {
      next.focus();
    } else {
      addTerm();
    }
  });
  $("add-term").addEventListener("click", () => addTerm());
  document.querySelector(".term-remove").addEventListener("click", () => {
    document.querySelector(".term").value = "";
  });
  $("operation").addEventListener("change", operationChanged);
  $("run").addEventListener("click", submit);
  const initialize = async () => {
    operationChanged();
    try {
      await populateFiles();
      const data = await endpoint("/api/manifests");
      $("manifest").replaceChildren(new Option("Choose a JSON manifest", ""));
      data.manifests.forEach(name => $("manifest").add(new Option(name, name)));
    } catch (error) { setNotice(error.message, "error"); }
  };
  initialize();
})();
