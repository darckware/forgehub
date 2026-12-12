import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { apiClient } from "@/lib/api";

/**
 * Governance domain (see docs/SPEC.md 4.8 Governance Domain / PRD.md 5.7, 6.2, 6.5):
 *   approvals, audit_events, policies
 *
 * Approval is the primary entity -- it records the outcome of a gated
 * transition, targeted polymorphically via (entity_type, entity_id).
 * AuditEvent is read-mostly: every major entity transition produces one
 * (create + list/get only, no update/delete, by design -- audit
 * integrity). Policy is a governed rule that approvals are evaluated
 * against.
 *
 * Backend contract (backend/app/api/routes/governance.py), all under the
 * /api/v1/governance prefix:
 *   Approval:   POST/GET /approvals, GET /approvals/{id},
 *               POST /approvals/{id}/approve, POST /approvals/{id}/reject
 *               (no update/delete -- a decided approval is final)
 *   AuditEvent: POST/GET /audit-events, GET /audit-events/{id}
 *   Policy:     POST/GET /policies, GET/PUT/DELETE /policies/{id}
 */

export const APPROVAL_STATUSES = ["pending", "approved", "rejected"] as const;
export type ApprovalStatus = (typeof APPROVAL_STATUSES)[number];

// Free-text discriminator on the backend (Approval.entity_type) -- these
// are the values used elsewhere in this codebase, not an enforced enum.
export const APPROVAL_ENTITY_TYPES = [
  "pipeline_stage_gate",
  "release",
  "skill",
  "change_request",
  "artifact",
  // Approving a project_task Approval auto-dispatches it via Messages --
  // see governance.py's _decide_approval (Pacote 4, 2026-08-01).
  "project_task",
] as const;
export type ApprovalEntityType = (typeof APPROVAL_ENTITY_TYPES)[number];

// ---------------------------------------------------------------------------
// Schemas (field names match backend/app/api/schemas/governance.py exactly)
// ---------------------------------------------------------------------------

export const approvalSchema = z.object({
  id: z.string(),
  entity_type: z.string(),
  entity_id: z.string(),
  approval_type: z.string(),
  status: z.enum(APPROVAL_STATUSES).default("pending"),
  policy_id: z.string().nullable().optional(),
  requested_by: z.string(),
  decided_by: z.string().nullable().optional(),
  comments: z.string().nullable().optional(),
  created_at: z.string().optional(),
  updated_at: z.string().optional(),
});

export type Approval = z.infer<typeof approvalSchema>;

export const auditEventSchema = z.object({
  id: z.string(),
  entity_type: z.string(),
  entity_id: z.string(),
  event_type: z.string(),
  actor: z.string(),
  payload: z.record(z.string(), z.unknown()).nullable().optional(),
  created_at: z.string().optional(),
  updated_at: z.string().optional(),
});

export type AuditEvent = z.infer<typeof auditEventSchema>;

export const policySchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable().optional(),
  policy_type: z.string(),
  rules: z.record(z.string(), z.unknown()).nullable().optional(),
  is_active: z.boolean().default(true),
  entity_type: z.string().nullable().optional(),
  entity_id: z.string().nullable().optional(),
  created_at: z.string().optional(),
  updated_at: z.string().optional(),
});

export type Policy = z.infer<typeof policySchema>;

// Payload schema (what the create form submits) for the primary entity --
// matches ApprovalCreate (backend/app/api/schemas/governance.py:49-59).
export const approvalCreateSchema = z.object({
  entity_type: z.string().min(1, "Entity type is required").max(100, "Too long"),
  entity_id: z.string().min(1, "Entity ID is required").max(200, "Entity ID is too long"),
  approval_type: z.string().min(1, "Approval type is required").max(100, "Too long"),
  requested_by: z.string().min(1, "Requested by is required").max(150, "Too long"),
  comments: z.string().max(4000, "Too long").optional().or(z.literal("")),
  policy_id: z.string().optional().or(z.literal("")),
});

export type ApprovalCreateInput = z.infer<typeof approvalCreateSchema>;

// ---------------------------------------------------------------------------
// Query keys
// ---------------------------------------------------------------------------

export const governanceKeys = {
  all: ["governance"] as const,
  detail: (id: string) => ["governance", id] as const,
  auditEvents: ["governance-audit-events"] as const,
  policies: ["governance-policies"] as const,
};

const RESOURCE = "/api/v1/governance";

// ---------------------------------------------------------------------------
// Approval hooks (primary entity)
// ---------------------------------------------------------------------------

export function useApprovals() {
  return useQuery({
    queryKey: governanceKeys.all,
    queryFn: () => apiClient.get<Approval[]>(`${RESOURCE}/approvals`),
  });
}

export function useApproval(id: string | undefined) {
  return useQuery({
    queryKey: governanceKeys.detail(id ?? ""),
    queryFn: () => apiClient.get<Approval>(`${RESOURCE}/approvals/${id}`),
    enabled: Boolean(id),
  });
}

export function useCreateApproval() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: ApprovalCreateInput) =>
      apiClient.post<Approval>(`${RESOURCE}/approvals`, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: governanceKeys.all });
    },
  });
}

export interface ApprovalDecisionInput {
  decided_by: string;
  comments?: string;
}

