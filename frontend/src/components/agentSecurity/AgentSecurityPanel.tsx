import { Loader2, ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useAgentSecurityViewModel } from "@/hooks/useAgentSecurityViewModel";

/** "Segurança dos agentes" (MSG-082), inside Decisões das tarefas. Shown only while an agent is
 *  marked; the excerpts are agent-written text, rendered as quotes. */
export function AgentSecurityPanel() {
  const { t, i18n } = useTranslation("personal");
  const vm = useAgentSecurityViewModel();
  if (vm.agents.length === 0 && vm.status !== "error") return null;
  const date = (value: string | null) => value
    ? new Intl.DateTimeFormat(i18n.language, { dateStyle: "short", timeStyle: "short" }).format(new Date(value)) : "—";
  return <section id="agent-security" aria-labelledby="agent-security-title"
    className="space-y-3 rounded-md border border-red-300 p-3 dark:border-red-900">
    <h3 id="agent-security-title" className="flex items-center gap-2 font-semibold">
      <ShieldAlert className="h-4 w-4 text-red-600" aria-hidden="true" />{t("agentSecurity.title")}
    </h3>
    <p className="text-sm text-muted-foreground">{t("agentSecurity.description")}</p>
    {vm.status === "error" && <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
      {t("agentSecurity.loadError")}<Button size="sm" variant="outline" onClick={vm.retry}>{t("agentTasks.retryLoad")}</Button>
    </div>}
    <ul className="space-y-3">
      {vm.agents.map(agent => <li key={agent.agent_id} className="space-y-2 rounded-md bg-muted/40 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{agent.name}</span>
          <Badge variant={agent.state === "blocked" ? "destructive" : "outline"}>{t(`agentSecurity.state.${agent.state}`)}</Badge>
          <span className="text-xs text-muted-foreground">{t("agentSecurity.since", { date: date(agent.since) })}</span>
          <div className="flex w-full flex-wrap gap-2 sm:ml-auto sm:w-auto">
            {agent.state === "blocked" && <Button size="sm" disabled={vm.status === "submitting"} onClick={() => vm.ask(agent, "reactivate")}>
              {vm.status === "submitting" && vm.pending?.agent.agent_id === agent.agent_id && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
              {t("agentSecurity.reactivate")}</Button>}
            <Button size="sm" variant="outline" disabled={vm.status === "submitting"} onClick={() => vm.ask(agent, "clear")}>
              {t("agentSecurity.clear")}</Button>
          </div>
        </div>
        <ul className="space-y-1 text-sm">
          {agent.strikes.map(strike => <li key={strike.id} className="break-words">
            <span className="text-muted-foreground">{date(strike.at)} · </span>
            <span className="font-medium">{t(`agentSecurity.kind.${strike.kind ?? "refused"}`)}</span>
            {strike.number !== null && strike.demand_id && <> · <Link className="underline underline-offset-2" to={`/demands?message=${strike.demand_id}`}>#{strike.number}</Link></>}
            {strike.why && <span> — {strike.why}</span>}
            {strike.excerpt && <blockquote className="mt-1 border-l-2 pl-2 text-xs italic text-muted-foreground">
              {t("agentSecurity.quoted")}: {strike.excerpt}</blockquote>}
          </li>)}
        </ul>
      </li>)}
    </ul>
    <ConfirmDialog
      open={vm.pending !== null}
      variant={vm.pending?.action === "reactivate" ? "default" : "destructive"}
      icon="warning"
      title={vm.pending ? t(`agentSecurity.confirm.${vm.pending.action}.title`, { name: vm.pending.agent.name }) : ""}
      description={vm.pending ? t(`agentSecurity.confirm.${vm.pending.action}.description`) : ""}
      confirmLabel={vm.pending ? t(`agentSecurity.${vm.pending.action}`) : ""}
      reasonLabel={t("agentSecurity.confirm.reason")}
      reasonRequired
      loading={vm.status === "submitting"}
      error={vm.error}
      onConfirm={reason => { void vm.confirm(reason ?? ""); }}
      onCancel={vm.cancel}
    />
  </section>;
}

/** The small marker on an agent card and the Dashboard tile reuse the same query. */
export function AgentSecurityMarker({ state }: { state: "blocked" | "contaminated" }) {
  const { t } = useTranslation("personal");
  return <span className={`shrink-0 rounded border px-1 text-[9px] font-semibold uppercase ${state === "blocked"
    ? "border-red-500 text-red-600" : "border-amber-500 text-amber-700 dark:text-amber-300"}`}>
    {t(`agentSecurity.state.${state}`)}
  </span>;
}
