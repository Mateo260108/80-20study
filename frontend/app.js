import { t, setLang, getLang, pct, num } from "./i18n.js";
import { renderChart, itemName, escapeHtml as esc } from "./chart.js";

const EXAM_EXT = [".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".txt"];
const INDEX_EXT = [".txt", ".md"];
const LEVELS = ["topic", "content", "concept"];
const ICON_PLUS = `<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" stroke-linecap="round"/></svg>`;
const ICON_CHECK = `<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const ICON_TRASH = `<svg viewBox="0 0 24 24"><path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

const view = document.getElementById("view");
const tooltip = document.getElementById("tooltip");

const emptyDraft = () => ({ exams: [], skipped: [], index: null, preview: null, name: "", ects: "", busy: false });

const HOURS_PER_ECTS = 25;
const MAX_ECTS = 60;

function parseEcts(value) {
  const n = Number(String(value).trim().replace(",", "."));
  return String(value).trim() && Number.isFinite(n) && n > 0 && n <= MAX_ECTS ? n : null;
}

function ectsHint(value) {
  const n = parseEcts(value);
  if (n) return t("ects.total", { h: num(n * HOURS_PER_ECTS, 0) });
  return String(value).trim() ? t("ects.invalid", { max: MAX_ECTS }) : t("ects.rate", { h: HOURS_PER_ECTS });
}

const state = {
  subjects: [],
  draft: emptyDraft(),
  subject: null,
  analyses: null,
  level: "content",
  k: 0,
  lastSlider: "input",
  inputPct: 20,
  outputPct: 80,
  showPlan: false,
  exercises: null,
  open: { exercises: false, warnings: false },
  pollTimer: null,
};

const ext = (name) => (name.match(/\.[^.]+$/)?.[0] || "").toLowerCase();
const analysis = () => state.analyses?.[state.level] || null;
const busyCount = (s) => s.exams.pending + s.exams.processing;

async function api(path, options = {}) {
  const res = await fetch(path, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || res.statusText);
  return body;
}

function toast(message) {
  const node = document.createElement("div");
  node.className = "toast";
  node.textContent = message;
  document.body.appendChild(node);
  setTimeout(() => node.remove(), 3500);
}

function fail(err) {
  console.error(err);
  toast(t("error.generic", { msg: err.message || err }));
}

function confirmDialog({ title, body, action, danger = false, input = null }) {
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.className = "modal-overlay";
    overlay.innerHTML = `
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <h3 id="modal-title">${esc(title)}</h3>
        <p>${esc(body)}</p>
        ${input ? `<input class="modal-input" type="text" inputmode="decimal" placeholder="${esc(input.placeholder || "")}" value="${esc(input.value ?? "")}">
          <div class="modal-hint small muted"></div>` : ""}
        <div class="modal-actions">
          <button class="btn secondary" data-answer="no">${t("modal.cancel")}</button>
          <button class="btn ${danger ? "destructive" : ""}" data-answer="yes">${esc(action)}</button>
        </div>
      </div>`;
    const field = overlay.querySelector(".modal-input");
    const close = (answer) => {
      overlay.classList.add("closing");
      document.removeEventListener("keydown", onKey);
      setTimeout(() => overlay.remove(), 180);
      resolve(field ? (answer ? field.value : null) : answer);
    };
    const onKey = (e) => {
      if (e.key === "Escape") close(false);
      if (e.key === "Enter" && field && document.activeElement === field) close(true);
    };
    if (field && input.hint) {
      const hint = overlay.querySelector(".modal-hint");
      const update = () => { hint.textContent = input.hint(field.value); };
      field.addEventListener("input", update);
      update();
    }
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) close(false);
      const answer = e.target.closest("[data-answer]")?.dataset.answer;
      if (answer) close(answer === "yes");
    });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(overlay);
    (field || overlay.querySelector("[data-answer=no]")).focus();
    field?.select();
  });
}

async function deleteSubject(subject) {
  const ok = await confirmDialog({
    title: t("manage.confirmDeleteTitle"),
    body: t("manage.confirmDelete", { name: subject.name }),
    action: t("modal.delete"),
    danger: true,
  });
  if (!ok) return false;
  await api(`/api/subjects/${subject.id}`, { method: "DELETE" });
  return true;
}

