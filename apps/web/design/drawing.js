// Direction A, "Drawing": the load plan as a technical drawing with to-scale views.
import "@fontsource-variable/ibm-plex-sans";
import "@fontsource/ibm-plex-sans-condensed/400.css";
import "@fontsource/ibm-plex-sans-condensed/600.css";
import "./drawing.css";

import {
  Check,
  ChevronLeft,
  ChevronRight,
  Minus,
  Play,
  Plus,
  TriangleAlert,
  X,
} from "lucide-react";

import { phones } from "./phones.js";
import { render, stopColour } from "./scene.js";
import {
  CHECKS,
  HAND_CHECKS,
  NOTICE,
  STEP,
  current,
  dimension,
  dims,
  figures,
  flight,
  floorSize,
  floorSpace,
  following,
  icon,
  move,
  num,
  patterns,
  phoneCamera,
  picked,
  round,
  sideRects,
  stops,
  topRects,
} from "./shared.js";

export const fonts = ["400 16px 'IBM Plex Sans Variable'", "600 16px 'IBM Plex Sans Condensed'"];

const PEN = { light: "#c22f17", dark: "#ff9272" };
const LIFT = [235, 0, 12];

const camera = (span, to) => ({ from: [to[0] + 1470, to[1] - 1620, to[2] + 1100], to, span });

const defs = (theme) =>
  patterns(
    "a",
    [1, 2, 3].map((n) => stopColour("drawing", theme, n)),
    theme === "light" ? "rgba(22,38,63,.45)" : "rgba(207,226,251,.45)",
  );

const swatch = (n, size = 34) =>
  `<svg class="swatch" width="${size}" height="${size}"><rect width="100%" height="100%" fill="url(#a-${n})"/></svg>`;

const cell = (caption, value, unit = "") =>
  `<div><span class="cap">${caption}</span><b>${value} <i>${unit}</i></b></div>`;

// The title block of the sheet carries the key figures.
function block(rank, action) {
  const f = figures(round, rank);
  return `<header class="block"><div class="name"><span class="cap">Load plan, 16 December</span><b>Tour 118</b></div>${cell("Space used", num(f.fill, 1), "%")}${cell("Load", num(f.mass), `of ${num(f.payload)} kg`)}${f.axles.map((a) => cell(a.name, num(a.load), `of ${num(a.max)} kg`)).join("")}${cell(rank ? "Loaded" : "Planned", rank ?? 50, "of 50")}<div class="act">${action}</div></header>`;
}

// Side view over top view on one x axis, as on a real drawing; the chain between them dimensions
// the floor of each stop. Plan units: cm.
function views(scale, { mark, text = 12.5 } = {}) {
  const size = text / scale;
  const [gx, gy, gz] = figures(round).cg;
  const { length_cm: length, width_cm: width, height_cm: height } = round.vehicle.interior;
  const cross = (x, y) =>
    `<circle class="cg" cx="${x}" cy="${y}" r="13"/><path class="cgfill" d="M${x} ${y}V${y - 13}A13 13 0 0 1 ${x + 13} ${y}zM${x} ${y}v13A13 13 0 0 1 ${x - 13} ${y}z"/>`;
  const wheels = round.vehicle.supports
    .map(
      (s) =>
        `<circle class="truck" cx="${s.x_cm}" cy="60" r="50"/><circle class="truck" cx="${s.x_cm}" cy="60" r="27"/>`,
    )
    .join("");
  const chain = stops
    .map((s) => dimension(s.from, s.to, 152, size, { text: `${s.name} ${num(s.to - s.from)}` }))
    .join("");
  const free = floorSpace.box.origin.x_cm;
  return `<svg class="views" viewBox="-232 -272 972 712" width="${972 * scale}" height="${712 * scale}">
    <path class="truck" d="M-18 -8V-203L-60 -224-172 -208-204 -96-212 -60V76H-166L-160 46-138 22H-62L-40 38-18 38z"/>
    <path class="thin" d="M-84 -168V-88H-192L-180 -152-170 -168z"/>
    <path class="truck" d="M-200 10H712V38H-200z"/><rect class="truck" x="-6" y="${-height}" width="${length + 6}" height="${height + 10}"/>
    ${sideRects(round, "a", { mark })}${wheels}${cross(gx, -gz)}${chain}${dimension(free, length, 152, size, { text: `free ${num(length - free)}` })}
    <g transform="translate(0 188)"><path class="truck" d="M-16 4H-190Q-212 4-212 30V215Q-212 241-190 241H-16z"/><path class="thin" d="M-190 22Q-176 122-190 223"/>
    <rect class="truck" x="-6" y="-4" width="${length + 6}" height="${width + 8}"/>${topRects(round, "a", { mark })}${cross(gx, width - gy)}</g></svg>`;
}

