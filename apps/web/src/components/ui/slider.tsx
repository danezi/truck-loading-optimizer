import { useId } from "react";

/** Props of {@link Slider}. */
export interface SliderProps {
  /** Visible name. */
  label: string;
  /** Smallest value. */
  min: number;
  /** Largest value. */
  max: number;
  /** Distance between two values. */
  step: number;
  /** The value. */
  value: number;
  /** The value as text with its unit, also for screen readers. */
  valueText: string;
  /** Called while the user moves it. */
  onValueChange: (value: number) => void;
}

/**
 * A value on a scale when the exact figure does not matter. A native range input on purpose: arrow
 * keys, Home, End and touch work as everywhere on the device.
 *
 * @param props - Name, scale, value and change handler.
 * @returns The labelled slider.
 */
export function Slider(props: SliderProps) {
  const { label, min, max, step, value, valueText, onValueChange } = props;
  const id = useId();
  return (
    <div className="flex min-h-11 items-center gap-3 text-sm">
      <label htmlFor={id} className="font-medium">
        {label}
      </label>
      <input
        id={id}
        type="range"
        {...{ min, max, step, value }}
        aria-valuetext={valueText}
        onChange={(event) => {
          onValueChange(event.target.valueAsNumber);
        }}
        className="focus-ring h-11 min-w-0 flex-1 cursor-pointer rounded-sm accent-primary"
      />
      <span aria-hidden="true" className="min-w-14 text-right text-muted-foreground tabular-nums">
        {valueText}
      </span>
    </div>
  );
}
