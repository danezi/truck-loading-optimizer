import { heading } from "./about";

/**
 * Root component of the web app (Phase 0 placeholder).
 *
 * @returns The page content with the product heading and the decision-support notice.
 */
export function App() {
  return (
    <main>
      <h1>{heading("planner")}</h1>
      <p>Load plans are decision support only and must be validated by a trained person.</p>
    </main>
  );
}
