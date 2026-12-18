import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";

import { Checkbox } from "./checkbox";
import { Field } from "./field";
import { FieldNotes, noteIds } from "./field-notes";
import { Input } from "./input";
import { RadioGroup } from "./radio-group";
import { Select } from "./select";
import { Switch } from "./switch";
import { Slider } from "./slider";
import { Textarea } from "./textarea";

/** Form controls. `Field` links the label, the hint and the error to any control. */
const meta: Meta = {
  title: "Components/Form",
  component: Field,
  subcomponents: { Input, Textarea, Select, Checkbox, Switch, RadioGroup, FieldNotes },
  decorators: [
    (Story) => (
      <div className="max-w-sm space-y-6">
        <Story />
      </div>
    ),
  ],
};
export default meta;

type Story = StoryObj;

export const TextInput: Story = {
  render: () => (
    <>
      <Field label="Name">
        {(control) => <Input {...control} defaultValue="Euro pallet, drinks" />}
      </Field>
      <Field label="Customer reference" hint="Optional">
        {(control) => <Input {...control} />}
      </Field>
    </>
  ),
};
export const InputWithHint: Story = {
  render: () => (
    <Field label="Height" hint="In cm, including the pallet">
      {(control) => <Input {...control} inputMode="decimal" defaultValue="144" />}
    </Field>
  ),
};
export const InputWithUnit: Story = {
  render: () => (
    <Field label="Length">
      {(control) => <Input {...control} unit="cm" inputMode="decimal" defaultValue="120" />}
    </Field>
  ),
};
export const SeveralLines: Story = {
  render: () => (
    <Field label="Remarks" optional="optional">
      {(control) => <Textarea {...control} defaultValue="Ring at the side door." />}
    </Field>
  ),
};
/** For a control that is not inside a `Field`. */
export const Notes: Story = {
  render: () => {
    const notes = { id: "pieces", hint: "From 1 to 10000.", error: "Enter a whole number." };
    return (
      <div className="space-y-2">
        <Input
          aria-label="Pieces"
          aria-describedby={noteIds(notes)}
          aria-invalid
          defaultValue="1.5"
        />
        <FieldNotes {...notes} />
      </div>
    );
  },
};
export const InputWithError: Story = {
  render: () => (
    <Field
      label="Weight"
      hint="In kg"
      error="The weight must be more than 0 kg. Enter the gross weight."
    >
      {(control) => <Input {...control} inputMode="decimal" defaultValue="0" />}
    </Field>
  ),
};
export const InputDisabled: Story = {
  render: () => (
    <Field label="Plan number">
      {(control) => <Input {...control} disabled defaultValue="PLAN-0042" />}
    </Field>
  ),
};
export const SelectInput: Story = {
  render: () => (
    <>
      <Field label="Vehicle">
        {(control) => (
          <Select {...control} defaultValue="40">
            <option value="20">20 ft container</option>
            <option value="40">40 ft container</option>
          </Select>
        )}
      </Field>
      <Field label="Stop" error="Choose a stop.">
        {(control) => (
          <Select {...control} defaultValue="">
            <option value="">Not chosen</option>
            <option value="1">Stop 1</option>
          </Select>
        )}
      </Field>
    </>
  ),
};
export const Checkboxes: Story = {
  render: () => (
    <div>
      <Checkbox label="Nothing on top" defaultChecked />
      <Checkbox label="Keep upright" />
      <Checkbox label="All items (some are chosen)" checked="indeterminate" />
      <Checkbox label="Dangerous goods (not available)" disabled />
      <Checkbox
        label="I have compared these values with the papers"
        hint="Two values are not verified."
        error="Check the values and confirm."
      />
    </div>
  ),
};
export const Switches: Story = {
  render: () => (
    <div>
      <Switch label="Show labels" defaultChecked />
      <Switch label="Show free spaces" />
      <Switch label="Fragile goods only" description="Medium or high fragility, or not declared." />
      <Switch label="Follow the camera (not available)" disabled />
    </div>
  ),
};

function UnitsExample() {
  const [value, setValue] = useState<"metric" | "imperial" | "other">("metric");
  return (
    <RadioGroup
      label="Units"
      value={value}
      onValueChange={setValue}
      options={[
        { value: "metric", label: "Metric (cm, kg)" },
        { value: "imperial", label: "Imperial (in, lb)" },
        { value: "other", label: "Other (not available)", disabled: true },
      ]}
    />
  );
}
export const Radios: Story = { render: () => <UnitsExample /> };

function SectionExample() {
  const [value, setValue] = useState(300);
  return (
    <Slider
      label="Section"
      min={0}
      max={720}
      step={5}
      value={value}
      valueText={`${String(value)} cm`}
      onValueChange={setValue}
    />
  );
}
export const Sliders: Story = { render: () => <SectionExample /> };
