import { useTranslation } from "react-i18next";

import type { Loaded } from "../../api/useLoaded";
import { emptyGoods } from "../articles/goods";
import type { Pick } from "./PickDialog";
import { useCommonItems } from "./queries";

// The items with a translated name; a newer server may know more and names them in English.
const NAMED = [
  "moving-box",
  "book-box",
  "wardrobe-box",
  "washing-machine",
  "fridge-freezer",
  "sofa-3-seat",
  "armchair",
  "mattress-140",
  "dining-table",
  "chair",
  "tv-boxed",
  "bicycle",
] as const;

/**
 * The common items as goods, named in the user's language (LI-02). Their sizes and weights are
 * typical values and stay marked as estimates (DM-02).
 *
 * @returns Their state (see {@link Loaded}).
 */
export function useCommonGoods(): Loaded<Pick[]> {
  const { t } = useTranslation();
  const items = useCommonItems();
  const empty = emptyGoods();
  return {
    ...items,
    data: items.data?.map((item) => {
      const known = NAMED.find((id) => id === item.id);
      return {
        id: item.id,
        goods: {
          ...empty,
          designation: known === undefined ? item.name : t(`item.${known}`),
          shape: {
            kind: "box",
            size: {
              length_cm: item.length_cm,
              width_cm: item.width_cm,
              height_cm: item.height_cm,
            },
          },
          massKg: item.gross_mass_kg,
          massSource: item.mass_source,
          sizeSource: item.dimensions_source,
          rest: {
            ...empty.rest,
            contents: {
              ...empty.rest.contents,
              categories: item.categories,
              fragility: item.fragility,
            },
          },
        },
      };
    }),
  };
}
