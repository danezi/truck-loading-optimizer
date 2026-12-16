// Direction C, "Studio": the load as a calm product photograph with floating panels.
import "@fontsource-variable/inter";
import "./studio.css";

import { ArrowLeft, ArrowRight, Check, Minus, Play, Plus, TriangleAlert, X } from "lucide-react";

import { phones } from "./phones.js";
import { render, snapshot, stopColour } from "./scene.js";
import {
  CHECKS,
  HAND_CHECKS,
  NOTICE,
  STEP,
  current,
  dims,
  figures,
  flight,
  floorSize,
  floorSpace,
  icon,
  linesOf,
  move,
  num,
  patterns,
  phoneCamera,
  picked,
  round,
  stops,
} from "./shared.js";

export const fonts = ["400 16px 'Inter Variable'", "600 16px 'Inter Variable'"];

const ACCENT = { light: "#1d5fc4", dark: "#7fb0f7" };
const SPACE = { light: "#1d5fc4", dark: "#7fb0f7" };
const LIFT = [235, 0, 12];

const dot = (theme, n) =>
  `<span class="dot" style="background:${stopColour("studio", theme, n)}">${n}</span>`;

const figure = (name, value, unit = "") =>
  `<div><dt>${name}</dt><dd>${value} <i>${unit}</i></dd></div>`;

function top(rank, button) {
  const f = figures(round, rank);
  return `<header class="panel top"><h1>Tour 118</h1><dl>${figure("Space used", num(f.fill, 1), "%")}${figure("Load", num(f.mass), `of ${num(f.payload)} kg`)}${f.axles.map((a) => figure(a.name, num(a.load), `of ${num(a.max)} kg`)).join("")}${figure(rank ? "Loaded" : "Planned", rank ?? 50, "of 50")}</dl>${button}</header>`;
}

const meters = (f) =>
  f.axles
    .map(
      (a) =>
        `<div class="meter"><p><span>${a.name}</span><span>${num(a.share)} %</span></p><div><i style="width:${a.share}%"></i></div></div>`,
    )
    .join("");

const legal = `<p class="legal">${NOTICE}</p>`;

const view = (to, fov) => ({ from: [to[0] + 1300, to[1] - 1320, to[2] + 560], to, fov });

async function planner(root, theme) {
  const groups = stops.map(
    (stop) =>
      `<div class="stop">${dot(theme, stop.sequence)}<h2>${stop.name}</h2><small>${num(stop.mass)} kg</small></div><ul class="rows">${stop.lines
        .map(
          (line) =>
            `<li class="${line.line === picked.line ? "on" : ""}"><span>${line.name}</span><span>${line.count}</span></li>`,
        )
        .join("")}</ul>`,
  );
  // One picture per stop: the state of the truck when its goods are in.
  const states = [...stops].reverse();
  const pictures = [];
  for (const stop of states) {
    const rank = Math.max(...round.units.filter((u) => u.stop === stop.id).map((u) => u.rank));
    pictures.push(
      await snapshot(
        round,
        { style: "studio", theme, upTo: rank, camera: view([230, 120, 20], 23) },
        232,
        116,
      ),
    );
  }
  root.innerHTML = `<main class="stage" id="stage"></main>${top(undefined, `<button class="cta">Start loading</button>`)}
  <aside class="panel lhs">${groups.join("")}</aside>
  <aside class="panel rhs">
    <section><h2>${picked.name}</h2><small>${picked.id}, for Kehl</small><dl class="spec"><dt>Size</dt><dd>${dims(picked.article_cm)} cm</dd><dt>Mass</dt><dd>${num(picked.mass_kg)} kg</dd><dt>From the front wall</dt><dd>${num(picked.position_cm[0])} cm</dd><dt>Loaded as</dt><dd>${picked.rank} of 50</dd></dl></section>
    <section><h2>Axles</h2>${meters(figures(round))}</section>
    <section class="alert">${icon(TriangleAlert, 20)}<span>There are gaps between the goods. Fill them or lash the load.</span></section></aside>
  <footer class="panel film">${states
    .map(
      (stop, i) =>
        `<div class="frame"><img src="${pictures[i]}" alt="" /><p><b>${stop.name} loaded</b></p></div>`,
    )
    .join("")}</footer>${legal}`;
  const stage = document.getElementById("stage");
  const project = await render(stage, round, {
    style: "studio",
    theme,
    accent: ACCENT[theme],
    selected: picked.id,
    spaces: [4],
    spaceColour: SPACE[theme],
    camera: view([240, 120, 10], 35),
    shiftPx: [6, -44],
  });
  const [x, y] = project(665, 0, 285);
  stage.insertAdjacentHTML(
    "beforeend",
    `<p class="tag" style="left:${x}px;top:${y}px">${floorSize} cm free<br /><span>carries ${num(floorSpace.admissible_load_kg)} kg</span></p>`,
  );
}

