import {
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  type LucideIcon,
} from "lucide-react";
import { useId, useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../components/ui/button";
import { ResizeHandle } from "../components/ui/resize-handle";
import { Tabs } from "../components/ui/tabs";
import { Tooltip } from "../components/ui/tooltip";
import { cn } from "../lib/utils";
import { PANEL_WIDTH, type PanelSide } from "../stores/workspace";
import { shortcutText, useCommands, type Command, type Shortcut } from "./commands";
import { useWorkspace } from "./context";
import { useMediaQuery, useWindowWidth, WORKSPACE_QUERY } from "./media";
import { Notice } from "./Notice";
import { MAIN_ID } from "./shell-context";
import { TopBar } from "./TopBar";

// The same keys as the side bars of common editors.
const SHORTCUTS: Readonly<Record<PanelSide, Shortcut>> = {
  left: { key: "b" },
  right: { key: "b", alt: true },
};

const ICONS: Readonly<Record<PanelSide, { open: LucideIcon; closed: LucideIcon }>> = {
  left: { open: PanelLeftClose, closed: PanelLeftOpen },
  right: { open: PanelRightClose, closed: PanelRightOpen },
};

// Neither panel may take more than this share of the window: the view in the middle stays usable.
const PANEL_SHARE = 0.32;

type View = "view" | PanelSide;

/** Props of {@link Workspace}. */
export interface WorkspaceProps {
  /** Name of the plan, the page's heading. */
  title: string;
  /** Status next to the name. */
  status?: ReactNode;
  /** Key figures in the top bar. */
  figures?: ReactNode;
  /** A message above everything else, e.g. a refused plan. */
  message?: ReactNode;
  /** The load list; leave it and the inspector out when there is no plan to show. */
  list?: ReactNode;
  /** The inspector. */
  details?: ReactNode;
  /** The view in the middle. */
  children: ReactNode;
}

/**
 * The plan workspace (CLAUDE.md 8c, ADR-0036): top bar with key figures, load list on the left,
 * the view in the middle and the inspector on the right. Both panels can be resized and hidden.
 * On tablets and phones the three parts become tabs.
 *
 * @param props - Title, figures and the content of the three parts.
 * @returns The screen.
 */
export function Workspace(props: WorkspaceProps) {
  const { title, status, figures, message, children } = props;
  const parts = props.list !== undefined && props.details !== undefined;
  const wide = useMediaQuery(WORKSPACE_QUERY);
  const [view, setView] = useState<View>("view");
  usePanelCommands(parts, wide, setView);
  let content: ReactNode;
  if (!parts) {
    content = (
      <main id={MAIN_ID} tabIndex={-1} className="flex flex-1 flex-col outline-none">
        <div className="m-auto w-full max-w-2xl">{children}</div>
      </main>
    );
  } else if (wide) {
    content = <Panels {...props} />;
  } else {
    content = <PartTabs {...props} view={view} onViewChange={setView} />;
  }
  return (
    <div
      className={cn(
        "studio-backdrop flex min-h-dvh flex-col gap-4 bg-fixed p-4",
        wide && "h-dvh min-h-0",
      )}
    >
      <TopBar>
        {/* Below the tools on a narrow bar, between navigation and tools on a wide one. */}
        <div className="order-last flex w-full min-w-0 flex-wrap items-center gap-x-8 gap-y-3 px-2 xl:order-none xl:w-auto xl:flex-1">
          <div className="flex min-w-0 items-center gap-3">
            <h1 className="min-w-0 text-lg font-semibold break-words">{title}</h1>
            {status}
          </div>
          {figures}
        </div>
      </TopBar>
      {message}
      {content}
      <Notice />
    </div>
  );
}

function usePanelCommands(parts: boolean, wide: boolean, setView: (view: View) => void): void {
  const { t } = useTranslation();
  const toggle = useWorkspace((w) => w.toggle);
  const reset = useWorkspace((w) => w.reset);
  const leftOpen = useWorkspace((w) => w.left.open);
  const rightOpen = useWorkspace((w) => w.right.open);
  const commands = useMemo<Command[]>(() => {
    if (!parts) {
      return [];
    }
    const group = t("command.view");
    const show = (side: PanelSide) => () => {
      if (wide) {
        toggle(side);
      } else {
        setView(side);
      }
    };
    return [
      {
        id: "panel.left",
        group,
        label: wide && leftOpen ? t("panel.hideList") : t("panel.showList"),
        shortcut: SHORTCUTS.left,
        run: show("left"),
      },
      {
        id: "panel.right",
        group,
        label: wide && rightOpen ? t("panel.hideDetails") : t("panel.showDetails"),
        shortcut: SHORTCUTS.right,
        run: show("right"),
      },
      ...(wide ? [{ id: "panel.reset", group, label: t("command.resetPanels"), run: reset }] : []),
    ];
  }, [t, parts, wide, leftOpen, rightOpen, toggle, reset, setView]);
  useCommands(commands);
}

const PANEL =
  "shrink-0 self-start max-h-full overflow-y-auto rounded-lg bg-surface p-3 " +
  "text-surface-foreground shadow-panel";

function Panels({ list, details, children }: WorkspaceProps) {
  const { t } = useTranslation();
  const ids = { left: useId(), right: useId() };
  const left = useWorkspace((w) => w.left);
  const right = useWorkspace((w) => w.right);
  const setWidth = useWorkspace((w) => w.setWidth);
  const max = Math.min(PANEL_WIDTH.max, Math.floor(useWindowWidth() * PANEL_SHARE));
  const panel = (side: PanelSide) => {
    const state = side === "left" ? left : right;
    const title = side === "left" ? t("list.title") : t("details.title");
    return state.open ? (
      <aside
        id={ids[side]}
        aria-label={title}
        // A scrollable region must be reachable without a mouse.
        tabIndex={0}
        style={{ width: Math.min(state.width, max) }}
        className={cn("focus-ring", PANEL)}
      >
        <h2 className="px-2 pt-1 pb-3 text-xs font-medium text-muted-foreground">{title}</h2>
        {side === "left" ? list : details}
      </aside>
    ) : null;
  };
  const handle = (side: PanelSide) => {
    const state = side === "left" ? left : right;
    return state.open ? (
      <div
        className={cn(
          "absolute top-1/2 z-10 -translate-y-1/2",
          side === "left" ? "-left-4" : "-right-4",
        )}
      >
        <ResizeHandle
          side={side}
          controls={ids[side]}
          label={side === "left" ? t("panel.listWidth") : t("panel.detailsWidth")}
          width={Math.min(state.width, max)}
          min={PANEL_WIDTH.min}
          max={max}
          onWidthChange={(width) => {
            setWidth(side, width);
          }}
        />
      </div>
    ) : null;
  };
  return (
    <div className="flex min-h-0 flex-1 gap-4">
      {panel("left")}
      <main
        id={MAIN_ID}
        tabIndex={-1}
        className="relative flex min-w-0 flex-1 flex-col outline-none"
      >
        <div className="flex justify-between">
          <PanelToggle side="left" open={left.open} controls={ids.left} />
          <PanelToggle side="right" open={right.open} controls={ids.right} />
        </div>
        {handle("left")}
        {handle("right")}
        {/* Scrolls on low windows, so it must be reachable without a mouse. */}
        <div
          role="group"
          aria-label={t("plan.view")}
          tabIndex={0}
          className="focus-ring flex min-h-0 flex-1 flex-col overflow-y-auto rounded-lg px-8 pb-4"
        >
          {/* Centred by its margins: centring the flex box would cut off the top when it scrolls. */}
          <div className="my-auto">{children}</div>
        </div>
      </main>
      {panel("right")}
    </div>
  );
}

// Always in the same place, so the focus stays on it when its panel comes or goes.
function PanelToggle({
  side,
  open,
  controls,
}: {
  side: PanelSide;
  open: boolean;
  controls: string;
}) {
  const { t } = useTranslation();
  const toggle = useWorkspace((w) => w.toggle);
  const Icon = open ? ICONS[side].open : ICONS[side].closed;
  const label = {
    left: open ? t("panel.hideList") : t("panel.showList"),
    right: open ? t("panel.hideDetails") : t("panel.showDetails"),
  }[side];
  const shortcut = shortcutText(SHORTCUTS[side], t("command.control"), navigator.userAgent);
  return (
    <Tooltip text={`${label} (${shortcut})`}>
      <Button
        variant="ghost"
        size="icon"
        aria-label={label}
        {...(open ? { "aria-controls": controls } : {})}
        onClick={() => {
          toggle(side);
        }}
      >
        <Icon aria-hidden="true" />
      </Button>
    </Tooltip>
  );
}

function PartTabs({
  list,
  details,
  children,
  view,
  onViewChange,
}: WorkspaceProps & { view: View; onViewChange: (view: View) => void }) {
  const { t } = useTranslation();
  const card = (content: ReactNode) => (
    <div className="rounded-lg bg-surface p-3 text-surface-foreground shadow-panel">{content}</div>
  );
  return (
    <main id={MAIN_ID} tabIndex={-1} className="min-w-0 flex-1 outline-none">
      <Tabs
        label={t("plan.parts")}
        value={view}
        onValueChange={(value) => {
          onViewChange(value === "left" || value === "right" ? value : "view");
        }}
        items={[
          { value: "view", label: t("plan.view"), content: children },
          { value: "left", label: t("list.title"), content: card(list) },
          { value: "right", label: t("details.title"), content: card(details) },
        ]}
      />
    </main>
  );
}
