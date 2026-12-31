/** Backend classifications are facts to display, never client-side permission decisions. */
export const MESSAGE_LABELS = [
  "analysis_pending", "authorization_pending", "agent_review", "decision_pending", "awaiting_executor",
  "quota_unavailable", "executor_busy", "executor_unavailable", "executor_unassigned",
  "awaiting_information", "awaiting_dependency", "awaiting_service", "scheduled", "ready",
  "running", "awaiting_verification", "uncertain_execution", "needs_correction", "delivery_verified",
  "completed", "archived", "possible_duplicate", "possible_obsolete", "obsolete", "informational_feedback", "missing_context",
  "authorization_refused",
] as const;
export type MessageLabel = typeof MESSAGE_LABELS[number];
const known = new Set<string>(MESSAGE_LABELS);
export function visibleMessageLabels(labels: readonly string[] = []): MessageLabel[] {
  return [...new Set(labels)].filter((label): label is MessageLabel => known.has(label)).slice(0, 3);
}
export const MESSAGE_LABEL_GROUPS = {
  incoming: ["analysis_pending", "missing_context", "authorization_pending", "agent_review", "decision_pending"],
  outgoing: ["analysis_pending", "ready", "scheduled", "authorization_pending", "agent_review", "decision_pending"],
  incubations: ["analysis_pending", "decision_pending", "awaiting_information", "awaiting_dependency", "possible_obsolete"],
  execution: ["awaiting_executor", "quota_unavailable", "executor_busy", "executor_unavailable", "executor_unassigned", "awaiting_information", "awaiting_dependency", "awaiting_service", "scheduled", "ready", "running", "awaiting_verification", "uncertain_execution", "needs_correction"],
  completed: ["delivery_verified", "completed", "informational_feedback"],
  archived: ["archived", "authorization_refused", "obsolete", "possible_duplicate", "possible_obsolete", "informational_feedback"],
} satisfies Record<string, MessageLabel[]>;

type OperatorDestinationLabel = "answers" | "decisions" | "agent_tasks" | "incubations" | "moodle_approvals";
const OPERATOR_DESTINATION_PATHS: Record<OperatorDestinationLabel, string> = {
  answers: "/demands?tab=agent-work&workTab=answers",
  decisions: "/demands?tab=agent-work&workTab=decisions",
  agent_tasks: "/demands?tab=agent-work&workTab=approvals",
  incubations: "/demands?tab=agent-work&workTab=incubation&incubationView=decision",
  moodle_approvals: "/demands?tab=agent-work&workTab=approvals",
};

export function operatorDestinationLabel(item: {
  operator_destination?: string | null; operator_decision?: string | null;
}): OperatorDestinationLabel | null {
  if (!["authorization", "question", "correction", "reconciliation"].includes(item.operator_decision ?? "")) return null;
  if (item.operator_decision === "question") return "answers";
  if (item.operator_destination === "agent_tasks" && ["correction", "reconciliation"].includes(item.operator_decision ?? "")) {
    return "decisions";
  }
  return item.operator_destination && item.operator_destination in OPERATOR_DESTINATION_PATHS
    ? item.operator_destination as OperatorDestinationLabel
    : null;
}

export function operatorDestination(item: {
  operator_destination?: string | null; operator_decision?: string | null; operator_question_id?: string | null;
}): string | null {
  const label = operatorDestinationLabel(item);
  if (!label) return null;
  const destination = OPERATOR_DESTINATION_PATHS[label];
  // A question is answered in Respostas, whichever group the message is in.
  return label === "answers" && item.operator_question_id
    ? `${destination}&questionId=${encodeURIComponent(item.operator_question_id)}`
    : destination;
}