// The vehicle as a beam on two supports, filled to each axle's share of its limit.
function beam(f) {
  const at = (x) => 34 + ((x + 210) / 930) * 200;
  const support = (a) => {
    const x = at(a.x);
    const level = 0.44 * a.share;
    return `<path d="M${x} 22l-9 14h18z" fill="var(--ink)"/><rect x="${x - 22}" y="42" width="44" height="44" fill="none" stroke="var(--ink)"/><rect x="${x - 22}" y="${86 - level}" width="44" height="${level}" fill="var(--ink)"/><text x="${x}" y="103" text-anchor="middle" font-weight="600">${num(a.share)} %</text><text x="${x}" y="120" text-anchor="middle">${a.name}</text>`;
  };
  return `<svg class="beam" width="264" height="124" viewBox="0 0 264 124"><path d="M${at(-210)} 22H${at(720)}" stroke="var(--ink)" stroke-width="5"/>${f.axles.map(support).join("")}<circle cx="${at(f.cg[0])}" cy="10" r="7" fill="var(--sheet)" stroke="var(--pen)" stroke-width="3"/></svg>`;
}

// Where the current item goes, from above, with its distance from the front wall.
const placement = (width, text) =>
  `<svg class="views" viewBox="-14 -50 420 306" width="${width}" height="${width * 0.7286}"><rect class="truck" x="-6" y="-4" width="406" height="253"/>${topRects(round, "a", { upTo: STEP, mark: current.id })}${dimension(0, current.position_cm[0], -14, text, { red: true })}</svg>`;

const foot = `<footer class="foot"><span>${NOTICE}</span><span class="soft">Lengths in cm</span></footer>`;

const stopRows = (stop) =>
  `<div class="group">${swatch(stop.sequence)}<div><h2>${stop.sequence}. ${stop.name}</h2><small>${stop.count} pieces, ${num(stop.mass)} kg</small></div></div><table class="parts">${stop.lines
    .map(
      (line) =>
        `<tr class="${line.line === picked.line ? "on" : ""}"><td>${line.line}</td><td>${line.name}<small>${dims(line.article_cm)}</small></td><td>${line.count}</td><td>${num(line.total)} kg</td></tr>`,
    )
    .join("")}</table>`;

