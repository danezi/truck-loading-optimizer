/**
 * Project identity shared by the web app.
 *
 * Placeholder module of the Phase 0 skeleton; the real app foundation is plan step P1.34.
 */

/** Product name shown in the UI. */
export const PROJECT_NAME = "Truck Loading Optimizer";

/**
 * Build the page heading for a component of the product.
 *
 * @param component - Name of the component, e.g. `"planner"`. Must not be blank.
 * @returns The heading text, e.g. `"Truck Loading Optimizer · planner"`.
 * @throws {RangeError} If `component` is empty or only whitespace.
 */
export function heading(component: string): string {
  const name = component.trim();
  if (name === "") {
    throw new RangeError("component must not be blank");
  }
  return `${PROJECT_NAME} · ${name}`;
}
