import { CircleCheck, CircleX, Info, TriangleAlert, type LucideIcon } from "lucide-react";

/** Meaning of a message or a status. */
export type Tone = "info" | "success" | "warning" | "danger";

/** Icon and colours of each tone: colour never carries the meaning alone (ER-04). */
export const TONES: Readonly<Record<Tone, { icon: LucideIcon; text: string; border: string }>> = {
  info: { icon: Info, text: "text-info", border: "border-info" },
  success: { icon: CircleCheck, text: "text-success", border: "border-success" },
  warning: { icon: TriangleAlert, text: "text-warning", border: "border-warning" },
  danger: { icon: CircleX, text: "text-danger", border: "border-danger" },
};
