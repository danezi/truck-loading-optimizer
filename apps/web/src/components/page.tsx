/** Frame of the ordinary pages: heading, and content that comes from the server. */
import { ArrowLeft } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate } from "react-router";

import type { Loaded } from "../api/useLoaded";
import { usePageTitle } from "../app/usePageTitle";
import { Problem, StaleNote } from "./problem";
import { Alert } from "./ui/alert";
import { Skeleton } from "./ui/skeleton";
import { cn } from "../lib/utils";
import { Switch } from "./ui/switch";

/** Props of {@link Page}. */
export interface PageProps {
  /** Heading, also the title of the browser tab. */
  title: string;
  /** Way back to the page above this one. */
  back?: { to: string; label: string };
  /** Buttons beside the heading. */
  actions?: ReactNode;
  /** Makes the page an editor: heading and buttons stay in view. */
  editor?: {
    /** What is left to do, e.g. "Not saved yet". */
    state?: string | undefined;
    /** What just happened, with a way to undo it; announced to screen readers. */
    notice?: ReactNode;
  };
  /** The content. */
  children: ReactNode;
}

/**
 * A page with its heading and actions. A page opened after saving says so once, not again when the
 * user comes back to it (`navigate(to, { state: SAVED })`).
 *
 * @param props - Title, way back, actions and content.
 * @returns The page.
 */
export function Page({ title, back, actions, editor, children }: PageProps) {
  const { t } = useTranslation();
  const location = useLocation();
  const navigate = useNavigate();
  const arrivedSaved = isSaved(location.state);
  const [saved] = useState(arrivedSaved);
  usePageTitle(title);
  useEffect(() => {
    if (arrivedSaved) {
      void navigate(location, { replace: true, state: null });
    }
  }, [arrivedSaved, location, navigate]);
  return (
    <section aria-labelledby="page-title" className="space-y-6">
      {back && (
        <Link
          to={back.to}
          className="focus-ring mb-1 -ml-2 inline-flex min-h-11 items-center gap-2 rounded-md px-2 text-sm font-medium text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft aria-hidden="true" className="size-4" />
          {back.label}
        </Link>
      )}
      <div className={cn(editor && "page-bar")}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 flex-1 basis-40">
            <h1
              id="page-title"
              className={cn(
                "font-semibold tracking-tight wrap-anywhere",
                editor ? "line-clamp-2 text-xl" : "text-2xl",
              )}
            >
              {title}
            </h1>
            {editor?.state !== undefined && (
              <p className="text-sm text-muted-foreground">{editor.state}</p>
            )}
          </div>
          {actions && <div className="flex flex-wrap gap-3">{actions}</div>}
        </div>
        {editor && (
          <div role="status" className="text-sm">
            {editor.notice}
          </div>
        )}
      </div>
      {saved && <Alert tone="success" title={t("form.saved")} />}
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

/** Looks of a row that is a link, in the lists of records: its content and the chevron. */
export const rowLinkClass =
  "flex min-h-16 items-center gap-4 px-4 py-3 text-sm transition-colors " +
  "duration-[var(--duration-fast)] ease-standard hover:bg-accent active:bg-accent " +
  "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring";

/** Looks of the content of such a row; it wraps where room is short, the chevron stays outside. */
export const rowContentClass = "flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1";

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
    <div className="flex">
      <Switch
        label={t("form.showArchived")}
        checked={props.checked}
        onCheckedChange={props.onChange}
      />
    </div>
  );
}
