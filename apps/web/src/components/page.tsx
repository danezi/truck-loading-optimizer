/** Frame of the ordinary pages: heading, and content that comes from the server. */
import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router";

import type { Loaded } from "../api/useLoaded";
import { usePageTitle } from "../app/usePageTitle";
import { Problem, StaleNote } from "./problem";
import { Alert } from "./ui/alert";
import { Skeleton } from "./ui/skeleton";
import { Switch } from "./ui/switch";

/** Props of {@link Page}. */
export interface PageProps {
  /** Heading, also the title of the browser tab. */
  title: string;
  /** Way back to the page above this one. */
  back?: { to: string; label: string };
  /** Buttons beside the heading. */
  actions?: ReactNode;
  /** The content. */
  children: ReactNode;
}

/**
 * A page with its heading and actions. A page opened after saving says so once
 * (`navigate(to, { state: SAVED })`).
 *
 * @param props - Title, way back, actions and content.
 * @returns The page.
 */
export function Page({ title, back, actions, children }: PageProps) {
  const { t } = useTranslation();
  const { state } = useLocation() as { state: unknown };
  usePageTitle(title);
  return (
    <section aria-labelledby="page-title" className="space-y-6">
      <div className="space-y-1">
        {back && (
          <Link
            to={back.to}
            className="focus-ring -ml-2 inline-flex min-h-11 items-center gap-2 rounded-md px-2 text-sm font-medium text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft aria-hidden="true" className="size-4" />
            {back.label}
          </Link>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1
            id="page-title"
            className="min-w-0 text-2xl font-semibold tracking-tight wrap-anywhere"
          >
            {title}
          </h1>
          {actions && <div className="flex flex-wrap gap-3">{actions}</div>}
        </div>
      </div>
      {isSaved(state) && <Alert tone="success" title={t("form.saved")} />}
      {children}
    </section>
  );
}

/** Navigation state that makes the next {@link Page} say that the entries are saved. */
export const SAVED = { saved: true } as const;

function isSaved(state: unknown): boolean {
  return typeof state === "object" && state !== null && "saved" in state && state.saved === true;
}

/** Props of {@link LoadedContent}. */
export interface LoadedContentProps<T> {
  /** State of the query. */
  loaded: Loaded<T>;
  /** Draws the data. */
  children: (data: T) => ReactNode;
}

/**
 * Content from the server in all its states: loading, failed, shown, and shown without a
 * connection (CLAUDE.md 8c).
 *
 * @param props - State of the query and how to draw the data.
 * @returns The content or what is known instead.
 */
export function LoadedContent<T>({ loaded, children }: LoadedContentProps<T>) {
  const { t } = useTranslation();
  const { data, error, retry, retrying } = loaded;
  if (data === undefined) {
    return error !== null ? (
      <Problem error={error} onRetry={retry} retrying={retrying} />
    ) : (
      <div aria-busy="true" className="space-y-3">
        <p role="status" className="sr-only">
          {t("form.loading")}
        </p>
        {[1, 2, 3].map((row) => (
          <Skeleton key={row} className="h-16 w-full rounded-lg" />
        ))}
      </div>
    );
  }
  return (
    <>
      {error !== null && (
        <StaleNote title={t("problem.staleListTitle")} onRetry={retry} retrying={retrying} />
      )}
      {children(data)}
    </>
  );
}

/** Looks of a row that is a link, in the lists of records. */
export const rowLinkClass =
  "flex min-h-16 flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-sm transition-colors " +
  "duration-[var(--duration-fast)] ease-standard hover:bg-accent active:bg-accent " +
  "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring";

/** Looks of the list around such rows. */
export const rowListClass =
  "divide-y divide-border overflow-hidden rounded-lg bg-surface text-surface-foreground shadow-panel";

/** Records asked for at once, the most the server gives. */
export const RECORDS_SHOWN = 500;

/**
 * Says that a list may go on.
 *
 * @param props - `shown` records and the `limit` asked for.
 * @returns The note, or nothing when every record is shown.
 */
export function MoreNote({ shown, limit }: { shown: number; limit: number }) {
  const { t } = useTranslation();
  return shown < limit ? null : <p className="text-sm">{t("form.more", { shown: limit })}</p>;
}

/**
 * Shows archived records too.
 *
 * @param props - Whether it is on, and the change handler.
 * @returns The switch.
 */
export function ArchivedSwitch(props: { checked: boolean; onChange: (checked: boolean) => void }) {
  const { t } = useTranslation();
  return (
    <Switch
      label={t("form.showArchived")}
      checked={props.checked}
      onCheckedChange={props.onChange}
    />
  );
}
