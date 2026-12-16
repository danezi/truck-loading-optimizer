import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Alert } from "./alert";
import { Badge } from "./badge";
import { Button } from "./button";
import { Checkbox } from "./checkbox";
import { Dialog, DialogClose } from "./dialog";
import { Field } from "./field";
import { Input } from "./input";
import { loadLevel } from "./load-gauge";
import { Progress } from "./progress";
import { RadioGroup } from "./radio-group";
import { ResizeHandle } from "./resize-handle";
import { Switch } from "./switch";
import { Tabs } from "./tabs";

describe("[ER-04] Button", () => {
  it("does not submit a form by accident and ignores clicks while loading", () => {
    const onClick = vi.fn();
    const { rerender } = render(<Button onClick={onClick}>Compute</Button>);
    const button = screen.getByRole("button", { name: "Compute" });
    expect(button.getAttribute("type")).toBe("button");
    fireEvent.click(button);
    rerender(
      <Button onClick={onClick} loading>
        Compute
      </Button>,
    );
    fireEvent.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
    expect(button.getAttribute("aria-busy")).toBe("true");
    // Not `disabled`: the keyboard focus would be lost.
    expect(button.hasAttribute("disabled")).toBe(false);
  });

  it("shows only the spinner in a loading icon button", () => {
    render(
      <Button size="icon" loading aria-label="Add">
        <svg data-testid="plus" />
      </Button>,
    );
    expect(screen.queryByTestId("plus")).toBeNull();
    expect(screen.getByRole("button", { name: "Add" }).querySelectorAll("svg")).toHaveLength(1);
  });

  it("does not submit its form while loading", () => {
    const onSubmit = vi.fn((event: React.SyntheticEvent) => {
      event.preventDefault();
    });
    render(
      <form onSubmit={onSubmit}>
        <Button type="submit" loading>
          Save
        </Button>
      </form>,
    );
    fireEvent.click(screen.getByRole("button"));
    expect(onSubmit).not.toHaveBeenCalled();
  });
});

describe("[ER-04] form controls", () => {
  it("links label, hint and error to the control", () => {
    render(
      <Field label="Height" hint="In cm" error="Too high">
        {(control) => <Input {...control} />}
      </Field>,
    );
    const input = screen.getByLabelText("Height");
    const described = (input.getAttribute("aria-describedby") ?? "")
      .split(" ")
      .map((id) => document.getElementById(id)?.textContent);
    expect(described).toEqual(["In cm", "Too high"]);
    expect(input.getAttribute("aria-invalid")).toBe("true");
  });

  it("has no description or error state without texts", () => {
    render(<Field label="Name">{(control) => <Input {...control} />}</Field>);
    const input = screen.getByLabelText("Name");
    expect(input.hasAttribute("aria-describedby")).toBe(false);
    expect(input.hasAttribute("aria-invalid")).toBe(false);
  });

  it("toggles checkbox and switch through their labels", () => {
    const onCheck = vi.fn();
    const onSwitch = vi.fn();
    render(
      <>
        <Checkbox label="Nothing on top" onCheckedChange={onCheck} />
        <Switch label="Show labels" onCheckedChange={onSwitch} />
      </>,
    );
    // The row is the label, so the space around the small control works too.
    fireEvent.click(screen.getByText("Nothing on top"));
    fireEvent.click(screen.getByText("Show labels"));
    expect(onCheck.mock.calls).toEqual([[true]]);
    expect(onSwitch.mock.calls).toEqual([[true]]);
    // A click on the control itself toggles once, not twice through the label.
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("switch"));
    expect(onCheck.mock.calls).toEqual([[true], [false]]);
    expect(onSwitch.mock.calls).toEqual([[true], [false]]);
  });

  it("names the radio group and reports the choice", () => {
    const onChange = vi.fn();
    render(
      <RadioGroup
        label="Units"
        value="metric"
        onValueChange={onChange}
        options={[
          { value: "metric", label: "Metric" },
          { value: "imperial", label: "Imperial" },
        ]}
      />,
    );
    expect(screen.getByRole("radiogroup", { name: "Units" })).toBeDefined();
    fireEvent.click(screen.getByLabelText("Imperial"));
    expect(onChange).toHaveBeenCalledWith("imperial");
  });
});

