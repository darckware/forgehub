import { useAgentSecurity } from "@/hooks/useAgentSecurity";
import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Boxes, History, LayoutGrid, Loader2, Network, Radio, RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { ActivityEventTable } from "@/components/agent-activity/ActivityEventTable";
import { ActivityPulse } from "@/components/agent-activity/ActivityPulse";
import { ActivitySwimlanes } from "@/components/agent-activity/ActivitySwimlanes";
import { AgentConstellation } from "@/components/agent-activity/AgentConstellation";
import { ActivityViewSwitch, readActivityView, type ActivityOperationalView } from "@/components/agent-activity/ActivityViewSwitch";
import { AgentInspector } from "@/components/agent-activity/AgentInspector";
import { ContinuityTimeline } from "@/components/agent-activity/ContinuityTimeline";
import { CurrentFlowBoard } from "@/components/agent-activity/CurrentFlowBoard";
import { LiveAgentCards } from "@/components/agent-activity/LiveAgentCards";
import { RequestAthosDialog } from "@/components/agent-activity/RequestAthosDialog";
import { SeverityInbox } from "@/components/agent-activity/SeverityInbox";
import { Button } from "@/components/ui/button";
import { useSyncHermesAgents } from "@/hooks/useAgent";
import { useAgentActivity, type ActivityIncident } from "@/hooks/useAgentActivity";
import { useActivityTraceViewModel } from "@/hooks/useActivityTraceViewModel";
import { useAgentActivityStreamViewModel } from "@/hooks/useAgentActivityStreamViewModel";
import { useAgentBoardViewModel } from "@/hooks/useAgentBoardViewModel";
import { cn } from "@/lib/utils";

import { OperationsCentral } from "@/components/agent-activity/OperationsCentral";
import { readOperationsLocation, writeOperationsLocation } from "@/components/agent-activity/operationsLocation";
import { useAuthStore } from "@/store/authStore";

type MainView = "cards" | "constellation" | "central";
const MAIN_VIEW_STORAGE_KEY = "forgehub:agent-activity:main:v2";

function readMainView(): MainView {
  try {
    const saved = window.localStorage.getItem(MAIN_VIEW_STORAGE_KEY);
    return saved === "cards" || saved === "constellation" ? saved : "central";
  } catch {
    return "central";
  }
}

/** Re-renders once a second so elapsed times ("42 s") keep moving between frames. */
function useNow(intervalMs = 1_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}

function openCanonicalRecord(path: string) {
  if (path.startsWith("/")) window.location.assign(path);
}

function ReservedMainState({ state }: { state: "loading" | "error" }) {
  const { t } = useTranslation("agentActivity");
  const failed = state === "error";
  return (
    <section
      role="region"
      aria-label={t("mainView.label")}
      className="flex min-h-[22rem] flex-col overflow-hidden rounded-lg border border-border bg-card"
    >
      <div className="flex min-h-11 items-center gap-2 border-b border-border px-3 py-2">
        <Radio className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
        <h2 className="text-sm font-medium">{t("mainView.label")}</h2>
      </div>
      <div className="flex min-h-[17rem] flex-1 items-center justify-center px-6 text-center">
        {failed ? (
          <p role="alert" className="max-w-md rounded-md border border-destructive/40 bg-destructive/10 px-4 py-3 text-sm text-destructive">
            {t("states.requestFailed")}
          </p>
        ) : (
          <p className="inline-flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 motion-safe:animate-spin" aria-hidden="true" />
            {t("states.loading")}
          </p>
        )}
      </div>
    </section>
  );
}

