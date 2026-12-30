import { useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AlertCircle, Bot, Loader2 } from "lucide-react";
import { useBatchResolutionViewModel, type BatchRow, type BatchResolutionViewModel } from "@/hooks/useBatchResolutionViewModel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Select } from "@/components/ui/select";
import { Markdown } from "@/components/Markdown";

/**
 * Resolução em lote (MSG-080, 2026-12-28): one specialized agent (Porthus, Aramis or Dartan)
 * analyses every pending item and question together. What isn't critical was already applied;
 * this panel shows it, and lets Marcelo apply what stayed with him and send a proposed answer.
 */
type Pending = { kind: "apply"; numbers: number[] } | { kind: "answer"; id: string; number: number; text: string };

export function BatchResolutionPanel() {
  return <BatchResolutionView vm={useBatchResolutionViewModel()} />;
}

/** A pure render of the view model (Agent Tasks owns the hook: it also decides which analysis shows). */
export function BatchResolutionView({ vm }: { vm: BatchResolutionViewModel }) {
  const { t, i18n } = useTranslation("personal");
  const [pending, setPending] = useState<Pending | null>(null);
  const date = (value: string) => new Intl.DateTimeFormat(i18n.language, { dateStyle: "short", timeStyle: "short" }).format(new Date(value));
  const verb = (value?: string | null) => value ? t(`agentTasks.batch.verbs.${value}`, { defaultValue: value }) : "—";
  const link = (row: { id: string; number: number }) =>
    <Link className="font-medium text-primary underline-offset-2 hover:underline" to={`/demands?message=${row.id}`}>#{row.number}</Link>;

  if (vm.status === "loading") return null;
  const data = vm.data;
  if (!data) return vm.error ? <p role="alert" className="flex items-center gap-2 text-sm text-destructive"><AlertCircle className="h-4 w-4" />{vm.error}</p> : null;
  // Off with no history: the screen keeps the per-item analysis it always had.
  if (!data.enabled && !data.latest) return null;
  const latest = data.latest;
  const outcome = latest?.outcome ?? null;
  const nothing = data.pending_items === 0 && data.pending_questions === 0;

  const needsYou = vm.applicable.length > 0 || Boolean(outcome?.questions.some(q => q.open));
  const summaryBlock = latest?.summary ? <details className="rounded-md bg-muted/40 p-3 text-sm">
        <summary className="cursor-pointer font-medium">{t("agentTasks.batch.summary")}</summary>
        <div className="mt-2 break-words"><Markdown content={latest.summary} /></div>
      </details> : null;

  const rowList = (rows: BatchRow[], extra?: (row: BatchRow) => React.ReactNode) => <ul className="space-y-1 text-sm">
    {rows.map(row => <li key={row.number} className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
      {link(row)}<Badge variant="outline">{verb(row.verb)}</Badge>
      <span className="min-w-0 flex-1 break-words text-muted-foreground">{row.why || row.detail}</span>
      {extra?.(row)}
    </li>)}
  </ul>;

  return <section aria-label={t("agentTasks.batch.title")} className="space-y-3 rounded-lg border p-4">
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0 space-y-1">
        <h3 className="flex items-center gap-2 font-semibold"><Bot className="h-4 w-4" />{t("agentTasks.batch.title")}</h3>
        <p className="text-sm text-muted-foreground">{t("agentTasks.batch.description")}</p>
        <p className="text-sm">{t("agentTasks.batch.pending", { items: data.pending_items, questions: data.pending_questions })}</p>
      </div>
      {data.enabled ? <div className="flex flex-wrap items-center gap-2">
        <Select aria-label={t("agentTasks.batch.resolver")} value={vm.resolver} onChange={e => vm.setResolver(e.target.value)} className="h-9 w-full sm:w-40">
          <option value="">{t("agentTasks.batch.auto")}</option>
          {data.resolvers.map(slug => <option key={slug} value={slug}>{slug}</option>)}
        </Select>
        <Button onClick={vm.start} disabled={vm.status === "starting" || vm.running || nothing} className="max-md:h-auto max-md:whitespace-normal">
          {vm.status === "starting" && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}{t("agentTasks.batch.start")}
        </Button>
      </div> : <p className="text-sm text-muted-foreground">{t("agentTasks.batch.disabled")}</p>}
    </div>
    {vm.error && <p role="alert" className="flex items-center gap-2 text-sm text-destructive"><AlertCircle className="h-4 w-4" />{vm.error}</p>}
    {latest && <div className="space-y-3 border-t pt-3">
      <p role="status" className="text-sm">
        {t(`agentTasks.batch.state.${latest.state}`, { number: latest.task_number, resolver: latest.resolver ?? "?", date: date(latest.created_at),
          items: latest.item_count, questions: latest.question_count })}{" "}
        <Link className="text-primary underline-offset-2 hover:underline" to={`/demands?message=${latest.task_id}`}>{t("agentTasks.batch.openTask")}</Link>
      </p>
      {outcome?.status === "failed" && <p role="alert" className="text-sm text-destructive">{t("agentTasks.batch.failed", { error: outcome.error ?? "" })}</p>}
      {/* A finished batch with nothing left for him folds, so the list below stays in sight (2026-12-29). */}
      {outcome?.status === "completed" ? <details key={`${latest.task_id}-${needsYou}`} open={needsYou} className="space-y-3">
        <summary className="cursor-pointer text-sm font-medium">{t("agentTasks.batch.result", { owner: outcome.owner.length, questions: outcome.questions.length, applied: outcome.applied.length })}</summary>
        {summaryBlock}
      <div className="mt-3 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="space-y-2">
          <h4 className="text-sm font-semibold">{t("agentTasks.batch.forYou", { count: outcome.owner.length })}</h4>
          {outcome.owner.length === 0 ? <p className="text-sm text-muted-foreground">{t("agentTasks.batch.none")}</p>
            : rowList(outcome.owner, row => row.applied_by_owner ? <Badge variant="secondary">{t("agentTasks.batch.applied")}</Badge>
              : row.verb && row.verb !== "MARCELO" ? <Button size="sm" variant="outline" disabled={vm.status === "applying"}
                  onClick={() => setPending({ kind: "apply", numbers: [row.number] })}>{t("agentTasks.batch.apply")}</Button> : null)}
          {vm.applicable.length > 1 && <Button size="sm" disabled={vm.status === "applying"} onClick={() => setPending({ kind: "apply", numbers: vm.applicable.map(r => r.number) })}>
            {t("agentTasks.batch.applyAll", { count: vm.applicable.length })}</Button>}
        </div>
        <div className="space-y-2">
          <h4 className="text-sm font-semibold">{t("agentTasks.batch.questions", { count: outcome.questions.length })}</h4>
          {outcome.questions.length === 0 ? <p className="text-sm text-muted-foreground">{t("agentTasks.batch.none")}</p>
            : <ul className="space-y-2 text-sm">{outcome.questions.map(q => <li key={q.id} className="space-y-1">
                <div className="flex flex-wrap items-center gap-2"><span className="font-medium">P{q.number}</span><Badge variant="outline">{verb(q.verb)}</Badge>
                  {!q.open && <Badge variant="secondary">{t("agentTasks.batch.answered")}</Badge>}</div>
                {q.proposal && <p className="whitespace-pre-wrap break-words text-muted-foreground">{q.proposal}</p>}
                {q.open && q.verb === "RESPONDER" && q.proposal && <Button size="sm" variant="outline" disabled={vm.answering === q.id}
                  onClick={() => setPending({ kind: "answer", id: q.id, number: q.number, text: q.proposal! })}>
                  {vm.answering === q.id && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}{t("agentTasks.batch.answer")}</Button>}
              </li>)}</ul>}
        </div>
        <div className="space-y-2">
          <h4 className="text-sm font-semibold">{t("agentTasks.batch.appliedTitle", { count: outcome.applied.length })}</h4>
          {outcome.applied.length === 0 ? <p className="text-sm text-muted-foreground">{t("agentTasks.batch.none")}</p> : rowList(outcome.applied)}
        </div>
        {(outcome.skipped.length > 0 || outcome.unanswered.length > 0) && <div className="space-y-2">
          <h4 className="text-sm font-semibold">{t("agentTasks.batch.notApplied", { count: outcome.skipped.length + outcome.unanswered.length })}</h4>
          {rowList([...outcome.skipped, ...outcome.unanswered.map(r => ({ ...r, detail: t("agentTasks.batch.noLine") }))])}
        </div>}
      </div>
      </details> : summaryBlock}
    </div>}
    <ConfirmDialog open={pending !== null} variant="default" icon="warning"
      title={pending?.kind === "answer" ? t("agentTasks.batch.confirmAnswerTitle", { number: pending.number }) : t("agentTasks.batch.confirmApplyTitle", { count: pending?.kind === "apply" ? pending.numbers.length : 0 })}
      description={pending?.kind === "answer" ? pending.text : t("agentTasks.batch.confirmApply")}
      confirmLabel={pending?.kind === "answer" ? t("agentTasks.batch.answer") : t("agentTasks.batch.apply")}
      loading={vm.status === "applying"}
      onCancel={() => setPending(null)}
      children={pending?.kind === "apply" && outcome ? <ul aria-label={t("agentTasks.batch.confirmList")} className="max-h-60 space-y-1 overflow-y-auto text-sm">
        {outcome.owner.filter(r => pending.numbers.includes(r.number)).map(r => <li key={r.number} className="break-words">
          <span className="font-medium">#{r.number}</span> · {verb(r.verb)} — {r.why}
          {r.detail && <span className={r.detail.startsWith("crítica") ? "block font-medium text-destructive" : "block text-muted-foreground"}>{r.detail}</span>}
        </li>)}
      </ul> : undefined}
      onConfirm={() => {
        if (pending?.kind === "apply") vm.apply(pending.numbers);
        if (pending?.kind === "answer") vm.answer(pending.id, pending.text);
        setPending(null);
      }} />
  </section>;
}
