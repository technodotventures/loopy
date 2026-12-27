const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

/** @param {string} id */
function element(id) {
  const item = document.getElementById(id);
  if (!item) throw new Error(`Missing #${id}`);
  return item;
}

const menu = element("menu");
const sections = element("sections");
function closeMenu() {
  menu.ariaExpanded = "false";
}

menu.addEventListener("click", () => {
  menu.ariaExpanded = String(menu.ariaExpanded !== "true");
});
document.addEventListener("click", (event) => {
  if (event.target !== menu) closeMenu();
});
document.addEventListener("focusin", (event) => {
  if (event.target instanceof Node && event.target !== menu && !sections.contains(event.target)) closeMenu();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && menu.ariaExpanded === "true") {
    closeMenu();
    menu.focus();
  }
});

for (const ticks of document.querySelectorAll(".ticks")) {
  const count = Number(ticks.getAttribute("data-n"));
  for (let hour = 0; hour < 24; hour++) {
    const tick = document.createElement("i");
    if (count && hour % (24 / count) === 0) tick.className = "active";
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
const live = element("simulation");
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
  const score = Math.min(0.995, 0.36 + 0.5 * (1 - Math.exp(-runs / 65)) + noise * 0.06);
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
  const low = Math.min(Math.max(0.2, best - 0.42), ...points.map((p) => p.score));
  const high = Math.min(1, Math.max(low + 0.6, best + 0.02));
  // Keep labels at the same size and fit the visible history to the plot.
  const right = chart.clientWidth - 18;
  const bottom = chart.clientHeight - 28;
  const first = points[0].index;
  /** @param {number} index */
  const x = (index) => 46 + ((right - 46) * (index - first)) / points.length;
  /** @param {number} score */
  const y = (score) => 20 + ((bottom - 20) * (high - score)) / (high - low);
  const plot = document.createDocumentFragment();
  for (const value of [low, (low + high) / 2, high]) {
    plot.append(
      shape("line", { x1: 46, x2: right, y1: y(value), y2: y(value), stroke: "var(--grid)" }),
      shape("text", { x: 39, y: y(value) + 4, "text-anchor": "end", class: "ax" }, value.toFixed(2)),
    );
  }
  let path = "";
  let crosses = "";
  const marks = document.createDocumentFragment();
  for (const point of points) {
    const left = x(point.index);
    if (point.index % runsPerCycle === 0 && right - left >= 64) {
      plot.append(
        shape("line", {
          x1: left,
          x2: left,
          y1: 20,
          y2: bottom,
          stroke: "var(--grid-strong)",
          "stroke-dasharray": "3 5",
        }),
        shape("text", { x: left, y: bottom + 19, class: "ax" }, `cycle ${1 + point.index / runsPerCycle}`),
      );
    }
    if (!path) path = `M${left} ${y(point.best)}`;
    else if (point.kept) path += ` H${left} V${y(point.best)}`;
    const cy = y(point.score);
    if (point.kept) {
      marks.append(
        shape("circle", {
          cx: left,
          cy,
          r: 4.5,
          fill: "var(--amber)",
          stroke: "var(--card)",
          "stroke-width": 1.5,
        }),
      );
    } else {
      crosses += `M${left - 2.5} ${cy - 2.5}l5 5m0 -5l-5 5`;
    }
  }
  plot.append(
    shape("path", { d: crosses, stroke: "var(--quiet)", "stroke-width": 1.4, "stroke-linecap": "round" }),
    shape("path", { d: path + " H" + right, fill: "none", stroke: "var(--ink)", "stroke-width": 2 }),
    marks,
  );
  chart.replaceChildren(plot);
  runCount.textContent = String(runs);
  keptCount.textContent = String(kept);
  bestScore.textContent = best.toFixed(2);
  spent.textContent = `$${Math.round(spend)}`;
  bar.style.width = `${(100 * spend) / budget}%`;
  const cycle = 1 + Math.floor((runs - 1) / runsPerCycle);
  const day = 1 + Math.floor((((runs - 1) % runsPerCycle) * 7) / runsPerCycle);
  cycleLabel.textContent = `cycle ${cycle} · day ${day} of 7`;
}

for (let i = 0; i < 40; i++) experiment();
new ResizeObserver(draw).observe(chart);
const toggle = element("toggle-cycle");
let manuallyPaused = false;
let paused = reducedMotion.matches;
let onScreen = false;
let timer = 0;
function syncPlayback() {
  clearInterval(timer);
  toggle.textContent = paused ? "Play" : "Pause";
  const playing = onScreen && !paused && !document.hidden;
  live.classList.toggle("paused", !playing);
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
new IntersectionObserver((entries) => {
  onScreen = entries[entries.length - 1].isIntersecting;
  syncPlayback();
}).observe(live);
syncPlayback();
