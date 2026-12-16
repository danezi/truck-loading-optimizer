// Entry of the mock-ups: ?direction=drawing|dock|studio &screen=planner|step|control|tablet|mix|mobile
// &theme=light|dark. Static pictures for the owner's choice (plan step P1.36), not product code.
import "./base.css";

const query = new URLSearchParams(location.search);
const direction = query.get("direction") ?? "drawing";
const screen = query.get("screen") ?? "planner";
const theme = query.get("theme") ?? "light";
const directions = {
  drawing: () => import("./drawing.js"),
  dock: () => import("./dock.js"),
  studio: () => import("./studio.js"),
};

document.documentElement.dataset.theme = theme;
document.body.className = `${direction} ${screen}`;
const { fonts, screens } = await directions[direction]();
await Promise.all(fonts.map((font) => document.fonts.load(font)));
await screens[screen](document.getElementById("root"), theme);
await document.fonts.ready;
document.documentElement.dataset.ready = "true";
