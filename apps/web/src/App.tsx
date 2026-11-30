import { heading } from "./about";

/** Root component of the web app (Phase 0 placeholder). */
export function App() {
  return (
    <main>
      <h1>{heading("planner")}</h1>
      <p>Load plans are decision support only and must be validated by a trained person.</p>
    </main>
  );
}
