import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { formatSize } from "../../lib/units";
import { sidesOf, type Goods } from "./goods";

/**
 * Size of goods in the user's units, or that it is missing.
 *
 * @param props - `goods` to show.
 * @returns The text.
 */
export function GoodsSize({ goods }: { goods: Goods }) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const { length, width, height } = sidesOf(goods);
  return length === null || width === null || height === null
    ? t("goods.noSize")
    : formatSize([length, width, height], units, language);
}
