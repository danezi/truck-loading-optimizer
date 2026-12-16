/** Names of axles on the screen. */
import type { TFunction } from "i18next";

import { capitalised } from "../../lib/utils";
import type { AxleFigure } from "./model";

/**
 * Name of an axle, kingpin or coupling; says so when it belongs to the tractor.
 *
 * @param axle - The server's figure.
 * @param t - Translates.
 * @param language - Language of the app.
 * @returns The name, e.g. "Tractor: drive".
 */
export function axleName(axle: AxleFigure, t: TFunction, language: string): string {
  return axle.tractor
    ? t("details.tractor", { label: axle.label })
    : capitalised(axle.label, language);
}
