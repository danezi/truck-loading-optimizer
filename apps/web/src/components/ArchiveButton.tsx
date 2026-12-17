import { Archive } from "lucide-react";
import { useTranslation } from "react-i18next";

import { SendProblemNote } from "./form";
import { Button } from "./ui/button";
import { Dialog, DialogClose } from "./ui/dialog";

/** The request that archives a record, as a mutation gives it. */
export interface ArchiveRequest {
  /** Sends it. */
  mutate: () => void;
  /** Whether it is on its way. */
  isPending: boolean;
  /** Why it failed, or `null`. */
  error: unknown;
}

/** Props of {@link ArchiveButton}. */
export interface ArchiveButtonProps {
  /** Name of the record. */
  name: string;
  /** The request. */
  archive: ArchiveRequest;
}

/**
 * Puts a record into the archive after a question: nothing is deleted, but the app has no way back.
 *
 * @param props - Name and request.
 * @returns The button and its dialog.
 */
export function ArchiveButton({ name, archive }: ArchiveButtonProps) {
  const { t } = useTranslation();
  return (
    <Dialog
      trigger={
        <Button variant="secondary">
          <Archive aria-hidden="true" />
          {t("form.archive")}
        </Button>
      }
      title={t("form.archiveTitle", { name })}
      description={t("form.archiveBody")}
      closeLabel={t("form.close")}
      actions={
        <>
          <DialogClose asChild>
            <Button variant="secondary">{t("form.cancel")}</Button>
          </DialogClose>
          <Button
            variant="danger"
            loading={archive.isPending}
            onClick={() => {
              archive.mutate();
            }}
          >
            {t("form.archive")}
          </Button>
        </>
      }
    >
      {archive.error !== null && <SendProblemNote problem={{ error: archive.error, rest: [] }} />}
    </Dialog>
  );
}
