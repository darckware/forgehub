import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import McpPage from "./index";

vi.mock("@/hooks/useAgent", () => ({
  useAgentsMcpOverview: () => ({
    data: {
      agents: [
        {
          agent_id: "ag-1",
          agent_name: "Athos",
          runtime_type: "hermes",
          supported: true,
          servers: [{ name: "forgehub", enabled: true }],
          error: null,
        },
        {
          agent_id: "ag-2",
          agent_name: "Dartan",
          runtime_type: "agy",
          supported: true,
          servers: [{ name: "forgehub", enabled: true }, { name: "coreti", enabled: false }],
          error: null,
        },
      ],
    },
    isLoading: false,
    isError: false,
    error: null,
    isFetching: false,
    refetch: vi.fn(),
  }),
  useSyncAgentRuntimes: () => ({
    mutate: vi.fn(),
    isPending: false,
    isError: false,
    isSuccess: false,
    data: null,
    error: null,
  }),
}));

vi.mock("@/components/mcp/McpServerManager", () => ({
  McpServerManager: () => <div>MCP Manager</div>,
}));

describe("McpPage tabs", () => {
  it("switches between Cobertura por aplicação and Por agente tabs", () => {
    render(
      <MemoryRouter>
        <McpPage />
      </MemoryRouter>
    );

    const coverageTab = screen.getByRole("tab", { name: /Cobertura por aplicação/i });
    const byAgentTab = screen.getByRole("tab", { name: /mcp\.page\.byAgentTitle/i });

    expect(coverageTab).toHaveAttribute("aria-selected", "true");
    expect(byAgentTab).toHaveAttribute("aria-selected", "false");
    expect(screen.getByText("forgehub")).toBeInTheDocument();
    expect(screen.getByText("coreti")).toBeInTheDocument();

    fireEvent.click(byAgentTab);
    expect(coverageTab).toHaveAttribute("aria-selected", "false");
    expect(byAgentTab).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Athos")).toBeInTheDocument();
    expect(screen.getByText("Dartan")).toBeInTheDocument();
    expect(screen.queryByText("coreti")).not.toBeInTheDocument();
    expect(screen.getByText("Exibindo 1–2 de 2 registros")).toBeInTheDocument();
  });
});
