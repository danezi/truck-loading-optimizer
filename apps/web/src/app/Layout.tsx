import type { ReactNode } from "react";
import { Outlet } from "react-router";

import { Notice } from "./Notice";
import { MAIN_ID } from "./shell-context";
import { TopBar } from "./TopBar";

/**
 * Frame of the ordinary pages: top bar, a centred page, and the decision-support notice.
 *
 * @param props - The page.
 * @returns The frame around it.
 */
export function PageFrame({ children }: { children: ReactNode }) {
  return (
    <div className="studio-backdrop flex min-h-dvh flex-col gap-4 bg-fixed p-4">
      <TopBar />
      <main
        id={MAIN_ID}
        tabIndex={-1}
        className="mx-auto w-full max-w-5xl flex-1 py-4 outline-none"
      >
        {children}
      </main>
      <Notice />
    </div>
  );
}

/**
 * Layout of the ordinary pages.
 *
 * @returns The frame around the current page.
 */
export function Layout() {
  return (
    <PageFrame>
      <Outlet />
    </PageFrame>
  );
}
