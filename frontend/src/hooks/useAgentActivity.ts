import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { apiClient } from "@/lib/api";
import { demandKeys } from "./useDemands";
import { notificationKeys } from "./useNotifications";

const uuidSchema = z.guid();
// Pydantic's `datetime` contract permits both timezone-aware and naive ISO
// strings, so accept either serialization without changing the raw value.
const timestampSchema = z.string().datetime({ offset: true, local: true });

export const activityRecordLinkSchema = z.object({
  source_type: z.string(),
  source_id: uuidSchema,
  canonical_path: z.string(),
  label: z.string().nullable(),
});
export type ActivityRecordLink = z.infer<typeof activityRecordLinkSchema>;

export const activityCheckpointSchema = z.object({
  id: uuidSchema,
  execution_id: uuidSchema,
  occurred_at: timestampSchema,
  status: z.string(),
  resume_from_step_key: z.string().nullable(),
  summary: z.string().nullable(),
  evidence_summary: z.string().nullable(),
  verification_summary: z.string().nullable(),
  error_code: z.string().nullable(),
  blocker_code: z.string().nullable(),
  canonical_path: z.string(),
});
export type ActivityCheckpoint = z.infer<typeof activityCheckpointSchema>;

export const activityContextSchema = z.object({
  context_kind: z.enum(["conception", "project"]),
  context_id: uuidSchema,
  product_id: uuidSchema,
  product_name: z.string(),
  development_request_id: uuidSchema.nullable(),
  concept_id: uuidSchema.nullable(),
  concept_revision_id: uuidSchema.nullable(),
  project_id: uuidSchema.nullable(),
  project_name: z.string().nullable(),
  working_directory_path: z.string().nullable(),
  title: z.string(),
  status: z.string(),
  canonical_path: z.string(),
  created_at: timestampSchema,
  updated_at: timestampSchema,
});
export type ActivityContext = z.infer<typeof activityContextSchema>;

const activityContextReferenceShape = {
  context_kind: z.enum(["conception", "project"]).nullable().optional(),
  context_id: uuidSchema.nullable().optional(),
  development_request_id: uuidSchema.nullable().optional(),
  concept_id: uuidSchema.nullable().optional(),
  concept_revision_id: uuidSchema.nullable().optional(),
};

export const activityProfileSummarySchema = z.object({
  status: z.enum(["healthy", "warning", "error", "unavailable"]),
  checked_at: timestampSchema,
  runtime_native: z.boolean(),
  canonical_path: z.string(),
  profile_path: z.string().nullable(),
  last_heartbeat_at: timestampSchema.nullable(),
  issues: z.array(z.string()),
});
export type ActivityProfileSummary = z.infer<typeof activityProfileSummarySchema>;

export const activityCurrentWorkSchema = z.object({
  project_id: uuidSchema.nullable(),
  project_name: z.string().nullable(),
  project_path: z.string().nullable(),
  task_id: uuidSchema.nullable(),
  task_number: z.number().int().nullish(),
  task_owner_agent_id: uuidSchema.nullish(),
  task_title: z.string().nullable(),
  task_path: z.string().nullable(),
  assignment_id: uuidSchema.nullable(),
  work_package_id: uuidSchema.nullable(),
  execution_id: uuidSchema.nullable(),
  execution_path: z.string().nullable(),
  action: z.string().nullable(),
  branch: z.string().nullable(),
  working_directory_path: z.string().nullable(),
  requested_by_agent_id: uuidSchema.nullable(),
  source_message_id: uuidSchema.nullable(),
  source_message_path: z.string().nullable(),
  ...activityContextReferenceShape,
});
export type ActivityCurrentWork = z.infer<typeof activityCurrentWorkSchema>;

export const activityLiveStateSchema = z.object({
  state: z.enum(["executing", "thinking", "conversing", "waiting", "degraded", "idle"]),
  since: timestampSchema.nullable(),
  source: z.enum(["runtime", "workspace", "messages"]).nullable(),
  platform: z.string().nullable(),
  counterpart_kind: z.enum(["owner", "human", "agent", "system"]).nullable(),
  counterpart_ref: z.string().nullable(),
  model: z.string().nullable(),
  tool_name: z.string().nullable(),
  session_id: z.string().nullable(),
  turn_id: z.string().nullable(),
  last_event_at: timestampSchema.nullable(),
  reason: z.string().nullable(),
  message_number: z.number().int().nullable().optional(),
  turns_last_hour: z.number().int(),
  tools_last_hour: z.number().int(),
  failures_last_hour: z.number().int(),
  pending_count: z.number().int(),
});
export type ActivityLiveState = z.infer<typeof activityLiveStateSchema>;

