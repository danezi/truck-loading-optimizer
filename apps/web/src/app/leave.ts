/**
 * Leave the app for another site in this tab (the company's identity provider, ADR-0054).
 *
 * One small module, so that tests can replace it: jsdom cannot navigate.
 *
 * @param url - The address to open.
 */
export function leaveTo(url: string): void {
  window.location.assign(url);
}