function pickFiles({ accept, multiple = false, directory = false }) {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    if (accept) input.accept = accept;
    input.multiple = multiple;
    if (directory) input.webkitdirectory = true;
    input.addEventListener("change", () => resolve([...input.files]));
    input.click();
  });
}

async function filesFromDrop(dataTransfer) {
  const entries = [...dataTransfer.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
  if (!entries.length) return [...dataTransfer.files];
  const out = [];
  const walk = async (entry) => {
    if (entry.isFile) {
      out.push(await new Promise((res, rej) => entry.file(res, rej)));
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      let batch;
      do {
        batch = await new Promise((res, rej) => reader.readEntries(res, rej));
        for (const child of batch) await walk(child);
      } while (batch.length);
    }
  };
  for (const entry of entries) await walk(entry);
  return out;
}

function splitExamFiles(files) {
  const visible = files.filter((f) => !f.name.startsWith("."));
  return {
    ok: visible.filter((f) => EXAM_EXT.includes(ext(f.name))),
    skipped: visible.filter((f) => !EXAM_EXT.includes(ext(f.name))).map((f) => f.name),
  };
}

function makeDropTarget(node, onFiles) {
  node.addEventListener("dragover", (e) => { e.preventDefault(); node.classList.add("over"); });
  node.addEventListener("dragleave", () => node.classList.remove("over"));
  node.addEventListener("drop", async (e) => {
    e.preventDefault();
    node.classList.remove("over");
    onFiles(await filesFromDrop(e.dataTransfer));
  });
}

function indexSummary(counts) {
  const base = t("index.counts", counts);
  return counts.excluded ? `${base} · ${t("index.excluded", { n: counts.excluded })}` : base;
}

function route() {
  clearTimeout(state.pollTimer);
  tooltip.hidden = true;
  const hash = location.hash || "#/";
  const m = hash.match(/^#\/s\/(\d+)/);
  if (m) return showSubject(Number(m[1]));
  showHome(hash === "#/new");
}

function renderNav() {
  document.querySelectorAll("[data-i18n]").forEach((n) => { n.textContent = t(n.dataset.i18n); });
  document.querySelectorAll(".lang button").forEach((b) => b.classList.toggle("active", b.dataset.lang === getLang()));
}

function render() {
  renderNav();
  if (location.hash.startsWith("#/s/")) renderSubject();
  else renderHome();
}

async function showHome(scrollToNew) {
  state.subject = null;
  state.analyses = null;
  renderHome();
  await loadSubjects();
  if (scrollToNew) document.getElementById("new")?.scrollIntoView({ behavior: "smooth" });
}

async function loadSubjects() {
  try {
    state.subjects = await api("/api/subjects");
    renderSubjects();
  } catch (err) { fail(err); }
  if (state.subjects.some((s) => busyCount(s) > 0) && !location.hash.startsWith("#/s/")) {
    state.pollTimer = setTimeout(loadSubjects, 4000);
  }
}

function renderHome() {
  view.innerHTML = `
    <section class="hero">
      <p class="eyebrow">${t("hero.eyebrow")}</p>
      <h1>${t("hero.title")}</h1>
      <p>${t("hero.subtitle")}</p>
      <a class="btn" href="#/new">${t("hero.cta")}</a>
    </section>
    <section class="section">
      <h2 class="headline">${t("subjects.title")}</h2>
      <div id="subjects"></div>
    </section>
    <section class="section" id="new">
      <h2 class="headline">${t("new.title")}</h2>
      <p class="lead">${t("new.subtitle")}</p>
      <div id="drops"></div>
      <details class="format">
        <summary>${t("format.title")}</summary>
        <p class="warning">${t("format.warning")}</p>
        <p class="muted small">${t("format.body")}</p>
        <p class="muted small">${t("format.exclude")}</p>
        <pre>${esc(t("format.example"))}</pre>
      </details>
    </section>`;
  renderSubjects();
  renderDrops();
}

function renderSubjects() {
  const box = document.getElementById("subjects");
  if (!box) return;
  if (!state.subjects.length) {
    box.innerHTML = `<p class="empty-note">${t("subjects.empty")}</p>`;
    return;
  }
  box.innerHTML = `<div class="grid">${state.subjects.map((s) => {
    const pill = busyCount(s)
      ? `<span class="pill grey">${t("subjects.processing")} · ${s.exams.done}/${s.exams.total}</span>`
      : `<span class="pill">${t("subjects.ready")}</span>`;
    return `<a class="subject-card" href="#/s/${s.id}">
      <button class="card-delete" data-delete="${s.id}" title="${esc(t("manage.delete"))}" aria-label="${esc(t("manage.delete"))}">${ICON_TRASH}</button>
      <h3>${esc(s.name)}</h3>
      <div class="meta">${s.exams.total} ${t("subjects.exams")} · ${indexSummary(s.index)}</div>
      ${pill}
    </a>`;
  }).join("")}</div>`;
  box.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", async (e) => {
    e.preventDefault();
    e.stopPropagation();
    const subject = state.subjects.find((s) => s.id === Number(b.dataset.delete));
    try {
      if (await deleteSubject(subject)) {
        state.subjects = state.subjects.filter((s) => s.id !== subject.id);
        renderSubjects();
      }
    } catch (err) { fail(err); }
  }));
}

