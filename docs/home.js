const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

/** @param {string} id */
function element(id) {
  const item = document.getElementById(id);
  if (!item) throw new Error(`Missing #${id}`);
  return item;
}

for (const ticks of document.querySelectorAll(".ticks")) {
  const interval = 24 / Number(ticks.getAttribute("data-n"));
  for (let hour = 0; hour < 24; hour++) {
    const tick = document.createElement("i");
    if (hour % interval === 0) tick.className = "active";
    ticks.append(tick);
  }
}

const status = element("copy-status");
const manualCopy = document.querySelector("dialog");
const snippet = document.querySelector("textarea");
let copyRequest = 0;
for (const button of document.querySelectorAll("button[data-copy]")) {
  if (!(button instanceof HTMLButtonElement)) continue;
  const label = button.querySelector("em") ?? button;
  const original = label.textContent;
  let reset = 0;
  button.addEventListener("click", async () => {
    const text = button.dataset.copy;
    if (!text) return;
    const request = ++copyRequest;
    clearTimeout(reset);
    status.textContent = "";
    label.textContent = original;
    try {
      await navigator.clipboard.writeText(text);
      if (request !== copyRequest) return;
      label.textContent = "Copied";
      status.textContent = "Copied to clipboard";
      reset = window.setTimeout(() => {
        label.textContent = original;
        if (request === copyRequest) status.textContent = "";
      }, 1400);
    } catch {
      if (request !== copyRequest || !manualCopy || !snippet) return;
      snippet.value = text;
      manualCopy.showModal();
      snippet.select();
    }
  });
}

// The example is seeded so readers see the same first 40 experiments.
let seed = 2654435761;
function random() {
  seed ^= seed << 13;
  seed ^= seed >>> 17;
  seed ^= seed << 5;
  return ((seed >>> 0) % 100000) / 100000;
}

const chart = element("livesvg");
const live = chart.closest(".live");
const runCount = element("s-runs");
const keptCount = element("s-kept");
const bestScore = element("s-best");
const spent = element("s-spend");
const bar = element("s-bar");
const cycleLabel = element("cyclabel");
const visibleCount = 64;
const runsPerCycle = 24;
const budget = 150;
/** @type {{index: number, score: number, kept: boolean, best: number}[]} */
const points = [];
let best = 0.4;
let runs = 0;
let kept = 0;
let spend = 0;

function experiment() {
  if (runs % runsPerCycle === 0) spend = 0;
  const noise = Math.sqrt(-2 * Math.log(random() || 1e-6)) * Math.cos(2 * Math.PI * random());
  const score = Math.min(0.995, 0.36 + 0.55 * (1 - Math.exp(-runs / 260)) + noise * 0.06);
  const improved = score > best;
  if (improved) {
    best = score;
    kept++;
  }
  points.push({ index: runs, score, kept: improved, best });
  if (points.length > visibleCount) points.shift();
  runs++;
  spend += 2.1 + random() * 2.6;
}

/**
 * @param {string} tag
 * @param {Record<string, string | number>} attributes
 * @param {string} [text]
 */
function shape(tag, attributes, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
  if (text) node.textContent = text;
  return node;
}

function draw() {
  const low = Math.min(Math.max(0.2, best - 0.42), ...points.map(p => p.score));
  const high = Math.min(1, Math.max(low + 0.6, best + 0.02));
  const first = points[0].index;
  /** @param {number} index */
  const x = index => 52 + 968 * (index - first) / (visibleCount - 1);
  /** @param {number} score */
  const y = score => 24 + 240 * (high - score) / (high - low);
  const plot = document.createDocumentFragment();
  for (const value of [low, (low + high) / 2, high]) {
    plot.append(
      shape("line", { x1: 52, x2: 1020, y1: y(value), y2: y(value), stroke: "var(--grid)" }),
      shape("text", { x: 42, y: y(value) + 4, "text-anchor": "end", class: "ax" }, value.toFixed(2)),
    );
  }
  let path = "";
  for (const point of points) {
    const left = x(point.index);
    if (point.index && point.index % runsPerCycle === 0) {
      plot.append(
        shape("line", { x1: left - 4, x2: left - 4, y1: 24, y2: 264, stroke: "var(--grid-strong)", "stroke-dasharray": "3 5" }),
        shape("text", { x: Math.min(975, left + 2), y: 286, class: "ax" }, `cycle ${1 + point.index / runsPerCycle}`),
      );
    }
    path += path ? ` H${left} V${y(point.best)}` : `M${left} ${y(point.best)}`;
  }
  plot.append(shape("path", { d: path + " H1020", fill: "none", stroke: "var(--ink)", "stroke-width": 2.6 }));
  for (const point of points) {
    const cx = x(point.index);
    const cy = y(point.score);
    plot.append(point.kept
      ? shape("circle", { cx, cy, r: 5, fill: "var(--amber)", stroke: "var(--card)", "stroke-width": 1.5 })
      : shape("path", { d: `M${cx-4} ${cy-4}l8 8m0 -8l-8 8`, stroke: "var(--quiet)", "stroke-width": 1.8, "stroke-linecap": "round" }));
  }
  chart.replaceChildren(plot);
  runCount.textContent = String(runs);
  keptCount.textContent = String(kept);
  bestScore.textContent = best.toFixed(2);
  spent.textContent = `$${Math.round(spend)}`;
  bar.style.width = `${100 * spend / budget}%`;
  const cycle = 1 + Math.floor((runs - 1) / runsPerCycle);
  const day = 1 + Math.floor(((runs - 1) % runsPerCycle) * 7 / runsPerCycle);
  cycleLabel.textContent = `cycle ${cycle} · day ${day} of 7`;
}

for (let i = 0; i < 40; i++) experiment();
draw();
const toggle = element("toggle-cycle");
let manuallyPaused = false;
let paused = reducedMotion.matches;
let onScreen = false;
let timer = 0;
function syncPlayback() {
  clearInterval(timer);
  toggle.textContent = paused ? "Play" : "Pause";
  const playing = onScreen && !paused && !document.hidden;
  live?.classList.toggle("paused", !playing);
  if (playing) {
    timer = window.setInterval(() => {
      experiment();
      draw();
    }, 900);
  }
}
toggle.addEventListener("click", () => {
  paused = !paused;
  manuallyPaused = paused;
  syncPlayback();
});
reducedMotion.addEventListener("change", () => {
  paused = manuallyPaused || reducedMotion.matches;
  syncPlayback();
});
document.addEventListener("visibilitychange", syncPlayback);
new IntersectionObserver(entries => {
  onScreen = entries[entries.length - 1].isIntersecting;
  syncPlayback();
}).observe(chart);
syncPlayback();
