import { Outlet } from "react-router";

import { Notice } from "./Notice";
import { MAIN_ID } from "./shell-context";
import { TopBar } from "./TopBar";

/**
 * Layout of the ordinary pages: top bar, a centred page, and the decision-support notice.
 *
 * @returns The layout around the current page.
 */
export function Layout() {
  return (
    <div className="studio-backdrop flex min-h-dvh flex-col gap-4 bg-fixed p-4">
      <TopBar />
      <main
        id={MAIN_ID}
        tabIndex={-1}
        className="mx-auto w-full max-w-5xl flex-1 py-4 outline-none"
      >
        <Outlet />
      </main>
      <Notice />
    </div>
  );
}
