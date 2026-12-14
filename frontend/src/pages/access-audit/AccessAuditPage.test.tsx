import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import AccessAuditPage from "./index";

vi.mock("@/lib/api", () => ({
  apiClient: {
    get: vi.fn(async () => [
      {
        id: "ev-1",
        event: "login_accepted",
        actor: "marcelodarck",
        created_at: "2026-12-14T15:00:00Z",
        details: { ip_address: "203.0.113.10", user_agent: "Mozilla/5.0" },
      },
    ]),
  },
}));

describe("AccessAuditPage", () => {
  it("loads and displays access audit events immediately without an expand toggle", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AccessAuditPage />
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByText("marcelodarck")).toBeInTheDocument());
    expect(screen.getByText("203.0.113.10")).toBeInTheDocument();
  });
});
