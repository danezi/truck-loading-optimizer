import type { Meta, StoryObj } from "@storybook/react-vite";
import { Tag } from "lucide-react";

import { Button } from "./button";
import { Card } from "./card";
import { Dialog, DialogClose } from "./dialog";
import { Tabs } from "./tabs";
import { Tooltip } from "./tooltip";

/** Dialogs, tooltips, tabs and cards. */
const meta: Meta = {
  title: "Components/Layers and panels",
  component: Dialog,
  subcomponents: { Tooltip, Tabs, Card },
};
export default meta;

type Story = StoryObj;

function DeleteDialog({ open }: { open?: boolean }) {
  return (
    <Dialog
      {...(open === undefined ? {} : { open })}
      trigger={<Button variant="danger">Delete plan</Button>}
      title="Delete this plan?"
      description="The plan and its PDF are deleted for everyone. This cannot be undone."
      closeLabel="Close"
      actions={
        <>
          <DialogClose asChild>
            <Button variant="secondary">Keep the plan</Button>
          </DialogClose>
          <Button variant="danger">Delete plan</Button>
        </>
      }
    />
  );
}
export const DialogClosed: Story = { render: () => <DeleteDialog /> };
export const DialogOpen: Story = { render: () => <DeleteDialog open /> };

export const TooltipOpen: Story = {
  render: () => (
    <div className="p-16">
      <Tooltip text="Show labels on the items" defaultOpen>
        <Button variant="ghost" size="icon" aria-label="Show labels">
          <Tag aria-hidden="true" />
        </Button>
      </Tooltip>
    </div>
  ),
};

export const TabPanels: Story = {
  render: () => (
    <Card className="max-w-md">
      <Tabs
        label="Selected item"
        items={[
          { value: "details", label: "Details", content: <p>120 × 80 × 144 cm, 480 kg</p> },
          { value: "rules", label: "Rules", content: <p>Nothing on top</p> },
          { value: "warnings", label: "Warnings", content: <p>No warning</p> },
        ]}
      />
    </Card>
  ),
};
