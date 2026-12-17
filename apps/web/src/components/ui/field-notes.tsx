import { CircleAlert, TriangleAlert } from "lucide-react";

import { cn } from "../../lib/utils";

/** Texts below a control. */
export interface FieldNotesProps {
  /** Id of the control; the notes' ids start with it. */
  id: string;
  /** Help text, e.g. the unit or the expected format. */
  hint?: string | undefined;
  /** The hint asks for care, e.g. at a value nobody has verified. */
  caution?: boolean | undefined;
  /** Error text: what is wrong and how to fix it. */
  error?: string | undefined;
}

/**
 * Ids of the notes that are shown, for the control's `aria-describedby`.
 *
 * @param props - The control's id and the texts.
 * @returns The ids, or `undefined` without notes.
 */
export function noteIds(props: FieldNotesProps): string | undefined {
  const { id, hint, error } = props;
  return [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ") || undefined;
}

/**
 * Hint and error of a control, linked to it through {@link noteIds} (ER-04).
 *
 * @param props - The control's id and the texts.
 * @returns The notes.
 */
export function FieldNotes({ id, hint, caution = false, error }: FieldNotesProps) {
  return (
    <>
      {hint && (
        <p
          id={`${id}-hint`}
          className={cn(
            "text-sm",
            caution ? "flex items-start gap-2 text-warning" : "text-muted-foreground",
          )}
        >
          {caution && <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />}
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="flex items-start gap-2 text-sm text-danger">
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {error}
        </p>
      )}
    </>
  );
}