function renderDrops() {
  const box = document.getElementById("drops");
  if (!box) return;
  const d = state.draft;
  const examsDone = d.exams.length > 0;
  const indexDone = !!d.index;

  const examsBody = examsDone
    ? `<div class="check">${ICON_CHECK}</div>
       <div class="title">${d.exams.length} ${t("new.files")}</div>
       <div class="file-list">${d.exams.slice(0, 4).map((f) => esc(f.name)).join(" · ")}${d.exams.length > 4 ? " …" : ""}</div>
       ${d.skipped.length ? `<div class="hint">${d.skipped.length} ${t("new.unsupported")}</div>` : ""}
       <button class="link" data-act="change-exams">${t("new.change")}</button>`
    : `<div class="plus">${ICON_PLUS}</div><div class="hint">${t("new.exams")}</div>`;

  let indexBody = `<div class="plus">${ICON_PLUS}</div><div class="hint">${t("new.index")}</div>`;
  if (indexDone) {
    const p = d.preview;
    indexBody = `<div class="check">${ICON_CHECK}</div>
      <div class="title">${esc(d.index.name)}</div>
      ${p ? `<div class="file-list">${indexSummary(p.counts)}</div>` : ""}
      ${p && p.warnings.length ? `<div class="hint">${t("index.ignored", { n: p.warnings.length })}</div>` : ""}
      ${p && p.counts.concepts === 0 ? `<div class="warn">${t("index.noConcepts")}</div>` : ""}
      <button class="link" data-act="change-index">${t("new.change")}</button>`;
  }

  box.innerHTML = `
    <div class="drops">
      <div class="drop ${examsDone ? "filled" : ""}" id="drop-exams" role="button" tabindex="0">${examsBody}</div>
      <div class="drop ${indexDone ? "filled" : ""}" id="drop-index" role="button" tabindex="0">${indexBody}</div>
    </div>
    ${examsDone && indexDone ? `
      <form class="name-step" id="name-form">
        <label for="subject-name">${t("new.name")}</label>
        <input id="subject-name" autocomplete="off" placeholder="${esc(t("new.namePlaceholder"))}" value="${esc(d.name)}">
        <label for="subject-ects">${t("new.ects")}</label>
        <input id="subject-ects" class="ects" type="text" inputmode="decimal" autocomplete="off" placeholder="6" value="${esc(d.ects)}">
        <span class="ects-hint small muted" id="ects-hint">${esc(ectsHint(d.ects))}</span>
        <button class="btn" type="submit" ${d.name.trim() && !d.busy ? "" : "disabled"}>
          ${d.busy ? t("new.creating") : t("new.create")}
        </button>
      </form>` : ""}`;

  const dropExams = box.querySelector("#drop-exams");
  const dropIndex = box.querySelector("#drop-index");
  const chooseExams = async () => setExams(await pickFiles({ directory: true }));
  const chooseIndex = async () => setIndex((await pickFiles({ accept: INDEX_EXT.join(",") }))[0]);
  makeDropTarget(dropExams, setExams);
  makeDropTarget(dropIndex, (files) => setIndex(files.find((f) => INDEX_EXT.includes(ext(f.name))) || files[0]));
  if (!examsDone) dropExams.addEventListener("click", chooseExams);
  if (!indexDone) dropIndex.addEventListener("click", chooseIndex);
  box.querySelector("[data-act=change-exams]")?.addEventListener("click", chooseExams);
  box.querySelector("[data-act=change-index]")?.addEventListener("click", chooseIndex);

  const form = box.querySelector("#name-form");
  if (form) {
    const input = form.querySelector("#subject-name");
    const ectsInput = form.querySelector("#subject-ects");
    const button = form.querySelector("button");
    const sync = () => {
      button.disabled = !d.name.trim() || d.busy || (d.ects.trim() !== "" && !parseEcts(d.ects));
    };
    input.addEventListener("input", () => { d.name = input.value; sync(); });
    ectsInput.addEventListener("input", () => {
      d.ects = ectsInput.value;
      form.querySelector("#ects-hint").textContent = ectsHint(d.ects);
      sync();
    });
    sync();
    form.addEventListener("submit", (e) => { e.preventDefault(); createSubject(); });
  }
}

