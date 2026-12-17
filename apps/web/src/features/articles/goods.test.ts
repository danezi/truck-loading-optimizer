import { describe, expect, it } from "vitest";

import { NO_NUMBER, type NumberValue } from "../../lib/fields";
import { DATA } from "../../test/data-server";
import {
  articleOf,
  emptyGoods,
  goodsField,
  goodsOf,
  goodsSchema,
  goodsValues,
  sidesOf,
  typedSource,
  withPallet,
  type Article,
  type Goods,
  type GoodsValues,
} from "./goods";

const typed = (text: string): NumberValue => ({ text });
const SIZE = { length: typed("120"), width: typed("80"), height: typed("100") };

// The goods after the form was changed and sent.
function edited(base: Goods, patch: Partial<GoodsValues>, draft = false) {
  const values = { ...goodsValues(base, "metric", "en"), ...patch };
  return goodsSchema(values, { system: "metric", draft, base }).safeParse(values);
}
const errors = (result: ReturnType<typeof edited>) =>
  Object.fromEntries(result.error?.issues.map((i) => [i.path.join("."), i.message]) ?? []);

const stored = DATA.articles[0].article;

// An article with a value in everything the form does not show.
const rich: Article = {
  ...stored,
  shape: {
    kind: "pallet",
    pallet_type: "eur",
    size: { length_cm: 120, width_cm: 80, height_cm: 125 },
    base_length_cm: null,
    base_width_cm: null,
    base_height_cm: 14.4,
    fork_entry: "four_way",
  },
  contents: { ...stored.contents, emits_odour: true, fragility: "low" },
  stacking: { nothing_on_top: false, max_load_on_top_kg: 300, max_levels: 3 },
  orientation: { this_side_up: false, allowed: ["LWH", "LHW"] },
  handling_overrides: { accessible: true },
  center_of_gravity: { x_cm: 60, y_cm: 35, z_cm: 50 },
  lashing_points: [{ capacity_n: 5000, position: { x_cm: 0, y_cm: 0, z_cm: 100 } }],
};

