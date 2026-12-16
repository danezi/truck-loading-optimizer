// Direction B, "Dock": road signs and dock markings, made to be read from two metres away.
import "@fontsource/barlow/500.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow-semi-condensed/700.css";
import "./dock.css";

import {
  Archive,
  Armchair,
  ArrowLeft,
  ArrowRight,
  Bed,
  Check,
  Minus,
  Package,
  Play,
  Plus,
  Sofa,
  Table2,
  TriangleAlert,
  X,
} from "lucide-react";

import { phones } from "./phones.js";
import { digitColour, render, stopColour } from "./scene.js";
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
  move,
  num,
  patterns,
  phoneCamera,
  picked,
  round,
  stops,
} from "./shared.js";

export const fonts = ["500 16px Barlow", "600 16px Barlow", "700 16px 'Barlow Semi Condensed'"];

// "Place it here" and the selection: the green of a signal that says go.
const GO = { light: "#00913f", dark: "#4fd68d" };
const LIFT = [235, 0, 12];

const cube = (theme, n) =>
  `<span class="cube" style="background:${stopColour("dock", theme, n)};color:${digitColour("dock", theme, n)}">${n}</span>`;

const town = (theme, stop, extra = "") =>
  `<div class="town">${cube(theme, stop.sequence)}<b>${stop.name}</b>${extra}</div>`;

const figure = (name, value, unit = "") =>
  `<div><dt>${name}</dt><dd>${value} <i>${unit}</i></dd></div>`;

function band(rank, button) {
  const f = figures(round, rank);
  return `<header class="band"><b class="route">118</b><dl>${figure("Space used", num(f.fill), "%")}${figure("Load", num(f.mass), `of ${num(f.payload)} kg`)}${f.axles.map((a) => figure(a.name, num(a.load), `of ${num(a.max)} kg`)).join("")}${figure(rank ? "Loaded" : "Planned", rank ?? 50, "of 50")}</dl>${button}</header>`;
}

const axles = (f) =>
  f.axles
    .map(
      (a) =>
        `<div class="axle"><p><span>${a.name}</span><span class="num">${num(a.share)} %</span></p><div class="track"><i style="width:${a.share}%"></i></div></div>`,
    )
    .join("");

// All pieces in loading order, in the colour of their stop.
function order(theme, rank) {
  const segments = round.units.map((unit) => {
    const { sequence } = stops.find((stop) => stop.id === unit.stop);
    const state = !rank || unit.rank > rank ? "" : unit.rank === rank ? "now" : "done";
    return `<li class="${state}" style="background:${stopColour("dock", theme, sequence)}"></li>`;
  });
  const names = [...stops]
    .reverse()
    .map((stop) => `<span style="flex:${stop.count}"><b>${stop.sequence} ${stop.name}</b></span>`);
  return `<div class="order"><ol>${segments.join("")}</ol><div>${names.join("")}</div></div>`;
}

const view = (to, fov) => ({
  from: [to[0] + 1200, to[1] - 1280, to[2] + 640],
  to,
  fov,
});

async function planner(root, theme) {
  const groups = stops.map(
    (stop) =>
      `${town(theme, stop, `<span>${num(stop.mass)} kg</span>`)}<ul class="goods">${stop.lines
        .map(
          (line) =>
            `<li class="${line.line === picked.line ? "on" : ""}"><span class="num">${line.count}×</span><span>${line.name}<small>${dims(line.article_cm)} cm, ${num(line.mass_kg)} kg each</small></span></li>`,
        )
        .join("")}</ul>`,
  );
  root.innerHTML = `<div class="page">${band(undefined, `<button class="big">${icon(Play, 24, 2.25)} Start loading</button>`)}
  <aside class="side">${groups.join("")}</aside>
  <main class="stage" id="stage"><p class="notice">${NOTICE}</p></main>
  <aside class="side">
    <section><h2>${picked.name}</h2><dl class="facts-b"><dt>Number</dt><dd>${picked.id}</dd><dt>Size</dt><dd>${dims(picked.article_cm)} cm</dd><dt>Mass</dt><dd>${num(picked.mass_kg)} kg</dd><dt>From the front wall</dt><dd>${num(picked.position_cm[0])} cm</dd><dt>Loaded as</dt><dd>${picked.rank} of 50</dd></dl></section>
    <section><h2>Axles</h2>${axles(figures(round))}</section>
    <section><h2>Space at the doors</h2><dl class="facts-b"><dt>Size</dt><dd>${floorSize} cm</dd><dt>Can carry</dt><dd>${num(floorSpace.admissible_load_kg)} kg</dd></dl></section>
    <section class="warn">${icon(TriangleAlert, 28, 2.25)}<span>Gaps between the goods. Fill them or lash the load.</span></section></aside>
  <footer class="strip">${order(theme)}</footer></div>`;
  await render(document.getElementById("stage"), round, {
    style: "dock",
    theme,
    accent: GO[theme],
    selected: picked.id,
    camera: view([262, 120, 20], 29),
  });
}

