import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AlertCircle, Loader2, ShieldCheck } from "lucide-react";
import { useDispatchQueue, type DispatchQueueRow, type DispatchQueueState } from "@/hooks/useDemands";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/**
 * Fila de execução (2026-12-28, Marcelo: "colocar uma fila de execução, para
 * ver a ordem de execução das tarefas"). What runs now, then every queued
 * task in the order the dispatcher will take it and why each one waits. The
 * order comes from the backend's own dispatch plan, never recomputed here.
 */
const STATE_TONE: Record<DispatchQueueState, string> = {
  next: "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  agent_running: "border-sky-500/40 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  agent_queued: "border-sky-500/40 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  waiting_slot: "border-sky-500/40 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  scheduled: "border-border bg-muted text-muted-foreground",
  agent_unavailable: "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  agent_quota: "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  blocked: "border-destructive/40 bg-destructive/10 text-destructive",
};

export function DispatchQueuePanel() {
  const { t, i18n } = useTranslation("personal");
  const query = useDispatchQueue();
  const date = (value?: string | null) => value
    ? new Intl.DateTimeFormat(i18n.language, { dateStyle: "short", timeStyle: "short" }).format(new Date(value)) : "—";
  const task = (row: DispatchQueueRow) => <div className="min-w-0">
    <Link className="font-medium text-primary underline-offset-2 hover:underline" to={`/demands?message=${row.id}`}>#{row.number}</Link>
    <span className="ml-2 break-words">{row.subject}</span>
    {row.is_review && <Badge variant="outline" className="ml-2 gap-1 align-middle"><ShieldCheck className="h-3 w-3" />{t("agentTasks.queue.review")}</Badge>}
    {row.project_name && <p className="mt-0.5 text-xs text-muted-foreground">{t("agentTasks.queue.project")}: {row.project_name}</p>}
    {row.description && <p className="mt-1 max-w-xl break-words text-xs text-muted-foreground">{row.description}</p>}
  </div>;
  // Who asked: the sender agent, or Marcelo/a user when the request came from the screen (MSG-077).
  const requester = (row: DispatchQueueRow) => {
    const by = row.requested_by ?? "";
    if (by.startsWith("owner:")) return t("agentTasks.queue.byOwner");
    if (by.startsWith("user:")) return by.slice(5);
    return row.from_agent_name ?? "—";
  };
  const dates = (row: DispatchQueueRow, second: string, value?: string | null) => <div className="space-y-0.5 whitespace-nowrap text-xs">
    <p><span className="text-muted-foreground">{t("agentTasks.queue.created")}: </span>{date(row.created_at)}</p>
    <p><span className="text-muted-foreground">{second}: </span>{date(value)}</p>
  </div>;

  if (query.isLoading) return <p role="status" className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" />{t("agentTasks.loading")}</p>;
  if (query.isError || !query.data) return <p role="alert" className="flex items-center gap-2 text-destructive"><AlertCircle className="h-4 w-4" />{t("agentTasks.queue.error")}</p>;
  const { running, queue, max_concurrent: cap, free_slots: free, truncated } = query.data;

  return <div className="space-y-6">
    <p className="text-sm text-muted-foreground">{t("agentTasks.queue.intro", { running: running.length, cap, free })}</p>
    {query.data.night_sequential && <p role="status" className="text-sm text-amber-700 dark:text-amber-300">{t("agentTasks.queue.nightSequential")}</p>}

    <section aria-label={t("agentTasks.queue.runningTitle")} className="space-y-2">
      <h3 className="font-semibold">{t("agentTasks.queue.runningTitle")} ({running.length})</h3>
      {running.length === 0 ? <p className="text-sm text-muted-foreground">{t("agentTasks.queue.runningEmpty")}</p> :
        <Table paginate={false} sortable={false}><TableHeader><TableRow>
          <TableHead>{t("agentTasks.queue.task")}</TableHead><TableHead>{t("agentTasks.queue.requester")}</TableHead>
          <TableHead>{t("agentTasks.queue.agent")}</TableHead><TableHead>{t("agentTasks.queue.state")}</TableHead>
          <TableHead>{t("agentTasks.queue.dates")}</TableHead><TableHead>{t("agentTasks.queue.deadline")}</TableHead>
          <TableHead>{t("agentTasks.queue.attempts")}</TableHead>
        </TableRow></TableHeader><TableBody>
          {running.map(row => <TableRow key={row.id}>
            <TableCell>{task(row)}</TableCell>
            <TableCell>{requester(row)}</TableCell>
            <TableCell>{row.agent_name ?? "—"}</TableCell>
            <TableCell>{row.uncertain
              ? <span className="inline-block rounded-md border border-amber-400 px-2 py-0.5 text-xs font-medium text-amber-700 dark:text-amber-300">{t("agentTasks.queue.uncertain")}</span>
              : <span className="inline-block whitespace-nowrap rounded-md border border-sky-400 px-2 py-0.5 text-xs font-medium text-sky-700 dark:text-sky-300">{t("agentTasks.queue.runningState")}</span>}</TableCell>
            <TableCell>{dates(row, t("agentTasks.queue.started"), row.dispatched_at)}</TableCell>
            <TableCell className="whitespace-nowrap text-xs">{date(row.deadline_at)}</TableCell>
            <TableCell className="font-mono text-sm">{row.dispatch_attempts}</TableCell>
          </TableRow>)}
        </TableBody></Table>}
    </section>

    <section aria-label={t("agentTasks.queue.queueTitle")} className="space-y-2">
      <h3 className="font-semibold">{t("agentTasks.queue.queueTitle")} ({queue.length}{truncated ? "+" : ""})</h3>
      {queue.length === 0 ? <p className="text-sm text-muted-foreground">{t("agentTasks.queue.queueEmpty")}</p> :
        <Table paginate={false} sortable={false}><TableHeader><TableRow>
          <TableHead className="w-12">{t("agentTasks.queue.position")}</TableHead><TableHead>{t("agentTasks.queue.task")}</TableHead>
          <TableHead>{t("agentTasks.queue.requester")}</TableHead>
          <TableHead>{t("agentTasks.queue.agent")}</TableHead><TableHead>{t("agentTasks.queue.state")}</TableHead>
          <TableHead>{t("agentTasks.queue.dates")}</TableHead><TableHead>{t("agentTasks.queue.attempts")}</TableHead>
        </TableRow></TableHeader><TableBody>
          {queue.map(row => <TableRow key={row.id}>
            <TableCell className="font-mono text-sm">{row.position}</TableCell>
            <TableCell>{task(row)}</TableCell>
            <TableCell>{requester(row)}</TableCell>
            <TableCell>{row.agent_name ?? "—"}</TableCell>
            <TableCell>
              {row.state && <span className={`inline-block rounded-md border px-2 py-0.5 text-xs font-medium ${STATE_TONE[row.state]}`}>
                {t(`agentTasks.queue.states.${row.state}`, { until: date(row.until) })}</span>}
              {row.reason && <p className="mt-1 max-w-md break-words text-xs text-muted-foreground">{row.reason}</p>}
            </TableCell>
            <TableCell>{dates(row, t("agentTasks.queue.scheduled"), row.scheduled_at)}</TableCell>
            <TableCell className="font-mono text-sm">{row.dispatch_attempts}</TableCell>
          </TableRow>)}
        </TableBody></Table>}
      {truncated && <p className="text-xs text-muted-foreground">{t("agentTasks.queue.truncated")}</p>}
    </section>
  </div>;
}
