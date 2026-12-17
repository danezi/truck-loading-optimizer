import { useQuery } from "@tanstack/react-query";
import { CircleCheck, CloudOff, LoaderCircle } from "lucide-react";
import { useTranslation } from "react-i18next";

import { cn } from "../lib/utils";
import { useServices } from "./context";

/** The key of the server status among the queries. */
export const HEALTH_KEY = ["health"] as const;

/** How often the server is asked again while it does not answer (ms). */
export const HEALTH_RETRY_MS = 30_000;

/**
 * Whether the server answers (`GET /health`). The app keeps working when it does not (degraded
 * mode, CLAUDE.md 2.5); the badge says so with an icon and text, never colour alone, and it
 * recovers by itself when the server comes back.
 *
 * @param props - `compact` shows the badge only while there is something to say; screen readers
 *   always hear it.
 * @returns The status badge.
 */
export function ApiStatus({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  const { api } = useServices();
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
  if (health.isError) {
    tone = "text-warning";
    icon = <CloudOff aria-hidden="true" className="size-4 shrink-0" />;
    label = t("api.offline");
    detail = t("api.offlineDetail");
  } else if (health.isSuccess) {
    tone = "text-success";
    icon = <CircleCheck aria-hidden="true" className="size-4 shrink-0" />;
    label = t("api.online", { version: health.data.version });
  }
  // One persistent live region: screen readers announce changes of its content, not new regions.
  return (
    <span
      role="status"
      title={detail}
      className={cn(
        "flex min-w-0 items-center gap-2 px-2 text-sm",
        tone,
        compact && !health.isError && "sr-only",
      )}
    >
      {icon}
      <span className="truncate max-sm:sr-only">{label}</span>
      {detail !== undefined && <span className="sr-only">{detail}</span>}
    </span>
  );
}
