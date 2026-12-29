// The private move on four phone screens: list, vehicle, result and one loading step. The flow is
// the same in every direction; each gives its own marks, icons and style sheet.
import { NOTICE, dims, figures, linesOf, move, num, topRects } from "./shared.js";

const total = figures(move);
const step = move.units.find((unit) => unit.line === "MATT");

const SLIDES = "Strap the load. It does not fill the van, so it can slide.";
const HEAVY_SIDE = total.cg[1] < move.vehicle.interior.width_cm / 2 ? "left" : "right";
const WARNINGS = {
  blocking_capacity: SLIDES,
  void: SLIDES,
  centre_of_gravity: `The load is heavier on the ${HEAVY_SIDE} side than recommended.`,
};

// Every warning of the validator is shown; an unknown one stops the rendering.
function notes(sign) {
  const texts = move.warnings.map((code) => {
    if (!(code in WARNINGS)) throw new Error(`no text for the warning ${code}`);
    return WARNINGS[code];
  });
  return [...new Set(texts)]
    .map((text) => `<p class="note">${sign}<span>${text}</span></p>`)
    .join("");
}

function leftOut() {
  const counts = new Map();
  for (const { name } of move.smaller_vehicle.left_out)
    counts.set(name, (counts.get(name) ?? 0) + 1);
  return [...counts]
    .map(([name, n]) => (n > 1 ? `${n} ${name.toLowerCase()}es` : `1 ${name.toLowerCase()}`))
    .join(", ");
}

// Load beds from above, both to the same scale, so the sizes can be compared.
function bed(vehicle, style) {
  const { length_cm: length, width_cm: width } = vehicle.interior;
  const text = `${num(length / 100, 1)} m`;
  return `<svg class="bed" viewBox="-8 -2 436 ${width + 36}" width="346" height="${(346 * (width + 36)) / 436}"><rect class="body" width="${length}" height="${width}"/>${topRects({ ...move, ...vehicle }, style)}<path class="span" d="M0 ${width + 22}H${length}M0 ${width + 15}v14M${length} ${width + 15}v14"/><rect class="gap" x="${length / 2 - 32}" y="${width + 12}" width="64" height="20"/><text x="${length / 2}" y="${width + 29}" text-anchor="middle" font-size="18">${text}</text></svg>`;
}

/**
 * Markup of the four phones.
 *
 * `look`: `style` (pattern prefix), `defs` (SVG patterns), `mark(line)` (picture of a thing) and
 * the icon markup `plus`, `minus`, `yes`, `no`, `warn`.
 */
export const phones = (look) => `${look.defs}<div class="phones">
  <section class="phone list"><header><p class="where">Your move</p><h1>What do you want to take?</h1></header>
    <ul class="things">${linesOf(move)
      .map(
        (line) =>
          `<li><span class="mark">${look.mark(line)}</span><span class="grow"><b>${line.name}</b><small>${dims(line.article_cm)} cm, ${num(line.mass_kg)} kg</small></span><span class="count"><button aria-label="One less">${look.minus}</button><b>${line.count}</b><button aria-label="One more">${look.plus}</button></span></li>`,
      )
      .join("")}</ul>
    <button class="quiet">${look.plus} Add something</button>
    <footer><p><b>${move.units.length} items</b>, ${num(total.mass)} kg, ${num(total.loadedM3, 1)} m³</p><button class="go">Find a vehicle</button></footer></section>
  <section class="phone vehicle"><header><p class="where">Your move</p><h1>Which van is big enough?</h1></header>
    <article class="card yes"><h2>Van, 3.5 t <span class="state">${look.yes} Everything fits</span></h2>${bed({ ...move.vehicle, units: move.units }, look.style)}<p>${num(total.fill)} % of the space used, ${num(total.payload - total.mass)} kg to spare</p></article>
    <article class="card no"><h2>Small van <span class="state">${look.no} Not everything fits</span></h2>${bed(move.smaller_vehicle, look.style)}<p>Stays behind: ${leftOut()}</p></article>
    <footer><button class="go">Take the 3.5 t van</button><small>${NOTICE}</small></footer></section>
  <section class="phone result"><header><p class="where">Van, 3.5 t</p><h1>Everything fits</h1></header>
    <div class="stage" id="phone-result"></div>
    <dl class="facts"><div><dt>Space used</dt><dd>${num(total.fill)} %</dd></div><div><dt>Weight</dt><dd>${num(total.mass)} kg</dd></div><div><dt>Trips</dt><dd>1</dd></div></dl>
    ${notes(look.warn)}
    <footer><button class="go">Start loading</button><small>${NOTICE}</small></footer></section>
  <section class="phone steps"><header><p class="where">Step ${step.rank} of ${move.units.length}</p><h1>${step.name}</h1><p>Lay it flat on the floor, beside the chest of drawers.</p></header>
    <div class="stage" id="phone-step"></div>
    <p class="next">Next: ${move.units[5].name.toLowerCase()}</p>
    <footer class="pair"><button class="back">Back</button><button class="go">It is in place</button><small>${NOTICE}</small></footer></section></div>`;
