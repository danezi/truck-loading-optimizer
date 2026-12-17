import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useRef } from "react";
import { useTranslation } from "react-i18next";

import { FormSection } from "../../components/form";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { StopMark } from "../../components/ui/stop-mark";
import { withMovedStop, withoutStop, withStop, type ListDraft } from "./list";

/** Props of {@link StopsEditor}. */
export interface StopsEditorProps {
  /** The list. */
  draft: ListDraft;
  /** Whether the stops can be changed. */
  editable: boolean;
  /** Takes the changed list, and the name of a stop that was removed from it. */
  onChange: (draft: ListDraft, removed?: string) => void;
}

/**
 * The delivery stops in the order of unloading (LI-04).
 *
 * @param props - The list and the change handler.
 * @returns The card with the stops.
 */
export function StopsEditor({ draft, editable, onChange }: StopsEditorProps) {
  const { t } = useTranslation();
  const { stops } = draft;
  const addRef = useRef<HTMLButtonElement>(null);
  return (
    <FormSection title={t("stops.title")} hint={t("stops.hint")}>
      {stops.length > 0 && (
        <ol className="space-y-2">
          {stops.map((stop, index) => {
            const name = stop.name.trim() || stop.id;
            return (
              <li key={stop.id} className="flex flex-wrap items-center gap-2">
                <StopMark number={index + 1} />
                <Input
                  aria-label={t("stops.name", { number: index + 1 })}
                  className="min-w-0 flex-1 basis-40"
                  placeholder={stop.id}
                  maxLength={120}
                  readOnly={!editable}
                  value={stop.name}
                  onChange={(event) => {
                    onChange({
                      ...draft,
                      stops: stops.map((s) =>
                        s.id === stop.id ? { ...s, name: event.target.value } : s,
                      ),
                    });
                  }}
                />
                {editable && (
                  <span className="flex">
                    <Button
                      variant="ghost"
                      size="icon"
                      // Not disabled: the button would lose the focus at the end of the way.
                      aria-disabled={index === 0}
                      className="aria-disabled:opacity-50"
                      aria-label={t("stops.earlier", { name })}
                      onClick={() => {
                        if (index > 0) {
                          onChange(withMovedStop(draft, index, -1));
                        }
                      }}
                    >
                      <ArrowUp aria-hidden="true" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-disabled={index === stops.length - 1}
                      className="aria-disabled:opacity-50"
                      aria-label={t("stops.later", { name })}
                      onClick={() => {
                        if (index < stops.length - 1) {
                          onChange(withMovedStop(draft, index, 1));
                        }
                      }}
                    >
                      <ArrowDown aria-hidden="true" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={t("stops.remove", { name })}
                      onClick={() => {
                        onChange(withoutStop(draft, stop.id), name);
                        addRef.current?.focus();
                      }}
                    >
                      <Trash2 aria-hidden="true" />
                    </Button>
                  </span>
                )}
              </li>
            );
          })}
        </ol>
      )}
      {editable && (
        <Button
          ref={addRef}
          variant="secondary"
          onClick={() => {
            onChange(withStop(draft));
          }}
        >
          <Plus aria-hidden="true" />
          {t("stops.add")}
        </Button>
      )}
    </FormSection>
  );
}