export default function AgentActivityPage() {
  const { t, i18n } = useTranslation("agentActivity");
  const security = useAgentSecurity();
  const securityByAgent = useMemo(() => new Map((security.data?.agents ?? []).map(agent => [agent.agent_id, agent.state] as const)), [security.data]);
  const stream = useAgentActivityStreamViewModel();
  const userId = useAuthStore((state) => state.user?.id ?? "local");
  const [initial] = useState(() => readOperationsLocation(userId, readMainView() === "central"));
  const trace = useActivityTraceViewModel(initial.preset, initial.cursor, initial.anchor);
  const clock = useNow();
  // Replay (phase 4): with the cursor on a past instant, the cards, constellation and pulse
  // show the frame as it stood then instead of the stream's current one.
  const replaying = trace.cursor !== null;
  const liveSnapshot = replaying ? trace.replaySnapshot : stream.snapshot;
  const now = replaying ? trace.cursor! : clock;
  const [mainView, setMainView] = useState<MainView>(() => initial.active ? "central" : readMainView());
  const activity = useAgentActivity(
    mainView === "central" && trace.preset !== "custom" ? { window_minutes: parseInt(trace.preset) * 60 } : {},
    { keepWindow: true, refetchInterval: stream.status === "live" ? 30_000 : 5_000 },
  );
  const syncHermes = useSyncHermesAgents();
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(initial.agent);
  const [monitoringIncident, setMonitoringIncident] = useState<ActivityIncident | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [operationalView, setOperationalView] = useState<ActivityOperationalView>(readActivityView);

  const handleSyncAgents = async () => {
    try {
      await syncHermes.mutateAsync();
      await activity.refetch();
    } catch {
      // syncHermes.error is displayed in UI
    }
  };

  const data = activity.data;
  // A.1: every eligible agent of the registry, external executors included (idle when
  // Messages runs nothing for them) -- the backend decides who is eligible.
  const board = useAgentBoardViewModel({
    agents: data?.agents,
    snapshot: liveSnapshot,
    isLoading: activity.isLoading,
    isError: activity.isError,
  });
  const { agents, snapshotByAgent } = board;
  const selectMainView = (next: MainView) => {
    try {
      window.localStorage.setItem(MAIN_VIEW_STORAGE_KEY, next);
    } catch {
      // Private mode / blocked storage: the choice just isn't remembered.
    }
    if (next !== "central" && mainView === "central") {
      writeOperationsLocation({ central: null, agent: null, at: null, anchor: null, record: null, period: null });
    }
    setMainView(next);
  };
  const incidentFallbackAgentId = data?.incidents.find((incident) => incident.affected_agent_id)?.affected_agent_id ?? null;
  const effectiveSelectedAgentId = selectedAgentId === ""
    ? null
    : selectedAgentId !== null && agents.some((agent) => agent.id === selectedAgentId)
    ? selectedAgentId
    : selectedAgentId === null
    ? incidentFallbackAgentId
    : null;
  const selectedAgent = agents.find((agent) => agent.id === effectiveSelectedAgentId) ?? null;
  // Lanes and events filter only on an agent the user picked, never on the incident
  // fallback the inspector opens by itself.
  const explicitAgentId = selectedAgentId ? effectiveSelectedAgentId : null;
  const unavailableSources = data?.source_freshness.filter((source) => source.status === "unavailable") ?? [];
  const staleSources = data?.source_freshness.filter((source) => source.status === "stale") ?? [];
  const recordStatus = activity.isLoading
    ? "loading"
    : activity.isError && !data
      ? "unavailable"
      : unavailableSources.length > 0 || staleSources.length > 0 || activity.isError
        ? "degraded"
        : "live";
  const RecordStatusIcon = recordStatus === "live" ? Radio : recordStatus === "loading" ? Loader2 : AlertTriangle;

  useEffect(() => {
    document.title = t("documentTitle");
  }, [t, i18n.language]);

  const selectIncident = (incident: ActivityIncident) => {
    if (incident.affected_agent_id) setSelectedAgentId(incident.affected_agent_id);
    // A host-level alert (e.g. a cron no agent owns) has nothing to select: open its record.
    else if (incident.canonical_path) openCanonicalRecord(incident.canonical_path);
  };

  const requestMonitoring = (incident: ActivityIncident) => {
    selectIncident(incident);
    setMonitoringIncident(incident);
    setDialogOpen(true);
  };


  return (
    <div className="mx-auto w-full max-w-[100rem] space-y-3">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight">{t("title")}</h1>
            <span
              role="status"
              className={cn(
                "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium",
                recordStatus === "live" && "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
                recordStatus === "loading" && "border-border bg-muted text-muted-foreground",
                recordStatus === "degraded" && "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-400",
                recordStatus === "unavailable" && "border-destructive/40 bg-destructive/10 text-destructive",
              )}
            >
              <RecordStatusIcon
                className={cn("h-3 w-3", recordStatus === "loading" && "motion-safe:animate-spin")}
                aria-hidden="true"
              />
              {recordStatus === "live" ? t("liveRecords") : t(`recordStatus.${recordStatus}`)}
            </span>
            <span
              role="status"
              data-testid="activity-stream-status"
              className={cn(
                "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-medium",
                stream.status === "live" && "border-emerald-500/40 text-emerald-700 dark:text-emerald-400",
                (stream.status === "connecting" || stream.status === "idle") && "border-border text-muted-foreground",
                stream.status === "reconnecting" && "border-amber-500/40 text-amber-700 dark:text-amber-400",
                stream.status === "error" && "border-destructive/40 text-destructive",
              )}
            >
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  stream.status === "live" ? "bg-emerald-500 motion-safe:animate-pulse" : stream.status === "error" ? "bg-destructive" : "bg-amber-500",
                )}
                aria-hidden="true"
              />
              {t(`stream.${stream.status === "idle" ? "connecting" : stream.status}`)}
            </span>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">{t("subtitle")}</p>
        </div>
        <div className="flex items-center gap-2">
          {(stream.receivedAt || data?.generated_at) && (
            <p className="font-mono text-[10px] text-muted-foreground">
              {t("updatedAt", {
                value: new Intl.DateTimeFormat(i18n.language, {
                  hour: "2-digit",
                  minute: "2-digit",
                  second: "2-digit",
                }).format(stream.receivedAt ? new Date(stream.receivedAt) : new Date(data!.generated_at)),
              })}
            </p>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={handleSyncAgents}
            disabled={syncHermes.isPending || activity.isLoading}
            className="h-8 gap-1.5 text-xs"
            title={t("syncAgentsTooltip")}
          >
            <RefreshCw
              className={cn(
                "h-3.5 w-3.5",
                (syncHermes.isPending || activity.isFetching) && "animate-spin"
              )}
            />
            {syncHermes.isPending ? t("syncingAgents") : t("syncAgents")}
          </Button>
        </div>
      </header>

      {syncHermes.isError && (
        <p
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
        >
          {t("syncError", {
            message: (syncHermes.error as Error)?.message || "Erro desconhecido",
          })}
        </p>
      )}

      {(unavailableSources.length > 0 || staleSources.length > 0) && (
        <div role="status" className="space-y-2" aria-label={t("states.sourceHealth")}>
          {unavailableSources.map((source) => (
            <p key={source.name} className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              {t("states.optionalUnavailable", { source: source.name })}
              {source.detail ? ` — ${source.detail}` : ""}
            </p>
          ))}
          {staleSources.map((source) => (
            <p key={source.name} className="flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs text-amber-700 dark:text-amber-400">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              {t("states.stale", { source: source.name })}
              {source.detail ? ` — ${source.detail}` : ""}
            </p>
          ))}
        </div>
      )}

      {replaying && (
        <div
          role="status"
          className="flex flex-col gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-300 sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="flex items-start gap-2">
            {trace.replayLoading ? (
              <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 motion-safe:animate-spin" aria-hidden="true" />
            ) : (
              <History className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            )}
            <span>
              <strong className="font-medium">
                {t("trace.replaying", {
                  time: new Intl.DateTimeFormat(i18n.language, {
                    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
                  }).format(trace.cursor!),
                })}
              </strong>{" "}
              · {t("trace.replayNote")}
            </span>
          </p>
          <Button variant="outline" size="sm" className="h-7 shrink-0 gap-1.5 text-xs" onClick={trace.backToLive}>
            <Radio className="h-3.5 w-3.5" aria-hidden="true" />
            {t("trace.live")}
          </Button>
        </div>
      )}

      {mainView !== "central" && <ActivityPulse pulse={liveSnapshot?.pulse ?? null} />}

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className={cn("min-w-0 space-y-2", mainView === "central" && "lg:col-span-2")}>
          <div role="tablist" aria-label={t("mainView.label")} className="inline-flex flex-wrap rounded-md border border-border bg-card p-0.5">
            {([
              { value: "central" as const, icon: Boxes },
              { value: "cards" as const, icon: LayoutGrid },
              { value: "constellation" as const, icon: Network },
            ]).map((option) => {
              const Icon = option.icon;
              const selected = mainView === option.value;
              return (
                <button
                  key={option.value}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => selectMainView(option.value)}
                  className={cn(
                    "inline-flex min-h-8 cursor-pointer items-center gap-1.5 rounded px-3 text-xs text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    selected && "bg-muted text-foreground shadow-sm",
                  )}
                >
                  <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                  {t(`mainView.${option.value}`)}
                </button>
              );
            })}
          </div>
          {board.status === "loading" ? (
            <ReservedMainState state="loading" />
          ) : board.status === "error" ? (
            <ReservedMainState state="error" />
          ) : mainView === "central" && data ? (
            <OperationsCentral data={{ ...data, agents }} trace={trace} now={clock} selectedAgentId={explicitAgentId}
              onSelectAgent={setSelectedAgentId} userId={userId} />
          ) : mainView === "cards" ? (
            <LiveAgentCards
              agents={agents}
              snapshotByAgent={snapshotByAgent}
              channelBadgesByAgent={board.channelBadgesByAgent}
              securityByAgent={securityByAgent}
              selectedAgentId={effectiveSelectedAgentId}
              onSelectAgent={setSelectedAgentId}
              now={now}
            />
          ) : (
            <AgentConstellation
              agents={agents}
              snapshotByAgent={snapshotByAgent}
              links={liveSnapshot?.links ?? []}
              messageEdges={data?.message_edges ?? []}
              selectedAgentId={effectiveSelectedAgentId}
              onSelectAgent={setSelectedAgentId}
              now={now}
            />
          )}
        </div>

        {mainView === "central" && liveSnapshot?.pulse && (
          <div className="lg:col-span-2"><ActivityPulse pulse={liveSnapshot.pulse} /></div>
        )}
        <aside aria-label={t("rail.title")} className={cn("grid content-start gap-3", mainView === "central" && "lg:col-span-2 lg:grid-cols-2")}>
          <SeverityInbox
            incidents={data?.incidents ?? []}
            selectedAgent={selectedAgent}
            onSelectIncident={selectIncident}
            onRequestMonitoring={requestMonitoring}
            onClearFilter={() => setSelectedAgentId("")}
          />
          <AgentInspector
            agent={selectedAgent}
            agents={agents}
            onSelectAgent={(agentId) => setSelectedAgentId(agentId)}
            onClearSelection={() => setSelectedAgentId("")}
            onOpenRecord={openCanonicalRecord}
          />
        </aside>

        {mainView !== "central" && <div className="space-y-2 lg:col-span-2">
          <ActivityViewSwitch value={operationalView} onChange={setOperationalView} />
          <div role="tabpanel" aria-label={t(`views.${operationalView}`)}>
            {operationalView === "lanes" ? (
              <ActivitySwimlanes
                trace={trace}
                agents={data?.agents ?? []}
                selectedAgentId={explicitAgentId}
                onClearAgent={() => setSelectedAgentId("")}
                onOpenRecord={openCanonicalRecord}
              />
            ) : operationalView === "events" ? (
              <ActivityEventTable
                trace={trace}
                agents={data?.agents ?? []}
                selectedAgentId={explicitAgentId}
                onOpenRecord={openCanonicalRecord}
              />
            ) : operationalView === "flow" ? (
              <CurrentFlowBoard items={data?.flow_items ?? []} />
            ) : (
              <ContinuityTimeline events={data?.timeline ?? []} selectedAgentId={effectiveSelectedAgentId} />
            )}
          </div>
        </div>}
      </div>

      <RequestAthosDialog incident={monitoringIncident} open={dialogOpen} onOpenChange={setDialogOpen} />
    </div>
  );
}