/** Telegram channel + host gateway health (A.1). "unknown" = the host-bridge could not be read. */
export const activityChannelHealthSchema = z.object({
  telegram: z.enum(["ok", "not_running", "not_configured", "unknown", "not_applicable"]),
  gateway: z.enum(["ok", "down", "unknown", "not_applicable"]),
});
export type ActivityChannelHealth = z.infer<typeof activityChannelHealthSchema>;

export const activityAgentSchema = z.object({
  sex: z.enum(["male", "female"]).nullish(),
  id: uuidSchema,
  name: z.string(),
  sector: z.string().nullish(),
  department: z.string().nullish(),
  avatar_data_url: z.string().nullable(),
  profile_slug: z.string().nullable(),
  runtime_type: z.string(),
  availability: z.enum(["available", "busy", "degraded", "unavailable", "unknown"]),
  availability_reason: z.string().nullable(),
  last_heartbeat_at: timestampSchema.nullable(),
  canonical_path: z.string(),
  current_work: activityCurrentWorkSchema.nullable(),
  latest_checkpoint: activityCheckpointSchema.nullable(),
  profile_summary: activityProfileSummarySchema,
  // Absent on older payloads and null when the agent's runtime never reported.
  live: activityLiveStateSchema.nullable().optional(),
  // Absent on payloads older than A.1.
  channel_health: activityChannelHealthSchema.nullable().optional(),
});
export type ActivityAgent = z.infer<typeof activityAgentSchema>;

export const activityProjectSchema = z.object({
  id: uuidSchema,
  name: z.string(),
  status: z.string(),
  canonical_path: z.string(),
});
export type ActivityProject = z.infer<typeof activityProjectSchema>;

export const activityResourceSchema = z.object({
  key: z.string(),
  kind: z.enum(["database", "platform", "gateway", "vault", "portal", "site"]),
  label: z.string(),
  detail: z.string().nullable(),
  status: z.enum(["available", "degraded", "unavailable"]),
});
export type ActivityResource = z.infer<typeof activityResourceSchema>;

export const activityTopologyRelationSchema = z.object({
  key: z.string(),
  kind: z.enum([
    "current_work",
    "membership",
    "persistence",
    "transition",
    "orchestration",
    "ai_routing",
    "vault_sync",
    "portal_sync",
  ]),
  from_type: z.enum(["agent", "project", "conception"]),
  from_id: z.string(),
  to_type: z.enum(["project", "resource"]),
  to_id: z.string(),
  label: z.string(),
});
export type ActivityTopologyRelation = z.infer<typeof activityTopologyRelationSchema>;

export const activityMessageEdgeSchema = z.object({
  message_id: uuidSchema,
  from_agent_id: uuidSchema.nullable(),
  from_agent_name: z.string().nullable(),
  target_agent_id: uuidSchema.nullable(),
  target_agent_name: z.string().nullable(),
  task_number: z.number().int().nullish(),
  task_owner_agent_id: uuidSchema.nullish(),
  channel: z.string().nullish(),
  feedback_sent_at: timestampSchema.nullish(),
  reply_to_id: uuidSchema.nullable(),
  project_id: uuidSchema.nullable(),
  development_request_id: uuidSchema.nullable().default(null),
  product_id: uuidSchema.nullable().default(null),
  task_id: uuidSchema.nullable(),
  subject: z.string().nullable(),
  dispatch_status: z.string(),
  requires_response: z.boolean(),
  response_status: z.string().nullable(),
  waiting_for_response: z.boolean(),
  waiting_on_agent_id: uuidSchema.nullable(),
  sent_at: timestampSchema,
  updated_at: timestampSchema,
  responded_at: timestampSchema.nullable(),
  canonical_path: z.string(),
  factory_context_path: z.string().nullable().default(null),
});
export type ActivityMessageEdge = z.infer<typeof activityMessageEdgeSchema>;

export const activityPriorAttemptSchema = z.object({
  id: uuidSchema,
  execution_id: uuidSchema,
  attempt_number: z.number().int().min(1),
  started_at: timestampSchema,
  completed_at: timestampSchema.nullable(),
  outcome: z.string(),
  error_code: z.string().nullable(),
  summary: z.string().nullable(),
  canonical_path: z.string(),
  related_records: z.array(activityRecordLinkSchema),
});
export type ActivityPriorAttempt = z.infer<typeof activityPriorAttemptSchema>;

