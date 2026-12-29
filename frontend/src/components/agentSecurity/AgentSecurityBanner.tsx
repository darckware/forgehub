import { ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useAgentSecurity } from "@/hooks/useAgentSecurity";

/** Top of both Messages views while an agent is marked (MSG-082). It can't be dismissed: it
 *  disappears only when Marcelo reactivates or clears the agent. */
export function AgentSecurityBanner() {
  const { t } = useTranslation("personal");
  const { data } = useAgentSecurity();
  const agents = data?.agents ?? [];
  if (agents.length === 0) return null;
  const blocked = agents.filter(agent => agent.state === "blocked");
  const tone = blocked.length > 0
    ? "border-red-400 bg-red-50 text-red-900 dark:bg-red-950/40 dark:text-red-100"
    : "border-amber-400 bg-amber-50 text-amber-900 dark:bg-amber-950/40 dark:text-amber-100";
  return <div role="alert" className={`mx-4 mt-3 flex flex-col gap-1 rounded-md border px-3 py-2 text-sm sm:flex-row sm:items-center sm:gap-3 ${tone}`}>
    <ShieldAlert className="h-4 w-4 shrink-0 max-sm:hidden" aria-hidden="true" />
    <ul className="min-w-0 flex-1 space-y-0.5 break-words">
      {agents.map(agent => <li key={agent.agent_id}>
        {t(`agentSecurity.banner.${agent.state}`, { name: agent.name, count: agent.strikes.length })}
      </li>)}
    </ul>
    <Link to="/demands?tab=agent-work&security=1" className="shrink-0 font-medium underline underline-offset-2">
      {t("agentSecurity.banner.details")}
    </Link>
  </div>;
}
