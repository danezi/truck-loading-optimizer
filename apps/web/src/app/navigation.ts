/** The pages of the main navigation; top bar and command palette show the same ones. */
import {
  ClipboardList,
  Container,
  Layers,
  Package,
  Settings,
  KeyRound,
  type LucideIcon,
} from "lucide-react";

import { DATA_READERS, may, PLAN_WRITERS } from "../lib/permissions";
import type { Session } from "../stores/session";

/** One page of the navigation. */
export interface NavEntry {
  /** Address. */
  to: string;
  /** Icon, shown alone where room is short. */
  icon: LucideIcon;
  /** Key of its name under `nav`. */
  name: "plans" | "rent" | "lists" | "fleet" | "articles" | "settings";
}

const PLANS: NavEntry = { to: "/", icon: Layers, name: "plans" };
// Which van takes my things (LO-02): asking computes plans, so it needs the right to plan.
const RENT: NavEntry = { to: "/rent", icon: KeyRound, name: "rent" };
const DATA: readonly NavEntry[] = [
  { to: "/lists", icon: ClipboardList, name: "lists" },
  { to: "/fleet", icon: Container, name: "fleet" },
  { to: "/articles", icon: Package, name: "articles" },
];
const SETTINGS: NavEntry = { to: "/settings", icon: Settings, name: "settings" };

/**
 * The pages a user can open.
 *
 * @param session - The session.
 * @param session.status - Whether somebody is signed in.
 * @param session.account - Who, with their roles.
 * @returns The pages in order; only the settings when nobody is signed in.
 */
export function navigation({
  status,
  account,
}: Pick<Session, "status" | "account">): readonly NavEntry[] {
  if (status !== "signedIn") {
    return [SETTINGS];
  }
  return [
    PLANS,
    ...(may(account, PLAN_WRITERS) ? [RENT] : []),
    ...(may(account, DATA_READERS) ? DATA : []),
    SETTINGS,
  ];
}