async function step(root, theme) {
  const rows = round.units
    .slice(STEP - 4, STEP + 6)
    .map(
      (unit) =>
        `<li class="${unit.rank === STEP ? "on" : ""}" style="padding-block:8px"><span class="num">${unit.rank}</span><span class="grow">${unit.name}<small>${unit.id}, ${num(unit.mass_kg)} kg</small></span>${unit.rank < STEP ? `<span class="ok">${icon(Check, 24, 2.5)}</span>` : ""}</li>`,
    );
  root.innerHTML = `<div class="page">${band(STEP - 1, `<button class="big plain">Full plan</button>`)}
  <aside class="side">${town(theme, stops[1])}<p class="before">Freiburg is done, Kehl comes last</p><ul class="goods">${rows.join("")}</ul></aside>
  <main class="stage" id="stage"><p class="notice">${NOTICE}</p></main>
  <aside class="side"><section><p class="where-b">Step ${STEP} of 50</p><p class="lead">${current.name}</p></section>
    <section><p class="where-b">On the floor, against the left wall</p><p class="measure" style="margin-top:8px"><b>${num(current.position_cm[0])}</b> cm from the front wall</p></section>
    <section><dl class="facts-b"><dt>Size</dt><dd>${dims(current.article_cm)} cm</dd><dt>Mass</dt><dd>${num(current.mass_kg)} kg</dd></dl></section>
    <section><h2>Axles after this step</h2>${axles(figures(round, STEP))}</section></aside>
  <footer class="strip"><button class="side-btn" aria-label="Previous">${icon(ArrowLeft, 28, 2.25)}</button><button class="side-btn" aria-label="Play">${icon(Play, 26, 2.25)}</button>${order(theme, STEP)}<button class="big go-on">Next ${icon(ArrowRight, 26, 2.25)}</button></footer></div>`;
  const stage = document.getElementById("stage");
  const project = await render(stage, round, {
    style: "dock",
    theme,
    accent: GO[theme],
    upTo: STEP,
    current: STEP,
    lift: LIFT,
    camera: view([262, 120, 20], 29),
  });
  stage.insertAdjacentHTML("beforeend", flight(project, current, LIFT, GO[theme], 6));
}

async function control(root, theme) {
  const tests = CHECKS.map(
    ([name, detail]) =>
      `<li><span class="ok">${icon(Check, 26, 2.75)}</span><span><b>${name}</b><small>${detail}</small></span></li>`,
  );
  const tasks = HAND_CHECKS.map(
    (text, i) =>
      `<button class="task ${i === 0 ? "ticked" : ""}">${i === 0 ? icon(Check, 40, 3) : `<span class="hole"></span>`}${text}</button>`,
  );
  root.innerHTML = `<div class="page">${band(50, `<button class="big plain">Print the plan</button>`)}
  <main class="stage" id="stage"><p class="notice">${NOTICE}</p></main>
  <aside class="side" style="padding:20px"><h2 style="font-size:28px">Checked by the system</h2><ul class="tests">${tests.join("")}</ul></aside>
  <footer class="tasks">${tasks.join("")}<button class="locked" disabled>Release the truck<span>Two checks by hand are still open</span></button></footer></div>`;
  await render(document.getElementById("stage"), round, {
    style: "dock",
    theme,
    accent: GO[theme],
    camera: view([210, 120, 20], 22),
  });
}

async function tablet(root, theme) {
  root.innerHTML = `<div class="page">${town(theme, stops[1], `<span class="step-of">${STEP} of 50</span>`)}
  <main class="stage" id="stage"></main>
  <aside class="side"><p class="lead">${current.name}</p><p class="where-b" style="margin-top:6px">${current.id}, ${num(current.mass_kg)} kg</p>
  <p class="measure"><b>${num(current.position_cm[0])}</b> cm</p><p class="where-b">from the front wall, on the floor, against the left wall</p><p class="advice">${NOTICE}</p></aside>
  <footer class="keys"><button class="big plain" aria-label="Previous">${icon(ArrowLeft, 52, 2.5)}</button><button class="big plain">Cannot load it</button><button class="big go-on">${icon(Check, 48, 3)} It is in place</button></footer></div>`;
  const stage = document.getElementById("stage");
  const project = await render(stage, round, {
    style: "dock",
    theme,
    accent: GO[theme],
    upTo: STEP,
    current: STEP,
    lift: LIFT,
    camera: view([330, 120, 25], 22),
  });
  stage.insertAdjacentHTML("beforeend", flight(project, current, LIFT, GO[theme], 8));
}

const THINGS = {
  SOFA: Sofa,
  CHAIR: Armchair,
  CHEST: Archive,
  MATT: Bed,
  DESK: Table2,
  BOX: Package,
};

async function mobile(root, theme) {
  const fills = [1, 2, 3].map((n) => stopColour("dock", theme, n));
  root.innerHTML = phones({
    style: "b",
    defs: patterns("b", fills, "#10181f"),
    mark: (line) => icon(THINGS[line.line], 36, 1.75),
    plus: icon(Plus, 24, 2.5),
    minus: icon(Minus, 24, 2.5),
    yes: icon(Check, 18, 3),
    no: icon(X, 18, 3),
    warn: icon(TriangleAlert, 24, 2.25),
  });
  const base = { style: "dock", theme, accent: GO[theme] };
  await render(document.getElementById("phone-result"), move, {
    ...base,
    camera: phoneCamera("dock", 0.9),
  });
  await render(document.getElementById("phone-step"), move, {
    ...base,
    upTo: 5,
    current: 5,
    lift: [150, 0, 24],
    camera: phoneCamera("dock", 0.72, 190),
  });
}

export const screens = { planner, step, control, tablet, mobile };
