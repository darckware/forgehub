import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/api";
import { useAgentWork } from "./useDemands";
import { useGovernedApprovalRequests } from "./useGovernance";
import { usePendingQuestions } from "./useOperationsViewModel";
import { missionDecisionsKey } from "./useMissions";
import { useAuthStore } from "@/store/authStore";
import { useAgentSecurity } from "./useAgentSecurity";

export const MOODLE_APPROVALS_KEY = ["personal", "moodle-approvals"] as const;
type MoodleApprovalsSummary = { items: unknown[] };

export interface DecisionsTotal {
  stuck: number;
  approvals: number;
  questions: number;
  /** Open incubations (incubating or waiting for a decision). An overdue one is also in `stuck`. */
  incubations: number;
  /** Agents marked contaminated or blocked (MSG-082): each is a decision of Marcelo's. */
  security: number;
  /** What waits on a decision: Travadas + Aprovações + Perguntas + agents marked (each counted once). */
  total: number;
}

/**
 * The counts behind the "Decisões das tarefas" badge and its summary tiles (2026-12-29, Marcelo:
 * "preciso corrigir o total das tarefas aguardando decisão": the badge showed only approvals).
 * Same queries (and cache entries) as useAgentTasksViewModel, so the badge and the tiles agree.
 */
export function useDecisionsTotal(): DecisionsTotal {
  const approvalsQueue = useAgentWork({ group: "tasks", view: "approvals_queue", page: 1, page_size: 1 }, true);
  const stuckQueue = useAgentWork({ group: "decisions", view: "stuck", page: 1, page_size: 1 }, true);
  const isAdmin = useAuthStore(state => state.user?.is_admin ?? false);
  // Only the owner may read Moodle approvals; any other session just counts none.
  const moodle = useQuery({ queryKey: MOODLE_APPROVALS_KEY, queryFn: () => apiClient.get<MoodleApprovalsSummary>("/api/v1/personal/moodle-approvals"),
    refetchInterval: 30_000, retry: false });
  const missions = useQuery({ queryKey: missionDecisionsKey, queryFn: () => apiClient.get<unknown[]>("/api/v1/missions/pending-decisions"),
    enabled: isAdmin, refetchInterval: 60_000, retry: false });
  const governed = useGovernedApprovalRequests("pending");
  const pendingQuestions = usePendingQuestions();
  const stuck = stuckQueue.data?.counts?.stuck ?? 0;
  // Disjoint sources: the queue excludes Moodle messages, incubations and question-blocked items;
  // missions and governed task approvals aren't messages.
  const approvals = (approvalsQueue.data?.counts?.approvals_queue ?? 0)
    + (Array.isArray(moodle.data?.items) ? moodle.data.items.length : 0)
    + (isAdmin && Array.isArray(missions.data) ? missions.data.length : 0)
    + (governed.data ?? []).filter(request => request.target_type === "project_task").length;
  const questions = (pendingQuestions.data ?? []).filter(question => question.status === "pending").length;
  const incubations = stuckQueue.data?.counts?.incubation ?? 0;
  const security = useAgentSecurity().data?.agents.length ?? 0;
  return { stuck, approvals, questions, incubations, security, total: stuck + approvals + questions + security };
}