export const activityIncidentSchema = z.object({
  key: z.string(),
  kind: z.enum([
    "execution_failed",
    "heartbeat_lost",
    "runtime_limit",
    "blocked",
    "approval_pending",
    "source_unavailable",
    "turn_stuck",
    "adapter_fatal",
    "cron_failing",
    "provider_error",
    "usage_anomaly",
    "routine_missed",
    "routine_failed",
    "routine_skipped_budget",
  ]),
  severity: z.enum(["info", "warning", "error", "critical"]),
  title: z.string(),
  occurred_at: timestampSchema,
  source_type: z.string(),
  source_id: uuidSchema,
  affected_agent_id: uuidSchema.nullable(),
  project_id: uuidSchema.nullable(),
  task_id: uuidSchema.nullable(),
  execution_id: uuidSchema.nullable(),
  checkpoint_id: uuidSchema.nullable(),
  resume_from_step_key: z.string().nullable(),
  error_code: z.string().nullable(),
  blocker_code: z.string().nullable(),
  summary: z.string().nullable(),
  recommended_action: z.enum([
    "request_athos_monitoring",
    "open_approval",
    "open_message",
    "inspect_execution",
    "open_agent",
    "open_crons",
  ]),
  prior_attempts: z.array(activityPriorAttemptSchema),
  last_observed_at: timestampSchema.nullable(),
  impact: z.string().nullable(),
  runtime_type: z.string().nullable(),
  provider: z.string().nullable(),
  current_owner_agent_id: uuidSchema.nullable(),
  canonical_path: z.string().nullable(),
  related_records: z.array(activityRecordLinkSchema),
  ...activityContextReferenceShape,
});
export type ActivityIncident = z.infer<typeof activityIncidentSchema>;

export const activityFlowStageSchema = z.enum([
  "incoming",
  "planning",
  "queued",
  "executing",
  "verifying",
  "completed",
  "attention",
  "archived",
]);
export type ActivityFlowStage = z.infer<typeof activityFlowStageSchema>;

export const activityFlowItemSchema = z.object({
  key: z.string(),
  stage: activityFlowStageSchema,
  source_type: z.string(),
  source_id: uuidSchema,
  source_status: z.string(),
  title: z.string(),
  occurred_at: timestampSchema,
  updated_at: timestampSchema,
  canonical_path: z.string(),
  agent_id: uuidSchema.nullable(),
  project_id: uuidSchema.nullable(),
  task_id: uuidSchema.nullable(),
  execution_id: uuidSchema.nullable(),
  ...activityContextReferenceShape,
});
export type ActivityFlowItem = z.infer<typeof activityFlowItemSchema>;

export const activityTimelineEventSchema = z.object({
  key: z.string(),
  kind: z.string(),
  occurred_at: timestampSchema,
  source_type: z.string(),
  source_id: uuidSchema,
  source_status: z.string(),
  lane: z.enum(["communication", "planning", "execution", "checkpoint", "governance"]),
  title: z.string(),
  canonical_path: z.string(),
  summary: z.string().nullable(),
  agent_id: uuidSchema.nullable(),
  project_id: uuidSchema.nullable(),
  task_id: uuidSchema.nullable(),
  execution_id: uuidSchema.nullable(),
  checkpoint_id: uuidSchema.nullable(),
  approval_id: uuidSchema.nullable(),
  notification_id: uuidSchema.nullable(),
  related_records: z.array(activityRecordLinkSchema),
  ...activityContextReferenceShape,
});
export type ActivityTimelineEvent = z.infer<typeof activityTimelineEventSchema>;

export const activitySourceFreshnessSchema = z.object({
  name: z.string(),
  status: z.enum(["fresh", "stale", "unavailable"]),
  checked_at: timestampSchema,
  observed_at: timestampSchema.nullable(),
  age_seconds: z.number().int().min(0).nullable(),
  detail: z.string().nullable(),
  error_code: z.string().nullable(),
});
export type ActivitySourceFreshness = z.infer<typeof activitySourceFreshnessSchema>;

export const agentActivitySchema = z.object({
  contract_version: z.literal("forge-agent-activity/v1"),
  generated_at: timestampSchema,
  project_id: uuidSchema.nullable(),
  agents: z.array(activityAgentSchema),
  contexts: z.array(activityContextSchema),
  projects: z.array(activityProjectSchema),
  resources: z.array(activityResourceSchema),
  topology_relations: z.array(activityTopologyRelationSchema),
  flow_items: z.array(activityFlowItemSchema),
  message_edges: z.array(activityMessageEdgeSchema),
  incidents: z.array(activityIncidentSchema),
  timeline: z.array(activityTimelineEventSchema),
  source_freshness: z.array(activitySourceFreshnessSchema),
});
export type AgentActivity = z.infer<typeof agentActivitySchema>;

