import { useState } from "react";
import { type MarkedAgent, useAgentSecurity, useAgentSecurityAction } from "./useAgentSecurity";

export type AgentSecurityAction = "reactivate" | "clear";

export interface AgentSecurityViewModel {
  status: "loading" | "ready" | "error" | "confirming" | "submitting";
  agents: MarkedAgent[];
  blocked: number;
  contaminated: number;
  pending: { agent: MarkedAgent; action: AgentSecurityAction } | null;
  error: string | null;
  ask: (agent: MarkedAgent, action: AgentSecurityAction) => void;
  confirm: (reason: string) => Promise<void>;
  cancel: () => void;
  retry: () => void;
}

/** The "Segurança dos agentes" panel (MSG-082): Marcelo reactivates or clears, always with a reason. */
export function useAgentSecurityViewModel(): AgentSecurityViewModel {
  const query = useAgentSecurity();
  const action = useAgentSecurityAction();
  const [pending, setPending] = useState<AgentSecurityViewModel["pending"]>(null);
  const [error, setError] = useState<string | null>(null);
  const status = action.isPending ? "submitting" : pending ? "confirming"
    : query.isLoading ? "loading" : query.isError ? "error" : "ready";
  return {
    status, pending, error,
    agents: query.data?.agents ?? [],
    blocked: query.data?.blocked ?? 0,
    contaminated: query.data?.contaminated ?? 0,
    ask: (agent, kind) => { setError(null); setPending({ agent, action: kind }); },
    cancel: () => { setPending(null); setError(null); },
    retry: () => { void query.refetch(); },
    confirm: async reason => {
      if (!pending) return;
      try {
        await action.mutateAsync({ agentId: pending.agent.agent_id, action: pending.action, reason });
        setPending(null);
      } catch (exc) {
        setError(exc instanceof Error ? exc.message : String(exc));
      }
    },
  };
}