function setExams(files) {
  if (!files?.length) return;
  const { ok, skipped } = splitExamFiles(files);
  state.draft.exams = ok;
  state.draft.skipped = skipped;
  renderDrops();
}

async function setIndex(file) {
  if (!file) return;
  if (!INDEX_EXT.includes(ext(file.name))) return toast(`${file.name}: .txt / .md`);
  state.draft.index = file;
  state.draft.preview = null;
  renderDrops();
  try {
    const fd = new FormData();
    fd.append("index", file);
    state.draft.preview = await api("/api/index/validate", { method: "POST", body: fd });
    renderDrops();
  } catch (err) { fail(err); }
}

async function createSubject() {
  const d = state.draft;
  if (d.busy || !d.name.trim()) return;
  d.busy = true;
  renderDrops();
  try {
    const fd = new FormData();
    fd.append("name", d.name.trim());
    fd.append("index", d.index);
    if (parseEcts(d.ects)) fd.append("ects", parseEcts(d.ects));
    d.exams.forEach((f) => fd.append("exams", f, f.name));
    const subject = await api("/api/subjects", { method: "POST", body: fd });
    state.draft = emptyDraft();
    location.hash = `#/s/${subject.id}`;
  } catch (err) {
    d.busy = false;
    renderDrops();
    fail(err);
  }
}

async function showSubject(id) {
  if (state.subject?.id !== id) {
    state.subject = null;
    state.analyses = null;
    state.exercises = null;
    state.showPlan = false;
    state.open = { exercises: false, warnings: false };
    const known = state.subjects.find((s) => s.id === id);
    view.innerHTML = `<div class="subject-head"><a class="back" href="#/">‹ ${t("subject.back")}</a>
      <h1>${esc(known?.name || "")}</h1><p class="muted loading">${t("common.loading")}</p></div>`;
  }
  await refreshSubject(id, true);
}

async function refreshSubject(id, force = false) {
  try {
    const prev = state.subject;
    const subject = await api(`/api/subjects/${id}`);
    if (location.hash !== `#/s/${id}`) return;
    const changed = force || !prev || JSON.stringify(prev.exams) !== JSON.stringify(subject.exams)
      || JSON.stringify(prev.index) !== JSON.stringify(subject.index);
    state.subject = subject;
    if (changed) {
      if (!state.analyses) renderSubject();
      state.analyses = await api(`/api/subjects/${id}/analysis`);
      if (state.exercises) state.exercises = await api(`/api/subjects/${id}/exercises`);
      if (location.hash !== `#/s/${id}`) return;
      applySlider();
      renderSubject();
    }
    if (busyCount(subject) > 0) state.pollTimer = setTimeout(() => refreshSubject(id), 3000);
  } catch (err) {
    if (String(err.message).includes("subject_not_found")) location.hash = "#/";
    else fail(err);
  }
}

