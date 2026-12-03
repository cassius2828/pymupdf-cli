(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const token = document.querySelector('meta[name="local-token"]').content;
  const state = { files: [], chosen: "" };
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
  const pdfPreview = (path, extra) => {
    $("results").replaceChildren();
    const header = document.createElement("div");
    header.className = "result-header";
    const title = document.createElement("strong");
    title.textContent = path.split("/").pop();
    const open = document.createElement("a");
    open.textContent = "Open PDF ↗";
    open.href = filenameURL(path);
    open.target = "_blank";
    open.rel = "noopener noreferrer";
    header.append(title, open);
    $("results").append(header);
    const wrap = document.createElement("div");
    wrap.className = "preview";
    const frame = document.createElement("iframe");
    frame.title = "PDF document preview";
    frame.src = filenameURL(path);
    wrap.append(frame);
    $("results").append(wrap);
    if (extra) {
      const info = document.createElement("pre");
      info.textContent = JSON.stringify(extra, null, 2);
      $("results").append(info);
    }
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
    const list = $("files");
    list.replaceChildren();
    if (!state.files.length) {
      const empty = document.createElement("div");
      empty.className = "placeholder";
      empty.textContent = "No PDFs yet. Add one below.";
      list.append(empty);
    }
    for (const item of state.files) {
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
      small.textContent = item.folder + " · " + (item.size / 1024).toFixed(1) + " KB";
      meta.append(strong, small);
      button.append(icon, meta);
      button.addEventListener("click", () => {
        $("file").value = item.path;
        state.chosen = item.path;
        list.querySelectorAll(".file-item").forEach(node => node.classList.remove("selected"));
        button.classList.add("selected");
        pdfPreview(item.path);
        setNotice("Previewing " + item.name);
      });
      list.append(button);
    }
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
        await populateFiles();
        pdfPreview(result.output, result.validation);
        setNotice("Saved " + result.redacted_rectangles + " redaction rectangle(s). Review the result.",
          result.validation.valid ? "success" : "error");
      } else if (op === "compare") {
        $("results").replaceChildren();
        for (const url of result.images) {
          const image = document.createElement("img");
          image.src = url;
          image.alt = "Original, modified and difference preview";
          image.className = "diff-image";
          $("results").append(image);
        }
        const summary = document.createElement("pre");
        summary.textContent = JSON.stringify(result.report.pages, null, 2);
        $("results").append(summary);
        setNotice("Comparison generated in .workspace/comparisons/.", "success");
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
  $("refresh").addEventListener("click", async () => {
    try { await populateFiles(); setNotice("File list refreshed."); }
    catch (error) { setNotice(error.message, "error"); }
  });
  $("file").addEventListener("change", (event) => {
    state.chosen = event.target.value;
    if (state.chosen) pdfPreview(state.chosen);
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