describe("[ER-04] feedback", () => {
  it("interrupts the screen reader for errors only", () => {
    render(
      <>
        <Alert tone="danger" title="Failed" />
        <Alert tone="warning" title="3 weights are estimated" />
      </>,
    );
    expect(screen.getByRole("alert").textContent).toBe("Failed");
    expect(screen.getByRole("status").textContent).toBe("3 weights are estimated");
  });

  it("gives every status badge an icon next to its text", () => {
    const { container } = render(<Badge tone="danger">Overloaded</Badge>);
    expect(container.querySelector("svg")).not.toBeNull();
    expect(container.textContent).toBe("Overloaded");
  });

  it.each([
    [42, "42"],
    [140, "100"],
    [-5, "0"],
    [null, null],
  ])("limits a progress of %s to the bar", (value, shown) => {
    render(<Progress label="Import" value={value} />);
    const bar = screen.getByRole("progressbar", { name: "Import" });
    expect(bar.getAttribute("aria-valuenow")).toBe(shown);
  });
});

describe("[ER-04] dialog and tabs", () => {
  it("opens with title and description and closes with the cancel button and Escape", () => {
    render(
      <Dialog
        trigger={<Button>Delete</Button>}
        title="Delete this plan?"
        description="This cannot be undone."
        closeLabel="Close"
        actions={
          <DialogClose asChild>
            <Button>Keep</Button>
          </DialogClose>
        }
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByRole("dialog", { name: "Delete this plan?" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Close" })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Keep" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("gives the focus back when it was opened without a trigger", async () => {
    const dialog = (open: boolean) => (
      <>
        <button type="button">3D view</button>
        <Dialog open={open} title="Help" description="Shortcuts" closeLabel="Close" />
      </>
    );
    const { rerender } = render(dialog(false));
    const before = screen.getByRole("button", { name: "3D view" });
    before.focus();
    rerender(dialog(true));
    expect(document.activeElement).not.toBe(before);
    rerender(dialog(false));
    await waitFor(() => {
      expect(document.activeElement).toBe(before);
    });
  });

  it("shows the first tab and switches the panel", () => {
    render(
      <Tabs
        label="Item"
        items={[
          { value: "a", label: "Details", content: "480 kg" },
          { value: "b", label: "Rules", content: "Nothing on top" },
        ]}
      />,
    );
    expect(screen.getByRole("tabpanel").textContent).toBe("480 kg");
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Rules" }), { button: 0 });
    expect(screen.getByRole("tabpanel").textContent).toBe("Nothing on top");
  });
});

describe("Storybook", () => {
  it("shows every component of this folder in a story", () => {
    const stories = Object.values(
      import.meta.glob<string>("./*.stories.tsx", {
        query: "?raw",
        import: "default",
        eager: true,
      }),
    ).join("\n");
    const components = Object.keys(import.meta.glob("./*.tsx"))
      .filter((path) => !/\.(stories|test)\.tsx$/.test(path))
      .map((path) => path.replace(".tsx", ""));
    expect(components.length).toBeGreaterThan(10);
    expect(components.filter((path) => !stories.includes(`from "${path}"`))).toEqual([]);
  });
});

describe("[RE-02] LoadGauge", () => {
  it("judges a load against its limit", () => {
    expect(loadLevel(949, 1000)).toBe("ok");
    expect(loadLevel(950, 1000)).toBe("near");
    expect(loadLevel(1000, 1000)).toBe("near");
    // The validator's tolerance is a millionth of a kilogram, whatever the limit.
    expect(loadLevel(11_500.005, 11_500)).toBe("over");
    expect(loadLevel(100, null)).toBe("unknown");
    expect(loadLevel(-1, 1000)).toBe("lifted");
  });
});

describe("[ER-04] ResizeHandle", () => {
  it("follows the pointer outwards and stops at its limits", () => {
    const onWidthChange = vi.fn();
    render(
      <ResizeHandle
        side="right"
        controls="panel"
        label="Width"
        width={300}
        min={240}
        max={400}
        onWidthChange={onWidthChange}
      />,
    );
    const grip = screen.getByRole("separator", { name: "Width" });
    // jsdom has no pointer capture.
    grip.setPointerCapture = () => undefined;
    fireEvent.pointerMove(grip, { clientX: 400 });
    expect(onWidthChange).not.toHaveBeenCalled();
    fireEvent.pointerDown(grip, { clientX: 500, pointerId: 1 });
    fireEvent.pointerMove(grip, { clientX: 460 });
    expect(onWidthChange).toHaveBeenLastCalledWith(340);
    fireEvent.pointerMove(grip, { clientX: 0 });
    expect(onWidthChange).toHaveBeenLastCalledWith(400);
    fireEvent.pointerUp(grip);
    fireEvent.pointerMove(grip, { clientX: 500 });
    expect(onWidthChange).toHaveBeenCalledTimes(2);
  });
});