function cumulativeAt(k) {
  return k > 0 ? analysis().items[k - 1].cumulative : 0;
}

function applySlider() {
  const items = analysis()?.items || [];
  const n = items.length;
  if (!n) { state.k = 0; return; }
  if (state.lastSlider === "input") {
    state.k = Math.round((state.inputPct / 100) * n);
  } else {
    const target = state.outputPct / 100 - 1e-9;
    const idx = items.findIndex((it) => it.cumulative >= target);
    state.k = state.outputPct === 0 ? 0 : idx === -1 ? n : idx + 1;
  }
}

function hoursFor(k) {
  return analysis().items.slice(0, k).reduce((sum, it) => sum + (it.hours || 0), 0);
}

function analysisBody() {
  const s = state.subject;
  const a = analysis();
  if (!a) return `<div class="card empty-note center loading">${t("common.loading")}</div>`;
  const totalWeight = a.items.reduce((sum, it) => sum + it.share, 0);
  if (!a.items.length) return `<div class="card empty-note center">${t("empty.noItems")}</div>`;
  if (totalWeight === 0) {
    return `<div class="card empty-note center">${t(busyCount(s) && !s.exams.done ? "empty.processing" : "empty.noMatches")}</div>`;
  }
  return `
    <div class="card chart-card">
      <svg class="chart" id="chart" role="img" aria-label="${esc(t("chart.y"))}"></svg>
      <div class="chart-caption"><span>${t("chart.y")}</span><span>${t("chart.x")}</span></div>
      ${a.items.some((it) => it.needed_by) ? `<div class="chart-legend"><span class="swatch"></span>${t("req.legend")}</div>` : ""}
    </div>
    <div class="controls">
      <div class="card control">
        <div class="label">${t("slider.input")}</div>
        <div class="value" id="in-value"></div>
        <div class="detail" id="in-detail"></div>
        <input type="range" id="in-range" min="0" max="100" step="1" aria-label="${esc(t("slider.input"))}">
      </div>
      <div class="card control accent">
        <div class="label">${t("slider.output")}</div>
        <div class="value" id="out-value"></div>
        <div class="detail" id="out-detail"></div>
        <input type="range" id="out-range" min="0" max="100" step="1" aria-label="${esc(t("slider.output"))}">
      </div>
    </div>
    <p class="disclaimer"><span>*</span><span>${t("disclaimer")}</span></p>
    ${a.stats.unclassified_share > 0.005 ? `<div class="notice">${t("unclassified", { p: pct(a.stats.unclassified_share) })}</div>` : ""}
    <div class="center plan-btn">
      <button class="btn" id="plan-toggle">${t(state.showPlan ? "plan.hide" : "plan.show")}</button>
      <button class="btn secondary" id="download-index">${t("plan.download")}</button>
    </div>
    <div id="plan"></div>`;
}

