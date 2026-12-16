// Entry of the mock-ups: ?direction=drawing|dock|studio, &screen=planner|step|control|tablet|mobile
// (and mix for studio), &theme=light|dark. Pictures for the owner's choice (plan step P1.36), not
// product code.
import "./base.css";

const query = new URLSearchParams(location.search);
const directions = new Map([
  ["drawing", () => import("./drawing.js")],
  ["dock", () => import("./dock.js")],
  ["studio", () => import("./studio.js")],
]);

// Only known names are called: the address is input like any other.
function known(map, name) {
  const entry = map.get(name);
  if (typeof entry !== "function") throw new Error(`unknown: ${name}`);
  return entry;
}

const direction = query.get("direction") ?? "drawing";
const screen = query.get("screen") ?? "planner";
const theme = query.get("theme") === "dark" ? "dark" : "light";
const { fonts, screens } = await known(directions, direction)();
const draw = known(new Map(Object.entries(screens)), screen);

document.documentElement.dataset.theme = theme;
document.body.className = `${direction} ${screen}`;
await Promise.all(fonts.map((font) => document.fonts.load(font)));
await draw(document.getElementById("root"), theme);
await document.fonts.ready;
document.documentElement.dataset.ready = "true";
