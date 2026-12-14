import { t, pct } from "./i18n.js";

const NS = "http://www.w3.org/2000/svg";
const M = { top: 28, right: 46, bottom: 26, left: 46 };

function el(name, attrs = {}, parent) {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}

export function renderChart(svg, items, k, { onPick, tooltip } = {}) {
  const width = svg.clientWidth || 800;
  const height = svg.clientHeight || 360;
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.replaceChildren();

  const n = items.length;
  const W = width - M.left - M.right;
  const H = height - M.top - M.bottom;
  const maxShare = Math.max(...items.map((i) => i.share), 0.0001);
  const byId = Object.fromEntries(items.map((it) => [it.id, it]));
  const x = (i) => M.left + (i / n) * W;
  const yCum = (v) => M.top + H - v * H;
  const yBar = (v) => M.top + H - (v / maxShare) * H * 0.92;

  const defs = el("defs", {}, svg);
  const grad = el("linearGradient", { id: "fillGrad", x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
  el("stop", { offset: "0%", "stop-color": "#c9bca6", "stop-opacity": 0.55 }, grad);
  el("stop", { offset: "100%", "stop-color": "#e4dccd", "stop-opacity": 0.15 }, grad);

  const axis = el("g", { class: "axis" }, svg);
  for (const v of [0, 0.25, 0.5, 0.75, 1]) {
    el("line", { class: "gridline", x1: M.left, x2: M.left + W, y1: yCum(v), y2: yCum(v) }, axis);
    el("text", { x: M.left - 10, y: yCum(v) + 4, "text-anchor": "end" }, axis).textContent = pct(v);
  }
  for (const v of [0, maxShare / 2, maxShare]) {
    el("text", { x: M.left + W + 10, y: yBar(v) + 4 }, axis).textContent = pct(v, v < 0.1 ? 1 : 0);
  }
  for (const v of [0, 0.2, 0.4, 0.6, 0.8, 1]) {
    el("text", { x: M.left + v * W, y: height - 6, "text-anchor": v === 0 ? "start" : v === 1 ? "end" : "middle" }, axis)
      .textContent = pct(v);
  }

  const pts = [[x(0), yCum(0)]];
  items.forEach((it, i) => pts.push([x(i + 1), yCum(it.cumulative)]));
  if (k > 0) {
    const area = [`M${x(0)},${yCum(0)}`, ...pts.slice(1, k + 1).map(([a, b]) => `L${a},${b}`), `L${x(k)},${yCum(0)}`, "Z"];
    el("path", { d: area.join(" "), fill: "url(#fillGrad)" }, svg);
  }

  const gap = n > 60 ? 0 : Math.min(4, (W / n) * 0.25);
  const bars = el("g", {}, svg);
  const barNodes = items.map((it, i) =>
    el("rect", {
      class: `bar${i < k ? " on" : ""}${it.needed_by ? " prereq" : ""}`,
      x: x(i) + gap / 2,
      width: Math.max(W / n - gap, 0.5),
      y: Math.min(yBar(it.share), yBar(0) - (it.needed_by ? 4 : 0)),
      height: Math.max(yBar(0) - yBar(it.share), it.share > 0 ? 1 : 0, it.needed_by ? 4 : 0),
      rx: Math.min(3, W / n / 4),
    }, bars));

  const line = (arr) => arr.map(([a, b], i) => `${i ? "L" : "M"}${a},${b}`).join(" ");
  el("path", { class: "ramp-ghost", d: line(pts) }, svg);
  if (k > 0) el("path", { class: "ramp", d: line(pts.slice(0, k + 1)) }, svg);

  const cum = k > 0 ? items[k - 1].cumulative : 0;
  el("line", { class: "marker", x1: x(k), x2: x(k), y1: M.top - 6, y2: yCum(0) }, svg);
  el("circle", { class: "dot", cx: x(k), cy: yCum(cum), r: 5 }, svg);
  const lbl = el("text", {
    class: "label", x: x(k) + (k / n > 0.85 ? -10 : 10), y: Math.max(yCum(cum) - 10, M.top + 4),
    "text-anchor": k / n > 0.85 ? "end" : "start",
  }, svg);
  lbl.textContent = pct(cum);

  svg.__chart = { n, W, width, items, byId, barNodes, onPick, tooltip, hovered: -1 };
  if (!svg.__bound) bind(svg);
}

function bind(svg) {
  svg.__bound = true;
  const rel = (ev) => {
    const c = svg.__chart;
    const r = svg.getBoundingClientRect();
    return ((ev.clientX - r.left) * (c.width / r.width) - M.left) / c.W;
  };
  const pick = (ev) => {
    const c = svg.__chart;
    if (c.onPick) c.onPick(Math.round(Math.min(Math.max(rel(ev), 0), 1) * c.n));
  };
  const hide = () => {
    const c = svg.__chart;
    if (c.hovered >= 0) c.barNodes[c.hovered]?.classList.remove("hover");
    c.hovered = -1;
    if (c.tooltip) c.tooltip.hidden = true;
  };
  svg.addEventListener("pointerdown", (ev) => {
    svg.setPointerCapture(ev.pointerId);
    pick(ev);
  });
  svg.addEventListener("pointermove", (ev) => {
    if (ev.buttons === 1) pick(ev);
    const c = svg.__chart;
    const i = Math.floor(rel(ev) * c.n);
    if (i < 0 || i >= c.n) return hide();
    c.barNodes.forEach((b, j) => b.classList.toggle("hover", j === i));
    c.hovered = i;
    if (!c.tooltip) return;
    const it = c.items[i];
    const requires = (it.requires || []).map((id) => c.byId[id]).filter(Boolean);
    const neededBy = c.byId[it.needed_by];
    c.tooltip.innerHTML = `<b>${it.rank}. ${escapeHtml(itemName(it))}</b>
      <span>${t("chart.share", { p: pct(it.share, 1) })}</span>
      <span>${t("chart.appear", { n: it.appearances, e: it.exams })}</span>
      ${neededBy ? `<span class="req">${t("req.neededBy", { name: escapeHtml(itemName(neededBy)) })}</span>` : ""}
      ${requires.length ? `<span class="req">${t("req.requires", { names: requires.map((r) => escapeHtml(itemName(r))).join(", ") })}</span>` : ""}`;
    c.tooltip.hidden = false;
    const tw = c.tooltip.offsetWidth;
    c.tooltip.style.left = `${Math.min(ev.clientX + 14, window.innerWidth - tw - 10)}px`;
    c.tooltip.style.top = `${ev.clientY + 14}px`;
  });
  svg.addEventListener("pointerleave", hide);
}

export function itemName(it) {
  return it.code && it.code !== it.title ? `${it.code} ${it.title}` : it.title;
}

export function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
