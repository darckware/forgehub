import { Bot, ClipboardCheck, Factory, LayoutPanelLeft, MessageCircle, Send } from "lucide-react";
import type { AgentActivity } from "@/hooks/useAgentActivity";
import type { ActivityTimeline } from "@/hooks/useAgentActivityTimeline";
import type { SceneNode, SceneTransfer } from "./OperationsScene3D";

const applications = {
  telegram: { name: "Telegram", icon: <Send /> },
  whatsapp_group: { name: "WhatsApp", icon: <MessageCircle /> },
  workspace: { name: "Workspace", icon: <LayoutPanelLeft /> },
  factory: { name: "Factory", icon: <Factory /> },
  assistant: { name: "Assistant", icon: <Bot /> },
  auditor: { name: "Auditor", icon: <ClipboardCheck /> },
};

export interface MapTransfer extends SceneTransfer {
  at: number;
  path: string;
  type: "messages" | "routines";
  ownerId?: string | null;
}

export function buildOperationsMap(data: AgentActivity, timeline: ActivityTimeline | null,
  start: number, end: number, replay: boolean) {
  const nodes = new Map<string, SceneNode>();
  const records = new Map<string, MapTransfer>();
  function application(key: string | null | undefined) {
    if (!key || !Object.prototype.hasOwnProperty.call(applications, key)) return null;
    const id = "app:" + key;
    nodes.set(id, { id, kind: "application", ...applications[key as keyof typeof applications] });
    return id;
  }
  for (const agent of data.agents) {
    nodes.set(agent.id, { id: agent.id, name: agent.name, portrait: agent.avatar_data_url,
      kind: "agent", sex: agent.sex, liveState: replay ? undefined : agent.live?.state,
      sector: agent.sector ?? agent.department });
  }
  for (const agent of data.agents) {
    const work = agent.current_work;
    const owner = work?.task_owner_agent_id && nodes.get(work.task_owner_agent_id);
    if (!replay && work?.task_number != null) {
      const executor = nodes.get(agent.id);
      if (executor) executor.taskNumber = work.task_number;
      if (owner) owner.taskNumber = work.task_number;
    }
  }
  for (const lane of timeline?.lanes ?? []) {
    const node = nodes.get(lane.agent_id);
    const active = lane.blocks.find(block => block.task_number != null &&
      Date.parse(block.start) <= end && (!block.end || Date.parse(block.end) > end));
    if (node && active) {
      node.taskNumber = active.task_number;
      node.running = true;
    }
  }
  function inWindow(at: number) { return at >= start && at <= end; }
  for (const edge of data.message_edges) {
    const at = Date.parse(edge.sent_at);
    if (!inWindow(at)) continue;
    const from = edge.from_agent_id ?? application(edge.channel);
    const to = edge.target_agent_id;
    if (from && to) records.set(edge.message_id, {
      id: edge.message_id, from, to, at, label: edge.subject ?? "Mensagem",
      path: edge.canonical_path, taskNumber: edge.task_number, type: "messages",
      status: replay ? undefined : edge.dispatch_status === "failed" ? "Falha no envio" : edge.waiting_for_response ? "Aguardando resposta" : edge.responded_at ? "Respondida" : undefined,
      ownerId: replay ? null : edge.task_owner_agent_id,
    });
  }
  for (const msg of timeline?.messages ?? []) {
    const at = Date.parse(msg.at);
    if (!inWindow(at) || records.has(msg.id)) continue;
    records.set(msg.id, { id: msg.id, from: msg.from_agent_id, to: msg.target_agent_id,
      label: msg.subject ?? "Mensagem", at, path: msg.canonical_path, type: "messages", taskNumber: msg.task_number });
  }
  for (const run of timeline?.routines ?? []) {
    const executor = nodes.get(run.agent_id);
    if (executor && run.outcome === "running" && inWindow(Date.parse(run.occurrence_at))) executor.running = true;
    if (!run.audit_batch_id || !run.finished_at || !run.canonical_path) continue;
    const at = Date.parse(run.finished_at);
    if (!inWindow(at)) continue;
    const id = "audit:" + run.audit_batch_id;
    records.set(id, { id, from: run.agent_id, to: application("auditor")!, at,
      label: run.title, detail: run.detail, path: run.canonical_path, type: "routines", delivered: true });
  }
  application("auditor");
  application("workspace");
  return { nodes: [...nodes.values()], transfers: [...records.values()].sort((a, b) => b.at - a.at || a.id.localeCompare(b.id)) };
}
