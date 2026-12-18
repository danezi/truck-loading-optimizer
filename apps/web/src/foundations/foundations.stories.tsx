import type { Meta, StoryObj } from "@storybook/react-vite";
import type { ReactNode } from "react";

/** The design tokens of `src/styles/tokens.css`. Switch the theme in the toolbar. */
const meta: Meta = { title: "Foundations/Tokens" };
export default meta;

type Story = StoryObj;

const SURFACES = ["background", "surface", "muted", "accent", "border", "input", "ring"];
const FILLS = [
  "primary",
  "primary-hover",
  "info",
  "success",
  "warning",
  "danger",
  "danger-hover",
] as const;

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">{title}</h2>
      <div className="flex flex-wrap gap-4">{children}</div>
    </section>
  );
}

function Sample({ name, children }: { name: string; children: ReactNode }) {
  return (
    <figure className="w-36 space-y-1">
      {children}
      <figcaption className="text-sm text-muted-foreground">{name}</figcaption>
    </figure>
  );
}

export const Colours: Story = {
  render: () => (
    <div className="space-y-8">
      <Group title="Surfaces and lines">
        {SURFACES.map((name) => (
          <Sample key={name} name={name}>
            <div
              className="h-16 rounded-md border border-border"
              style={{ backgroundColor: `var(--${name})` }}
            />
          </Sample>
        ))}
      </Group>
      <Group title="Actions and states, with their text colour">
        {FILLS.map((name) => (
          <Sample key={name} name={name}>
            <div
              className="grid h-16 place-items-center rounded-md font-medium"
              style={{
                backgroundColor: `var(--${name})`,
                color: `var(--${name.replace("-hover", "")}-foreground)`,
              }}
            >
              Text
            </div>
          </Sample>
        ))}
      </Group>
      {[
        [
          "Delivery stops (always with their number)",
          ["stop-1", "stop-2", "stop-3", "stop-4", "stop-5", "stop-6", "stop-none"],
        ],
        [
          "Ordered classes: fragility, load versus capacity",
          ["heat-1", "heat-2", "heat-3", "heat-4"],
        ],
        ["Types of goods", ["type-1", "type-2", "type-3", "type-4", "type-5", "type-6"]],
      ].map(([title, names]) => (
        <Group key={String(title)} title={String(title)}>
          {(names as string[]).map((name) => (
            <Sample key={name} name={name}>
              <div
                className="h-16 rounded-md border border-border"
                style={{ backgroundColor: `var(--${name})` }}
              />
            </Sample>
          ))}
        </Group>
      ))}
      <Group title="Text">
        <p>foreground: main text</p>
        <p className="text-muted-foreground">muted-foreground: secondary text</p>
        <p className="text-info">info</p>
        <p className="text-success">success</p>
        <p className="text-warning">warning</p>
        <p className="text-danger">danger</p>
      </Group>
    </div>
  ),
};

export const Typography: Story = {
  render: () => (
    <div className="space-y-4">
      <p className="text-3xl font-semibold tracking-tight">text-3xl: 30 px, hero figures</p>
      <p className="text-2xl font-semibold tracking-tight">text-2xl: 24 px, page titles and KPIs</p>
      <p className="text-lg font-semibold">text-lg: 18 px, section titles</p>
      <p className="text-base">text-base: 16 px, dock mode and reading text</p>
      <p className="text-sm">text-sm: 14 px, default interface text</p>
      <p className="text-xs">text-xs: 12 px, badges only</p>
      <p className="font-mono text-sm">font-mono: PLAN-2026-0042, identifiers</p>
      <p className="text-sm">
        Tabular figures line up:
        <br />
        1,111.1 kg
        <br />
        8,888.8 kg
      </p>
    </div>
  ),
};

export const SpacingRadiusAndShadow: Story = {
  render: () => (
    <div className="space-y-8">
      <Group title="Spacing (4 px grid)">
        {[1, 2, 3, 4, 6, 8].map((step) => (
          <Sample key={step} name={`${String(step)}: ${String(step * 4)} px`}>
            <div
              className="h-4 bg-primary"
              style={{ width: `calc(var(--spacing) * ${String(step)})` }}
            />
          </Sample>
        ))}
      </Group>
      <Group title="Radius">
        {["sm", "md", "lg"].map((size) => (
          <Sample key={size} name={`radius-${size}`}>
            <div
              className="h-16 border border-input bg-surface"
              style={{ borderRadius: `var(--radius-${size})` }}
            />
          </Sample>
        ))}
      </Group>
      <Group title="Shadow">
        {["sm", "md"].map((size) => (
          <Sample key={size} name={`shadow-${size}`}>
            <div
              className="h-16 rounded-md bg-surface"
              style={{ boxShadow: `var(--shadow-${size})` }}
            />
          </Sample>
        ))}
      </Group>
    </div>
  ),
};

export const Motion: Story = {
  render: () => (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        Hover a bar. With &quot;reduce motion&quot; set on the device, every duration is zero.
      </p>
      {["fast", "normal", "slow"].map((speed) => (
        <div key={speed} className="group rounded-md border border-border bg-surface p-3">
          <p className="pb-2 text-sm">duration-{speed}</p>
          <div
            className="h-2 w-1/4 rounded-full bg-primary transition-[width] ease-standard group-hover:w-full"
            style={{ transitionDuration: `var(--duration-${speed})` }}
          />
        </div>
      ))}
    </div>
  ),
};
