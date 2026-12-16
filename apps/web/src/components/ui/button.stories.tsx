import type { Meta, StoryObj } from "@storybook/react-vite";
import { ChevronLeft, ChevronRight, Play, Plus, Trash2 } from "lucide-react";

import { Button } from "./button";

const meta = {
  title: "Components/Button",
  component: Button,
  args: { children: "Compute plan" },
} satisfies Meta<typeof Button>;
export default meta;

type Story = StoryObj<typeof meta>;

export const Primary: Story = {};
export const Secondary: Story = { args: { variant: "secondary" } };
export const Ghost: Story = { args: { variant: "ghost" } };
export const Danger: Story = {
  args: {
    variant: "danger",
    children: (
      <>
        <Trash2 aria-hidden="true" />
        Delete plan
      </>
    ),
  },
};
export const DockMode: Story = {
  render: () => (
    <div className="flex gap-3">
      <Button size="lg" variant="secondary">
        <ChevronLeft aria-hidden="true" />
        Previous
      </Button>
      <Button size="lg">
        Next
        <ChevronRight aria-hidden="true" />
      </Button>
      <Button size="icon-lg" variant="secondary" aria-label="Play">
        <Play aria-hidden="true" />
      </Button>
    </div>
  ),
};
export const IconOnly: Story = {
  args: { size: "icon", "aria-label": "Add item", children: <Plus aria-hidden="true" /> },
};
export const Loading: Story = { args: { loading: true, children: "Computing…" } };
export const LoadingIconOnly: Story = {
  args: {
    size: "icon",
    loading: true,
    "aria-label": "Add item",
    children: <Plus aria-hidden="true" />,
  },
};
export const Disabled: Story = { args: { disabled: true } };
export const AsLink: Story = {
  args: { asChild: true, variant: "secondary", children: <a href="#plans">Open plans</a> },
};
