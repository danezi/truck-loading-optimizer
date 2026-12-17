import { useTranslation } from "react-i18next";

import type { SupportNames } from "./vehicle";

/**
 * Names of new axles and couplings in the user's language.
 *
 * @returns The names.
 */
export function useSupportNames(): SupportNames {
  const { t } = useTranslation();
  return {
    front: t("supportName.front"),
    rear: t("supportName.rear"),
    kingpin: t("supportName.kingpin"),
    coupling: t("supportName.coupling"),
  };
}
