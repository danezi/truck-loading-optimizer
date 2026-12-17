import { useMutation } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { answered, ApiProblem, type FieldError } from "../../api/problem";
import { useServices } from "../../app/context";
import { SendProblemNote } from "../../components/form";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Dialog, DialogClose } from "../../components/ui/dialog";
import { Disclosure } from "../../components/ui/disclosure";
import { Field } from "../../components/ui/field";
import type { Completion } from "./list";

/** Largest file the server reads (2 MB). */
const MAX_BYTES = 2_000_000;

const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

// The columns every file may have; German and French names work too (api.md lists them all).
const COLUMNS =
  "designation; quantity; length_cm; width_cm; height_cm; gross_mass_kg; fragility; stop; stop_sequence";

/** The file was changed after it was chosen: the browser may no longer read it. */
class FileChangedError extends Error {}

/** Props of {@link ImportDialog}. */
export interface ImportDialogProps {
  /** Takes the server's reading of the file. */
  onImport: (completion: Completion, fileName: string) => void;
  /** Closes the dialog. */
  onClose: () => void;
}

/**
 * Import a CSV or Excel file (SA-02, IN-06). A file with an error imports nothing: every error is
 * shown with its row and column.
 *
 * @param props - What to do with the lines.
 * @returns The dialog.
 */
export function ImportDialog({ onImport, onClose }: ImportDialogProps) {
  const { t } = useTranslation();
  const { api } = useServices();
  const [file, setFile] = useState<File | null>(null);
  const [missing, setMissing] = useState(false);
  const tooLarge = file !== null && file.size > MAX_BYTES;
  const read = useMutation({
    mutationFn: async (chosen: File) => {
      // Read here, not while sending: a file that cannot be read looks like a lost connection there.
      const content = await chosen.arrayBuffer().catch((error: unknown) => {
        throw new FileChangedError(chosen.name, { cause: error });
      });
      return answered(
        await api.POST("/v1/load-lists/import", {
          headers: {
            "Content-Type": /\.xlsx$/i.test(chosen.name) ? XLSX : "text/csv",
          },
          // The schema does not describe the body: it is the file itself.
          body: content as never,
          bodySerializer: (body: unknown) => body as ArrayBuffer,
        }),
      );
    },
    onSuccess: (completion, chosen) => {
      onImport(completion, chosen.name);
    },
  });
  const errors = read.error instanceof ApiProblem ? read.error.details : [];
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) {
          onClose();
        }
      }}
      title={t("import.title")}
      description={t("import.body")}
      closeLabel={t("form.close")}
      actions={
        <>
          <DialogClose asChild>
            <Button variant="secondary">{t("form.cancel")}</Button>
          </DialogClose>
          <Button
            loading={read.isPending}
            onClick={() => {
              if (file === null) {
                setMissing(true);
              } else if (!tooLarge) {
                read.mutate(file);
              }
            }}
          >
            <Upload aria-hidden="true" />
            {t("import.submit")}
          </Button>
        </>
      }
    >
      <Field
        label={t("import.file")}
        hint={t("import.hint")}
        error={
          tooLarge
            ? t("import.tooLarge")
            : missing && file === null
              ? t("import.choose")
              : undefined
        }
      >
        {(control) => (
          <input
            {...control}
            type="file"
            accept=".csv,.txt,.xlsx"
            className="form-control py-2 file:mr-3 file:border-0 file:bg-transparent file:font-medium"
            // Choosing the corrected file must count as a change, also when its name is the same.
            onClick={(event) => {
              event.currentTarget.value = "";
              setFile(null);
              read.reset();
            }}
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              read.reset();
            }}
          />
        )}
      </Field>
      <Disclosure summary={t("import.format")}>
        <p className="text-muted-foreground">{t("import.formatBody")}</p>
        <p className="mt-2 font-mono text-xs break-words">{COLUMNS}</p>
      </Disclosure>
      {read.error !== null &&
        (errors.length > 0 ? (
          <Alert tone="danger" title={t("import.refused", { errors: errors.length })}>
            <ul className="max-h-64 list-disc space-y-1 overflow-y-auto pl-4" tabIndex={0}>
              {errors.map((error) => (
                <li key={`${error.path} ${error.message}`}>
                  <RowError error={error} />
                </li>
              ))}
            </ul>
          </Alert>
        ) : read.error instanceof FileChangedError ? (
          <Alert tone="danger" title={t("import.changed")} />
        ) : (
          <SendProblemNote texts="import.problem" problem={{ error: read.error, rest: [] }} />
        ))}
    </Dialog>
  );
}

// The path is `rows.<row>.<column>`; row 0 stands for the file itself.
function RowError({ error }: { error: FieldError }) {
  const { t } = useTranslation();
  const [, row, column] = error.path.split(".");
  return (
    <>
      {row !== undefined && row !== "0" && (
        <strong className="font-medium">{t("import.place", { row, column: column ?? "" })} </strong>
      )}
      <span lang="en">{error.message}</span>
    </>
  );
}
