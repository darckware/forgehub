import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/api";
import { useAuthStore } from "@/store/authStore";

/** MSG-082 (2026-12-29): agents marked contaminated or blocked for persistence. Admin only. */
export const AGENT_SECURITY_KEY = ["agent-security"] as const;

export interface AgentStrike {
  id: string;
  kind: "malicious" | "block_suggested" | "refused" | "persistence" | null;
  why: string | null;
  number: number | null;
  demand_id: string | null;
  /** Agent-written text: always shown as a quote, never as an instruction. */
  excerpt: string | null;
  at: string;
}

export interface MarkedAgent {
  agent_id: string;
  name: string;
  slug: string | null;
  state: "blocked" | "contaminated";
  since: string | null;
  strikes: AgentStrike[];
}

export interface AgentSecurityStatus {
  agents: MarkedAgent[];
  blocked: number;
  contaminated: number;
}

export function useAgentSecurity() {
  const isAdmin = useAuthStore(state => state.user?.is_admin ?? false);
  return useQuery({
    queryKey: AGENT_SECURITY_KEY,
    queryFn: () => apiClient.get<AgentSecurityStatus>("/api/v1/agent-security"),
    enabled: isAdmin, refetchInterval: 60_000, retry: false,
  });
}

export function useAgentSecurityAction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, action, reason }: { agentId: string; action: "reactivate" | "clear"; reason: string }) =>
      apiClient.post<AgentSecurityStatus>(`/api/v1/agent-security/${agentId}:${action}`, { reason }),
    onSuccess: data => {
      client.setQueryData(AGENT_SECURITY_KEY, data);
      void client.invalidateQueries({ queryKey: ["agents"] });
    },
  });
}