async function step(root, theme) {
  const rows = round.units
    .slice(STEP - 5, STEP + 8)
    .map(
      (unit) =>
        `<li class="${unit.rank === STEP ? "on" : ""}"><span class="rank">${unit.rank}</span><span class="grow">${unit.name}</span><span>${unit.rank < STEP ? `<span style="color:var(--ok)">${icon(Check, 18, 2.25)}</span>` : `${num(unit.mass_kg)} kg`}</span></li>`,
    );
  const near = [STEP - 1, STEP, STEP + 1, STEP + 2, STEP + 3];
  const pictures = [];
  for (const rank of near)
    pictures.push(
      await snapshot(
        round,
        {
          style: "studio",
          theme,
          upTo: rank,
          selected: round.units[rank - 1].id,
          accent: ACCENT[theme],
          camera: view([270, 120, 40], 12),
        },
        128,
        84,
      ),
    );
  root.innerHTML = `<main class="stage" id="stage"></main>${top(STEP - 1, `<button class="ghost">Full plan</button>`)}
  <aside class="panel lhs"><div class="stop">${dot(theme, 2)}<div><h2>Now loading: Offenburg</h2><small>Freiburg is done, Kehl comes last</small></div></div><ul class="rows plain">${rows.join("")}</ul></aside>
  <aside class="panel rhs"><section><p class="soft">Step ${STEP} of 50</p><p class="headline">${current.name}</p><p class="text">On the floor, against the left wall, <b>${num(current.position_cm[0])} cm</b> from the front wall.</p></section>
    <section><dl class="spec" style="margin:0"><dt>Number</dt><dd>${current.id}</dd><dt>Size</dt><dd>${dims(current.article_cm)} cm</dd><dt>Mass</dt><dd>${num(current.mass_kg)} kg</dd></dl></section>
    <section><h2>Axles after this step</h2>${meters(figures(round, STEP))}</section></aside>
  <footer class="panel film"><button class="round-btn" aria-label="Previous">${icon(ArrowLeft, 22)}</button><button class="round-btn" aria-label="Play">${icon(Play, 20)}</button>${near
    .map(
      (rank, i) =>
        `<div class="frame ${rank === STEP ? "on" : ""}"><img src="${pictures[i]}" alt="" /><p>${rank === STEP ? `<b>${rank}, now</b>` : rank}</p></div>`,
    )
    .join(
      "",
    )}<button class="round-btn main" aria-label="Next">${icon(ArrowRight, 22)}</button></footer>${legal}`;
  const stage = document.getElementById("stage");
  const project = await render(stage, round, {
    style: "studio",
    theme,
    accent: ACCENT[theme],
    upTo: STEP,
    current: STEP,
    lift: LIFT,
    camera: view([240, 120, 10], 35),
    shiftPx: [6, -44],
  });
  stage.insertAdjacentHTML("beforeend", flight(project, current, LIFT, ACCENT[theme], 3));
}

async function control(root, theme) {
  const seals = CHECKS.map(
    ([name, detail]) =>
      `<li>${icon(Check, 20, 2.25)}<span><b>${name}</b><small>${detail}</small></span></li>`,
  );
  const hands = HAND_CHECKS.map(
    (text, i) =>
      `<li><span class="box ${i === 0 ? "in" : ""}">${i === 0 ? icon(Check, 18, 3) : ""}</span>${text}</li>`,
  );
  root.innerHTML = `<main class="stage" id="stage"></main>${top(50, `<button class="ghost">Print the plan</button>`)}
  <section class="panel verdict"><div><h2>Checked by the system</h2><ul class="seals">${seals.join("")}</ul></div>
  <div><h2>Check by hand</h2><ul class="hands">${hands.join("")}</ul><button class="off" disabled>Release the truck: two checks open</button></div></section>${legal}`;
  await render(document.getElementById("stage"), round, {
    style: "studio",
    theme,
    accent: ACCENT[theme],
    camera: view([230, 120, 10], 33),
    shiftPx: [0, -108],
  });
}