async function planner(root, theme) {
  root.innerHTML = `${defs(theme)}<div class="sheet">${block(undefined, `<button class="ink">Start loading</button>`)}
  <aside class="left">${stops.map(stopRows).join("")}</aside>
  <main class="centre"><div class="stage" id="stage"></div><div>${views(0.555, { mark: picked.id })}</div></main>
  <aside class="right">
    <section><h2 class="pen">${picked.id}</h2><p style="margin-bottom:10px">${picked.name}, for Kehl</p><dl class="data"><dt>Size</dt><dd>${dims(picked.article_cm)}</dd><dt>Mass</dt><dd>${num(picked.mass_kg)} kg</dd><dt>From the front wall</dt><dd>${num(picked.position_cm[0])}</dd><dt>From the left wall</dt><dd>${num(picked.position_cm[1])}</dd><dt>Stands on</dt><dd>the floor</dd><dt>Loaded as</dt><dd>${picked.rank} of 50</dd></dl></section>
    <section><h2>Load on the axles</h2>${beam(figures(round))}</section>
    <section><h2>Space left at the doors</h2><dl class="data"><dt>Size</dt><dd>${floorSize}</dd><dt>Can carry</dt><dd>${num(floorSpace.admissible_load_kg)} kg</dd></dl></section>
    <section><h2>Before departure</h2><p class="note">${icon(TriangleAlert, 20)}<span>There are gaps between the goods. Fill them or lash the load.</span></p></section>
  </aside>${foot}</div>`;
  await render(document.getElementById("stage"), round, {
    style: "drawing",
    theme,
    accent: PEN[theme],
    selected: picked.id,
    camera: camera(650, [235, 120, 45]),
  });
}

// Timeline as a ruler: one tick per piece, a long tick where a new stop begins.
function ruler() {
  const at = (rank) => 10 + ((rank - 1) / 49) * 880;
  const marks = round.units.map((unit, i) => {
    const first = i === 0 || round.units[i - 1].stop !== unit.stop;
    const done = unit.rank <= STEP;
    const name = stops.find((stop) => stop.id === unit.stop).name;
    return `<path d="M${at(unit.rank)} ${first ? 18 : done ? 30 : 36}V48" stroke="var(--ink)" stroke-width="${done ? 3 : 1}"/>${first ? `<text x="${at(unit.rank)}" y="12" font-size="13" fill="var(--ink)">${name}</text>` : ""}`;
  });
  return `<svg class="grow" viewBox="0 0 900 62" height="62"><path d="M${at(1)} 48H${at(50)}" stroke="var(--ink)"/>${marks.join("")}<path d="M${at(STEP)} 50l-8 12h16z" fill="var(--pen)"/></svg>`;
}

async function step(root, theme) {
  const rows = round.units
    .slice(STEP - 6, STEP + 6)
    .map(
      (unit) =>
        `<tr class="${unit.rank === STEP ? "on" : ""}"><td>${unit.rank}</td><td>${unit.name}<small>${unit.id}</small></td><td>${unit.rank < STEP ? icon(Check, 16) : ""}</td><td>${num(unit.mass_kg)} kg</td></tr>`,
    );
  root.innerHTML = `${defs(theme)}<div class="sheet">${block(STEP - 1, `<button class="line">Full plan</button>`)}
  <aside class="left"><div class="group">${swatch(2)}<div><h2>Now loading: Offenburg</h2><small>Freiburg is done, Kehl comes last</small></div></div><table class="parts steps">${rows.join("")}</table></aside>
  <main class="stage" id="stage"><p class="notice">${NOTICE}</p></main>
  <aside class="right"><section><p class="soft">Step ${STEP} of 50</p><p class="big">${current.name}</p></section>
    <section><h2>Place it here</h2><p style="margin-bottom:12px">On the floor, against the left wall, ${num(current.position_cm[0])} cm from the front wall.</p>${placement(264, 22)}</section>
    <section><dl class="data"><dt>Size</dt><dd>${dims(current.article_cm)}</dd><dt>Mass</dt><dd>${num(current.mass_kg)} kg</dd></dl></section>
    <section><h2>Axles after this step</h2>${beam(figures(round, STEP))}</section></aside>
  <div class="ticks"><button class="line" aria-label="Previous">${icon(ChevronLeft, 24)}</button><button class="line" aria-label="Play">${icon(Play, 22)}</button>${ruler()}<button class="ink">Next: ${following.id} ${icon(ChevronRight, 22)}</button></div></div>`;
  const stage = document.getElementById("stage");
  const project = await render(stage, round, {
    style: "drawing",
    theme,
    accent: PEN[theme],
    upTo: STEP,
    current: STEP,
    lift: LIFT,
    camera: camera(830, [230, 120, 20]),
  });
  const [x, y] = project(current.position_cm[0] + LIFT[0] + 130, 90, 45);
  stage.insertAdjacentHTML(
    "beforeend",
    `${flight(project, current, LIFT, PEN[theme], 2.5)}<span class="tag" style="left:${x}px;top:${y}px">${current.id}</span>`,
  );
}

