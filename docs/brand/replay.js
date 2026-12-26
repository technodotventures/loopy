const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const logo = document.querySelectorAll(".heroword .inf");
const chart = document.getElementById("bestline");
const marks = [...document.querySelectorAll(".chart .try, .chart .keep")]
  .map(mark => ({ mark, x: mark.getBoundingClientRect().x }))
  .sort((a, b) => a.x - b.x)
  .map(({ mark }) => mark);

/** @param {Element | null} line @param {number} delay @param {number} duration */
function trace(line, delay, duration) {
  if (!(line instanceof SVGPathElement)) return;
  const length = line.getTotalLength();
  line.animate(
    { strokeDasharray: [length, length], strokeDashoffset: [length, 0] },
    { delay, duration, easing: "cubic-bezier(.5,0,.2,1)", fill: "backwards" },
  );
}

function replay() {
  for (const element of [...logo, chart, ...marks]) {
    for (const animation of element?.getAnimations() ?? []) animation.cancel();
  }
  if (reducedMotion.matches) return;
  logo.forEach((line, index) => trace(line, 100 + index * 750, 800));
  trace(chart, 300, 1900);
  marks.forEach((mark, index) => {
    mark.animate({ opacity: [0, 1] }, { delay: 150 + index * 36, duration: 250, fill: "backwards" });
  });
}

document.getElementById("replay")?.addEventListener("click", replay);
reducedMotion.addEventListener("change", replay);
replay();
