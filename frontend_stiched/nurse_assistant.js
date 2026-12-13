"use strict";
// Reference screen client. Treats every server string as text, never as markup.
(function () {
  const $ = (id) => document.getElementById(id);

  function phase() {
    const h = new Date().getHours();
    return h < 8 ? "morning" : h < 17 ? "day" : h < 21 ? "evening" : "night";
  }
  function tick() {
    document.documentElement.dataset.phase = phase();
    $("clock").textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  tick();
  setInterval(tick, 10000);

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

  async function api(path, options) {
    const res = await fetch(path, Object.assign({ cache: "no-store" }, options));
    let data = null;
    try { data = await res.json(); } catch (_) { /* fall through */ }
    if (!res.ok) {
      const message = data && data.error ? data.error : "The gateway could not complete that request.";
      const err = new Error(message);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  // ---- Library status ----
  api("/api/status").then((s) => {
    $("status").textContent = `${s.papers} papers · ${s.chunks} passages`;
    $("libmeta").textContent = s.generation_ready ? "Grounded answers" : "Sources only";
  }).catch(() => { $("status").textContent = "Library unavailable"; });

  // ---- Ask the reference library ----
  const askForm = $("askForm");
  askForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const question = $("question").value.trim();
    const answer = $("answer");
    const sourcesBox = $("sourcesBox");
    clear(answer);
    sourcesBox.hidden = true;
    if (question.length < 3) {
      answer.appendChild(el("div", "msg warn", "Enter a question of at least 3 characters."));
      return;
    }
    $("askBtn").disabled = true;
    $("askState").textContent = "Searching references…";
    try {
      const data = await api("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      renderAnswer(data);
    } catch (err) {
      clear(answer);
      answer.appendChild(el("div", "msg warn", err.message));
    } finally {
      $("askBtn").disabled = false;
      $("askState").textContent = "";
    }
  });

  function renderAnswer(data) {
    const answer = $("answer");
    clear(answer);
    if (data.message) answer.appendChild(el("div", "msg", data.message));
    (data.points || []).forEach((p) => {
      const card = el("div", "point");
      const map = { S1: "Source 1", S2: "Source 2", S3: "Source 3", S4: "Source 4", S5: "Source 5" };
      card.appendChild(el("div", "ref", map[p.source_id] || p.source_id));
      card.appendChild(el("div", null, p.text));
      if (p.evidence) card.appendChild(el("blockquote", null, p.evidence));
      answer.appendChild(card);
    });
    if (data.notice) answer.appendChild(el("div", "msg", data.notice));
    renderSources(data.sources || []);
  }

  function renderSources(sources) {
    const box = $("sourcesBox");
    const list = $("sources");
    clear(list);
    $("srcCount").textContent = String(sources.length);
    if (!sources.length) { box.hidden = true; return; }
    sources.forEach((s) => {
      const node = el("div", "src");
      const meta = el("div", "meta");
      meta.appendChild(el("b", null, `[${s.id}] ${s.title || s.file}`));
      meta.appendChild(document.createTextNode(` · ${s.category} · p.${s.page}`));
      node.appendChild(meta);
      node.appendChild(el("div", null, s.text));
      list.appendChild(node);
    });
    box.hidden = false;
  }

  // ---- Local document OCR ----
  const fileInput = $("file");
  const TYPES = {
    pdf: "application/pdf", png: "image/png", jpg: "image/jpeg",
    jpeg: "image/jpeg", webp: "image/webp",
  };
  function fileType(file) {
    if (file.type && Object.values(TYPES).includes(file.type)) return file.type;
    const ext = (file.name.split(".").pop() || "").toLowerCase();
    return TYPES[ext] || null;
  }
  fileInput.addEventListener("change", () => {
    $("ocrBtn").disabled = !fileInput.files.length;
    $("ocrState").textContent = "";
  });

  $("ocrForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = fileInput.files[0];
    const result = $("ocrResult");
    clear(result);
    if (!file) return;
    const type = fileType(file);
    if (!type) {
      result.appendChild(el("div", "msg warn", "Upload a PDF, PNG, JPEG or WebP document."));
      return;
    }
    if (file.size === 0 || file.size > 8 * 1024 * 1024) {
      result.appendChild(el("div", "msg warn", "Upload must be between 1 byte and 8 MB."));
      return;
    }
    $("ocrBtn").disabled = true;
    $("ocrState").textContent = "Reading locally…";
    try {
      const data = await api("/api/extract", {
        method: "POST",
        headers: { "Content-Type": type },
        body: file,
      });
      renderOcr(data);
    } catch (err) {
      clear(result);
      result.appendChild(el("div", "msg warn", err.message));
    } finally {
      $("ocrBtn").disabled = false;
      $("ocrState").textContent = "";
    }
  });

  function renderOcr(data) {
    const result = $("ocrResult");
    clear(result);
    if (data.notice) result.appendChild(el("div", "msg", data.notice));
    (data.pages || []).forEach((page) => {
      const card = el("div", "ocr-page");
      card.appendChild(el("div", "meta", `Page ${page.page} · ${page.method}`));
      (page.lines || []).forEach((line) => {
        const row = el("div", "ocr-line" + (line.review_required ? " review" : ""));
        row.textContent = line.confidence == null
          ? line.text
          : `${line.text}  (${Math.round(line.confidence * 100)}%)`;
        card.appendChild(row);
      });
      if (page.fields && page.fields.length) {
        const wrap = el("div", "fields");
        wrap.appendChild(el("div", "meta", "Candidate values — verify against the original"));
        const table = el("table");
        const head = el("tr");
        ["Measurement", "Value", "Unit"].forEach((h) => head.appendChild(el("th", null, h)));
        table.appendChild(head);
        page.fields.forEach((f) => {
          const tr = el("tr");
          tr.appendChild(el("td", null, f.name));
          tr.appendChild(el("td", null, f.value));
          tr.appendChild(el("td", null, f.unit));
          table.appendChild(tr);
        });
        wrap.appendChild(table);
        card.appendChild(wrap);
      }
      result.appendChild(card);
    });
    if (!data.pages || !data.pages.length) {
      result.appendChild(el("div", "msg", "No readable text was found."));
    }
  }
})();