function renderSubject() {
  const s = state.subject;
  if (!s) return;
  const busy = busyCount(s);
  const exercisesTotal = s.exam_list.reduce((sum, e) => sum + e.exercises, 0);
  const warnings = s.index_warnings || [];
  const processed = s.exams.done + s.exams.error;

  view.innerHTML = `
    <div class="subject-head">
      <a class="back" href="#/">‹ ${t("subject.back")}</a>
      <h1>${esc(s.name)}</h1>
      <div class="muted">${t("subject.summary", { exams: s.exams.total, exercises: exercisesTotal })} · ${indexSummary(s.index)} · ${s.ects
        ? t("subject.ects", { ects: num(s.ects, 1), h: num(s.total_hours, 0) })
        : `<button class="link" id="set-ects-inline">${t("subject.noEcts")}</button>`}</div>
      ${busy ? `<div class="progress"><div class="small muted">${t("subject.processing", { done: processed, total: s.exams.total })}</div>
        <div class="bar"><span style="width:${(processed / s.exams.total) * 100}%"></span></div></div>` : ""}
      ${s.exams.error ? `<div class="notice">${t("subject.errors", { n: s.exams.error })}</div>` : ""}
      ${s.index.concepts === 0 ? `<div class="notice">${t("index.noConcepts")}</div>` : ""}
    </div>
    <section class="section">
      <div class="segmented" role="tablist">
        ${LEVELS.map((lv) => `<button role="tab" data-level="${lv}" class="${state.level === lv ? "active" : ""}">${t(`level.${lv}`)}</button>`).join("")}
      </div>
      <div id="analysis">${analysisBody()}</div>
      <div class="manage">
        <h2>${t("manage.title")}</h2>
        <div class="manage-actions">
          <button class="btn secondary small" id="add-exams">${t("manage.addExams")}</button>
          <button class="btn secondary small" id="update-index">${t("manage.updateIndex")}</button>
          <button class="btn secondary small" id="set-ects">${t("manage.ects")}</button>
          <button class="btn secondary small" id="reprocess" ${busy ? "disabled" : ""}>${t("manage.reprocess")}</button>
          <span class="spacer"></span>
          <button class="btn danger small" id="delete">${t("manage.delete")}</button>
        </div>
        <div class="card list">
          ${s.exam_list.map((e) => `
            <div class="list-row">
              <span class="grow">${esc(e.filename)}</span>
              ${e.status === "done" ? `<span class="small muted">${e.exercises} ${t("plan.col.appear").toLowerCase()}</span>` : ""}
              ${e.status === "error" ? `<span class="small muted" title="${esc(e.error)}">${esc((e.error || "").slice(0, 60))}</span>
                <button class="link" data-retry="${e.id}">${t("manage.retry")}</button>` : ""}
              <span class="pill ${e.status === "done" ? "" : e.status === "error" ? "error" : "grey"}" style="margin:0">${t(`status.${e.status}`)}</span>
            </div>`).join("")}
        </div>
        <details class="block" id="ex-details" ${state.open.exercises ? "open" : ""}>
          <summary>${t("manage.exercises")}</summary>
          <p class="small muted">${t("manage.exercisesHint")}</p>
          <div id="exercises"></div>
        </details>
        ${warnings.length ? `
        <details class="block" id="warn-details" ${state.open.warnings ? "open" : ""}>
          <summary>${t("manage.warnings")} (${warnings.length})</summary>
          <div class="card list">${warnings.map((w) => `
            <div class="list-row"><span class="small muted">#${w.line}</span>
            <span class="grow">${esc(w.text)}</span><span class="small muted">${t(`warn.${w.code}`)}</span></div>`).join("")}
          </div>
        </details>` : ""}
      </div>
    </section>`;

  bindSubject();
  bindAnalysis();
  updateSelection();
  renderExercises();
}

function renderAnalysis() {
  const box = document.getElementById("analysis");
  if (!box) return;
  box.innerHTML = analysisBody();
  view.querySelectorAll("[data-level]").forEach((b) => b.classList.toggle("active", b.dataset.level === state.level));
  bindAnalysis();
  updateSelection();
}

