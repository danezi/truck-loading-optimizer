import { fireEvent, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { renderApp } from "../../test/render";
import { EMPTY_LIST, type ListDraft } from "./list";
import { LASHING_MODE_OFFERED, SecuringEditor } from "./SecuringEditor";

let latest: ListDraft = EMPTY_LIST;

function Harness({ start, offered }: { start: ListDraft; offered: boolean }) {
  const [draft, setDraft] = useState(start);
  return (
    <SecuringEditor
      draft={draft}
      editable
      offered={offered}
      onChange={(next) => {
        latest = next;
        setDraft(next);
      }}
    />
  );
}

function show(start: ListDraft = EMPTY_LIST, offered = true) {
  latest = start;
  return renderApp({
    routes: [{ path: "/", element: <Harness start={start} offered={offered} /> }],
  });
}

const mode = () => screen.getByRole("switch", { name: "Allow top-over straps" });

describe("[AR-05] the lashing mode of a load list", () => {
  it("is offered in development and test builds", () => {
    expect(LASHING_MODE_OFFERED).toBe(true);
  });

  it("turns on only after every confirmation", () => {
    show();
    expect(mode().getAttribute("aria-checked")).toBe("false");
    fireEvent.click(mode());
    const dialog = screen.getByRole("dialog", { name: "Allow top-over straps?" });
    const confirm = within(dialog).getByRole("button", { name: "Allow" });
    expect(confirm.hasAttribute("disabled")).toBe(true);
    expect(within(dialog).getAllByRole("checkbox")).toHaveLength(3);
    const tick = (name: RegExp) => {
      fireEvent.click(within(dialog).getByRole("checkbox", { name }));
    };
    tick(/at least the STF and LC the plan states/);
    tick(/Edge protectors and tension indicators/);
    expect(confirm.hasAttribute("disabled")).toBe(true);
    tick(/A trained person applies/);
    expect(confirm.hasAttribute("disabled")).toBe(false);
    fireEvent.click(confirm);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(latest.securing?.top_over_lashing).toBe(true);
    expect(mode().getAttribute("aria-checked")).toBe("true");
  });

  it("stays off when the dialog is cancelled", () => {
    show();
    fireEvent.click(mode());
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(latest.securing ?? null).toBeNull();
    expect(mode().getAttribute("aria-checked")).toBe("false");
  });

  it("turns off without asking", () => {
    show({ ...EMPTY_LIST, securing: { top_over_lashing: true, anti_slip_mats: false } });
    fireEvent.click(mode());
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(latest.securing?.top_over_lashing).toBe(false);
  });

  it("forgets the declared strap values when turned off", () => {
    show({
      ...EMPTY_LIST,
      securing: {
        top_over_lashing: true,
        anti_slip_mats: false,
        strap_stf_n: 2500,
        strap_lc_n: 20_000,
      },
    });
    fireEvent.click(mode());
    expect(latest.securing?.strap_stf_n ?? null).toBeNull();
    expect(latest.securing?.strap_lc_n ?? null).toBeNull();
  });

  it("takes declared strap values in daN and keeps them in N", () => {
    show({ ...EMPTY_LIST, securing: { top_over_lashing: true, anti_slip_mats: false } });
    fireEvent.change(screen.getByLabelText(/Declared STF \(standard tension force\)/), {
      target: { value: "250" },
    });
    expect(latest.securing).toMatchObject({ top_over_lashing: true, strap_stf_n: 2500 });
    fireEvent.change(screen.getByLabelText(/Declared LC \(lashing capacity\)/), {
      target: { value: "none" },
    });
    expect(latest.securing?.strap_lc_n ?? null).toBeNull();
  });

  it("[AR-06] offers the anti-slip mats only with the mode on, and forgets them when it goes off", () => {
    const mats = () => screen.queryByRole("switch", { name: "Anti-slip mats are at hand" });
    const { unmount } = show();
    expect(mats()).toBeNull();
    unmount();
    show({ ...EMPTY_LIST, securing: { top_over_lashing: true, anti_slip_mats: false } });
    const toggle = mats();
    expect(toggle?.getAttribute("aria-checked")).toBe("false");
    if (toggle === null) {
      throw new Error("the mats switch is missing");
    }
    fireEvent.click(toggle);
    expect(latest.securing).toMatchObject({ top_over_lashing: true, anti_slip_mats: true });
    fireEvent.click(mode());
    expect(latest.securing?.anti_slip_mats).toBe(false);
    expect(mats()).toBeNull();
  });

  it("is hidden in a release build unless the list has it on, which can then only be turned off", () => {
    const { container, unmount } = show(EMPTY_LIST, false);
    expect(container.textContent).not.toContain("top-over straps");
    unmount();
    show({ ...EMPTY_LIST, securing: { top_over_lashing: true, anti_slip_mats: false } }, false);
    expect(screen.getByText(/This build does not offer the mode/)).toBeDefined();
    expect(mode().hasAttribute("disabled")).toBe(false);
  });
});
