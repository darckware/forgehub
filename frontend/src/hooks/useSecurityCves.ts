import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/api";

export interface SecurityOverview {
  total_repos: number;
  enabled_repos: number;
  clean_repos: number;
  affected_repos: number;
  error_repos: number;
  open_total: number;
  critical_open: number;
  high_open: number;
  medium_open: number;
  low_open: number;
  fixed_total: number;
  dismissed_total: number;
  last_sync_at: string | null;
  auto_sync_enabled: boolean;
  sync_interval_hours: number;
  vault_secret_name: string;
  last_test_ok: boolean | null;
}

export interface MonitoredRepo {
  id: string;
  project_id: string | null;
  owner: string;
  repo: string;
  full_name: string;
  display_name: string;
  category: "site" | "platform" | "product" | "client" | "other";
  visibility: "private" | "public" | "unknown";
  enabled: boolean;
  last_synced_at: string | null;
  last_sync_status: "never" | "ok" | "error";
  last_error: string | null;
  open_count: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  fixed_count: number;
  dismissed_count: number;
  github_dependabot_url: string;
}

export interface SecurityAlert {
  id: string;
  repo_id: string;
  repo_full_name: string;
  repo_display_name: string;
  repo_category: string;
  github_alert_number: number;
  state: "open" | "fixed" | "dismissed" | "auto_dismissed";
  severity: "critical" | "high" | "medium" | "low";
  cve_id: string | null;
  ghsa_id: string | null;
  package_name: string;
  ecosystem: string;
  manifest_path: string | null;
  vulnerable_range: string | null;
  patched_version: string | null;
  cvss_score: number | null;
  summary: string | null;
  html_url: string | null;
  first_detected_at: string | null;
  fixed_at: string | null;
  dismissed_at: string | null;
  last_seen_at: string;
}

export interface SecurityAlertsPage {
  items: SecurityAlert[];
  total: number;
  limit: number;
  offset: number;
}

export interface SecuritySyncRun {
  id: string;
  trigger: "manual" | "scheduled" | "repo";
  triggered_by: string | null;
  status: "running" | "completed" | "partial" | "failed";
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  repos_synced: number;
  repos_failed: number;
  alerts_total_open: number;
  new_alerts_count: number;
  fixed_alerts_count: number;
  error_summary: string | null;
}

export interface SecurityCveConfig {
  vault_secret_name: string;
  github_org: string;
  auto_sync_enabled: boolean;
  sync_interval_hours: number;
  notify_on_critical_high: boolean;
  last_sync_at: string | null;
  last_auto_sync_at: string | null;
  last_test_at: string | null;
  last_test_ok: boolean | null;
  last_test_message: string | null;
}

export interface DiscoveredRepo {
  owner: string;
  repo: string;
  full_name: string;
  visibility: "private" | "public";
  description: string;
  html_url: string;
  already_monitored: boolean;
}

export interface ConnectionTestResult {
  ok: boolean;
  source: string | null;
  vault_secret_name: string;
  message: string;
  rate_limit_remaining: number | null;
  github_login: string | null;
}

export function useSecurityOverview(enabled = true) {
  return useQuery<SecurityOverview>({
    queryKey: ["security-cves", "overview"],
    queryFn: () => apiClient.get("/api/v1/security-cves/overview"),
    enabled,
    staleTime: 60_000,
    retry: false,
  });
}

export function useSecurityRepos() {
  return useQuery<MonitoredRepo[]>({
    queryKey: ["security-cves", "repos"],
    queryFn: () => apiClient.get("/api/v1/security-cves/repos"),
    retry: false,
  });
}

export function useSecurityAlerts(params: {
  repoId?: string;
  state?: string;
  severity?: string;
  ecosystem?: string;
  search?: string;
  limit?: number;
  offset?: number;
}) {
  const qs = new URLSearchParams();
  if (params.repoId && params.repoId !== "all") qs.set("repo_id", params.repoId);
  if (params.state) qs.set("state", params.state);
  if (params.severity && params.severity !== "all") qs.set("severity", params.severity);
  if (params.ecosystem && params.ecosystem !== "all") qs.set("ecosystem", params.ecosystem);
  if (params.search?.trim()) qs.set("search", params.search.trim());
  if (params.limit) qs.set("limit", String(params.limit));
  if (params.offset) qs.set("offset", String(params.offset));
  const query = qs.toString();

  return useQuery<SecurityAlertsPage>({
    queryKey: ["security-cves", "alerts", query],
    queryFn: () => apiClient.get(`/api/v1/security-cves/alerts${query ? `?${query}` : ""}`),
    retry: false,
  });
}

