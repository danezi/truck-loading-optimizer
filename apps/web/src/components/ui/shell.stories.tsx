import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";

import { Button } from "./button";
import { Card } from "./card";
import { CommandPalette } from "./command-palette";
import { LoadGauge, type LoadGaugeProps } from "./load-gauge";
import { ResizeHandle } from "./resize-handle";
import { StopMark } from "./stop-mark";

/** Parts of the plan workspace: load gauges, stops, panel grip and command palette. */
const meta: Meta = {
  title: "Components/Workspace",
  component: LoadGauge,
  subcomponents: { StopMark, ResizeHandle, CommandPalette },
};
export default meta;

type Story = StoryObj;

const LEVELS: LoadGaugeProps["levelText"] = {
  ok: "Within the limit",
  near: "Close to the limit",
  over: "Over the limit",
  lifted: "Lifts off the ground",
  unknown: "Limit unknown",
};

export const LoadGauges: Story = {
  render: () => (
    <Card className="max-w-xs space-y-5">
      <LoadGauge
        label="Front axle"
        loadKg={5764}
        limitKg={7100}
        valueText="81.2%"
        detail="5,764 kg of 7,100 kg"
        levelText={LEVELS}
      />
      <LoadGauge
        label="Rear axle"
        loadKg={11155}
        limitKg={11500}
        valueText="97%"
        detail="11,155 kg of 11,500 kg"
        levelText={LEVELS}
      />
      <LoadGauge
        label="Rear axle, overloaded"
        loadKg={12190}
        limitKg={11500}
        valueText="106%"
        detail="12,190 kg of 11,500 kg"
        levelText={LEVELS}
      />
      <LoadGauge
        label="Tandem"
        loadKg={14200}
        limitKg={null}
        valueText="Unknown"
        detail="14,200 kg"
        levelText={LEVELS}
      />
      <LoadGauge
        label="Front axle, lifting off"
        loadKg={-120}
        limitKg={7100}
        valueText="-1.6%"
        detail="-120 kg of 7,100 kg"
        levelText={LEVELS}
      />
    </Card>
  ),
};

/** Compact, as during the loading steps: the lowest load decides on lift-off. */
export const CompactLoadGauges: Story = {
  render: () => (
    <Card className="max-w-xs space-y-3">
      <LoadGauge
        compact
        label="Front axle"
        loadKg={3200}
        limitKg={7100}
        valueText="45.1%"
        detail="3,200 kg of 7,100 kg"
        levelText={LEVELS}
      />
      <LoadGauge
        compact
        label="Front axle, may lift off"
        loadKg={40}
        lowestKg={-15}
        limitKg={7100}
        valueText="0.6%"
        detail="40 kg of 7,100 kg"
        levelText={LEVELS}
      />
    </Card>
  ),
};

export const Stops: Story = {
  render: () => (
    <div className="flex gap-2">
      {[1, 2, 3, 4, 5, 6, 7, 12].map((number) => (
        <StopMark key={number} number={number} />
      ))}
    </div>
  ),
};

function Panel({ side }: { side: "left" | "right" }) {
  const [width, setWidth] = useState(280);
  return (
    <div className={side === "left" ? "flex items-center" : "flex flex-row-reverse items-center"}>
      <Card id={`panel-${side}`} style={{ width }}>
        {width} px
      </Card>
      <ResizeHandle
        side={side}
        controls={`panel-${side}`}
        label="Width of the panel"
        width={width}
        min={240}
        max={480}
        onWidthChange={setWidth}
      />
    </div>
  );
}
export const PanelGrip: Story = {
  render: () => (
    <div className="space-y-4">
      <Panel side="left" />
      <Panel side="right" />
    </div>
  ),
};

function Palette({ open: initial }: { open: boolean }) {
  const [open, setOpen] = useState(initial);
  const items = [
    { group: "View", label: "Hide the load list", shortcut: "Ctrl B" },
    { group: "View", label: "Hide the details", shortcut: "Ctrl Alt B" },
    { group: "Go to", label: "Load plans" },
    { group: "Go to", label: "Settings" },
    { group: "Theme", label: "Dark", current: true },
  ].map((item) => ({ ...item, id: item.label, run: () => undefined }));
  return (
    <>
      <Button
        onClick={() => {
          setOpen(true);
        }}
      >
        Open the commands
      </Button>
      <CommandPalette
        open={open}
        onOpenChange={setOpen}
        items={items}
        texts={{
          title: "Commands",
          search: "What do you want to do?",
          empty: "No command matches.",
          current: (name) => `${name}, current`,
        }}
      />
    </>
  );
}
export const CommandPaletteOpen: Story = { render: () => <Palette open /> };
