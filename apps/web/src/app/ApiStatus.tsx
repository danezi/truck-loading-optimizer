import { useQuery } from "@tanstack/react-query";
import { CircleCheck, CloudOff, LoaderCircle, WifiOff } from "lucide-react";
import { useTranslation } from "react-i18next";

import { cn } from "../lib/utils";
import { useServices } from "./context";
import { useOnline } from "./online";

/** The key of the server status among the queries. */
export const HEALTH_KEY = ["health"] as const;

/** How often the server is asked again while it does not answer (ms). */
export const HEALTH_RETRY_MS = 30_000;

/**
 * Whether the server answers (`GET /health`). The app keeps working when it does not (degraded
 * mode, CLAUDE.md 2.5); the badge says so with an icon and text, never colour alone, and it
 * recovers by itself when the server comes back. Without any network the badge says that first
 * (NF-04): what is on the screen stays as it was loaded.
 *
 * @param props - `compact` shows the badge only while there is something to say; screen readers
 *   always hear it. `variant="dock"` makes a problem a large warning pill with a short line on
 *   what still works, readable at arm's length in the loading bay (ER-01).
 * @returns The status badge.
 */
export function ApiStatus({
  compact = false,
  variant = "bar",
}: {
  compact?: boolean;
  variant?: "bar" | "dock";
}) {
  const { t } = useTranslation();
  const { api } = useServices();
  const online = useOnline();
  const health = useQuery({
    queryKey: HEALTH_KEY,
    queryFn: async () => {
      const { data, error } = await api.GET("/health");
      if (error !== undefined) {
        throw new Error("health check failed");
      }
      return data;
    },
    refetchInterval: (query) => (query.state.status === "error" ? HEALTH_RETRY_MS : false),
  });
  let tone = "text-muted-foreground";
  let icon = (
    <LoaderCircle aria-hidden="true" className="size-4 animate-spin motion-reduce:animate-none" />
  );
  let label = t("api.checking");
  let detail: string | undefined;
  let short: string | undefined;
  const problem = !online || health.isError;
  const dock = variant === "dock" && problem;
  const iconSize = dock ? "size-6" : "size-4";
  if (!online) {
    tone = "text-warning";
    icon = <WifiOff aria-hidden="true" className={cn(iconSize, "shrink-0")} />;
    label = t("api.noNetwork");
    detail = t("api.noNetworkDetail");
    short = t("api.noNetworkShort");
  } else if (health.isError) {
    tone = "text-warning";
    icon = <CloudOff aria-hidden="true" className={cn(iconSize, "shrink-0")} />;
    label = t("api.offline");
    detail = t("api.offlineDetail");
    short = t("api.offlineShort");
  } else if (health.isSuccess) {
    tone = "text-success";
    icon = <CircleCheck aria-hidden="true" className="size-4 shrink-0" />;
    label = t("api.online", { version: health.data.version });
  }
  // One persistent live region: screen readers announce changes of its content, not new regions.
  return (
    <span
      role="status"
      className={cn(
        "flex min-w-0 items-center gap-2 px-2 text-sm",
        tone,
        compact && !problem && "sr-only",
        // A solid pill: seen from a metre away, in both themes (AA contrast on the warning token).
        dock &&
          "ml-auto gap-3 rounded-md bg-warning px-3 py-2 text-lg font-semibold text-warning-foreground",
      )}
    >
      {icon}
      {dock ? (
        <span className="flex min-w-0 flex-col">
          <span>{label}</span>
          {/* Seen: touch screens show no tooltips, and this is what a loader must know. */}
          <span aria-hidden="true" className="text-base font-normal">
            {short}
          </span>
        </span>
      ) : (
        // The calm states leave the phone's bar to the navigation; a problem is always in words.
        <span className={cn("truncate", !problem && "max-sm:sr-only")}>{label}</span>
      )}
      {detail !== undefined && <span className="sr-only">{detail}</span>}
    </span>
  );
}
