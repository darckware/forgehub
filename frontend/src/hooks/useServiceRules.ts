/** Customer-service rules & SOUL.md SemVer version control (Lara & Maia).
 * Stored in ForgeHub (`agent_service_rules` + immutable `agent_rule_revisions`) and mirrored
 * atomically into the agent's profile (`SOUL.md` or `ATENDIMENTO_<CANAL>.md`). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { apiClient } from "@/lib/api";

const BASE = "/api/v1/personal/service-rules";

export const SERVICE_RULE_AGENTS = ["lara", "maia"] as const;
export const SERVICE_RULE_CHANNELS = ["soul", "whatsapp", "site", "email"] as const;
export const SERVICE_RULE_FILE_STATES = ["in_sync", "missing", "differs", "unknown"] as const;
export const SERVICE_RULE_BUMP_TYPES = ["patch", "minor", "major"] as const;
export const SERVICE_RULE_REVISION_BUMP_TYPES = [
  "baseline",
  "major",
  "minor",
  "patch",
  "rollback",
] as const;

export const serviceRuleSchema = z.object({
  agent: z.enum(SERVICE_RULE_AGENTS),
  channel: z.enum(SERVICE_RULE_CHANNELS),
  file_name: z.string(),
  file_path: z.string(),
  content: z.string(),
  content_hash: z.string().nullable(),
  current_version: z.string().nullable().optional().default(null),
  last_change_summary: z.string().nullable().optional().default(null),
  revisions_count: z.number().optional().default(0),
  chars: z.number(),
  max_chars: z.number(),
  updated_at: z.string().nullable(),
  updated_by: z.string().nullable(),
  file_state: z.enum(SERVICE_RULE_FILE_STATES),
});
export type ServiceRule = z.infer<typeof serviceRuleSchema>;
export type ServiceRuleAgent = ServiceRule["agent"];
export type ServiceRuleChannel = ServiceRule["channel"];
export type ServiceRuleFileState = ServiceRule["file_state"];
export type ServiceRuleBumpType = (typeof SERVICE_RULE_BUMP_TYPES)[number];
export type ServiceRuleRevisionBumpType = (typeof SERVICE_RULE_REVISION_BUMP_TYPES)[number];

export const serviceRuleRevisionSchema = z.object({
  id: z.string(),
  agent: z.enum(SERVICE_RULE_AGENTS),
  channel: z.enum(SERVICE_RULE_CHANNELS),
  version: z.string(),
  bump_type: z.enum(SERVICE_RULE_REVISION_BUMP_TYPES),
  content_hash: z.string(),
  previous_version: z.string().nullable(),
  previous_hash: z.string().nullable(),
  change_summary: z.string().nullable(),
  rolled_back_from_version: z.string().nullable(),
  actor: z.string(),
  chars: z.number(),
  created_at: z.string(),
});
export type ServiceRuleRevision = z.infer<typeof serviceRuleRevisionSchema>;

export const serviceRuleDiffLineSchema = z.object({
  kind: z.enum(["hunk", "context", "added", "removed"]),
  text: z.string(),
  old_line: z.number().nullable(),
  new_line: z.number().nullable(),
});
export const serviceRuleDiffSchema = z.object({
  from_label: z.string(),
  to_label: z.string(),
  added_lines: z.number(),
  removed_lines: z.number(),
  lines: z.array(serviceRuleDiffLineSchema),
});
export type ServiceRuleDiff = z.infer<typeof serviceRuleDiffSchema>;

export const serviceRuleHistoryEntrySchema = z.object({
  at: z.string(),
  actor: z.string(),
  content_hash: z.string(),
  previous_hash: z.string().nullable(),
  chars: z.number(),
  version: z.string().nullable().optional(),
  previous_version: z.string().nullable().optional(),
  bump_type: z.string().nullable().optional(),
  change_summary: z.string().nullable().optional(),
  rolled_back_from_version: z.string().nullable().optional(),
});
export type ServiceRuleHistoryEntry = z.infer<typeof serviceRuleHistoryEntrySchema>;

/** Computes the next SemVer preview matching the backend's `next_version`. */
export function computeNextVersion(
  current: string | null | undefined,
  bump: ServiceRuleBumpType,
): string {
  if (!current) return "1.0.0";
  const parts = current.split(".").map(Number);
  if (parts.length !== 3 || parts.some((n) => Number.isNaN(n) || n < 0)) return "1.0.0";
  const [major, minor, patch] = parts;
  if (bump === "major") return `${major + 1}.0.0`;
  if (bump === "minor") return `${major}.${minor + 1}.0`;
  return `${major}.${minor}.${patch + 1}`;
}

/** A pair's stable key, e.g. "lara:whatsapp". */
export function serviceRuleKey(rule: Pick<ServiceRule, "agent" | "channel">): string {
  return `${rule.agent}:${rule.channel}`;
}

export const serviceRulesKey = ["personal", "service-rules"] as const;
export const serviceRuleHistoryKey = (agent: string, channel: string) =>
  [...serviceRulesKey, "history", agent, channel] as const;
export const serviceRuleRevisionsKey = (agent: string, channel: string) =>
  [...serviceRulesKey, "revisions", agent, channel] as const;
export const serviceRuleDiffKey = (
  agent: string,
  channel: string,
  revisionId: string,
  compareTo: "previous" | "current",
) => [...serviceRulesKey, "diff", agent, channel, revisionId, compareTo] as const;

