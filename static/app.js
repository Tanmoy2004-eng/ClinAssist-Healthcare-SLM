(() => {
  const $ = (id) => document.getElementById(id);
  const LABEL = { en: "English", bn: "বাংলা", hi: "हिन्दी" };
  let token = "";
  let scanPending = false;
  let uploadBusy = false;
  const el = (tag, props = {}, ...kids) => {
    const e = Object.assign(document.createElement(tag), props);
    kids.flat().forEach((k) => e.append(k));
    return e;
  };

  function track(r, badge) {
    if (r.review_ticket) badge.dataset.ticket = r.review_ticket;
    return badge;
  }
  let polling = false;
  async function refreshReviews() {
    if (polling) return;
    const badges = [...document.querySelectorAll("#out [data-ticket]")];
    if (!badges.length) return;
    polling = true;
    try {
      for (let i=0; i<badges.length; i+=500) {
        const group = badges.slice(i,i+500);
        const states = await call("/api/review-progress", {method:"POST", headers:JSONH(), body:JSON.stringify({tickets:group.map(b=>b.dataset.ticket)})});
        for (const b of group) {
          const status = states[b.dataset.ticket];
          if (status === "approved") {
            b.textContent = "Checked"; b.className = "badge ok";
            b.closest("article")?.classList.remove("flag");
            const details = b.closest("details");
            if (details && [...details.querySelectorAll(".badge")].every(x => x.textContent === "Checked")) details.querySelector("summary").textContent = "Unreadable lines – reviewer checked (transcription still requires verification)";
          } else if (status === "rejectd" || status === "rejected") {
            b.textContent = "Rejected – needs review"; b.className = "badge review";
          }
        }
      }
    } catch (_) { /* retry on next poll */ } finally { polling = false; }
  }
  setInterval(refreshReviews, 1000);
  window.addEventListener("focus", refreshReviews);
  function card(r, i) {
    const tabs = el("div", { role: "tablist", ariaLabel: "Language" });
    const panels = [];
    const texts = { en: r.simple_english, bn: r.bengali, hi: r.hindi };
    Object.keys(LABEL).forEach((lang, n) => {
      const id = `p${i}-${lang}`;
      const tab = el("button", { role: "tab", id: "t" + id, textContent: LABEL[lang], tabIndex: n ? -1 : 0 });
      tab.setAttribute("aria-selected", n === 0); tab.setAttribute("aria-controls", id);
      const panel = el("div", { className: "panel", id, textContent: texts[lang], hidden: n !== 0, lang });
      panel.setAttribute("role", "tabpanel"); panel.dataset.label = LABEL[lang];
      tab.onclick = () => {
        tabs.querySelectorAll("[role=tab]").forEach((t) => { t.setAttribute("aria-selected", t === tab); t.tabIndex = t === tab ? 0 : -1; });
        panels.forEach((p) => (p.hidden = p !== panel));
      };
      tabs.append(tab); panels.push(panel);
    });
    const badge = el("span", { className: "badge " + (r.needs_human_review ? "review" : "ok"),
      textContent: r.needs_human_review ? "Needs review" : "Checked" });
    track(r, badge);
    const meta = el("div", { className: "meta" });
    if (r.review_reasons.length)
      meta.append(el("div", { className: "reasons", textContent: "Why this needs human review:" }),
        el("ul", {}, r.review_reasons.map((t) => el("li", { textContent: t }))));
    if (r.review_notes.length)
      meta.append(el("div", { textContent: "Notes:" }), el("ul", {}, r.review_notes.map((t) => el("li", { textContent: t }))));
    if (r.detected_abbreviations.length)
      meta.append(el("div", { textContent: "Short forms found:" }),
        el("ul", {}, r.detected_abbreviations.map((a) => el("li", { textContent: `${a.short_form} = ${a.meaning}${a.ambiguous ? "  (AMBIGUOUS)" : ""}` }))));
    meta.append(el("div", { textContent: `Confidence ${r.confidence.toFixed(2)}` }));
    return el("article", { className: "card" + (r.needs_human_review ? " flag" : "") },
      el("header", {}, el("span", { className: "orig", textContent: r.original_text }), badge), tabs, panels, meta);
  }

  const H = () => (token ? { Authorization: "Bearer " + token } : {});
  const JSONH = () => ({ "Content-Type": "application/json", ...H() });

  async function call(url, opts) {
    let res;
    try { res = await fetch(url, opts); }
    catch (_) { throw new Error("Cannot reach the app. Is `python run.py` still running in the terminal?"); }
    const raw = await res.text(); let data = {};
    try { data = JSON.parse(raw); } catch (_) { /* non-JSON error page */ }
    if (!res.ok) throw new Error(data.detail || raw.slice(0, 200) || res.statusText);
    return data;
  }

  // A line is "unreadable" when it is flagged AND nothing in it was recognised (typical of OCR noise / handwriting).
  const unreadable = (r) => r.needs_human_review && !r.detected_abbreviations.length && !(r.structured && r.structured.drug_name);

  let cardNo = 0;
  function renderSection(out, data, title) {
    const sec = el("section", { className: "pagesec" });
    if (title) sec.append(el("h3", { className: "pagehead", textContent: title }));
    const good = data.results.filter((r) => !unreadable(r)), bad = data.results.filter(unreadable);
    if (!data.results.length) sec.append(el("p", { className: "meta", textContent: "No instruction lines found on this page." }));
    good.forEach((r) => sec.append(card(r, cardNo++)));
    if (bad.length)
      sec.append(el("details", { className: "unread" },
        el("summary", { textContent: `${bad.length} line(s) could not be read - needs human review (handwriting or unclear scan)` }),
        el("ul", {}, bad.map((r) => el("li", {}, el("code", { textContent: r.original_text }), track(r, el("span", { className: "badge review", textContent: "Needs review" })))))));
    if (data.skipped_lines.length)
      sec.append(el("p", { className: "meta", textContent: "Skipped (not instructions): " + data.skipped_lines.map((x) => x.text).join(" | ") }));
    out.append(sec);
    return good.length;
  }

  async function explainAll() {
    if (uploadBusy) return;
    if (scanPending && !$("verifyScan")?.checked) { $("status").textContent = "Compare every line with the original and confirm transcription first."; return; }
    const boxes = [...document.querySelectorAll("#pages textarea")];
    const jobs = boxes.length ? boxes.map((t, i) => ({ title: boxes.length > 1 ? `Page ${i + 1}` : "", text: t.value })) : [{ title: "", text: $("text").value }];
    $("status").textContent = "Working…";
    try {
      const out = $("out"); out.replaceChildren(); cardNo = 0;
      let lines = 0, pii = 0, last = null;
      for (const j of jobs) {
        if (!j.text.trim()) continue;
        const data = await call("/api/explain", { method: "POST", headers: JSONH(), body: JSON.stringify({ text: j.text, document: boxes.length > 0 }) });
        renderSection(out, data, j.title); lines += data.results.length; pii += data.pii_items_masked; last = data;
      }
      if (!last) { $("status").textContent = "Nothing to explain - type or upload some text first."; return; }
      $("signoff").hidden = last.translation_signoff;
      $("disc").replaceChildren(...["en", "bn", "hi"].map((l) => el("div", { lang: l, textContent: last.disclaimer[l] })));
      $("status").textContent = `${lines} instruction line(s). ${pii} personal detail(s) masked before processing.`;
    } catch (e) { $("status").textContent = "Error: " + e.message; }
  }

  function showPages(info) {
    const box = $("pages"); box.replaceChildren(); box.hidden = false;
    const ocr = info.source === "ocr";
    scanPending = ocr;
    box.append(el("div", { className: "banner " + (ocr ? "warn" : "okb"), textContent: ocr
      ? `${info.filename}: scanned file - ${info.mode === "handwritten" ? "TrOCR handwriting recognition" : "printed OCR (" + (info.engine || "?") + ")"}. Transcription may contain errors. Check each page below, fix any mistakes, then press Explain.`
      : `${info.filename}: text read from the file (${info.pages.length} page${info.pages.length > 1 ? "s" : ""}).` }));
    info.pages.forEach((p) => {
      const t = el("textarea", { rows: Math.min(10, Math.max(3, p.text.split("\n").length + 1)), value: p.text, spellcheck: false });
      t.setAttribute("aria-label", "Page " + p.page);
      box.append(el("div", { className: "pagebox" }, el("label", { className: "pagelabel", textContent: `Page ${p.page} of ${info.pages.length}` }), t));
    });
    if (ocr) {
      const check = el("input", {type:"checkbox", id:"verifyScan"});
      box.append(el("label", {}, check, " I compared every line, medicine name and number with the original."));
      box.querySelectorAll("textarea").forEach(t => t.addEventListener("input", () => check.checked = false));
    }
  }

  $("go").onclick = explainAll;
  async function upload(f) {
    if (!f || uploadBusy) return;
    if (!/\.(txt|docx|pdf|png|jpe?g|bmp|tiff?|webp)$/i.test(f.name)) { $("status").textContent = "Error: unsupported file type. Use .txt, .docx, .pdf or an image (.png/.jpg)."; return; }
    $("fname").hidden = false; $("fname").textContent = "File: " + f.name;
    $("out").replaceChildren(); $("status").textContent = "Reading file (scanned files use OCR, this can take 10-30 seconds)…";
    uploadBusy = true; scanPending = true; $("pages").replaceChildren(); $("pages").hidden = true;
    const fd = new FormData(); fd.append("file", f); fd.append("mode", $("recognition").value);
    try {
      const info = await call("/api/extract-file", { method: "POST", headers: H(), body: fd });
      showPages(info); uploadBusy = false;
      if (info.source === "ocr") { $("status").textContent = `Read ${info.pages.length} page(s) with OCR. Check the text below, then press Explain.`; $("pages").scrollIntoView({ behavior: "smooth", block: "nearest" }); }
      else explainAll();
    } catch (e) { $("status").textContent = "Error: " + e.message; } finally { uploadBusy = false; }
  }
  $("file").onchange = (e) => { const f = e.target.files[0]; upload(f); setTimeout(() => { e.target.value = ""; }, 0); };
  const box = document.querySelector(".input");
  ["dragenter", "dragover"].forEach((t) => box.addEventListener(t, (e) => { e.preventDefault(); box.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((t) => box.addEventListener(t, (e) => { e.preventDefault(); box.classList.remove("drag"); }));
  box.addEventListener("drop", (e) => upload(e.dataTransfer.files[0]));
  $("print").onclick = () => window.print();
  $("clear").onclick = () => { if (uploadBusy) return; scanPending = false; $("pages").replaceChildren(); $("pages").hidden = true; $("fname").hidden = true; $("text").value = ""; $("out").replaceChildren(); $("status").textContent = ""; };
})();