export const activityFiltersSchema = z.object({
  project_id: uuidSchema.optional(),
  window_minutes: z.number().int().min(1).max(24 * 60).optional(),
});
export type ActivityFilters = z.infer<typeof activityFiltersSchema>;

export const requestAthosMonitoringResultSchema = z.object({
  message_id: uuidSchema,
  message_number: z.number().int(),
  notification_id: uuidSchema,
  created: z.boolean(),
});
export type RequestAthosMonitoringResult = z.infer<typeof requestAthosMonitoringResultSchema>;

export interface RequestAthosMonitoringVariables {
  incidentKey: string;
  executionId: string;
  /** Omit only when the browser can safely create an idempotency key. */
  idempotencyKey?: string;
}

export const agentActivityKeys = {
  all: ["agent-activity"] as const,
  detail: (filters: ActivityFilters = {}) => ["agent-activity", filters] as const,
};

export const agentLiveSnapshotItemSchema = z.object({
  agent_id: uuidSchema,
  live: activityLiveStateSchema.nullable(),
  spark: z.array(z.number().int()),
  tokens_last_hour: z.number().int(),
  cost_today: z.number(),
});
export type AgentLiveSnapshotItem = z.infer<typeof agentLiveSnapshotItemSchema>;

export const activityPulseSchema = z.object({
  agents_total: z.number().int(),
  agents_reporting: z.number().int(),
  agents_active: z.number().int(),
  agents_in_turn: z.number().int(),
  agents_degraded: z.number().int(),
  turns_last_hour: z.number().int(),
  tools_last_hour: z.number().int(),
  failures_last_hour: z.number().int(),
  pending_total: z.number().int(),
  llm_calls_last_hour: z.number().int().nullable(),
  tokens_last_hour: z.number().int().nullable(),
  cost_today: z.number().nullable(),
  turns_per_minute: z.array(z.number().int()),
});
export type ActivityPulse = z.infer<typeof activityPulseSchema>;

export const activityLinkSchema = z.object({
  key: z.string(),
  kind: z.enum(["conversation", "workspace", "message"]),
  source_type: z.enum(["owner", "human", "system", "agent"]),
  source_agent_id: uuidSchema.nullable(),
  target_agent_id: uuidSchema,
  channel: z.string().nullable(),
  active: z.boolean(),
  last_at: timestampSchema,
  count: z.number().int(),
  message_number: z.number().int().nullable(),
});
export type ActivityLink = z.infer<typeof activityLinkSchema>;

export const agentLiveSnapshotSchema = z.object({
  generated_at: timestampSchema,
  agents: z.array(agentLiveSnapshotItemSchema),
  pulse: activityPulseSchema,
  links: z.array(activityLinkSchema).default([]),
});
export type AgentLiveSnapshot = z.infer<typeof agentLiveSnapshotSchema>;

/**
 * The full read model. While the live stream is connected the page only needs it for the
 * slower-moving parts (topology, flow, timeline), so the caller relaxes the poll.
 */
export function useAgentActivity(filters: ActivityFilters = {}, options: { refetchInterval?: number; keepWindow?: boolean } = {}) {
  return useQuery({
    queryKey: agentActivityKeys.detail(filters),
    queryFn: () => apiClient.get<unknown>("/api/v1/agent-activity", { params: filters }),
    select: (value) => agentActivitySchema.parse(value),
    placeholderData: options.keepWindow ? (previous) => previous : undefined,
    refetchInterval: options.refetchInterval ?? 5_000,
    refetchIntervalInBackground: true,
  });
}

export function useRequestAthosMonitoring() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ incidentKey, executionId, idempotencyKey }: RequestAthosMonitoringVariables) => {
      const value = await apiClient.post<unknown>(
        `/api/v1/agent-activity/incidents/${encodeURIComponent(incidentKey)}:request-athos-monitoring`,
        {
          execution_id: executionId,
          idempotency_key: idempotencyKey ?? crypto.randomUUID(),
        }
      );
      return requestAthosMonitoringResultSchema.parse(value);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: agentActivityKeys.all }),
        queryClient.invalidateQueries({ queryKey: demandKeys.all }),
        queryClient.invalidateQueries({ queryKey: notificationKeys.all }),
      ]);
    },
  });
}
