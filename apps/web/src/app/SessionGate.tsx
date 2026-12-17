import { useQueryClient } from "@tanstack/react-query";
import { Activity, useEffect } from "react";
import { Outlet, useLocation, useNavigate } from "react-router";

import { useLeaveGuard } from "../components/form";
import { useServices, useSession } from "./context";
import { PageFrame } from "./Layout";
import { revoke } from "./revoke";
import { SignIn } from "./SignIn";

/**
 * Shows the pages behind it only to a signed-in user; others sign in at the same address
 * (ADR-0038).
 *
 * When a session ends the page is hidden, not removed: after signing in again the user finds their
 * entries as they left them. Another user gets a fresh page.
 *
 * @returns The page or the sign-in form.
 */
export function SessionGate() {
  const status = useSession((s) => s.status);
  const user = useSession((s) => s.account?.userId);
  useSessionEnd();
  return (
    <>
      {status !== "signedIn" && (
        <PageFrame>
          {/* Another form each time: nobody finds the name of the one before in it. */}
          <SignIn key={status} />
          {status === "expired" && <HiddenEntries />}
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

/** The longest time a timer can wait (ms). */
const LONGEST_TIMER_MS = 2 ** 31 - 1;

// Ends the session on the screen when its time is over, also when nobody touches the device: a
// tablet left in the loading bay shows no data all night (T30).
function useSessionEnd() {
  const { session } = useServices();
  const token = useSession((s) => s.token);
  const endsAt = useSession((s) => s.endsAt);
  useEffect(() => {
    if (token === null || endsAt === null) {
      return;
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    const check = () => {
      clearTimeout(timer);
      const left = endsAt - Date.now();
      if (left <= 0) {
        session.getState().expire(token);
      } else {
        // Again and again: a timer may go off a little early, and cannot wait for a month.
        timer = setTimeout(check, Math.min(left, LONGEST_TIMER_MS));
      }
    };
    check();
    // Timers stand still while a device sleeps.
    document.addEventListener("visibilitychange", check);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [session, token, endsAt]);
}

// Asks before the entries behind the sign-in form are lost: a hidden page cannot do it itself.
function HiddenEntries() {
  const { key } = useLocation();
  const unsavedAt = useSession((s) => s.unsavedAt);
  return useLeaveGuard(unsavedAt === key).dialog;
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
      void revoke(api, token);
    }
    void navigate("/", { replace: true });
  }, [api, session, queryClient, navigate]);
  return null;
}
