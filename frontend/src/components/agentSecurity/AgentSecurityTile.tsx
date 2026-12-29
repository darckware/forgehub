import { ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useAgentSecurity } from "@/hooks/useAgentSecurity";

/** Dashboard signal only (MSG-082): the decision stays in Messages → Decisões das tarefas. */
export function AgentSecurityTile() {
  const { t } = useTranslation("personal");
  const { data } = useAgentSecurity();
  if (!data || data.agents.length === 0) return null;
  return <Link to="/demands?tab=agent-work&security=1" role="alert"
    className="flex flex-col gap-1 rounded-md border border-red-400 bg-red-50 p-4 text-red-900 hover:bg-red-100 sm:flex-row sm:items-center sm:gap-3 dark:bg-red-950/40 dark:text-red-100">
    <ShieldAlert className="h-5 w-5 shrink-0" aria-hidden="true" />
    <span className="font-semibold">{t("agentSecurity.title")}</span>
    <span className="text-sm">{t("agentSecurity.tile", { blocked: data.blocked, contaminated: data.contaminated })}</span>
  </Link>;
}