export function useSecuritySyncRuns(limit = 25) {
  return useQuery<SecuritySyncRun[]>({
    queryKey: ["security-cves", "sync-runs", limit],
    queryFn: () => apiClient.get(`/api/v1/security-cves/sync-runs?limit=${limit}`),
    retry: false,
  });
}

export function useSecurityConfig(enabled = true) {
  return useQuery<SecurityCveConfig>({
    queryKey: ["security-cves", "config"],
    queryFn: () => apiClient.get("/api/v1/security-cves/config"),
    enabled,
    retry: false,
  });
}

export function useUpdateSecurityConfig() {
  const qc = useQueryClient();
  return useMutation<SecurityCveConfig, Error, Partial<SecurityCveConfig>>({
    mutationFn: (payload) => apiClient.put("/api/v1/security-cves/config", payload),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["security-cves"] });
    },
  });
}

export function useSaveVaultToken() {
  const qc = useQueryClient();
  return useMutation<
    { stored: boolean; vault_secret_name: string; vault_secret_id: string },
    Error,
    { token: string; vault_secret_name?: string }
  >({
    mutationFn: (payload) => apiClient.post("/api/v1/security-cves/config/vault-token", payload),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["security-cves"] });
    },
  });
}

export function useTestSecurityConnection() {
  const qc = useQueryClient();
  return useMutation<ConnectionTestResult, Error, void>({
    mutationFn: () => apiClient.post("/api/v1/security-cves/config/test", {}),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["security-cves"] });
    },
  });
}

export function useTriggerSecuritySync() {
  const qc = useQueryClient();
  return useMutation<SecuritySyncRun, Error, void>({
    mutationFn: () => apiClient.post("/api/v1/security-cves/sync", {}),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["security-cves"] });
      await qc.invalidateQueries({ queryKey: ["notifications"] });
    },
  });
}

export function useTriggerRepoSync() {
  const qc = useQueryClient();
  return useMutation<SecuritySyncRun, Error, string>({
    mutationFn: (repoId) => apiClient.post(`/api/v1/security-cves/repos/${repoId}/sync`, {}),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["security-cves"] });
      await qc.invalidateQueries({ queryKey: ["notifications"] });
    },
  });
}

export function useCreateSecurityRepo() {
  const qc = useQueryClient();
  return useMutation<
    MonitoredRepo,
    Error,
    {
      owner: string;
      repo: string;
      display_name: string;
      category: MonitoredRepo["category"];
      visibility?: MonitoredRepo["visibility"];
      enabled?: boolean;
    }
  >({
    mutationFn: (payload) => apiClient.post("/api/v1/security-cves/repos", payload),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["security-cves"] });
    },
  });
}

export function useUpdateSecurityRepo() {
  const qc = useQueryClient();
  return useMutation<
    MonitoredRepo,
    Error,
    {
      id: string;
      display_name?: string;
      category?: MonitoredRepo["category"];
      enabled?: boolean;
    }
  >({
    mutationFn: ({ id, ...payload }) => apiClient.patch(`/api/v1/security-cves/repos/${id}`, payload),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["security-cves"] });
    },
  });
}

export function useDeleteSecurityRepo() {
  const qc = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: (id) => apiClient.delete(`/api/v1/security-cves/repos/${id}`),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["security-cves"] });
    },
  });
}

export function useDiscoverSecurityRepos() {
  return useMutation<DiscoveredRepo[], Error, string | undefined>({
    mutationFn: (owner) =>
      apiClient.post(`/api/v1/security-cves/repos/discover${owner ? `?owner=${encodeURIComponent(owner)}` : ""}`, {}),
  });
}
