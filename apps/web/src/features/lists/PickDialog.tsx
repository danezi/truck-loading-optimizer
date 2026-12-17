import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import type { Loaded } from "../../api/useLoaded";
import { usePreferences } from "../../app/context";
import { ChoiceField, useDiscardGuard } from "../../components/form";
import { LoadedContent } from "../../components/page";
import { Button } from "../../components/ui/button";
import { Dialog, DialogClose } from "../../components/ui/dialog";
import { Field } from "../../components/ui/field";
import { Input } from "../../components/ui/input";
import { requiredNumber } from "../../lib/fields";
import { formatMass } from "../../lib/units";
import type { Goods } from "../articles/goods";
import { GoodsSize } from "../articles/GoodsSize";
import type { StopRow } from "./list";
import { useStopName } from "./useStopName";

/** Something that can be put into the list. */
export interface Pick {
  /** Id in its catalogue. */
  id: string;
  /** The goods. */
  goods: Goods;
}

/** Goods with their number of pieces. */
export interface Chosen {
  /** The goods. */
  goods: Goods;
  /** Number of pieces. */
  quantity: number;
}

/** Props of {@link PickDialog}. */
export interface PickDialogProps {
  /** Title. */
  title: string;
  /** What these goods are and how far their values can be trusted. */
  description: string;
  /** Said when there is nothing to choose. */
  empty: string;
  /** The goods to choose from. */
  picks: Loaded<readonly Pick[]>;
  /** The stops to choose from. */
  stops: readonly StopRow[];
  /** Takes the chosen goods with their number of pieces, and the stop they go to. */
  onAdd: (chosen: readonly Chosen[], stopId: string | null) => void;
  /** Closes the dialog. */
  onClose: () => void;
}

const PIECES = requiredNumber({
  measure: "plain",
  system: "metric",
  min: 1,
  max: 10_000,
  whole: true,
});

/**
 * Choose goods from the common items (LI-02) or the company's articles: a number of pieces beside
 * each, added all at once.
 *
 * @param props - The goods and what to do with the chosen ones.
 * @returns The dialog.
 */
export function PickDialog(props: PickDialogProps) {
  const { title, description, empty, picks, stops, onAdd, onClose } = props;
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const [search, setSearch] = useState("");
  const [pieces, setPieces] = useState<Readonly<Record<string, string>>>({});
  const [stopId, setStopId] = useState(stops.at(-1)?.id ?? null);
  const stopName = useStopName();
  const errorId = useId();
  const entered = Object.values(pieces).some((text) => text.trim() !== "");
  const { close, question } = useDiscardGuard(entered, onClose);
  const read = (id: string) => {
    const text = pieces[id] ?? "";
    return text.trim() === "" ? null : (PIECES.safeParse({ text }).data ?? "wrong");
  };
  const chosen = (picks.data ?? []).flatMap(({ id, goods }) => {
    const quantity = read(id);
    return typeof quantity === "number" ? [{ goods, quantity }] : [];
  });
  const wrong = (picks.data ?? []).some(({ id }) => read(id) === "wrong");
  const words = search.trim().toLocaleLowerCase(language);
  const matches = ({ goods }: Pick) =>
    `${goods.designation} ${goods.reference ?? ""}`.toLocaleLowerCase(language).includes(words);
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) {
          close();
        }
      }}
      title={title}
      description={description}
      closeLabel={t("form.close")}
      actions={
        <>
          <DialogClose asChild>
            <Button variant="secondary">{t("form.cancel")}</Button>
          </DialogClose>
          <Button
            disabled={chosen.length === 0 || wrong}
            onClick={() => {
              onAdd(chosen, stopId);
            }}
          >
            {t("pick.add", { items: chosen.length })}
          </Button>
        </>
      }
    >
      <Field label={t("pick.search")}>
        {(control) => (
          <Input
            {...control}
            type="search"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
            }}
          />
        )}
      </Field>
      {stopId !== null && (
        <ChoiceField
          label={t("line.stop")}
          options={stops.map((stop, index) => ({ value: stop.id, label: stopName(stop, index) }))}
          value={stopId}
          onChange={setStopId}
        />
      )}
      {wrong && (
        <p id={errorId} role="alert" className="text-sm text-danger">
          {t("pick.wrong")}
        </p>
      )}
      <LoadedContent loaded={picks}>
        {(all) => {
          const shown = all.filter(matches);
          return shown.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">
              {all.length === 0 ? empty : t("pick.none")}
            </p>
          ) : (
            <ul className="divide-y divide-border">
              {shown.map(({ id, goods }) => (
                <li key={id} className="flex items-center gap-3 py-2 text-sm">
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium break-words">{goods.designation}</span>
                    <span className="text-muted-foreground">
                      <GoodsSize goods={goods} />
                      {goods.massKg !== null && `, ${formatMass(goods.massKg, units, language)}`}
                    </span>
                  </span>
                  <Input
                    inputMode="numeric"
                    autoComplete="off"
                    placeholder="0"
                    aria-label={t("pick.pieces", { name: goods.designation })}
                    aria-invalid={read(id) === "wrong" || undefined}
                    aria-describedby={read(id) === "wrong" ? errorId : undefined}
                    className="w-20 shrink-0 text-right"
                    value={pieces[id] ?? ""}
                    onChange={(event) => {
                      setPieces({ ...pieces, [id]: event.target.value });
                    }}
                  />
                </li>
              ))}
            </ul>
          );
        }}
      </LoadedContent>
      {question}
    </Dialog>
  );
}
