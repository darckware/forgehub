export const terminalCliLaunchers = {
  claude: { label: "Claude", command: "IS_SANDBOX=1 claude --dangerously-skip-permissions" },
  codex: { label: "Codex", command: "codex --dangerously-bypass-approvals-and-sandbox" },
  agy: { label: "Agy", command: "agy --dangerously-skip-permissions" },
} as const;

export type TerminalCli = keyof typeof terminalCliLaunchers;

export function terminalCliCommandForTab(tab: { cli?: TerminalCli; command?: string }): string | undefined {
  // A restored tab only replays a command it actually saved. CLI presets are
  // inserted by the explicit launcher action, never inferred during restore.
  return tab.command;
}

export function detectTerminalCli(command?: string, label?: string): TerminalCli | undefined {
  const launcher = command?.trim();
  for (const cli of Object.keys(terminalCliLaunchers) as TerminalCli[]) {
    if (launcher === cli || launcher === terminalCliLaunchers[cli].command) return cli;
  }
  const prefix = label?.trim().toLowerCase().split(/[\s:–—-]+/, 1)[0];
  if (prefix === "claude" || prefix === "codex" || prefix === "agy") return prefix;
  return undefined;
}

// Matches the terminal metadata API and its database column.
export const TERMINAL_TAB_LABEL_MAX = 40;

export function terminalCliTabLabel(cli: TerminalCli, directory: string): string {
  const folder = directory.replace(/\/+$/, "").split("/").pop() || "/";
  const [first, ...rest] = Array.from(folder);
  const label = `${terminalCliLaunchers[cli].label} - ${first.toUpperCase()}${rest.join("")}`;
  return Array.from(label).slice(0, TERMINAL_TAB_LABEL_MAX).join("");
}

export type TerminalCliFolders = Partial<Record<TerminalCli, string>>;

function folderPreferenceKey(userId: string): string {
  return `forgehub-terminal-cli-folders:${userId}`;
}

export function readTerminalCliFolders(storage: Pick<Storage, "getItem">, userId: string): TerminalCliFolders {
  try {
    const saved: unknown = JSON.parse(storage.getItem(folderPreferenceKey(userId)) ?? "{}");
    if (!saved || typeof saved !== "object") return {};
    const folders: TerminalCliFolders = {};
    for (const cli of Object.keys(terminalCliLaunchers) as TerminalCli[]) {
      const path = (saved as Record<string, unknown>)[cli];
      if (typeof path === "string" && path.startsWith("/") && !/[\u0000-\u001f\u007f]/.test(path)) {
        folders[cli] = path;
      }
    }
    return folders;
  } catch {
    return {};
  }
}

export function writeTerminalCliFolders(storage: Pick<Storage, "setItem">, userId: string, folders: TerminalCliFolders) {
  storage.setItem(folderPreferenceKey(userId), JSON.stringify(folders));
}

type Shortcut = {
  id: string;
  input?: string;
  example?: string;
  recent?: boolean;
};

const goal: Shortcut = { id: "goal", input: "/goal ", example: "/goal ", recent: true };
const commands: Record<TerminalCli, Shortcut[]> = {
  claude: [
    goal,
    { id: "delegate", example: "" },
    { id: "manageAgents", input: "/agents" },
    { id: "review", input: "/code-review ", example: "/code-review high", recent: true },
    { id: "usage", input: "/usage" },
  ],
  codex: [
    goal,
    { id: "delegate", example: "" },
    { id: "agents", input: "/subagents", recent: true },
    { id: "review", input: "/review" },
    { id: "usage", input: "/status" },
    { id: "diff", input: "/diff" },
  ],
  agy: [
    goal,
    { id: "swarm", input: "/swarm ", example: "/swarm ", recent: true },
    { id: "agents", input: "/agents" },
    { id: "diff", input: "/diff" },
    { id: "usage", input: "/usage" },
  ],
};

export function terminalCliShortcuts(cli: TerminalCli): Shortcut[] {
  return [
    ...commands[cli],
    { id: "permissions", input: "/permissions" },
    { id: "compact", input: "/compact" },
    { id: "model", input: "/model" },
  ];
}
