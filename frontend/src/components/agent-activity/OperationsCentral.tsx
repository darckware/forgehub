import { useEffect, useMemo, useState } from "react";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { AgentActivity } from "@/hooks/useAgentActivity";
import type { ActivityTraceViewModel } from "@/hooks/useActivityTraceViewModel";
import { usePermission } from "@/hooks/usePermission";
import { OperationsRecordTabs } from "./OperationsRecordTabs";
import { OperationsScene3D } from "./OperationsScene3D";
import { buildOperationsMap } from "./operationsMap";
import { writeOperationsLocation, periodKey, type CentralTab } from "./operationsLocation";

export function OperationsCentral({ data, trace, now, selectedAgentId, onSelectAgent, userId }: {
  data: AgentActivity;
  trace: ActivityTraceViewModel;
  now: number;
  selectedAgentId: string | null;
  onSelectAgent: (id: string | null) => void;
  userId: string;
}) {

  const canMessages = usePermission("demands").can_view;
  const canAudit = usePermission("agents").can_view;
  const [tab, setTab] = useState<CentralTab>(() => {
    const saved = new URLSearchParams(location.search).get("central");
    return saved === "messages" && canMessages ? "messages" : saved === "routines" && canAudit ? "routines" : "map";
  });
  const [recordId, setRecordId] = useState(() => new URLSearchParams(location.search).get("record"));
  const [applicationId, setApplicationId] = useState<string | null>(null);
  const start = trace.windowStartMs ?? now;
  const limit = Math.min(trace.windowEndMs ?? now, now);
  const end = trace.cursor ?? limit;
  const replay = trace.cursor !== null;
  const { nodes, transfers } = useMemo(() => buildOperationsMap(data, trace.timeline, start, end, replay),
    [data, trace.timeline, start, end, replay]);
  const selected = transfers.find(item => item.id === recordId);
  const owner = nodes.find(node => node.id === selected?.ownerId);
  const activeId = applicationId ?? selectedAgentId;
  const flightWindow = replay ? trace.playbackSpeed * 3000 : 35_000;
  const animateIds = new Set(transfers.filter(item => item.at > end - flightWindow).map(item => item.id));

  function selectNode(id: string) {
    setRecordId(null);
    const next = activeId === id ? "" : id;
    setApplicationId(next.startsWith("app:") ? next : null);
    onSelectAgent(next.startsWith("app:") ? "" : next);
  }

  useEffect(() => {
    try { localStorage.setItem(periodKey(userId), trace.preset); } catch { /* Optional preference. */ }
    writeOperationsLocation({ central: tab, period: trace.preset, record: recordId,
      anchor: replay && trace.windowEndMs ? trace.windowEndMs - 60_000 : null,
      at: replay ? trace.cursor : null, agent: selectedAgentId });
  }, [tab, trace.preset, trace.cursor, trace.windowEndMs, replay, selectedAgentId, userId, recordId]);

  function selectRecord(id: string) {
    const item = transfers.find((transfer) => transfer.id === id);
    if (!item) return;
    if (trace.playing) trace.togglePlay();
    setRecordId(id);
    if (item.type === "routines" ? !canAudit : !canMessages) return;
    setTab(item.type);
  }

  return <section className="space-y-3">
    <Tabs value={tab} onValueChange={(value) => { setTab(value as CentralTab); setRecordId(null); }}>
      <TabsList className="flex h-auto flex-wrap">
        <TabsTrigger value="map">Mapa ao vivo</TabsTrigger>
        {canMessages && <TabsTrigger value="messages">Mensagens</TabsTrigger>}
        {canAudit && <TabsTrigger value="routines">Rotinas e auditorias</TabsTrigger>}
      </TabsList>
      <div className="my-2 flex flex-wrap items-center gap-2 text-xs">
        <select aria-label="Filtrar agente" className="rounded border bg-background p-2" value={selectedAgentId ?? ""} onChange={event => selectNode(event.target.value)}>
          <option value="">Todos os agentes</option>
          {data.agents.map(agent => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
        </select>
        {applicationId && <button onClick={() => selectNode("")}>Limpar aplicação ×</button>}
        {recordId && <button className="rounded border p-2" onClick={() => setRecordId(null)}>Limpar carta ×</button>}
        {selected && <span>{selected.taskNumber != null ? "Tarefa #" + selected.taskNumber : "Sem tarefa vinculada"}
          {owner && <> · Responsável pela tarefa · {owner.name}</>}</span>}
        {trace.status === "error" && <span role="alert">Histórico indisponível</span>}
        {trace.timeline?.truncated && <span>Histórico parcial</span>}
      </div>
    <div className="flex flex-wrap items-center gap-2">
      {(["1h", "2h", "6h", "24h"] as const).map((period) =>
        <button key={period} type="button" aria-pressed={trace.preset === period} onClick={() => { setRecordId(null); trace.setPreset(period); }}
          className="rounded border px-2 py-1 text-xs aria-pressed:bg-primary aria-pressed:text-primary-foreground">{period}</button>)}
      <button type="button" onClick={trace.togglePlay} className="rounded border px-2 py-1 text-xs">
        {trace.playing ? "Pausar" : "Reproduzir"}
      </button>
      {trace.playing && <select aria-label="Velocidade" value={trace.playbackSpeed} onChange={(event) => trace.setPlaybackSpeed(Number(event.target.value))} className="rounded border bg-background px-2 py-1 text-xs">
        <option value={15}>¼×</option><option value={60}>1×</option><option value={300}>5×</option>
      </select>}
      {trace.cursor !== null && <button type="button" onClick={trace.backToLive} className="rounded border px-2 py-1 text-xs">Ao vivo</button>}
      {trace.windowStartMs !== null && trace.windowEndMs !== null && <input aria-label="Instante da reprodução"
        type="range" min={trace.windowStartMs} max={Math.min(trace.windowEndMs, now)} value={end}
        onChange={(event) => { setRecordId(null); trace.setCursor(Number(event.target.value)); }} className="min-w-40 flex-1"/>}
    </div>
      <TabsContent value="map" className="mt-2">
        <OperationsScene3D nodes={nodes} transfers={transfers} animateIds={animateIds} paused={replay && !trace.playing}
          selectedId={activeId} onSelectNode={selectNode} onSelectTransfer={selectRecord}/>
      </TabsContent>
      {canMessages && <TabsContent value="messages" className="mt-2">
        <OperationsRecordTabs tab="messages" agents={data.agents} edges={data.message_edges}
          timeline={trace.timeline} agentId={selectedAgentId} messageId={recordId}
          cursor={trace.cursor} startMs={start} endMs={end}/>
      </TabsContent>}
      {canAudit && <TabsContent value="routines" className="mt-2">
        <OperationsRecordTabs tab="routines" batchId={recordId?.replace(/^audit:/, "")} agents={data.agents} edges={data.message_edges}
          timeline={trace.timeline} agentId={selectedAgentId} cursor={trace.cursor} startMs={start} endMs={end}/>
      </TabsContent>}
    </Tabs>
  </section>;
}
