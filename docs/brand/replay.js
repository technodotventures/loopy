const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const lines = document.querySelectorAll(".heroword .inf, #bestline");
const marks = [...document.querySelectorAll(".chart .try, .chart .keep")]
  .sort((a, b) => a.getBoundingClientRect().x - b.getBoundingClientRect().x);

function replay() {
  for (const element of [...lines, ...marks]) {
    for (const animation of element.getAnimations()) animation.cancel();
  }
  if (reducedMotion.matches) return;
  lines.forEach((line, index) => {
    if (!(line instanceof SVGPathElement)) return;
    const length = line.getTotalLength();
    line.animate(
      { strokeDasharray: [length, length], strokeDashoffset: [length, 0] },
      { delay: [100, 850, 300][index], duration: index === 2 ? 1900 : 800,
        easing: "cubic-bezier(.5,0,.2,1)", fill: "backwards" },
    );
  });
  marks.forEach((mark, index) => {
    mark.animate({ opacity: [0, 1] }, { delay: 150 + index * 36, duration: 250, fill: "backwards" });
  });
}

document.getElementById("replay")?.addEventListener("click", replay);
reducedMotion.addEventListener("change", replay);
replay();
