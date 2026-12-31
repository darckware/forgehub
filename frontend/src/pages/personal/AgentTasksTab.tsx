import { useEffect, useRef, useState } from "react";
import { MoodleApprovalPanel } from "./MoodleApprovalPanel";
import { MessageLabels } from "../demands/MessageLabels";
import { MissionDecisionsCard } from "./MissionDecisionsCard";
import { TaskBriefPanel } from "./TaskBriefPanel";
import { BatchResolutionView } from "./BatchResolutionPanel";
import { useBatchResolutionViewModel } from "@/hooks/useBatchResolutionViewModel";
import { Link, useLocation } from "react-router-dom";
import { Fragment } from "react";
import { useTranslation } from "react-i18next";
import { AgentSecurityPanel } from "@/components/agentSecurity/AgentSecurityPanel";
import { AlertCircle, Loader2, Sparkles } from "lucide-react";
import { QUESTION_FILTERS, SITUATIONS, useAgentTasksViewModel, workState, type QuestionFilter, type Situation, type WorkProgress } from "@/hooks/useAgentTasksViewModel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Markdown } from "@/components/Markdown";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/** "Em andamento" told running and queued work apart only in the Fila de execução tab (2026-12-29). */
function ProgressCell({ progress, date }: { progress: WorkProgress; date: (value: string | null) => string }) {
  const { t } = useTranslation("personal");
  return <div className="min-w-44 space-y-1">
    <Badge variant={progress.kind === "running" ? "default" : "outline"}>{t(`agentTasks.progress.${progress.kind}`)}</Badge>
    {progress.kind === "running" && progress.since && <p className="text-xs text-muted-foreground">{t("agentTasks.brief.since", { date: date(progress.since) })}</p>}
    {progress.kind === "queued" && <p className="text-xs text-muted-foreground">{t(`agentTasks.queue.states.${progress.state}`, { until: date(progress.until) })}</p>}
  </div>;
}

