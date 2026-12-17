import { useTranslation } from "react-i18next";

import type { StopRow } from "./list";

/**
 * Names stops on the screen.
 *
 * @returns A function from a stop and its place in the tour (from 0) to, e.g., "2: Cologne"; a stop
 *   without a name is called by its id.
 */
export function useStopName(): (stop: StopRow, index: number) => string {
  const { t } = useTranslation();
  return (stop, index) =>
    t("stops.numbered", { number: index + 1, name: stop.name.trim() || stop.id });
}
