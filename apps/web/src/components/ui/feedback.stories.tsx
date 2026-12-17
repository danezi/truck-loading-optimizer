import type { Meta, StoryObj } from "@storybook/react-vite";
import { CloudOff, PackageOpen } from "lucide-react";

import { Alert } from "./alert";
import { Badge } from "./badge";
import { Button } from "./button";
import { Card } from "./card";
import { Disclosure } from "./disclosure";
import { EmptyState } from "./empty-state";
import { Progress } from "./progress";
import { Skeleton } from "./skeleton";
import { Stat } from "./stat";

/** Status, loading, empty, error and offline states. */
const meta: Meta = {
  title: "Components/Feedback",
  component: Alert,
  subcomponents: { Badge, Disclosure, Progress, Skeleton, EmptyState, Stat },
};
export default meta;

type Story = StoryObj;

export const Badges: Story = {
  render: () => (
    <div className="flex flex-wrap gap-2">
      <Badge>Draft</Badge>
      <Badge tone="info">Computing</Badge>
      <Badge tone="success">Axles OK</Badge>
      <Badge tone="warning">Estimated weight</Badge>
      <Badge tone="danger">Overloaded</Badge>
    </div>
  ),
};
export const AlertInfo: Story = {
  render: () => (
    <Alert tone="info" title="The plan is being recomputed">
      You can keep working.
    </Alert>
  ),
};
export const AlertSuccess: Story = {
  render: () => <Alert tone="success" title="The load list was saved" />,
};
export const AlertWarning: Story = {
  render: () => (
    <Alert tone="warning" title="3 weights are estimated">
      Weigh these items before loading: the axle loads depend on them.
    </Alert>
  ),
};
export const AlertError: Story = {
  render: () => (
    <Alert
      tone="danger"
      title="The plan could not be computed"
      action={<Button variant="secondary">Try again</Button>}
    >
      The server did not answer in time. Your load list is unchanged.
    </Alert>
  ),
};
export const Loading: Story = {
  render: () => (
    <Card aria-busy="true" className="max-w-sm space-y-3">
      <p role="status" className="sr-only">
        Loading the plan
      </p>
      <Skeleton className="h-6 w-40" />
      <Skeleton className="h-4 w-full" />
      <Skeleton className="h-4 w-3/4" />
    </Card>
  ),
};
export const ProgressBars: Story = {
  render: () => (
    <div className="max-w-sm space-y-6">
      <Progress label="Computing the plan" value={42} valueText="42 %" />
      <Progress label="Importing the load list" value={100} valueText="100 %" />
      <Progress label="Connecting" value={null} />
    </div>
  ),
};
export const Empty: Story = {
  render: () => (
    <EmptyState
      icon={PackageOpen}
      title="No load plan yet"
      body="Enter what you want to load and choose a vehicle."
      action={<Button>Create a load plan</Button>}
    />
  ),
};
export const Offline: Story = {
  render: () => (
    <EmptyState
      icon={CloudOff}
      title="Server unavailable"
      body="Computing and saving plans needs a connection; the app retries by itself."
      action={<Button variant="secondary">Try again now</Button>}
    />
  ),
};
export const KeyFigures: Story = {
  render: () => (
    <Card className="flex flex-wrap gap-8">
      <Stat label="Payload used" value="18,420 kg" detail="of 24,000 kg" />
      <Stat label="Volume used" value="82.4 %" />
      <Stat
        label="Rear axle"
        value="11,480 kg"
        detail="of 11,500 kg"
        status={<Badge tone="warning">Near limit: 99.8 %</Badge>}
      />
    </Card>
  ),
};
export const Details: Story = {
  render: () => (
    <Disclosure summary="All values with their sources">
      <p className="text-muted-foreground">Inner length: 589 cm, not verified.</p>
    </Disclosure>
  ),
};