async function control(root, theme) {
  const checked = CHECKS.map(
    ([name, detail]) =>
      `<li>${icon(Check, 20, 2.25)}<span><b>${name}</b><small>${detail}</small></span></li>`,
  );
  const open = HAND_CHECKS.map(
    (text, i) =>
      `<li><span class="boxed">${i === 0 ? icon(Check, 28, 2.5) : ""}</span><span>${text}</span></li>`,
  );
  root.innerHTML = `${defs(theme)}<div class="sheet">${block(50, `<button class="line">Print the plan</button>`)}
  <main style="display:grid;place-items:center;overflow:hidden">${views(0.98, { text: 15 })}</main>
  <aside class="right"><section><h2>Checked by the system</h2><ul class="checks">${checked.join("")}</ul></section>
  <section><h2>Check by hand</h2><ul class="checks hand">${open.join("")}</ul></section>
  <section><button class="wide" disabled>Release the truck</button><p style="margin-top:8px"><small>Two checks by hand are still open.</small></p></section></aside>${foot}</div>`;
}

async function tablet(root, theme) {
  root.innerHTML = `${defs(theme)}<div class="sheet"><main class="stage" id="stage"><p class="notice">${NOTICE}</p></main>
  <aside><p class="many">${STEP} <i>of 50</i></p><div style="display:flex;gap:14px;align-items:center">${swatch(2, 56)}<p class="say">For Offenburg<br />${current.id}</p></div><h1>${current.name}</h1>
  <p class="say">On the floor, against the left wall, <b class="pen">${num(current.position_cm[0])} cm</b> from the front wall.</p>${placement(354, 26)}</aside>
  <div class="bar"><button aria-label="Previous">${icon(ChevronLeft, 44)}</button><p><span>Next</span><b>${following.id}</b></p><button>Cannot load it</button><button class="ink">${icon(Check, 34, 2.25)} It is in place</button></div></div>`;
  const stage = document.getElementById("stage");
  const project = await render(stage, round, {
    style: "drawing",
    theme,
    accent: PEN[theme],
    upTo: STEP,
    current: STEP,
    lift: LIFT,
    camera: camera(900, [240, 120, 10]),
  });
  stage.insertAdjacentHTML("beforeend", flight(project, current, LIFT, PEN[theme], 4));
}

async function mobile(root, theme) {
  // Every thing drawn to the same scale, seen from the side.
  const mark = ({ size_cm: [length, , height] }) =>
    `<svg width="46" height="26"><rect x="1" y="${25 - height * 0.27}" width="${length * 0.215}" height="${height * 0.27}" fill="url(#a-2)" stroke="var(--ink)"/></svg>`;
  root.innerHTML = phones({
    style: "a",
    defs: defs(theme),
    mark,
    plus: icon(Plus),
    minus: icon(Minus),
    yes: icon(Check),
    no: icon(X),
    warn: icon(TriangleAlert, 20),
  });
  const base = { style: "drawing", theme, accent: PEN[theme] };
  await render(document.getElementById("phone-result"), move, {
    ...base,
    camera: phoneCamera("drawing", 0.6, 90),
  });
  await render(document.getElementById("phone-step"), move, {
    ...base,
    upTo: 5,
    current: 5,
    lift: [150, 0, 24],
    camera: phoneCamera("drawing", 0.48, 170),
  });
}

export const screens = { planner, step, control, tablet, mobile };