describe("[MA-01] goods in the form", () => {
  it("gives a stored article back unchanged when nothing was edited", () => {
    for (const article of [rich, ...DATA.articles.map((a) => a.article)]) {
      for (const system of ["metric", "imperial"] as const) {
        const base = goodsOf(article);
        const values = goodsValues(base, system, "de");
        const result = goodsSchema(values, { system, draft: false, base }).parse(values);
        expect(articleOf(result, "")).toEqual({
          ...article,
          contents: { ...article.contents, fragility: article.contents.fragility ?? null },
          mass_low_kg: article.mass_low_kg ?? null,
        });
      }
    }
  });

  it("names every field that is missing", () => {
    expect(errors(edited(emptyGoods(), {}))).toEqual({
      designation: "required",
      reference: "required",
      length: "required",
      width: "required",
      height: "required",
      mass: "required",
    });
    const roll = errors(edited(emptyGoods(), { shape: "cylinder", designation: "Roll" }, true));
    expect(roll).toEqual({ length: "required", diameter: "required", mass: "required" });
    const pallet = errors(
      edited(emptyGoods(), { ...SIZE, shape: "pallet", palletType: "custom" }, true),
    );
    expect(pallet).toEqual({
      designation: "required",
      baseLength: "required",
      baseWidth: "required",
    });
  });

  it("lets size and weight of a list line wait", () => {
    const { data } = edited(emptyGoods(), { designation: "Sofa", length: typed("200") }, true);
    expect(data?.shape).toBeNull();
    expect(data && sidesOf(data)).toEqual({ length: 200, width: null, height: null });
    expect(data && articleOf(data, "L1", { lowKg: 10, highKg: 20 })).toBeNull();
  });

  it("uses the server's estimate at its highest and says so", () => {
    const { data } = edited(emptyGoods(), { ...SIZE, designation: "Books" }, true);
    expect(data && articleOf(data, "L3", { lowKg: 10, highKg: 20 })).toMatchObject({
      reference: "L3",
      gross_mass_kg: 20,
      mass_low_kg: 10,
      mass_source: "estimated",
    });
  });

  it("describes every kind of load unit", () => {
    const kinds = ["box", "pallet", "long_goods", "bag", "ibc", "machine", "roll_cage"] as const;
    for (const shape of kinds) {
      const { data } = edited(goodsOf(stored), { ...SIZE, shape });
      expect(data?.shape).toMatchObject({
        kind: shape,
        size: { length_cm: 120, width_cm: 80, height_cm: 100 },
      });
    }
    const roll = { shape: "cylinder", axis: "vertical", diameter: typed("90") } as const;
    const { data } = edited(goodsOf(stored), { ...roll, length: typed("150") });
    expect(data && sidesOf(data)).toEqual({ length: 90, width: 90, height: 150 });
  });

  it("forgets the strength of another packaging", () => {
    const { data } = edited(goodsOf(rich), { packaging: "wooden_crate" });
    expect(data?.rest.packaging).toEqual({ type: "wooden_crate" });
    expect(data?.rest.contents.emits_odour).toBe(true);
  });

  it("[MA-04] narrows the orientations the shipper allows, and never widens them", () => {
    const upright = edited(goodsOf(rich), { upright: true });
    // WLH is upright too, but the shipper does not allow it.
    expect(upright.data?.rest.orientation).toEqual({ this_side_up: true, allowed: ["LWH"] });
    const lying = { ...rich, orientation: { this_side_up: false, allowed: ["LHW" as const] } };
    expect(errors(edited(goodsOf(lying), { upright: true }))).toEqual({ upright: "upright" });
  });

  it("[DM-02] keeps a stored estimate until what it was made from changes", () => {
    const books = goodsOf({ ...stored, gross_mass_kg: 900, mass_low_kg: 800 });
    const estimated = { ...books, massSource: "estimated" as const };
    const mass = (patch: Partial<GoodsValues>, draft = true) => {
      const { data } = edited(estimated, patch, draft);
      return [data?.massKg, data?.massLowKg];
    };
    expect(mass({ designation: "Bricks" })).toEqual([900, 800]);
    expect(mass({ height: typed("150") })).toEqual([null, null]);
    expect(mass({ categories: ["glass"] })).toEqual([null, null]);
    expect(mass({ mass: typed("850"), massSource: "measured" })).toEqual([850, null]);
    // An article on its own has no server to estimate it again.
    expect(mass({ height: typed("150") }, false)).toEqual([900, 800]);
  });

  it("never loosens what may stand on top by itself", () => {
    const base = goodsOf(rich);
    expect(goodsValues(base, "metric", "en").onTop).toBe("allowed");
    expect(edited(base, { onTop: "nothing" }).data?.rest.stacking).toEqual({
      nothing_on_top: true,
      max_load_on_top_kg: null,
      max_levels: null,
    });
    expect(edited(base, { maxOnTop: NO_NUMBER }).data?.rest.stacking).toMatchObject({
      nothing_on_top: false,
      max_load_on_top_kg: null,
      max_levels: 3,
    });
    // One level means nothing on top, whatever else is stored.
    const single = { ...base, rest: { ...base.rest, stacking: { max_levels: 1 } } };
    expect(goodsValues(single, "metric", "en").onTop).toBe("nothing");
  });

  it("helps with pallets, sources and the server's answer", () => {
    const empty = goodsValues(emptyGoods(), "metric", "en");
    expect(withPallet(empty, "industrial", "metric", "en").width?.text).toBe("100");
    expect(withPallet({ ...empty, ...SIZE }, "half", "metric", "en").width).toBeUndefined();
    expect(typedSource("estimated")).toBe("declared");
    expect(typedSource("measured")).toBe("measured");
    expect(goodsField("shape.box.size.length_cm")).toBe("length");
    expect(goodsField("contents.categories")).toBeNull();
  });
});
