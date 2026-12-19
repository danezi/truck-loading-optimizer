import type { ReactNode } from "react";
import { Outlet, useLocation } from "react-router";

import { Notice } from "./Notice";
import { MAIN_ID } from "./shell-context";
import { TopBar } from "./TopBar";

/**
 * Frame of the ordinary pages: top bar, a centred page, and the decision-support notice.
 *
 * @param props - The page, and whether it belongs to the rental flow for private users.
 * @returns The frame around it.
 */
export function PageFrame({ children, rental = false }: { children: ReactNode; rental?: boolean }) {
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
      <Notice rental={rental} />
    </div>
  );
}

/**
 * Layout of the ordinary pages.
 *
 * @returns The frame around the current page.
 */
export function Layout() {
  const { pathname } = useLocation();
  return (
    <PageFrame rental={pathname === "/rent" || pathname.startsWith("/rent/")}>
      <Outlet />
    </PageFrame>
  );
}
