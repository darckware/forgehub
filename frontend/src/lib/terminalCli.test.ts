import { describe, expect, it } from "vitest";
import { terminalCliCommandForTab, terminalCliLaunchers } from "./terminalCli";

describe("terminal CLI launchers", () => {
  it("starts Claude, Codex, and Agy with full-access permissions", () => {
    expect(terminalCliLaunchers).toMatchObject({
      claude: { command: "IS_SANDBOX=1 claude --dangerously-skip-permissions" },
      codex: { command: "codex --dangerously-bypass-approvals-and-sandbox" },
      agy: { command: "agy --dangerously-skip-permissions" },
    });
  });

  it("preserves a saved command when restoring an existing CLI tab", () => {
    expect(terminalCliCommandForTab({ cli: "claude", command: "claude --permission-mode auto" })).toBe("claude --permission-mode auto");
    expect(terminalCliCommandForTab({ cli: "codex", command: "codex --sandbox workspace-write --ask-for-approval never" }))
      .toBe("codex --sandbox workspace-write --ask-for-approval never");
    expect(terminalCliCommandForTab({ cli: "agy", command: "agy --sandbox --mode auto" })).toBe("agy --sandbox --mode auto");
  });

  it("restores an incomplete CLI tab as a shell instead of inferring a launcher", () => {
    expect(terminalCliCommandForTab({ cli: "codex" })).toBeUndefined();
  });
});
