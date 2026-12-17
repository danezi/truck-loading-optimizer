import { useQueryClient } from "@tanstack/react-query";
import { Activity, useEffect } from "react";
import { Outlet, useNavigate } from "react-router";

import { useServices, useSession } from "./context";
import { PageFrame } from "./Layout";
import { SignIn } from "./SignIn";

/**
 * Shows the pages behind it only to a signed-in user; others sign in at the same address
 * (ADR-0038).
 *
 * When the server ends a session the page is hidden, not removed: after signing in again the user
 * finds their entries as they left them. Another user gets a fresh page.
 *
 * @returns The page or the sign-in form.
 */
export function SessionGate() {
  const status = useSession((s) => s.status);
  const user = useSession((s) => s.account?.userId);
  return (
    <>
      {status !== "signedIn" && (
        <PageFrame>
          <SignIn />
        </PageFrame>
      )}
      {status !== "signedOut" && (
        <Activity key={user} mode={status === "signedIn" ? "visible" : "hidden"}>
          <Outlet />
        </Activity>
      )}
    </>
  );
}

/**
 * Signs out. An address of its own, so that leaving unsaved entries asks first like any other link.
 *
 * @returns Nothing; the start page follows with the sign-in form.
 */
export function SignOut() {
  const { api, session } = useServices();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  useEffect(() => {
    const { token, end } = session.getState();
    end();
    queryClient.clear();
    if (token !== null) {
      // Without an answer the server ends the session by itself after eight hours at the latest;
      // this device has forgotten the token either way.
      api
        .POST("/v1/auth/logout", { headers: { Authorization: `Bearer ${token}` } })
        .catch(() => undefined);
    }
    void navigate("/", { replace: true });
  }, [api, session, queryClient, navigate]);
  return null;
}
