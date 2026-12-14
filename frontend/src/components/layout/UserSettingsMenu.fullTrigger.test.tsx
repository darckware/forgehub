import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ThemeProvider } from "@/lib/theme";
import { UserSettingsMenu } from "./UserSettingsMenu";

vi.mock("@/hooks/useAuth", () => ({
  useUpdateMe: () => ({ mutate: vi.fn(), isPending: false, isError: false }),
  useChangeMyPassword: () => ({ mutate: vi.fn(), isPending: false, isError: false }),
  useSetupTotp: () => ({ mutate: vi.fn(), isPending: false }),
  useEnableTotp: () => ({ mutate: vi.fn(), isPending: false }),
  useDisableTotp: () => ({ mutate: vi.fn(), isPending: false }),
  useClearQueryCacheOnLogout: () => vi.fn(),
}));

describe("UserSettingsMenu full user-block trigger", () => {
  it("opens dropdown when clicking the user's name or role inside the combined button", () => {
    const qc = new QueryClient();
    render(
      <ThemeProvider>
        <QueryClientProvider client={qc}>
          <MemoryRouter>
            <UserSettingsMenu
              collapsed={false}
              stretch={false}
              avatarTrigger
              avatarUrl={null}
              usernameInitial="M"
              displayName="Marcelo Darck"
              roleLabel="Admin"
              isAdmin
            />
          </MemoryRouter>
        </QueryClientProvider>
      </ThemeProvider>,
    );

    const nameEl = screen.getByText("Marcelo Darck");
    const roleEl = screen.getByText("Admin");
    expect(nameEl.closest("button")).not.toBeNull();
    expect(roleEl.closest("button")).toBe(nameEl.closest("button"));

    // Clicking on the role opens the dropdown menu
    fireEvent.click(roleEl);
    expect(screen.getByRole("button", { name: "Sair" })).toBeInTheDocument();
  });
});
