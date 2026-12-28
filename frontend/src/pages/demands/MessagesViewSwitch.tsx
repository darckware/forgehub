import { Bot, Inbox as InboxIcon } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { useAgentWork } from "@/hooks/useDemands";
import { cn } from "@/lib/utils";

/**
 * Messages has two views (2026-12-28, Marcelo: "colocar o módulo tarefas dos
 * agentes dentro da tela de mensagens dando duas visões"): the mailbox and the
 * Agent Tasks panel that used to be a tab of Rotina & Atendimento.
 *
 * The Agent Tasks view is `?tab=agent-work`, the same parameter its view model
 * already writes, so every existing deep link (`workTab`, `brief`,
 * `questionId`, ...) keeps working once the path is `/demands`. Switching
 * carries the project/area filter and the search across, since both views use
 * the same context keys (`project:<id>`, `area:<name>`, `unclassified`).
 */
export const AGENT_WORK_PARAMS = ["tab", "workTab", "workView", "workGroup", "workPage", "workSearch", "workContext",
  "workAgent", "workFrom", "workTo", "brief", "questionId", "incubationView", "taskView"];

export function isAgentWorkView(params: URLSearchParams): boolean {
  return params.get("tab") === "agent-work";
}

export function MessagesViewSwitch({ search, onSearch }: { search: string; onSearch: (value: string) => void }) {
  const { t } = useTranslation("demands");
  const [params, setParams] = useSearchParams();
  const agentWork = isAgentWorkView(params);
  // Same query (and cache entry) the Agent Tasks view model reads for its
  // Approvals count: what is waiting on a person, not on an agent.
  const approvals = useAgentWork({ group: "tasks", view: "approvals_queue", page: 1, page_size: 1 });
  const pending = approvals.data?.total ?? 0;

  const openMailbox = () => {
    const context = params.get("workContext");
    const carried = params.get("workSearch") ?? "";
    setParams(prev => {
      const next = new URLSearchParams(prev);
      AGENT_WORK_PARAMS.forEach(key => next.delete(key));
      if (context && context !== "all") next.set("context", context); else next.delete("context");
      return next;
    });
    onSearch(carried);
  };
  const openAgentWork = () => {
    const context = params.get("context");
    setParams(prev => {
      const next = new URLSearchParams(prev);
      next.delete("message");
      next.delete("context");
      next.set("tab", "agent-work");
      if (context) next.set("workContext", context);
      if (search.trim()) next.set("workSearch", search.trim()); else next.delete("workSearch");
      return next;
    });
  };

  const item = (active: boolean) => cn(
    "flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
    active ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
  );
  return (
    <div role="tablist" aria-label={t("views.label")} className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-muted p-1">
      <button type="button" role="tab" aria-selected={!agentWork} className={item(!agentWork)} onClick={() => agentWork && openMailbox()}>
        <InboxIcon className="h-4 w-4" />{t("views.mailbox")}
      </button>
      <button type="button" role="tab" aria-selected={agentWork} className={item(agentWork)} onClick={() => !agentWork && openAgentWork()}>
        <Bot className="h-4 w-4" />{t("views.agentWork")}
        {pending > 0 && <span className="rounded-full bg-amber-500/20 px-1.5 text-xs font-semibold text-amber-600 dark:text-amber-400"
          title={t("views.pendingTitle", { count: pending })}>{pending}</span>}
      </button>
    </div>
  );
}
