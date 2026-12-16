import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import type { ActivityAgent, ActivityMessageEdge } from "@/hooks/useAgentActivity";
import type { ActivityTimeline } from "@/hooks/useAgentActivityTimeline";
import { operationsKeys, type OperationsPolicy, type Routine } from "@/hooks/useOperationsViewModel";
import { apiClient } from "@/lib/api";

interface Props {
  tab: "messages" | "routines";
  agents: ActivityAgent[];
  edges: ActivityMessageEdge[];
  timeline?: ActivityTimeline | null;
  agentId?: string | null;
  batchId?: string;
  messageId?: string | null;
  cursor?: number | null;
  startMs?: number | null;
  endMs?: number | null;
}

function RoutineRecords({ batchId, agents, timeline, agentId, cursor, startMs, endMs }: Props) {
  const { t, i18n } = useTranslation(["operationRecords", "operations", "agentActivity"]);
  const routines = useQuery({
    queryKey: operationsKeys.routines,
    queryFn: () => apiClient.get<Routine[]>("/api/v1/operations/routines"),
  });
  const policy = useQuery({
    queryKey: operationsKeys.policy,
    queryFn: () => apiClient.get<OperationsPolicy | null>("/api/v1/operations/policy"),
  });
  const [kind, setKind] = useState("");
  const filter = (id: string, type: string) => (!agentId || id === agentId) && (!kind || kind === type);
  const items = (timeline?.routines ?? []).filter((item) => {
    const at = Date.parse(item.occurrence_at);
    if (batchId) return item.audit_batch_id === batchId && (!agentId || item.agent_id === agentId);
    return filter(item.agent_id, item.routine_kind) && at >= (startMs ?? -Infinity) &&
      at <= Math.min(cursor ?? Infinity, endMs ?? Infinity);
  }).sort((a, b) => b.occurrence_at.localeCompare(a.occurrence_at));
  const catalog = (routines.data ?? []).filter((r) => filter(r.agent_id, r.kind));
  const date = (value: string) => new Date(value).toLocaleString(i18n.language);
  return <section className="space-y-4 rounded-lg border bg-card p-4">
    <Select aria-label={t("operations:kind")} value={kind} onChange={(e) => setKind(e.target.value)}>
      <option value="">{t("allKinds")}</option>
      {["maintenance", "audit", "monitoring", "improvement", "report", "coordination"].map((k) =>
        <option key={k} value={k}>{t("operations:kinds." + k)}</option>)}
    </Select>
    <h3 className="font-semibold">{t("operations:tabs.runs")}</h3>
    {!items.length && <p className="text-sm text-muted-foreground">{t("operations:noRuns")}</p>}
    <ul className="divide-y">{items.map((item) => {
      const completedAfterCursor = cursor != null && item.finished_at && Date.parse(item.finished_at) > cursor;
      return <li key={item.key} className="space-y-1 py-2 text-sm">
        <p><strong>{item.title}</strong> · {agents.find((agent) => agent.id === item.agent_id)?.name ?? "—"}</p>
        <p>{date(item.occurrence_at)} · {completedAfterCursor ? t("inProgressUnknown") : t("agentActivity:trace.routine.outcome." + item.outcome)}</p>
        {!completedAfterCursor && <><p className="break-words">{item.detail}</p>
          {item.canonical_path && item.canonical_path !== "/operations" ? <Link className="text-primary underline" to={item.canonical_path}>{item.message_number && !item.audit_batch_id ? t("operations:messageNumber", {number: item.message_number}) : t("operations:auditBatch")}</Link> : <p className="text-xs text-muted-foreground">{t("noEvidence")}</p>}</>}
      </li>;
    })}</ul>
    <h3 className="font-semibold">{t("schedule")}</h3>
    {routines.isError && <p role="alert">{t("operations:loadError")}</p>}
    {routines.isLoading && <p>{t("operations:loading")}</p>}
    {routines.isSuccess && !catalog.length && <p>{t("operations:noRoutines")}</p>}
    {catalog.map((r) => <details key={r.id} className="rounded border p-2 text-sm">
      <summary className="cursor-pointer font-medium">{r.title} · {r.agent_name ?? "—"} · {r.enabled && r.next_occurrences[0] ? date(r.next_occurrences[0]) : t(r.enabled ? "noNext" : "operations:paused")}</summary>
      <p className="mt-2 whitespace-pre-wrap">{r.instructions}</p>
      {r.expected_evidence && <p>{t("operations:expectedEvidence")} · {r.expected_evidence}</p>}
      {r.linked_audit_checks.length > 0 && <p>{r.linked_audit_checks.join(", ")}</p>}
    </details>)}
    <details className="rounded border p-2 text-sm"><summary className="cursor-pointer">{t("policy")}</summary>
      {policy.isLoading ? t("operations:loading") : policy.isError ? <p role="alert">{t("operations:loadError")}</p> : policy.data ? <><p>{t("operations:policyVersion", { version: policy.data.version })}</p><p className="whitespace-pre-wrap">{policy.data.content}</p></> : t("operations:noPolicy")}
    </details>
  </section>;
}

