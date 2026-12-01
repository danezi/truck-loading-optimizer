import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { App } from "./App";

describe("App", () => {
  it("shows the heading and the decision-support notice", () => {
    const html = renderToStaticMarkup(<App />);
    expect(html).toContain("<h1>Truck Loading Optimizer · planner</h1>");
    expect(html).toContain("must be validated by a trained person");
  });
});
