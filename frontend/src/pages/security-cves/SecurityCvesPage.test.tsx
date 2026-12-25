import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "@/store/authStore";
import SecurityCvesPage from "./index";

const triggerSyncMutate = vi.fn();

vi.mock("@/hooks/useSecurityCves", () => ({
  useSecurityOverview: () => ({
    data: {
      total_repos: 10,
      enabled_repos: 10,
      clean_repos: 9,
      affected_repos: 1,
      error_repos: 0,
      open_total: 2,
      critical_open: 1,
      high_open: 1,
      medium_open: 0,
      low_open: 0,
      fixed_total: 12,
      dismissed_total: 0,
      last_sync_at: "2026-12-25T20:00:00Z",
      auto_sync_enabled: true,
      sync_interval_hours: 168,
      vault_secret_name: "GITHUB_DEPENDABOT_TOKEN",
      last_test_ok: true,
    },
    isLoading: false,
  }),
  useSecurityRepos: () => ({
    data: [
      {
        id: "repo-site",
        project_id: null,
        owner: "darckware",
        repo: "darckware",
        full_name: "darckware/darckware",
        display_name: "Site Darckware & Plataforma",
        category: "site",
        visibility: "private",
        enabled: true,
        last_synced_at: "2026-12-25T20:00:00Z",
        last_sync_status: "ok",
        last_error: null,
        open_count: 0,
        critical_count: 0,
        high_count: 0,
        medium_count: 0,
        low_count: 0,
        fixed_count: 10,
        dismissed_count: 0,
        github_dependabot_url: "https://github.com/darckware/darckware/security/dependabot",
      },
      {
        id: "repo-coreti",
        project_id: null,
        owner: "darckware",
        repo: "coreti",
        full_name: "darckware/coreti",
        display_name: "CoreTI Platform",
        category: "product",
        visibility: "private",
        enabled: true,
        last_synced_at: "2026-12-25T20:00:00Z",
        last_sync_status: "ok",
        last_error: null,
        open_count: 2,
        critical_count: 1,
        high_count: 1,
        medium_count: 0,
        low_count: 0,
        fixed_count: 2,
        dismissed_count: 0,
        github_dependabot_url: "https://github.com/darckware/coreti/security/dependabot",
      },
    ],
    isLoading: false,
  }),
  useSecurityAlerts: () => ({
    data: {
      items: [
        {
          id: "alert-1",
          repo_id: "repo-coreti",
          repo_full_name: "darckware/coreti",
          repo_display_name: "CoreTI Platform",
          repo_category: "product",
          github_alert_number: 42,
          state: "open",
          severity: "critical",
          cve_id: "CVE-2026-99999",
          ghsa_id: "GHSA-test-1234",
          package_name: "next",
          ecosystem: "npm",
          manifest_path: "web/package-lock.json",
          vulnerable_range: "< 15.5.29",
          patched_version: "15.5.29",
          cvss_score: 9.8,
          summary: "Critical advisory",
          html_url: "https://github.com/darckware/coreti/security/dependabot/42",
          first_detected_at: "2026-12-25T18:00:00Z",
          fixed_at: null,
          dismissed_at: null,
          last_seen_at: "2026-12-25T20:00:00Z",
        },
      ],
      total: 1,
      limit: 100,
      offset: 0,
    },
    isLoading: false,
  }),
  useSecuritySyncRuns: () => ({ data: [] }),
  useSecurityConfig: () => ({
    data: {
      vault_secret_name: "GITHUB_DEPENDABOT_TOKEN",
      github_org: "darckware",
      auto_sync_enabled: true,
      sync_interval_hours: 168,
      notify_on_critical_high: true,
      last_sync_at: "2026-12-25T20:00:00Z",
      last_auto_sync_at: null,
      last_test_at: null,
      last_test_ok: true,
      last_test_message: "Conectado via forgevault",
    },
  }),
  useTriggerSecuritySync: () => ({ mutate: triggerSyncMutate, isPending: false, isError: false }),
  useTriggerRepoSync: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCreateSecurityRepo: () => ({ mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false, isError: false }),
  useUpdateSecurityRepo: () => ({ mutate: vi.fn(), isPending: false }),
  useDeleteSecurityRepo: () => ({ mutate: vi.fn(), isPending: false }),
  useDiscoverSecurityRepos: () => ({ mutate: vi.fn(), isPending: false, isError: false, data: undefined }),
  useUpdateSecurityConfig: () => ({ mutate: vi.fn(), isPending: false }),
  useSaveVaultToken: () => ({ mutateAsync: vi.fn(), isPending: false, isError: false }),
  useTestSecurityConnection: () => ({ mutate: vi.fn(), isPending: false, data: undefined }),
}));

describe("SecurityCvesPage", () => {
  beforeEach(() => {
    triggerSyncMutate.mockClear();
    useAuthStore.getState().setAuth(
      "token",
      {
        id: "u1",
        username: "marcelo",
        email: "marcelo@darckware.net",
        full_name: "Marcelo",
        avatar_data_url: null,
        totp_enabled: false,
        is_active: true,
        is_admin: true,
        profile_id: null,
        ui_language: "pt-BR",
      },
      {},
    );
  });

  it("renders Darckware site, monitored apps, ForgeVault badge, and triggers sync", () => {
    render(
      <MemoryRouter>
        <QueryClientProvider client={new QueryClient()}>
          <SecurityCvesPage />
        </QueryClientProvider>
      </MemoryRouter>,
    );

    expect(screen.getByText("CVEs & Dependabot")).toBeInTheDocument();
    expect(screen.getByText("Site Darckware & Plataforma")).toBeInTheDocument();
    expect(screen.getByText("CoreTI Platform")).toBeInTheDocument();
    expect(screen.getByText("GITHUB_DEPENDABOT_TOKEN")).toBeInTheDocument();
    expect(screen.getByText("Semanal (7d)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Sincronizar GitHub agora/i }));
    expect(triggerSyncMutate).toHaveBeenCalledTimes(1);
  });
});