export function OperationsRecordTabs(props: Props) {
  return props.tab === "routines" ? <RoutineRecords {...props} /> : <MessageRecords {...props} />;
}

function MessageRecords({ agents, edges, timeline, agentId, messageId, cursor, startMs, endMs }: Props) {
  const { t, i18n } = useTranslation("operationRecords");
  const [query, setQuery] = useState("");
  const [direction, setDirection] = useState("");
  const [status, setStatus] = useState("");
  const names = new Map(agents.map((a) => [a.id, a.name]));
  const rows = new Map<string, {
    id: string; at: string; from: string | null; to: string | null; fromName?: string | null;
    toName?: string | null; subject: string | null; path: string; task?: number | null;
    number?: number | null; status?: string;
  }>();
  for (const msg of timeline?.messages ?? []) {
    rows.set(msg.id, {id: msg.id, at: msg.at, from: msg.from_agent_id, to: msg.target_agent_id,
      subject: msg.subject, path: msg.canonical_path, number: msg.number, task: msg.task_number});
  }
  for (const edge of edges) {
    const existing = rows.get(edge.message_id);
    rows.set(edge.message_id, {id: edge.message_id, at: edge.sent_at, from: edge.from_agent_id,
      to: edge.target_agent_id, fromName: edge.from_agent_name ?? edge.channel, toName: edge.target_agent_name,
      subject: edge.subject, path: edge.canonical_path, task: edge.task_number ?? existing?.task,
      number: existing?.number, status: cursor == null || Date.parse(edge.updated_at) <= cursor ? edge.dispatch_status : undefined});
  }
  const inWindow = Array.from(rows.values()).filter((r) => {
    const time = Date.parse(r.at);
    return time >= (startMs ?? (timeline ? Date.parse(timeline.start) : -Infinity)) &&
      time <= Math.min(endMs ?? (timeline ? Date.parse(timeline.end) : Infinity), cursor ?? Infinity) &&
      (!agentId || r.from === agentId || r.to === agentId) && (!messageId || r.id === messageId);
  });
  const states = [...new Set(inWindow.flatMap((r) => r.status ? [r.status] : []))].sort();
  const shown = inWindow.filter((r) => {
    if (agentId && direction && (direction === "out" ? r.from : r.to) !== agentId) return false;
    if (states.includes(status) && r.status !== status) return false;
    return [r.subject, r.number, r.task, r.fromName ?? names.get(r.from ?? ""), r.toName ?? names.get(r.to ?? "")]
      .join(" ").toLocaleLowerCase().includes(query.trim().toLocaleLowerCase().replace(/^#/, ""));
  }).sort((a,b) => Date.parse(b.at) - Date.parse(a.at));
  return <section className="space-y-3 rounded-lg border bg-card p-4">
    <div className="grid gap-2 sm:grid-cols-3">
      <Input aria-label={t("search")} placeholder={t("search")} value={query} onChange={(e) => setQuery(e.target.value)} />
      {agentId && <Select aria-label={t("direction")} value={direction} onChange={(e) => setDirection(e.target.value)}>
        <option value="">{t("both")}</option><option value="in">{t("in")}</option><option value="out">{t("out")}</option>
      </Select>}
      <Select aria-label={t("state")} value={states.includes(status) ? status : ""} onChange={(e) => setStatus(e.target.value)}>
        <option value="">{t("allStates")}</option>{states.map((s) => <option key={s}>{s}</option>)}
      </Select>
    </div>
    {!shown.length && <p className="text-sm text-muted-foreground">{t("empty")}</p>}
    <ul className="divide-y">{shown.map((r) => <li key={r.id} className="space-y-1 py-2 text-sm">
      <Link to={r.path} className="break-words font-medium text-primary underline">{r.subject ?? t("open")}</Link>
      <p>{r.fromName ?? names.get(r.from ?? "") ?? "?"} → {r.toName ?? names.get(r.to ?? "") ?? "?"}</p>
      <p className="text-xs text-muted-foreground">{[new Date(r.at).toLocaleString(i18n.language), r.status,
        r.task != null && t("task", {number:r.task}), r.number != null && t("message", {number:r.number})].filter(Boolean).join(" · ")}</p>
    </li>)}</ul>
  </section>;
}
