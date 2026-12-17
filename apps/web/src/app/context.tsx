/**
 * The app's services, provided once at the root so that components and tests can swap them:
 * the stores and the API client.
 */
import { createContext, use, type ReactNode } from "react";
import { useStore } from "zustand";

import type { ApiClient } from "../api/client";
import type { Preferences, PreferencesStore } from "../stores/preferences";
import type { Session, SessionStore } from "../stores/session";
import type { Workspace, WorkspaceStore } from "../stores/workspace";

/** Services available to every component. */
export interface Services {
  /** The preferences store. */
  preferences: PreferencesStore;
  /** Arrangement of the plan workspace. */
  workspace: WorkspaceStore;
  /** Who is signed in. */
  session: SessionStore;
  /** The typed API client. */
  api: ApiClient;
}

const ServicesContext = createContext<Services | null>(null);

/**
 * Provide the app's services.
 *
 * @param props - The services and the children that use them.
 * @returns The provider.
 */
export function ServicesProvider({
  services,
  children,
}: {
  services: Services;
  children: ReactNode;
}) {
  return <ServicesContext value={services}>{children}</ServicesContext>;
}

/**
 * The app's services.
 *
 * @returns The services of the nearest provider.
 * @throws {Error} If no {@link ServicesProvider} is above the component.
 */
export function useServices(): Services {
  const services = use(ServicesContext);
  if (services === null) {
    throw new Error("useServices needs a ServicesProvider above it");
  }
  return services;
}

/**
 * Select a value from the preferences.
 *
 * @param selector - Picks the value, e.g. `(p) => p.units`.
 * @returns The selected value; the component re-renders when it changes.
 */
export function usePreferences<T>(selector: (preferences: Preferences) => T): T {
  return useStore(useServices().preferences, selector);
}

/**
 * Select a value from the workspace arrangement.
 *
 * @param selector - Picks the value, e.g. `(w) => w.left.open`.
 * @returns The selected value; the component re-renders when it changes.
 */
export function useWorkspace<T>(selector: (workspace: Workspace) => T): T {
  return useStore(useServices().workspace, selector);
}

/**
 * Select a value from the session.
 *
 * @param selector - Picks the value, e.g. `(s) => s.status`.
 * @returns The selected value; the component re-renders when it changes.
 */
export function useSession<T>(selector: (session: Session) => T): T {
  return useStore(useServices().session, selector);
}
