// Test setup: jsdom lacks matchMedia (theme, layout) and scrollIntoView (command palette).
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// Whole screens take longer than the default second on a busy machine.
configure({ asyncUtilTimeout: 5000 });

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: (query: string) => ({
    matches: false,
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }),
});

// jsdom lays nothing out, so there is no size to report.
window.ResizeObserver = class {
  observe = () => undefined;
  unobserve = () => undefined;
  disconnect = () => undefined;
};
Element.prototype.scrollIntoView = () => undefined;

afterEach(() => {
  cleanup();
  localStorage.clear();
});
