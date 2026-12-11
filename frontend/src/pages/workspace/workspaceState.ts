import { z } from "zod";
import type { TerminalCli } from "@/lib/terminalCli";

export const WORKSPACE_STORAGE_VERSION = 1;
export const WORKSPACE_STORAGE_KEYS = {
  version: "forgehub-workspace-state-version",
  tabs: "forgehub-workspace-tabs",
  activeTab: "forgehub-workspace-active-tab",
  viewMode: "forgehub-workspace-view-mode",
  workingDir: "forgehub-workspace-working-dir",
} as const;

export type WorkspaceViewMode = "conversas" | "canais";

export type WebAppTarget =
  | { mode: "product"; id: string }
  | { mode: "app"; id: string }
  | { mode: "url" };

/** An SSH inventory server a tab is bound to: an SSH terminal tab records
 * the server it connects to, and an Explorer tab opened from it browses that
 * server (2026-09-27). `home` is where that Explorer starts. */
export interface TabServer {
  id: string;
  name: string;
  home: string;
}

export type WorkspaceTab =
  | {
      kind: "chat";
      id: string;
      agentId: string;
      historyCollapsed?: boolean;
      artifactsOpen?: boolean;
      composerText?: string;
      sessionId?: string;
    }
  | { kind: "terminal"; id: string; label: string; command?: string; cwd?: string; server?: TabServer; cli?: TerminalCli }
  | { kind: "telegram"; id: string; agentId: string }
  | { kind: "web"; id: string; label: string; url: string; target?: WebAppTarget }
  | { kind: "explorer"; id: string; label: string; path: string; server?: TabServer };

const nonEmptyString = z.string().trim().min(1);
const webTargetSchema = z.discriminatedUnion("mode", [
  z.object({ mode: z.literal("product"), id: nonEmptyString }),
  z.object({ mode: z.literal("app"), id: nonEmptyString }),
  z.object({ mode: z.literal("url") }),
]);
const tabServerSchema = z.object({ id: nonEmptyString, name: nonEmptyString, home: nonEmptyString });
const workspaceTabSchema = z.discriminatedUnion("kind", [
  z.object({
    kind: z.literal("chat"),
    id: nonEmptyString,
    agentId: nonEmptyString,
    historyCollapsed: z.boolean().optional(),
    artifactsOpen: z.boolean().optional(),
    composerText: z.string().optional(),
    sessionId: nonEmptyString.optional(),
  }),
  z.object({
    kind: z.literal("terminal"),
    id: nonEmptyString,
    label: nonEmptyString,
    command: z.string().optional(),
    cli: z.enum(["claude", "codex", "agy"]).optional(),
    cwd: nonEmptyString.optional(),
    server: tabServerSchema.optional(),
  }),
  z.object({
    kind: z.literal("telegram"),
    id: nonEmptyString,
    agentId: nonEmptyString,
  }),
  z.object({
    kind: z.literal("web"),
    id: nonEmptyString,
    label: nonEmptyString,
    url: nonEmptyString,
    target: webTargetSchema.optional(),
  }),
  z.object({
    kind: z.literal("explorer"),
    id: nonEmptyString,
    label: nonEmptyString,
    path: nonEmptyString,
    server: tabServerSchema.optional(),
  }),
]);
const workspaceTabsSchema = z.array(workspaceTabSchema);

interface StorageReader {
  getItem(key: string): string | null;
}

export interface RestoredWorkspaceState {
  tabs: WorkspaceTab[];
  activeTabId: string;
  viewMode: WorkspaceViewMode;
  workingDir?: string;
}

export function repairActiveTabId(tabs: WorkspaceTab[], requestedId: string): string {
  return tabs.some((tab) => tab.id === requestedId) ? requestedId : tabs[0]?.id ?? "";
}

export function restoreWorkspaceState(storage: StorageReader): RestoredWorkspaceState {
  const storedMode = storage.getItem(WORKSPACE_STORAGE_KEYS.viewMode);
  const viewMode: WorkspaceViewMode = storedMode === "canais" || storedMode === "conversas" ? storedMode : "conversas";

  let tabs: WorkspaceTab[] = [];
  const rawTabs = storage.getItem(WORKSPACE_STORAGE_KEYS.tabs);
  if (rawTabs) {
    try {
      const parsed = workspaceTabsSchema.safeParse(JSON.parse(rawTabs));
      if (parsed.success) tabs = parsed.data;
    } catch {
      // A corrupt local cache must never prevent the Workspace from loading.
    }
  }

  const requestedActiveTab = storage.getItem(WORKSPACE_STORAGE_KEYS.activeTab) ?? "";
  return {
    tabs,
    activeTabId: repairActiveTabId(tabs, requestedActiveTab),
    viewMode,
    workingDir: undefined,
  };
}

/** Where an Explorer on this server starts: root's home is /root, everyone
 * else's the conventional /home/<user>. */
export function serverHome(remoteUser: string): string {
  return remoteUser === "root" ? "/root" : `/home/${remoteUser}`;
}

/** The Explorer tab the toolbar button should focus or open, given the tab
 * in use: an SSH terminal's server, otherwise the VPS (`undefined`). An
 * Explorer tab already in use stays where it is. */
export function explorerServerFor(tabs: WorkspaceTab[], activeTabId: string): TabServer | undefined | "stay" {
  const active = tabs.find((tab) => tab.id === activeTabId);
  if (active?.kind === "explorer") return "stay";
  return active?.kind === "terminal" ? active.server : undefined;
}
