import { Bot, Inbox as InboxIcon, ListOrdered } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { useDecisionsTotal } from "@/hooks/useDecisionsTotal";
import { useDispatchQueue } from "@/hooks/useDemands";
import { cn } from "@/lib/utils";

/**
 * Messages has two views (2026-12-28, Marcelo: "colocar o módulo tarefas dos
 * agentes dentro da tela de mensagens dando duas visões"): the mailbox and the
 * Agent Tasks panel that used to be a tab of Rotina & Atendimento.
 *
 * The Agent Tasks view is `?tab=agent-work`, the same parameter its view model
 * already writes, so every existing deep link (`workTab`, `brief`,
 * `questionId`, ...) keeps working once the path is `/demands`. Switching
 * carries the search across.
 */
export const AGENT_WORK_PARAMS = ["tab", "workTab", "workView", "workGroup", "workPage", "workSearch", "workContext",
  "workAgent", "workFrom", "workTo", "brief", "questionId", "incubationView", "taskView"];

export function isAgentWorkView(params: URLSearchParams): boolean {
  return params.get("tab") === "agent-work" && params.get("workTab") !== "queue";
}

/** Third view (29/12/2026, Marcelo: "precisa aparecer na aba da tela de mensagem as tarefas na fila
 *  de execução"): what runs now and what waits, as its own tab of Messages. */
export function isQueueView(params: URLSearchParams): boolean {
  // Old links to the inner tab (`?tab=agent-work&workTab=queue`) land here too.
  return params.get("tab") === "queue" || (params.get("tab") === "agent-work" && params.get("workTab") === "queue");
}

export function MessagesViewSwitch({ search, onSearch }: { search: string; onSearch: (value: string) => void }) {
  const { t } = useTranslation("demands");
  const [params, setParams] = useSearchParams();
  const agentWork = isAgentWorkView(params);
  const queueView = isQueueView(params);
  const queueData = useDispatchQueue().data;
  const queued = queueData ? queueData.running.length + queueData.queue.length : 0;
  // Everything waiting on a decision, the same sum as the view's tiles (2026-12-29): Travadas +
  // Aprovações + Perguntas. It used to be the approvals alone.
  const pending = useDecisionsTotal().total;

  const openMailbox = () => {
    const carried = params.get("workSearch") ?? "";
    setParams(prev => {
      const next = new URLSearchParams(prev);
      AGENT_WORK_PARAMS.forEach(key => next.delete(key));
      // The mailbox has no project/area filter since 2026-12-28 (Marcelo: "remova o filtro de tipo de projetos").
      next.delete("context");
      return next;
    });
    onSearch(carried);
  };
  const openQueue = () => {
    setParams(prev => {
      const next = new URLSearchParams(prev);
      AGENT_WORK_PARAMS.forEach(key => next.delete(key));
      next.delete("message");
      next.delete("context");
      next.set("tab", "queue");
      return next;
    });
  };
  const openAgentWork = () => {
    setParams(prev => {
      const next = new URLSearchParams(prev);
      next.delete("message");
      next.delete("context");
      next.set("tab", "agent-work");
      if (search.trim()) next.set("workSearch", search.trim()); else next.delete("workSearch");
      return next;
    });
  };

  const item = (active: boolean) => cn(
    "flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
    active ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
  );
  return (
    <div role="tablist" aria-label={t("views.label")} className="ml-auto inline-flex max-w-full shrink-0 flex-wrap items-center gap-1 rounded-lg bg-muted p-1">
      <button type="button" role="tab" aria-selected={!agentWork && !queueView} className={item(!agentWork && !queueView)} onClick={() => (agentWork || queueView) && openMailbox()}>
        <InboxIcon className="h-4 w-4" />{t("views.mailbox")}
      </button>
      <button type="button" role="tab" aria-selected={agentWork} className={item(agentWork)} onClick={() => !agentWork && openAgentWork()}>
        <Bot className="h-4 w-4" />{t("views.agentWork")}
        {pending > 0 && <span className="rounded-full bg-amber-500/20 px-1.5 text-xs font-semibold text-amber-600 dark:text-amber-400"
          title={t("views.pendingTitle", { count: pending })}>{pending}</span>}
      </button>
      <button type="button" role="tab" aria-selected={queueView} className={item(queueView)} onClick={() => !queueView && openQueue()}>
        <ListOrdered className="h-4 w-4" />{t("views.queue")}
        {queued > 0 && <span className="rounded-full bg-sky-500/20 px-1.5 text-xs font-semibold text-sky-700 dark:text-sky-300"
          title={t("views.queueTitle", { running: queueData?.running.length ?? 0, waiting: queueData?.queue.length ?? 0 })}>{queued}</span>}
      </button>
    </div>
  );
}