/** Approving entity_type="project_task" auto-dispatches the task via
 * Messages server-side (Pacote 4) -- nothing extra to call here. */
export function useApproveApproval() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...payload }: ApprovalDecisionInput & { id: string }) =>
      apiClient.post<Approval>(`${RESOURCE}/approvals/${id}/approve`, payload),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: governanceKeys.all });
      queryClient.invalidateQueries({ queryKey: governanceKeys.detail(variables.id) });
    },
  });
}

export function useRejectApproval() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...payload }: ApprovalDecisionInput & { id: string }) =>
      apiClient.post<Approval>(`${RESOURCE}/approvals/${id}/reject`, payload),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: governanceKeys.all });
      queryClient.invalidateQueries({ queryKey: governanceKeys.detail(variables.id) });
    },
  });
}

// ---------------------------------------------------------------------------
// Audit event hooks (read-mostly -- no update/delete by design)
// ---------------------------------------------------------------------------

export function useAuditEvents() {
  return useQuery({
    queryKey: governanceKeys.auditEvents,
    queryFn: () => apiClient.get<AuditEvent[]>(`${RESOURCE}/audit-events`),
  });
}

export function useAuditEvent(id: string | undefined) {
  return useQuery({
    queryKey: [...governanceKeys.auditEvents, id],
    queryFn: () => apiClient.get<AuditEvent>(`${RESOURCE}/audit-events/${id}`),
    enabled: Boolean(id),
  });
}

// ---------------------------------------------------------------------------
// Policy hooks
// ---------------------------------------------------------------------------

export function usePolicies() {
  return useQuery({
    queryKey: governanceKeys.policies,
    queryFn: () => apiClient.get<Policy[]>(`${RESOURCE}/policies`),
  });
}

export function usePolicy(id: string | undefined) {
  return useQuery({
    queryKey: [...governanceKeys.policies, id],
    queryFn: () => apiClient.get<Policy>(`${RESOURCE}/policies/${id}`),
    enabled: Boolean(id),
  });
}

export interface PolicyInput {
  name: string;
  description?: string;
  policy_type: string;
  rules?: Record<string, unknown>;
  is_active?: boolean;
  entity_type?: string;
  entity_id?: string;
}

export function useCreatePolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: PolicyInput) => apiClient.post<Policy>(`${RESOURCE}/policies`, payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: governanceKeys.policies }),
  });
}

export function useUpdatePolicy(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: Partial<PolicyInput>) =>
      apiClient.put<Policy>(`${RESOURCE}/policies/${id}`, payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: governanceKeys.policies }),
  });
}

export function useDeletePolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.delete(`${RESOURCE}/policies/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: governanceKeys.policies }),
  });
}

export interface GovernedApprovalRequest {
  id: string; target_type: string; target_id: string; target_revision_id: string | null;
  target_hash: string; approval_type: string; policy_evaluation_id: string; status: string;
  requested_by_type: string; requested_by_id: string; requested_by_name: string;
  expires_at: string | null; created_at: string;
}

export function useGovernedApprovalRequests(statusFilter?: string) {
  return useQuery({
    queryKey: ["governed-approval-requests", statusFilter],
    queryFn: () => apiClient.get<GovernedApprovalRequest[]>("/api/v1/governed/approval-requests", { params: { status_filter: statusFilter } }),
  });
}

export function useDecideGovernedApproval() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ requestId, decision, comments }: { requestId: string; decision: "approved" | "rejected" | "changes_requested"; comments?: string }) =>
      apiClient.post(`/api/v1/governed/approval-requests/${requestId}:decide`, { decision, comments, idempotency_key: crypto.randomUUID() }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["governed-approval-requests"] });
      client.invalidateQueries({ queryKey: ["concept"] });
      client.invalidateQueries({ queryKey: ["blueprint"] });
      client.invalidateQueries({ queryKey: ["notifications"] });
      client.invalidateQueries({ queryKey: ["missions"] });
      client.invalidateQueries({ queryKey: ["mission-board"] });
      client.invalidateQueries({ queryKey: ["mission-timeline"] });
    },
  });
}

export interface AuthorityDelegation {
  id: string; grantee_id: string; scope_type: string; allowed_actions: string[];
  expires_at: string; status: string; reason: string | null;
  grantor_user_id?: string; max_risk?: string; valid_from?: string;
  product_id?: string | null; project_id?: string | null; servers?: string[]; host_groups?: string[];
}

export function useAuthorityDelegations(enabled = true) {
  return useQuery({ queryKey: ["authority-delegations"], queryFn: () => apiClient.get<AuthorityDelegation[]>("/api/v1/governed/authority-delegations"), enabled });
}

export function useGrantAuthorityDelegation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: { grantee_agent_id: string; allowed_actions: string[]; scope_type: string; max_risk: string; expires_at: string; reason?: string; servers?: string[]; host_groups?: string[] }) => apiClient.post<AuthorityDelegation>("/api/v1/governed/authority-delegations", payload),
    onSuccess: () => client.invalidateQueries({ queryKey: ["authority-delegations"] }),
  });
}

export function useRevokeAuthorityDelegation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.post<AuthorityDelegation>(`/api/v1/governed/authority-delegations/${id}:revoke`),
    onSuccess: () => client.invalidateQueries({ queryKey: ["authority-delegations"] }),
  });
}
