export const terminalCliLaunchers = {
  claude: { label: "Claude", command: "claude --permission-mode auto" },
  codex: { label: "Codex", command: "codex --sandbox workspace-write --ask-for-approval never" },
  agy: { label: "Agy", command: "agy --sandbox --mode auto" },
} as const;

export type TerminalCli = keyof typeof terminalCliLaunchers;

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