export function AgentTasksTab() {
  const { t, i18n } = useTranslation("personal");
  const vm = useAgentTasksViewModel();
  // MSG-080: when the batch resolution is on, it replaces the per-item model analysis.
  const batch = useBatchResolutionViewModel();
  const location = useLocation();
  const questionId = new URLSearchParams(location.search).get("questionId");
  const [governed, setGoverned] = useState<{ id: string; decision: "approved" | "rejected" } | null>(null);
  const [comments, setComments] = useState("");
  const [question, setQuestion] = useState<{ id: string; text: string } | null>(null);
  const [answer, setAnswer] = useState("");
  const searchInput = useRef<HTMLInputElement>(null);
  const listStart = useRef<HTMLDivElement>(null);
  const shown = vm.items;
  const selected = vm.selected;
  const action = vm.confirmation?.action;
  const evidenceRequired = action === "authorize_retry" || action === "record_investigation" || action === "confirm_inactive" || action === "close_delivered";
  const quotaRetry = action === "authorize_retry" && vm.confirmation?.item.dispatch_status === "waiting_quota";
  const runConfirmationRequired = action === "confirm_inactive" || quotaRetry;
  // Archive says why too (2026-11-19): recorded in the history, never a silent archive.
  const reasonRequired = action === "reject" || action === "postpone" || action === "drop" || action === "archive" || evidenceRequired;
  // Phase 2 (2026-11-19): a continuation says what is missing; "done by" names the task.
  const relatedValid = /^#?\d+$/.test(vm.relatedNumber.trim());
  const date = (value: string | null) => value ? new Intl.DateTimeFormat(i18n.language, { dateStyle: "short", timeStyle: "short" }).format(new Date(value)) : "—";
  const actionLabel = (name: string) => name === "authorize_retry" && (vm.confirmation?.item ?? selected)?.dispatch_status === "waiting_quota" ? t("agentTasks.quotaResume") : name === "approve" && (vm.confirmation?.item ?? selected)?.origin_type === "incubation"
    ? t("agentTasks.promote") : t(`agentTasks.actions.${name}`);
  const linkedQuestionId = vm.questions.find(item => item.id === questionId)?.id;
  useEffect(() => {
    if (!linkedQuestionId) return;
    const target = document.getElementById(`operator-question-${linkedQuestionId}`);
    target?.focus({ preventScroll: true });
    target?.scrollIntoView?.({ block: "center" });
  }, [linkedQuestionId]);
  const selectedCount = vm.selectedQuestionIds.length;
  const questionSection = <section aria-label={t("agentTasks.questionsTitle")} className="space-y-3">
    <h3 className="font-semibold">{vm.questionsError || vm.questionsLoading ? t("agentTasks.questionsTitle") : t("agentTasks.questionsHeading", { count: vm.questions.length })}</h3>
    {vm.questionsError && <p role="alert">{t("agentTasks.questionsError")}</p>}
    {vm.questions.length > 0 && <div className="flex flex-wrap items-center gap-2 rounded-md border p-2 text-sm">
      <label className="flex items-center gap-2 px-1">
        <input ref={element => { if (element) element.indeterminate = vm.someVisibleChecked; }} type="checkbox" className="h-4 w-4"
          checked={vm.allVisibleChecked} disabled={!vm.visibleQuestions.length} onChange={vm.toggleAllQuestions} />
        {t("agentTasks.questionBulk.selectAll")}</label>
      {vm.questionAnalysis.summary && <>
        <Select aria-label={t("agentTasks.questionBulk.filterLabel")} className="w-auto max-md:text-base" value={vm.questionFilter}
          onChange={e => vm.setQuestionFilter(e.target.value as QuestionFilter)}>
          {QUESTION_FILTERS.map(filter => <option key={filter} value={filter}>{t(`agentTasks.questionBulk.filter.${filter}`)}</option>)}
        </Select>
        <Button size="sm" variant="outline" className="max-md:h-auto max-md:whitespace-normal" disabled={!vm.suggestedArchiveCount}
          onClick={vm.selectSuggestedQuestions}>{t("agentTasks.questionBulk.selectSuggested", { count: vm.suggestedArchiveCount })}</Button>
      </>}
      {selectedCount > 0 && <>
        <span role="status">{t("agentTasks.questionBulk.selected", { count: selectedCount })}</span>
        <Button size="sm" variant="destructive" className="max-md:h-auto max-md:whitespace-normal" disabled={vm.bulkArchiving} onClick={vm.askBulkArchiveQuestions}>
          {vm.bulkArchiving && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}{t("agentTasks.questionBulk.archive", { count: selectedCount })}</Button>
        <Button size="sm" variant="ghost" onClick={vm.clearQuestionSelection}>{t("agentTasks.questionBulk.clear")}</Button>
      </>}
      {vm.overQuestionLimit && <p role="alert" className="w-full text-destructive">{t("agentTasks.questionBulk.limit", { max: vm.questionBulkMax })}</p>}
    </div>}
    {vm.bulkArchiveResults.length > 0 && <div role="status" className="space-y-1 rounded-md border p-3 text-sm">
      <p className="font-medium">{t("agentTasks.questionBulk.resultTitle", { cancelled: vm.bulkArchiveResults.filter(row => row.status === "cancelled").length, total: vm.bulkArchiveResults.length })}</p>
      <ul className="space-y-0.5">{vm.bulkArchiveResults.filter(row => row.status !== "cancelled").map(row => <li key={row.id} className="break-words">
        {row.number ? `#${row.number}` : row.id} · {t(`agentTasks.questionBulk.result.${row.status}`)}</li>)}</ul>
    </div>}
    {vm.visibleQuestions.map(item => {
      const recommendation = vm.recommendationFor(item.id);
      return <section id={`operator-question-${item.id}`} tabIndex={-1} key={item.id} className="space-y-2 rounded-md border p-4 focus-visible:outline focus-visible:outline-2">
        <div className="flex items-start gap-3">
          <input type="checkbox" className="mt-1 h-4 w-4 shrink-0" aria-label={t("agentTasks.questionBulk.selectItem", { number: item.number })}
            checked={vm.questionChecked(item.id)} onChange={() => vm.toggleQuestion(item.id)} />
          <div className="min-w-0 flex-1 space-y-2">
            <h3 className="break-words font-medium">{t(item.blocking ? "agentTasks.questionTitle" : "agentTasks.questionTitleOpen")} #{item.number} · {item.agent_name} · {item.id}</h3>
            {recommendation && <div className="flex flex-wrap items-center gap-2 text-sm">
              <Badge variant={recommendation.recommendation === "archive" ? "warning" : "secondary"}>{t(`agentTasks.questionBulk.recommendation.${recommendation.recommendation}`)}</Badge>
              <span className="text-muted-foreground">{t(`agentTasks.questionBulk.reasonCode.${recommendation.reason_code}`, { days: vm.questionAnalysisStaleDays })}</span>
            </div>}
            {item.origin_demand_id ? <Link className="text-sm underline" to={`/demands?message=${item.origin_demand_id}`}>{t("agentTasks.questionTask")}</Link> : <p className="text-sm text-muted-foreground">{t("agentTasks.questionUnlinked")}</p>}
            <p className="text-xs text-muted-foreground">{date(item.created_at)}</p>
            <p className="whitespace-pre-wrap break-words text-sm">{item.question}</p>
            {item.context && <p className="whitespace-pre-wrap break-words text-sm text-muted-foreground">{item.context}</p>}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => { setQuestion({ id: item.id, text: item.question }); setAnswer(""); vm.answerQuestion.reset(); }}>{t("agentTasks.answer")}</Button>
              <Button size="sm" variant="outline" disabled={vm.archivingQuestion && vm.archiving?.id === item.id}
                aria-label={t("agentTasks.archiveQuestion.button", { number: item.number })}
                onClick={() => vm.askArchiveQuestion({ id: item.id, number: item.number, question: item.question })}>
                {vm.archivingQuestion && vm.archiving?.id === item.id && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}{t("agentTasks.archiveQuestion.label")}</Button>
            </div>
          </div>
        </div>
      </section>;
    })}
    {!vm.questionsLoading && !vm.questionsError && vm.questions.length === 0 && <p className="text-sm text-muted-foreground">{t("agentTasks.answersEmpty")}</p>}
    {vm.questions.length > 0 && vm.visibleQuestions.length === 0 && <p className="text-sm text-muted-foreground">{t("agentTasks.questionBulk.filterEmpty")}</p>}
  </section>;
  const questionDialog = (<ConfirmDialog open={Boolean(question)} title={t("agentTasks.questionTitle")} description={question?.text} variant="default"
      confirmLabel={t("agentTasks.answer")} loading={vm.answerQuestion.isPending} error={vm.answerQuestion.error?.message} confirmDisabled={!answer.trim()}
      onCancel={() => { if (!vm.answerQuestion.isPending) setQuestion(null); }}
      onConfirm={() => { if (question) vm.answerQuestion.mutate({ id: question.id, answer }, { onSuccess: () => setQuestion(null) }); }}>
      <label className="block space-y-1 text-sm">{t("agentTasks.answer")}<Textarea className="resize-none" value={answer} onChange={e => setAnswer(e.target.value)} /></label>
    </ConfirmDialog>
  );

  const analysisButton = <Button aria-busy={vm.analysisBusy} disabled={vm.analysisBusy || vm.analysis.loading || vm.nothingToAnalyse || (vm.analysis.unavailable && vm.analysis.enabled !== false)} onClick={vm.runAnalysis}>
    {vm.analysisBusy && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}{t("agentTasks.analysis.start")}</Button>;
  // The questions' share of the result, appended to the triage line.
  const questionPart = vm.questionAnalysis.summary ? t("agentTasks.analysis.questions", { count: vm.questionAnalysis.summary.total, total: vm.questionAnalysis.summary.total, archive: vm.questionAnalysis.summary.archive })
    : vm.questionAnalysis.error ? t("agentTasks.analysis.questionsFailed") : vm.questionAnalysis.loading ? t("agentTasks.analysis.questionsRunning") : null;
  const withQuestions = (text: string) => questionPart ? `${text} · ${questionPart}` : text;
  const listTab = vm.tab === "tasks" || vm.tab === "decisions" || vm.tab === "incubation";
  const approvalsEmpty = vm.tab === "approvals" && !vm.query.isLoading && !vm.query.isError && vm.approvalsCount === 0;

  // What needs attention at a glance (2026-11-19). A card opens its list and brings it into
  // view: the batch panel sits between them, so the click looked like it did nothing (2026-12-29).
  const needsMarcelo: Situation[] = ["stuck", "approvals", "answers"];
  const openCard = (key: Situation) => { vm.openSituation(key); listStart.current?.scrollIntoView?.({ block: "start", behavior: "smooth" }); };
  const summaryStrip = <div role="group" aria-label={t("agentTasks.summary.label")} className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
    {SITUATIONS.map(key => <button key={key} type="button" aria-pressed={vm.situation === key} onClick={() => openCard(key)}
      className={`rounded-md border p-3 text-left transition-colors hover:bg-muted focus-visible:outline focus-visible:outline-2 ${needsMarcelo.includes(key) && vm.summary[key] > 0 ? "border-amber-400 bg-amber-50 dark:bg-amber-950/30" : ""} ${vm.situation === key ? "ring-2 ring-primary" : ""}`}>
      <span className="block text-xs text-muted-foreground">{t(`agentTasks.summary.${key}`)}</span>
      <span className="block text-2xl font-semibold tabular-nums">{vm.summary[key]}</span>
    </button>)}
  </div>;

  // The task opens under its own row (29/12/2026, Marcelo: "mostrar a tarefa abaixo da linha ao
  // clicar na linha, abre e recolhe").
  const chosen = shown.filter(item => vm.selectedIds.includes(item.id));
  const bulkActions = (["approve", "reject", "archive", "restore"] as const)
    .filter(action => chosen.length > 0 && chosen.every(item => vm.allowed(item, action)));
  const toggleRow = (id: string) => vm.setSelectedId(selected?.id === id ? null : id);
  const detailSection = selected ? <section aria-label={t("agentTasks.detail")} className="space-y-3">
      <h3 className="font-semibold">#{selected.number} · {selected.subject}</h3>
      <p className="text-sm text-muted-foreground">{vm.agentName(selected)} · {t("agentTasks.attempts", { count: selected.dispatch_attempts })}</p>
      {selected.dispatch_status === "waiting_quota" && <MessageLabels demand={selected} detail />}
      {selected.analysis && <div className="space-y-1 border-l-2 pl-3 text-sm">
        <p>{selected.analysis.summary}</p><p className="text-muted-foreground">{selected.analysis.reason}</p>
        <p>{t("agentTasks.recommendation")}: {selected.analysis.recommendation}</p>
        {selected.analysis.related_message_id && <Link className="underline" to={`/demands?message=${selected.analysis.related_message_id}`}>{t("agentTasks.relatedMessage")}</Link>}
        <p className="text-xs text-muted-foreground">{t("agentTasks.analyzedAt")}: {date(selected.analysis.analyzed_at)}</p>
      </div>}
      {selected.dispatch_error && selected.dispatch_status !== "waiting_quota" && <p className="break-words text-sm text-destructive"><AlertCircle className="mr-1 inline h-4 w-4" />{selected.dispatch_error}</p>}
      {workState(selected) === "uncertain" && <p className="text-sm">{t("agentTasks.uncertainHint")}</p>}
      {selected.moodle_approval && <p className="text-sm rounded border p-3">{t("agentTasks.moodleRelated")} · {t(`agentTasks.moodleStates.${selected.moodle_approval.outcome === "completed" ? "completed" : selected.moodle_approval.state}`)}
        <Link className="ml-2 underline" to="/demands?tab=agent-work&workTab=approvals">{t("agentTasks.groups.moodle")}</Link></p>}
      {selected.requires_approval && <p className="text-sm">{t("agentTasks.approvalHint")}</p>}
      {selected.decision_reason && <p className="whitespace-pre-wrap text-sm">{t("agentTasks.reason")}: {selected.decision_reason}</p>}
      {selected.dispatch_outcome && <p className="whitespace-pre-wrap break-words rounded-md border border-amber-500/40 bg-amber-500/10 p-2 text-sm">
        <span className="font-medium">{t(`agentTasks.outcomes.${selected.dispatch_outcome}`)}</span>{selected.outcome_note ? `: ${selected.outcome_note}` : ""}</p>}
      <div className="flex flex-wrap gap-2">
        {(["approve", "reject", "postpone", "drop", "restore", "reconcile", "record_investigation", "confirm_inactive", "retry", "authorize_retry", "continue", "done_by", "close_delivered", "archive", "delete"] as const).filter(action => vm.allowed(selected, action)).map(action => <Button key={action} size="sm" variant={action === "delete" ? "destructive" : action === "approve" ? "default" : "outline"} onClick={() => vm.ask(selected, action)}>{actionLabel(action)}</Button>)}
        <Link className="self-center text-sm text-primary underline" to={`/demands?message=${selected.id}`}>{t("agentTasks.openMessages")}</Link>
      </div>
      {selected.blocked_actions?.approve && selected.dispatch_status === null && <p className="text-sm text-muted-foreground">{t(`agentTasks.blocked.${selected.blocked_actions.approve}`)}</p>}
      {selected.status !== "archived" && (["archive", "delete"] as const).some(action => selected.blocked_actions?.[action]) && <ul className="space-y-1 text-sm text-muted-foreground" aria-label={t("agentTasks.blockedTitle")}>
        {(["archive", "delete"] as const).filter(action => selected.blocked_actions?.[action]).map(action => <li key={action}>
          <span className="font-medium">{t("agentTasks.blockedAction", { action: actionLabel(action) })}</span> {selected.blocked_actions?.[action] === "execution_check_evidence"
            ? t("demands:ruleErrors.EXECUTION_CHECK_EVIDENCE")
            : t(`agentTasks.blocked.${selected.blocked_actions?.[action]}`)}</li>)}
      </ul>}
      {vm.dependenciesError && <p role="alert">{t("agentTasks.dependenciesError")}</p>}
      {vm.sourcesError && <p role="alert">{t("agentTasks.sourcesError")}</p>}
      {vm.dependencies.length > 0 && <div><h4 className="text-sm font-medium">{t("agentTasks.dependencies")}</h4><ul className="mt-1 space-y-1 text-sm">
        {vm.dependencies.map(task => task && <li key={task.id}>#{task.number} · {task.title} — {t(`agentTasks.taskStates.${task.status}`)}</li>)}
      </ul></div>}
      {vm.sources.length > 0 && <div><h4 className="text-sm font-medium">{t("agentTasks.sources")}</h4><ul className="mt-1 space-y-1 text-sm">
        {vm.sources.map(item => <li key={item.id}><Link className="text-primary underline" to={`/demands?message=${item.id}`}>#{item.number} · {item.subject}</Link>
          {item.dispatch_error?.includes("uncertain") && <span className="ml-2">{t("agentTasks.states.uncertain")}</span>}</li>)}
      </ul></div>}
      {selected.consolidated_into_id && <Link className="text-sm text-primary underline" to={`/demands?message=${selected.consolidated_into_id}`}>{t("agentTasks.openSummary")}</Link>}
      <div className="max-h-96 overflow-auto break-words text-sm"><Markdown content={selected.body} /></div>
      {selected.dispatch_result && <details><summary className="cursor-pointer text-sm">{t("agentTasks.result")}</summary><div className="mt-2 max-h-96 overflow-auto break-words text-sm"><Markdown content={selected.dispatch_result} /></div></details>}
      <details><summary className="cursor-pointer text-sm">{t("agentTasks.history")}</summary>
        {vm.history.isLoading ? <p role="status">{t("agentTasks.loading")}</p> : vm.history.isError ? <p role="alert">{t("agentTasks.historyError")}</p> : <ol className="mt-2 space-y-3 text-sm">{(vm.history.data ?? []).map(event => <li key={event.id} className="border-l-2 pl-3">
          <p>{t(`agentTasks.events.${event.action}`, { defaultValue: event.action })} · {event.actor} · {date(event.created_at)}</p>
          {Boolean(event.payload?.run_id) && <p className="break-all font-mono text-xs">{String(event.payload?.run_id)}</p>}
          {Boolean(event.payload?.reason) && <p>{String(event.payload?.reason)}</p>}
          {Boolean(event.payload?.evidence_ref) && <p className="break-words">{t("agentTasks.evidence")}: {String(event.payload?.evidence_ref)}</p>}
          {Boolean(event.payload?.error) && <p className="break-words text-destructive">{String(event.payload?.error)}</p>}
          {Boolean(event.payload?.result) && <details><summary>{t("agentTasks.result")}</summary><Markdown content={String(event.payload?.result)} /></details>}
        </li>)}</ol>}
      </details>
    </section> : null;

  return <div className="space-y-4 pt-4">
    <AgentSecurityPanel />
    {summaryStrip}
    <BatchResolutionView vm={batch} />
    {!batch.enabled && <div className="space-y-2">
      {analysisButton}
      <p className="text-xs text-muted-foreground">{t(vm.tab === "answers" ? "agentTasks.analysis.scopeAnswers" : "agentTasks.analysis.scope")}</p>
      <div className="min-h-12 text-sm" aria-live="polite" aria-atomic="true">
        {vm.analysis.loading ? <p role="status">{t("agentTasks.analysis.loading")}</p>
          // Nothing pending in this scope: no tasks, incubations, approvals or questions to analyse.
          : vm.nothingToAnalyse && !vm.analysisBusy ? <div role="status" className="space-y-1">
              <p className="text-muted-foreground">{t("agentTasks.analysis.nothing")}</p>
              {vm.analysis.run && <p className="text-xs text-muted-foreground">{t("agentTasks.analysis.lastRun", { date: date(vm.analysis.run.finished_at ?? vm.analysis.run.created_at), processed: vm.analysis.run.processed, total: vm.analysis.run.total, applied: vm.analysis.run.applied })}</p>}
            </div>
          // Off on this installation (MESSAGE_TRIAGE_ENABLED=false): say so, and show the last
          // task analysis only as dated history, never as if it were the current state (2026-11-15).
          : vm.analysis.enabled === false ? <div role="status" className="space-y-1">
              <p>{questionPart ? `${t("agentTasks.analysis.disabled")} ${questionPart}` : t("agentTasks.analysis.disabled")}</p>
              {vm.analysis.run && <p className="text-xs text-muted-foreground">{t("agentTasks.analysis.lastRun", { date: date(vm.analysis.run.finished_at ?? vm.analysis.run.created_at), processed: vm.analysis.run.processed, total: vm.analysis.run.total, applied: vm.analysis.run.applied })}</p>}
            </div>
          : vm.analysis.error ? <div role="alert"><p>{t("agentTasks.analysis.unavailable")}</p><Button size="sm" variant="outline" onClick={vm.analysis.refresh}>{t("agentTasks.retryLoad")}</Button></div>
          : vm.analysis.run?.status === "failed" ? <div role="alert"><p>{t("agentTasks.analysis.failed")}</p>{vm.analysis.run.error && <p className="break-words">{vm.analysis.run.error}</p>}</div>
          : vm.analysis.run ? <p role="status">{withQuestions(t(`agentTasks.analysis.${vm.analysis.run.status}`, { date: date(vm.analysis.run.finished_at ?? vm.analysis.run.created_at), processed: vm.analysis.run.processed, total: vm.analysis.run.total, applied: vm.analysis.run.applied }))}</p>
          : questionPart ? <p role="status">{questionPart}</p>
          : <p role="status" className="text-muted-foreground">{t("agentTasks.analysis.ready")}</p>}
      </div>
    </div>}
    {vm.notice && <p role="status" className="text-sm">{t("agentTasks.saved")}</p>}
    {vm.promotedTask && <Link className="text-sm underline" to={`/demands?message=${vm.promotedTask.id}`}>{t("agentTasks.viewPromotedTask", { number: vm.promotedTask.number })}</Link>}
    <div ref={listStart} className="scroll-mt-4" />
    <p className="text-sm text-muted-foreground">{t(`agentTasks.tabDescriptions.${vm.tab}`)}</p>
    {vm.tab === "answers" && questionSection}
    <div className="flex flex-wrap gap-2">
      <Select aria-label={t("agentTasks.view")} value={vm.situation ?? vm.view} onChange={e => vm.openSituation(e.target.value as Situation)} className="w-full sm:w-56">
        {SITUATIONS.map(key => <option key={key} value={key}>{t(`agentTasks.summary.${key}`)} ({vm.summary[key]})</option>)}
        {/* An old link can open a view no card has: name it instead of showing a wrong one. */}
        {!vm.situation && <option value={vm.view}>{t(`agentTasks.views.${vm.view}`)}</option>}
      </Select>
      {(listTab || vm.tab === "approvals") && <>
      {vm.tab === "incubation" && <Select aria-label={t("agentTasks.incubationStage")} value={vm.view} onChange={e => vm.setView(e.target.value)} className="w-full sm:w-56">
        {vm.views.map(view => <option key={view} value={view}>{t(view === "incubation" ? "agentTasks.incubationOpen" : `agentTasks.views.${view}`)}{vm.counts[view] !== undefined ? ` (${vm.counts[view]})` : ""}</option>)}
      </Select>}
      <Select aria-label={t("agentTasks.context")} value={vm.context} onChange={e => vm.setContext(e.target.value)} className="w-full sm:w-56">
        <option value="all">{t("agentTasks.allContexts")}</option>
        {vm.contexts.map(context => <option key={context.key} value={context.key}>{context.label ?? t("agentTasks.unclassified")}</option>)}
      </Select>
      <Select aria-label={t("agentTasks.agentFilter")} value={vm.agent} onChange={e => vm.setAgent(e.target.value)} className="w-full sm:w-52">
        <option value="all">{t("agentTasks.allAgents")}</option>{vm.agents.map(agent => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
      </Select>
      <Input ref={searchInput} aria-label={t("agentTasks.search")} placeholder={t("agentTasks.search")} value={vm.search} onChange={e => vm.setSearch(e.target.value)} onCompositionStart={() => vm.setComposing(true)} onCompositionEnd={() => vm.setComposing(false)} className="min-w-0 sm:max-w-xs" />
      {vm.search && <Button variant="outline" onClick={() => { vm.setSearch(""); searchInput.current?.focus(); }}>{t("agentTasks.clearSearch")}</Button>}
      <label className="space-y-1 text-sm">{t("agentTasks.createdFrom")}<Input type="date" className="dark:[color-scheme:dark]" value={vm.from} onChange={e => vm.setFrom(e.target.value)} /></label>
      <label className="space-y-1 text-sm">{t("agentTasks.createdTo")}<Input type="date" className="dark:[color-scheme:dark]" value={vm.to} min={vm.from || undefined} onChange={e => vm.setTo(e.target.value)} /></label>
      </>}
    </div>
    {vm.approvalsFiltered && !approvalsEmpty && <div className="flex flex-wrap items-center gap-2 text-sm">
      <p role="status">{vm.approvalsShown === null ? t("agentTasks.approvalSections.filterOn") : t(vm.approvalsShown === 0 ? "agentTasks.approvalSections.filteredNone" : "agentTasks.approvalSections.filtered", { shown: vm.approvalsShown, total: vm.approvalsCount })}</p>
      <Button size="sm" variant="outline" onClick={vm.clearFilters}>{t("agentTasks.clearFilters")}</Button>
    </div>}
    {approvalsEmpty && <p className="text-sm text-muted-foreground">{t("agentTasks.approvalSections.empty")}</p>}
    {vm.tab === "approvals" && vm.total > 0 && <h3 className="font-semibold">{t("agentTasks.approvalSections.queue", { count: vm.total })}</h3>}
    {vm.selectedIds.length > 0 && <div className="flex flex-wrap items-center gap-2" role="region" aria-label={t("agentTasks.bulkSelection")}>
      <span className="text-sm">{t("agentTasks.selectedCount", { count: vm.selectedIds.length })}</span>
      {/* The same buttons as each task (29/12/2026, Marcelo: "tem que interagir de acordo com os botões
          das tarefas"): an action shows only when every selected task offers it. */}
      {bulkActions.map(action => <Button key={action} size="sm" variant={action === "approve" ? "default" : "outline"}
        onClick={() => vm.askBulk(action)}>{t(`agentTasks.bulk.${action}`, { count: vm.selectedIds.length })}</Button>)}
      {bulkActions.length === 0 && <span className="text-xs text-muted-foreground">{t("agentTasks.bulk.none")}</span>}
    </div>}
    {vm.briefId && vm.tab !== "answers" && <TaskBriefPanel brief={vm.brief} onClose={() => vm.setBriefId(null)} onAction={vm.ask}
      elsewhere={{ run: id => vm.elsewhere.mutate(id), isPending: vm.elsewhere.isPending, isError: vm.elsewhere.isError, off: vm.elsewhereOff }} />}
    {vm.bulkResults.length > 0 && <ul role="status" className="space-y-1 text-sm">{vm.bulkResults.map(result => <li key={result.id}>
      {result.number ? `#${result.number} · ${result.subject}` : result.subject ?? result.id}: {t(`agentTasks.bulkStatus.${result.status}`)}{result.detail ? ` — ${result.detail}` : ""}
    </li>)}</ul>}
    {(listTab || (vm.tab === "approvals" && (vm.query.isLoading || vm.query.isError || vm.total > 0))) && (vm.query.isLoading ? <p role="status" className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" />{t("agentTasks.loading")}</p>
      : vm.query.isError ? <div role="alert"><p>{t("agentTasks.loadError")}</p><Button variant="outline" onClick={() => void vm.query.refetch()}>{t("agentTasks.retryLoad")}</Button></div>
      : <>
        <div className="overflow-x-auto rounded-md border">
          {/* The server pages this list: one pager, and sorting only when every row is here (2026-12-29). */}
          <Table paginate={false} sortable={vm.total <= vm.items.length}><TableHeader><TableRow>
            <TableHead><input ref={element => { if (element) element.indeterminate = vm.selectedIds.length > 0 && vm.selectedIds.length < shown.length; }} type="checkbox" aria-label={t("agentTasks.selectPage")} checked={shown.length > 0 && vm.selectedIds.length === shown.length} disabled={!shown.length} onChange={vm.togglePage} /></TableHead>
            <TableHead>{t("agentTasks.task")}</TableHead><TableHead>{t("agentTasks.owner")}</TableHead>
            <TableHead>{t("agentTasks.context")}</TableHead><TableHead>{t("agentTasks.state")}</TableHead><TableHead>{t(vm.group === "incubation" ? "agentTasks.deadline" : "agentTasks.nextCheck")}</TableHead><TableHead>{t("agentTasks.rowActions")}</TableHead>
          </TableRow></TableHeader><TableBody>
            {!shown.length && <TableRow><TableCell colSpan={7} className="py-8 text-center text-muted-foreground">{t("agentTasks.empty")}</TableCell></TableRow>}
            {shown.map(item => <Fragment key={item.id}><TableRow data-state={selected?.id === item.id ? "selected" : undefined}
              className="cursor-pointer" onClick={() => toggleRow(item.id)}>
              <TableCell onClick={e => e.stopPropagation()}><input type="checkbox" aria-label={t("agentTasks.selectItem", { number: item.number })} checked={vm.selectedIds.includes(item.id)} onChange={() => vm.toggle(item.id)} /></TableCell>
              <TableCell className="min-w-56 max-w-lg"><button type="button" aria-expanded={selected?.id === item.id} className="cursor-pointer text-left font-medium hover:underline focus-visible:outline focus-visible:outline-2" onClick={e => { e.stopPropagation(); toggleRow(item.id); }}>
                <span className="mr-2 font-mono text-muted-foreground">#{item.number}</span>{item.subject}
              </button>{item.analysis && <div className="mt-1 space-y-1 text-xs">
                <p>{item.analysis.summary}</p><p className="text-muted-foreground">{item.analysis.reason}</p>
                <p><span className="font-medium">{t("agentTasks.recommendation")}: </span>{item.analysis.recommendation}</p>
              </div>}</TableCell>
              <TableCell>{vm.agentName(item)}</TableCell><TableCell>{vm.contextName(item) ?? t("agentTasks.unclassified")}</TableCell>
              <TableCell className={item.dispatch_status === "waiting_quota" || item.stuck ? "min-w-52" : undefined}>{item.stuck ? <div className="space-y-1">
                <Badge variant="warning">{t(`agentTasks.stuck.${item.stuck.reason}`)}</Badge>
                {item.stuck.since && <p className="text-xs text-muted-foreground">{t("agentTasks.brief.since", { date: date(item.stuck.since) })}</p>}
              </div> : item.dispatch_status === "waiting_quota" ? <MessageLabels demand={item} /> : item.waiting_check_number ? <Badge variant="outline">{t("agentTasks.waitingCheck", { number: item.waiting_check_number })}</Badge> : vm.progress(item) ? <ProgressCell progress={vm.progress(item)!} date={date} /> : <Badge variant={["uncertain", "failed", "overdue"].includes(vm.state(item)) ? "warning" : "outline"}>{t(`agentTasks.states.${vm.state(item)}`)}</Badge>}</TableCell>
              <TableCell className="whitespace-nowrap">{date(vm.group === "incubation" ? item.matures_at : vm.state(item) === "waiting" || vm.progress(item)?.kind === "queued" ? item.scheduled_at : null)}</TableCell>
              <TableCell onClick={e => e.stopPropagation()}><div className="flex flex-wrap gap-2">{item.status !== "archived" && <Button size="sm" variant={item.stuck ? "default" : "outline"}
                aria-label={t("agentTasks.analyzeItem", { number: item.number })} onClick={() => vm.setBriefId(item.id)}><Sparkles className="mr-1 h-3.5 w-3.5" />{t("agentTasks.analyze")}</Button>}
                <Button size="sm" variant="outline" disabled={!vm.allowed(item, item.status === "archived" ? "restore" : "archive")}
                aria-label={t(item.status === "archived" ? "agentTasks.restoreItem" : "agentTasks.archiveItem", { number: item.number })}
                title={item.blocked_actions?.archive ? t(`agentTasks.blocked.${item.blocked_actions.archive}`) : undefined}
                onClick={() => vm.ask(item, item.status === "archived" ? "restore" : "archive")}>{t(item.status === "archived" ? "agentTasks.actions.restore" : "agentTasks.actions.archive")}</Button></div>
                {/* The reason is on screen, not only in a hover title a touch
                    screen never shows (2026-11-19). */}
                {item.status !== "archived" && item.blocked_actions?.archive && <p className="mt-1 max-w-48 text-xs text-muted-foreground">{t(`agentTasks.blocked.${item.blocked_actions.archive}`)}</p>}</TableCell>
            </TableRow>
            {selected?.id === item.id && <TableRow className="hover:bg-transparent"><TableCell colSpan={7} className="bg-muted/30 p-4">{detailSection}</TableCell></TableRow>}
            </Fragment>)}
          </TableBody></Table>
        </div>
        <div className="flex items-center justify-between gap-2 text-sm" role="status">
          <span>{t("agentTasks.pageTotal", { page: vm.page, count: vm.total })}</span>
          <div className="flex gap-2"><Button variant="outline" size="sm" disabled={vm.page <= 1} onClick={() => vm.setPage(vm.page - 1)}>{t("agentTasks.previous")}</Button>
            <Button variant="outline" size="sm" disabled={vm.page * 25 >= vm.total} onClick={() => vm.setPage(vm.page + 1)}>{t("agentTasks.next")}</Button></div>
        </div>
      </>)}
    {vm.tab === "approvals" && vm.moodleVisible > 0 && <div className="space-y-2">
      <h3 className="font-semibold">{t("agentTasks.approvalSections.moodleCount", { count: vm.moodleVisible })}</h3>
      <MoodleApprovalPanel matches={vm.moodleMatches} />
    </div>}
    {vm.tab === "approvals" && <MissionDecisionsCard matches={vm.missionMatches} />}
    {vm.tab === "approvals" && (vm.visibleTaskApprovals.length > 0 || vm.approvals.isError) && <section aria-label={t("agentTasks.reviewsTitle")} className="space-y-2">
      <h3 className="font-semibold">{vm.approvals.isError ? t("agentTasks.reviewsTitle") : t("agentTasks.reviewsHeading", { count: vm.visibleTaskApprovals.length })}</h3>
      {vm.approvals.isError && <p role="alert">{t("agentTasks.governedError")}</p>}
      {vm.visibleTaskApprovals.map(request => <section key={request.id} className="space-y-2 rounded-md border p-4">
        <h3 className="font-medium">{t("agentTasks.governedTitle")}: {vm.taskName(request.target_id)}</h3>
        <p className="text-sm text-muted-foreground">{request.requested_by_name} · {date(request.created_at)}</p>
        <div className="flex flex-wrap gap-2"><Button size="sm" onClick={() => { setGoverned({ id: request.id, decision: "approved" }); setComments(""); vm.decideApproval.reset(); }}>{t("agentTasks.approveCompletion")}</Button>
          <Button size="sm" variant="outline" onClick={() => { setGoverned({ id: request.id, decision: "rejected" }); setComments(""); vm.decideApproval.reset(); }}>{t("agentTasks.requestRevision")}</Button></div>
      </section>)}
    </section>}
    <ConfirmDialog open={Boolean(vm.confirmation)} title={action ? actionLabel(action) : ""}
      description={vm.confirmation ? `#${vm.confirmation.item.number} · ${vm.confirmation.item.subject}` : undefined}
      confirmLabel={action ? actionLabel(action) : undefined} variant={action === "delete" ? "destructive" : "default"}
      loading={vm.mutation.isPending} error={vm.mutationError} onConfirm={vm.confirm} onCancel={vm.cancel}
      confirmDisabled={(reasonRequired && !vm.reason.trim()) || (evidenceRequired && !vm.evidence.trim()) || (runConfirmationRequired && vm.confirmation !== null && vm.runConfirmation.trim() !== vm.runIdentifier(vm.confirmation.item)) || (action === "postpone" && (!vm.postponeAt || new Date(vm.postponeAt).getTime() <= Date.now()))
        || (action === "continue" && !vm.reason.trim()) || (action === "done_by" && !relatedValid)}>
      {action === "approve" && <p className="text-sm">{t("agentTasks.approveHint")}</p>}
      {action === "archive" && <p className="text-sm">{t("agentTasks.archiveHint")}</p>}
      {action === "restore" && <p className="text-sm">{t("agentTasks.restoreHint")}</p>}
      {action === "authorize_retry" && <p className="text-sm">{t(quotaRetry ? "agentTasks.quotaResumeHint" : "agentTasks.authorizeRetryHint")}</p>}
      {action === "record_investigation" && <p className="text-sm">{t("agentTasks.investigationHint")}</p>}
      {action === "continue" && <><p className="text-sm">{t("agentTasks.continueHint")}</p>
        <label className="block space-y-1 text-sm">{t("agentTasks.missing")}<Textarea className="resize-none max-md:text-base" maxLength={4000} value={vm.reason} onChange={e => vm.setReason(e.target.value)} /></label></>}
      {action === "done_by" && <><p className="text-sm">{t("agentTasks.doneByHint")}</p>
        <label className="block space-y-1 text-sm">{t("agentTasks.relatedNumber")}<Input inputMode="numeric" autoComplete="off" placeholder="#" value={vm.relatedNumber} onChange={e => vm.setRelatedNumber(e.target.value)} className="max-md:text-base" /></label>
        <label className="block space-y-1 text-sm">{t("agentTasks.reason")}<Textarea className="resize-none max-md:text-base" maxLength={4000} value={vm.reason} onChange={e => vm.setReason(e.target.value)} /></label></>}
      {action === "close_delivered" && <p className="text-sm">{t("agentTasks.deliveredHint")}</p>}
      {runConfirmationRequired && vm.confirmation && <>{action === "confirm_inactive" && <p className="text-sm">{t("agentTasks.confirmInactiveHint")}</p>}
        <label className="block space-y-1 text-sm">{t("agentTasks.typeRun")} <code className="break-all font-mono text-xs">{vm.runIdentifier(vm.confirmation.item)}</code>
          <Input autoComplete="off" value={vm.runConfirmation} onChange={e => vm.setRunConfirmation(e.target.value)} className="font-mono max-md:text-base" /></label></>}
      {evidenceRequired && <label className="block space-y-1 text-sm">{t("agentTasks.evidence")}<Input value={vm.evidence} onChange={e => vm.setEvidence(e.target.value)} /></label>}
      {reasonRequired && <label className="block space-y-1 text-sm">{t("agentTasks.reason")}<Textarea className="resize-none" value={vm.reason} onChange={e => vm.setReason(e.target.value)} /></label>}
      {action === "postpone" && <label className="mt-3 block space-y-1 text-sm">{t("agentTasks.newDeadline")}<Input type="datetime-local" value={vm.postponeAt} onChange={e => vm.setPostponeAt(e.target.value)} /></label>}
    </ConfirmDialog>
    <ConfirmDialog open={Boolean(vm.bulkConfirmation)} title={t(`agentTasks.bulk.${vm.bulkConfirmation?.action ?? "archive"}`, { count: vm.bulkConfirmation?.items.length ?? 0 })}
      confirmLabel={t(`agentTasks.bulk.${vm.bulkConfirmation?.action ?? "archive"}`, { count: vm.bulkConfirmation?.items.length ?? 0 })}
      variant={vm.bulkConfirmation?.action === "reject" ? "destructive" : "default"} loading={vm.bulk.isPending} error={vm.bulkError} onConfirm={vm.confirmBulk} onCancel={vm.cancelBulk}
      confirmDisabled={(vm.bulkConfirmation?.action === "archive" || vm.bulkConfirmation?.action === "reject") && vm.reason.trim().length < 3}>
      <p className="text-sm">{t("agentTasks.bulkHint")}</p><ul className="mt-2 max-h-64 overflow-auto text-sm">{vm.bulkConfirmation?.items.map(item => <li key={item.id}>#{item.number} · {item.subject}</li>)}</ul>
      {(vm.bulkConfirmation?.action === "archive" || vm.bulkConfirmation?.action === "reject") && <label className="mt-3 block space-y-1 text-sm">{t(vm.bulkConfirmation?.action === "reject" ? "agentTasks.bulk.rejectReason" : "agentTasks.archiveReason")}
        <Textarea className="resize-none max-md:text-base" maxLength={4000} value={vm.reason} onChange={e => vm.setReason(e.target.value)} /></label>}
    </ConfirmDialog>
    <ConfirmDialog open={Boolean(governed)} title={t("agentTasks.governedTitle")} variant="default"
      confirmLabel={t(governed?.decision === "approved" ? "agentTasks.approveCompletion" : "agentTasks.requestRevision")}
      loading={vm.decideApproval.isPending} error={vm.decideApproval.error?.message} confirmDisabled={governed?.decision === "rejected" && !comments.trim()}
      onCancel={() => { if (!vm.decideApproval.isPending) setGoverned(null); }}
      onConfirm={() => { if (governed) vm.decideApproval.mutate({ requestId: governed.id, decision: governed.decision, comments }, { onSuccess: () => setGoverned(null) }); }}>
      <label className="block space-y-1 text-sm">{t("agentTasks.reason")}<Textarea className="resize-none" value={comments} onChange={e => setComments(e.target.value)} /></label>
    </ConfirmDialog>
    {questionDialog}
    <ConfirmDialog open={Boolean(vm.archiving)} variant="destructive" icon="trash"
      title={t("agentTasks.archiveQuestion.title", { number: vm.archiving?.number ?? "" })}
      description={vm.archiving?.question}
      confirmLabel={t("agentTasks.archiveQuestion.label")} loading={vm.archivingQuestion} error={vm.archiveQuestionError ?? undefined}
      confirmDisabled={!vm.archiveReasonValid} onCancel={vm.cancelArchiveQuestion} onConfirm={vm.confirmArchiveQuestion}>
      <p className="text-sm">{t("agentTasks.archiveQuestion.hint")}</p>
      <label className="mt-3 block space-y-1 text-sm">{t("agentTasks.archiveQuestion.reason")}
        <Textarea className="resize-none max-md:text-base" maxLength={4000} value={vm.archiveReason} onChange={e => vm.setArchiveReason(e.target.value)} /></label>
    </ConfirmDialog>
    <ConfirmDialog open={vm.bulkArchiveOpen} variant="destructive" icon="trash"
      title={t("agentTasks.questionBulk.title", { count: selectedCount })}
      confirmLabel={t("agentTasks.questionBulk.archive", { count: selectedCount })} loading={vm.bulkArchiving} error={vm.bulkArchiveError ?? undefined}
      confirmDisabled={!vm.bulkArchiveValid} onCancel={vm.cancelBulkArchiveQuestions} onConfirm={vm.confirmBulkArchiveQuestions}>
      <p className="text-sm">{t("agentTasks.questionBulk.hint", { count: selectedCount })}</p>
      {vm.overQuestionLimit && <p role="alert" className="mt-2 text-sm text-destructive">{t("agentTasks.questionBulk.limit", { max: vm.questionBulkMax })}</p>}
      <ul className="mt-2 max-h-48 overflow-auto text-sm">{vm.questions.filter(item => vm.questionChecked(item.id)).map(item =>
        <li key={item.id} className="break-words">#{item.number} · {item.agent_name} · {item.question.slice(0, 120)}</li>)}</ul>
      <label className="mt-3 block space-y-1 text-sm">{t("agentTasks.questionBulk.reasonLabel")}
        <Textarea className="resize-none max-md:text-base" maxLength={4000} value={vm.bulkArchiveReason} onChange={e => vm.setBulkArchiveReason(e.target.value)} /></label>
    </ConfirmDialog>
  </div>;
}