async function tablet(root, theme) {
  root.innerHTML = `<main class="stage" id="stage"></main>
  <aside class="panel brief"><p class="where"><span>Step ${STEP} of 50</span><span style="display:flex;align-items:center;gap:12px">Offenburg ${dot(theme, 2)}</span></p><h1>${current.name}</h1><p class="say">On the floor, against the left wall, <b>${num(current.position_cm[0])} cm</b> from the front wall.</p><dl class="spec"><dt>Number</dt><dd>${current.id}</dd><dt>Size</dt><dd>${dims(current.article_cm)} cm</dd><dt>Mass</dt><dd>${num(current.mass_kg)} kg</dd></dl></aside>
  <footer class="keys"><button aria-label="Previous">${icon(ArrowLeft, 36)}</button><button>Cannot load it</button><button class="main">${icon(Check, 32, 2.5)} It is in place</button></footer>${legal}`;
  const stage = document.getElementById("stage");
  const project = await render(stage, round, {
    style: "studio",
    theme,
    accent: ACCENT[theme],
    upTo: STEP,
    current: STEP,
    lift: LIFT,
    camera: view([315, 120, 30], 29),
    shiftPx: [-195, -60],
  });
  stage.insertAdjacentHTML("beforeend", flight(project, current, LIFT, ACCENT[theme], 5));
}

// The recommended mix: layout and sizes of the dock tablet, redrawn in the look of Studio.
async function mix(root, theme) {
  root.innerHTML = `<main class="stage" id="stage"></main>
  <header class="panel sign">${dot(theme, 2)}<h1>Offenburg</h1><b>${STEP} of 50</b></header>
  <aside class="panel brief"><h1>${current.name}</h1><p class="say">${current.id}, ${num(current.mass_kg)} kg</p><p class="far"><b>${num(current.position_cm[0])}</b> cm</p><p class="say">from the front wall, on the floor, against the left wall</p><p class="advice">${NOTICE}</p></aside>
  <footer class="keys"><button aria-label="Previous">${icon(ArrowLeft, 48, 2.25)}</button><button>Cannot load it</button><button class="main">${icon(Check, 44, 2.75)} It is in place</button></footer>`;
  const stage = document.getElementById("stage");
  const project = await render(stage, round, {
    style: "studio",
    theme,
    accent: ACCENT[theme],
    upTo: STEP,
    current: STEP,
    lift: LIFT,
    camera: view([315, 120, 30], 30),
    shiftPx: [-195, -10],
  });
  stage.insertAdjacentHTML("beforeend", flight(project, current, LIFT, ACCENT[theme], 8));
}

// A picture of one thing on its own: the same model as in the van, without the van.
async function portrait(line, theme) {
  const [length, width, height] = line.size_cm;
  const alone = {
    ...move,
    units: [{ ...line, rank: 1, position_cm: [-length / 2, -width / 2, -height / 2] }],
  };
  return snapshot(
    alone,
    { style: "studio", theme, bare: true, camera: view([0, 0, 0], 6.4) },
    52,
    46,
  );
}

async function mobile(root, theme) {
  const pictures = {};
  for (const line of linesOf(move)) pictures[line.line] = await portrait(line, theme);
  root.innerHTML = phones({
    style: "c",
    defs: patterns("c", ["#e3c096", "#e3c096", "#e3c096"], "#8a6538"),
    mark: (line) => `<img src="${pictures[line.line]}" alt="" />`,
    plus: icon(Plus, 20),
    minus: icon(Minus, 20),
    yes: icon(Check, 18, 2.25),
    no: icon(X, 18, 2.25),
    warn: icon(TriangleAlert, 20),
  });
  const base = { style: "studio", theme, accent: ACCENT[theme] };
  await render(document.getElementById("phone-result"), move, {
    ...base,
    camera: phoneCamera("studio", 0.9),
  });
  await render(document.getElementById("phone-step"), move, {
    ...base,
    upTo: 5,
    current: 5,
    lift: [150, 0, 24],
    camera: phoneCamera("studio", 0.72, 190),
  });
}

export const screens = { planner, step, control, tablet, mix, mobile };
