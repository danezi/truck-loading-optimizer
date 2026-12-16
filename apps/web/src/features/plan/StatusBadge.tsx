import { useTranslation } from "react-i18next";

import { Badge } from "../../components/ui/badge";
import type { Tone } from "../../components/ui/tone";

const TONE: Readonly<Record<"validated" | "incomplete" | "refused" | "draft", Tone>> = {
  validated: "success",
  incomplete: "warning",
  refused: "danger",
  draft: "warning",
};

/**
 * Whether the independent check accepted a plan (OP-07). A status this version does not know
 * shows as not checked, never as accepted.
 *
 * @param props - `status` from the API.
 * @returns The badge.
 */
export function StatusBadge({ status }: { status: string }) {
  const { t } = useTranslation();
  const known = status in TONE ? (status as keyof typeof TONE) : "draft";
  return <Badge tone={TONE[known]}>{t(`status.${known}`)}</Badge>;
}