function bindAnalysis() {
  const inRange = document.getElementById("in-range");
  const outRange = document.getElementById("out-range");
  inRange?.addEventListener("input", () => {
    state.lastSlider = "input";
    state.inputPct = Number(inRange.value);
    applySlider();
    updateSelection("input");
  });
  outRange?.addEventListener("input", () => {
    state.lastSlider = "output";
    state.outputPct = Number(outRange.value);
    applySlider();
    updateSelection("output");
  });
  document.getElementById("plan-toggle")?.addEventListener("click", () => {
    state.showPlan = !state.showPlan;
    document.getElementById("plan-toggle").textContent = t(state.showPlan ? "plan.hide" : "plan.show");
    renderPlan();
    if (state.showPlan) document.getElementById("plan").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  document.getElementById("download-index")?.addEventListener("click", () => {
    const params = new URLSearchParams({ level: state.level, k: state.k, lang: getLang() });
    const link = document.createElement("a");
    link.href = `/api/subjects/${state.subject.id}/reduced-index?${params}`;
    link.download = "";
    document.body.append(link);
    link.click();
    link.remove();
  });
}

function bindSubject() {
  const s = state.subject;
  const reload = () => {
    clearTimeout(state.pollTimer);
    state.analyses = null;
    refreshSubject(s.id, true);
  };

  view.querySelectorAll("[data-level]").forEach((b) => b.addEventListener("click", () => {
    if (state.level === b.dataset.level) return;
    state.level = b.dataset.level;
    applySlider();
    renderAnalysis();
  }));

  document.getElementById("add-exams").addEventListener("click", async () => {
    const { ok } = splitExamFiles(await pickFiles({ multiple: true, accept: EXAM_EXT.join(",") }));
    if (!ok.length) return;
    const fd = new FormData();
    ok.forEach((f) => fd.append("exams", f, f.name));
    try {
      await api(`/api/subjects/${s.id}/exams`, { method: "POST", body: fd });
      reload();
    } catch (err) { fail(err); }
  });

  document.getElementById("update-index").addEventListener("click", async () => {
    const [file] = await pickFiles({ accept: INDEX_EXT.join(",") });
    if (!file) return;
    const fd = new FormData();
    fd.append("index", file);
    try {
      await api(`/api/subjects/${s.id}/index`, { method: "PUT", body: fd });
      reload();
    } catch (err) { fail(err); }
  });

  const editEcts = async () => {
    const value = await confirmDialog({
      title: t("manage.ectsTitle"),
      body: t("manage.ectsBody", { h: HOURS_PER_ECTS }),
      action: t("modal.save"),
      input: { value: s.ects ?? "", placeholder: "6", hint: ectsHint },
    });
    if (value === null) return;
    const ects = parseEcts(value);
    if (value.trim() && !ects) return toast(t("ects.invalid", { max: MAX_ECTS }));
    const fd = new FormData();
    if (ects) fd.append("ects", ects);
    try {
      await api(`/api/subjects/${s.id}/ects`, { method: "PUT", body: fd });
      reload();
    } catch (err) { fail(err); }
  };
  document.getElementById("set-ects").addEventListener("click", editEcts);
  document.getElementById("set-ects-inline")?.addEventListener("click", editEcts);

  document.getElementById("reprocess").addEventListener("click", async () => {
    const ok = await confirmDialog({
      title: t("manage.confirmReprocessTitle"),
      body: t("manage.confirmReprocess", { n: s.exams.total }),
      action: t("modal.confirm"),
    });
    if (!ok) return;
    try {
      await api(`/api/subjects/${s.id}/reprocess`, { method: "POST" });
      reload();
    } catch (err) { fail(err); }
  });

  document.getElementById("delete").addEventListener("click", async () => {
    try {
      if (await deleteSubject(s)) location.hash = "#/";
    } catch (err) { fail(err); }
  });

  view.querySelectorAll("[data-retry]").forEach((b) => b.addEventListener("click", async () => {
    try {
      await api(`/api/exams/${b.dataset.retry}/retry`, { method: "POST" });
      reload();
    } catch (err) { fail(err); }
  }));

  const exDetails = document.getElementById("ex-details");
  exDetails.addEventListener("toggle", async () => {
    state.open.exercises = exDetails.open;
    if (exDetails.open && !state.exercises) {
      try {
        state.exercises = await api(`/api/subjects/${s.id}/exercises`);
        renderExercises();
      } catch (err) { fail(err); }
    }
  });
  const warnDetails = document.getElementById("warn-details");
  warnDetails?.addEventListener("toggle", () => { state.open.warnings = warnDetails.open; });
}

function updateSelection(source) {
  const a = analysis();
  const chart = document.getElementById("chart");
  if (!a || !chart) return;
  const n = a.items.length;
  const k = state.k;
  const cum = cumulativeAt(k);

  renderChart(chart, a.items, k, {
    tooltip,
    onPick: (newK) => {
      if (newK === state.k) return;
      state.lastSlider = "input";
      state.inputPct = Math.round((newK / n) * 100);
      state.k = newK;
      updateSelection();
    },
  });

  const inRange = document.getElementById("in-range");
  const outRange = document.getElementById("out-range");
  if (source !== "input") inRange.value = Math.round((k / n) * 100);
  if (source !== "output") outRange.value = Math.round(cum * 100);
  inRange.style.setProperty("--fill", `${inRange.value}%`);
  outRange.style.setProperty("--fill", `${outRange.value}%`);

  const unit = t(`level.${state.level}.${k === 1 ? "one" : "many"}`);
  document.getElementById("in-value").textContent = pct(k / n);
  const hours = state.level === "concept" ? "" : ` · ${t("slider.hours", { h: num(hoursFor(k), 1) })} ${t("slider.of", { total: num(a.stats.total_hours, 1) })}`;
  document.getElementById("in-detail").textContent = `${k} ${unit}${hours}`;
  document.getElementById("out-value").textContent = pct(cum);
  document.getElementById("out-detail").textContent = `${t("slider.covers")} ${pct(cum)}*`;

  renderPlan();
}

function renderPlan() {
  const box = document.getElementById("plan");
  if (!box) return;
  if (!state.showPlan) { box.innerHTML = ""; return; }
  const a = analysis();
  const maxShare = Math.max(...a.items.map((i) => i.share), 0.0001);
  const byId = Object.fromEntries(a.items.map((it) => [it.id, it]));
  const reqLine = (it) => {
    const parts = [];
    const short = (id) => esc(state.level === "concept" ? byId[id].title : byId[id].code);
    if (byId[it.needed_by]) parts.push(t("req.neededBy", { name: short(it.needed_by) }));
    const requires = (it.requires || []).filter((id) => byId[id]);
    if (requires.length) parts.push(t("req.requires", { names: requires.map(short).join(", ") }));
    return parts.length ? `<span class="req">${parts.join(" · ")}</span>` : "";
  };
  box.innerHTML = `
    <div class="card plan">
      <h3>${t("plan.title")}</h3>
      <table>
        <thead><tr>
          <th></th><th>${t("plan.col.item")}</th><th class="num">${t("plan.col.share")}</th>
          <th class="num">${t("plan.col.cum")}</th><th class="num">${t("plan.col.appear")}</th>
        </tr></thead>
        <tbody>${a.items.map((it, i) => `
          <tr class="${i === state.k - 1 ? "cut" : ""} ${i >= state.k ? "out" : ""}">
            <td class="rank">${it.rank}</td>
            <td><span class="code">${esc(it.code)}</span>${esc(it.title)}
              ${it.needed_by ? `<span class="tag">${t("req.tag")}</span>` : ""}
              ${it.parent ? `<span class="parent">${esc(it.parent)}</span>` : ""}${reqLine(it)}</td>
            <td class="num"><span class="share-bar" style="width:${(it.share / maxShare) * 60}px"></span>${pct(it.share, 1)}</td>
            <td class="num">${pct(it.cumulative)}</td>
            <td class="num">${it.appearances}</td>
          </tr>`).join("")}
        </tbody>
      </table>
    </div>`;
}

function renderExercises() {
  const box = document.getElementById("exercises");
  if (!box || !state.exercises) return;
  box.innerHTML = `<div class="card list">${state.exercises.map((ex) => `
    <div class="exercise">
      <div class="head">
        <span class="muted small">${esc(ex.exam)}</span>
        <span>${esc(ex.label)}</span>
        ${ex.points ? `<span class="muted small">${t("points", { p: num(ex.points, 2) })}</span>` : ""}
        <span class="muted small">· ${pct(ex.weight)}</span>
      </div>
      <div class="tags">${ex.concepts.length
        ? ex.concepts.map((c) => `<span class="tag" title="${esc(c.match)}">${esc(c.content)} · ${esc(c.name)}</span>`).join("")
        : `<span class="tag none">${t("manage.noConcepts")}</span>`}</div>
      <pre>${esc(ex.text.slice(0, 1200))}</pre>
    </div>`).join("")}</div>`;
}

document.querySelectorAll(".lang button").forEach((b) => b.addEventListener("click", () => {
  setLang(b.dataset.lang);
  render();
}));
window.addEventListener("hashchange", route);
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => updateSelection(), 120);
});

renderNav();
route();