export function useServiceRules() {
  return useQuery({
    queryKey: serviceRulesKey,
    queryFn: async () => z.array(serviceRuleSchema).parse(await apiClient.get(BASE)),
  });
}

export function useServiceRuleHistory(agent: string | undefined, channel: string | undefined, enabled = true) {
  return useQuery({
    queryKey: serviceRuleHistoryKey(agent ?? "", channel ?? ""),
    enabled: Boolean(agent && channel) && enabled,
    queryFn: async () =>
      z.array(serviceRuleHistoryEntrySchema).parse(await apiClient.get(`${BASE}/${agent}/${channel}/history`)),
  });
}

export function useServiceRuleRevisions(agent: string | undefined, channel: string | undefined, enabled = true) {
  return useQuery({
    queryKey: serviceRuleRevisionsKey(agent ?? "", channel ?? ""),
    enabled: Boolean(agent && channel) && enabled,
    queryFn: async () =>
      z.array(serviceRuleRevisionSchema).parse(await apiClient.get(`${BASE}/${agent}/${channel}/revisions`)),
  });
}

export function useServiceRuleDiff(
  agent: string | undefined,
  channel: string | undefined,
  revisionId: string | undefined,
  compareTo: "previous" | "current" = "previous",
) {
  return useQuery({
    queryKey: serviceRuleDiffKey(agent ?? "", channel ?? "", revisionId ?? "", compareTo),
    enabled: Boolean(agent && channel && revisionId),
    queryFn: async () =>
      serviceRuleDiffSchema.parse(
        await apiClient.get(`${BASE}/${agent}/${channel}/revisions/${revisionId}/diff?compare_to=${compareTo}`),
      ),
  });
}

export interface SaveServiceRuleInput {
  agent: ServiceRuleAgent;
  channel: ServiceRuleChannel;
  content: string;
  expected_hash: string | null;
  bump_type?: ServiceRuleBumpType;
  change_summary?: string | null;
}

export function useSaveServiceRule() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ agent, channel, content, expected_hash, bump_type, change_summary }: SaveServiceRuleInput) => {
      const body: Record<string, unknown> = { content, expected_hash };
      if (bump_type) body.bump_type = bump_type;
      if (change_summary && change_summary.trim()) body.change_summary = change_summary.trim();
      return serviceRuleSchema.parse(await apiClient.put(`${BASE}/${agent}/${channel}`, body));
    },
    onSuccess: (saved) => {
      qc.setQueryData<ServiceRule[]>(serviceRulesKey, (list) =>
        list?.map((rule) => (serviceRuleKey(rule) === serviceRuleKey(saved) ? saved : rule)),
      );
    },
    onSettled: (_data, _error, vars) => {
      void qc.invalidateQueries({ queryKey: serviceRulesKey, exact: true });
      void qc.invalidateQueries({ queryKey: serviceRuleHistoryKey(vars.agent, vars.channel) });
      void qc.invalidateQueries({ queryKey: serviceRuleRevisionsKey(vars.agent, vars.channel) });
      void qc.invalidateQueries({ queryKey: [...serviceRulesKey, "diff", vars.agent, vars.channel] });
    },
  });
}

export interface RollbackServiceRuleInput {
  agent: ServiceRuleAgent;
  channel: ServiceRuleChannel;
  target_revision_id: string;
  expected_hash: string | null;
  change_summary?: string | null;
}

export function useRollbackServiceRule() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      agent,
      channel,
      target_revision_id,
      expected_hash,
      change_summary,
    }: RollbackServiceRuleInput) => {
      const body: Record<string, unknown> = { target_revision_id, expected_hash };
      if (change_summary && change_summary.trim()) body.change_summary = change_summary.trim();
      return serviceRuleSchema.parse(await apiClient.post(`${BASE}/${agent}/${channel}/rollback`, body));
    },
    onSuccess: (saved) => {
      qc.setQueryData<ServiceRule[]>(serviceRulesKey, (list) =>
        list?.map((rule) => (serviceRuleKey(rule) === serviceRuleKey(saved) ? saved : rule)),
      );
    },
    onSettled: (_data, _error, vars) => {
      void qc.invalidateQueries({ queryKey: serviceRulesKey, exact: true });
      void qc.invalidateQueries({ queryKey: serviceRuleHistoryKey(vars.agent, vars.channel) });
      void qc.invalidateQueries({ queryKey: serviceRuleRevisionsKey(vars.agent, vars.channel) });
      void qc.invalidateQueries({ queryKey: [...serviceRulesKey, "diff", vars.agent, vars.channel] });
    },
  });
}

export function useImportServiceRuleFromDisk() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ agent, channel }: { agent: ServiceRuleAgent; channel: ServiceRuleChannel }) =>
      serviceRuleSchema.parse(await apiClient.post(`${BASE}/${agent}/${channel}/import-disk`, {})),
    onSuccess: (saved) => {
      qc.setQueryData<ServiceRule[]>(serviceRulesKey, (list) =>
        list?.map((rule) => (serviceRuleKey(rule) === serviceRuleKey(saved) ? saved : rule)),
      );
    },
    onSettled: (_data, _error, vars) => {
      void qc.invalidateQueries({ queryKey: serviceRulesKey, exact: true });
      void qc.invalidateQueries({ queryKey: serviceRuleHistoryKey(vars.agent, vars.channel) });
      void qc.invalidateQueries({ queryKey: serviceRuleRevisionsKey(vars.agent, vars.channel) });
      void qc.invalidateQueries({ queryKey: [...serviceRulesKey, "diff", vars.agent, vars.channel] });
    },
  });
}
