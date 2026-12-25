import { useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ArrowRight, Box, Expand, Mail, Minimize, Pause, Play, Star, UserRound } from "lucide-react";
import { useAuthStore } from "@/store/authStore";
import type { ActivityAgent, ActivityLiveState } from "@/hooks/useAgentActivity";
import { OfficeCharacter } from "./OfficeCharacter";
import "./OperationsScene3D.css";

export interface SceneNode {
  id: string;
  name: string;
  kind: "agent" | "application";
  sector?: string | null;
  portrait?: string | null;
  icon?: ReactNode;
  running?: boolean;
  sex?: ActivityAgent["sex"];
  liveState?: ActivityLiveState["state"];
  sectorOwner?: boolean;
  taskNumber?: number | null;
}

export interface SceneTransfer {
  id: string;
  from: string;
  to: string;
  taskNumber?: number | null;
  at?: number;
  label: string;
  delivered?: boolean;
  ownerId?: string | null;
  detail?: string | null;
  status?: string;
  type?: "messages" | "routines";
}

interface Props {
  nodes: SceneNode[];
  transfers: SceneTransfer[];
  selectedId?: string | null;
  onSelectNode: (id: string) => void;
  onSelectTransfer: (id: string) => void;
  paused?: boolean;
  animateIds?: ReadonlySet<string>;
}

function Face({ node }: { node: SceneNode }) {
  if (node.portrait) return <img src={node.portrait} alt="" />;
  return node.icon ?? (node.kind === "application" ? <Box /> : <UserRound />);
}

function sectorOf(node: SceneNode) {
  return node.sector?.trim() || (node.kind === "application" ? "Aplicações" : "Sem setor");
}

const desks = [[21, 12], [48, 10], [21, 57], [54, 54]];
const stations = [[76, 19], [89.5, 21]];

type Preferences = { sector: string; pinned: string; applications: boolean; still: boolean };
const defaults: Preferences = { sector: "", pinned: "", applications: true, still: false };

export function OperationsScene3D(props: Props) {
  const userId = useAuthStore(state => state.user?.id);
  return <Scene key={userId} {...props} storageKey={userId ? "forgehub:operations-scene:" + userId : null}/>;
}

function Scene({ nodes, transfers, selectedId, onSelectNode, onSelectTransfer, paused = false, animateIds, storageKey }: Props & {storageKey: string | null}) {
  const [focus, setFocus] = useState<string | null>(null);
  const sceneRef = useRef<HTMLElement>(null);
  const [fullscreen, setFullscreen] = useState(false);

  useEffect(() => {
    const updateFullscreen = () => setFullscreen(document.fullscreenElement === sceneRef.current);
    document.addEventListener("fullscreenchange", updateFullscreen);
    return () => document.removeEventListener("fullscreenchange", updateFullscreen);
  }, []);

  async function toggleFullscreen() {
    try {
      if (document.fullscreenElement === sceneRef.current) await document.exitFullscreen();
      else await sceneRef.current?.requestFullscreen();
    } catch { /* Fullscreen can be unavailable in embedded or restricted browsers. */ }
  }
  const [finished, setFinished] = useState<Set<string>>(() => new Set());
  const marker = useId().replace(/:/g, "");
  const [prefs, setPrefs] = useState<Preferences>(() => {
    try { return { ...defaults, ...(storageKey ? JSON.parse(localStorage.getItem(storageKey) ?? "{}") : {}) }; }
    catch { return defaults; }
  });
  const { sector, still, pinned, applications } = prefs;
  function changePrefs(change: Partial<Preferences>) {
    const next = { ...prefs, ...change };
    setPrefs(next);
    try { if (storageKey) localStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* Storage is optional. */ }
  }
  const sectorOptions = [...new Set(nodes.map(sectorOf))].sort();
  const effectiveSector = sectorOptions.includes(sector) ? sector : "";
  const allNodes = new Map(nodes.map(node => [node.id, node]));
  const agents = nodes.filter(node => node.kind === "agent");
  const visible = nodes.filter(node => (applications || node.kind === "agent") &&
    (!effectiveSector || sectorOf(node) === effectiveSector || node.id === pinned));
  const visibleIds = new Set(visible.map(node => node.id));
  const events = transfers.filter(event =>
    (visibleIds.has(event.from) || visibleIds.has(event.to)) &&
    (applications || ![event.from,event.to].some(id => allNodes.get(id)?.kind === "application")) &&
    (!selectedId || event.from === selectedId || event.to === selectedId));
  const recent = events.find(event => event.from !== event.to && allNodes.has(event.from) && allNodes.has(event.to) && !finished.has(event.id) && (animateIds?.has(event.id) ?? true));
  const inspected = events.find(event => event.id === focus);
  const current = inspected ?? recent ?? events[0];
  const from = current && allNodes.get(current.from);
  const to = current && allNodes.get(current.to);
  const owner = current?.ownerId ? allNodes.get(current.ownerId) : undefined;
  const active = selectedId ? allNodes.get(selectedId) : undefined;
  const pinnedNode = allNodes.get(pinned);
  const priority = new Set([from, to, active, owner, pinnedNode, ...visible]);
  const seated = [...priority].filter((node): node is SceneNode => node?.kind === "agent").slice(0, 4)
    .sort((a,b) => sectorOf(a).localeCompare(sectorOf(b)) || a.name.localeCompare(b.name));
  const apps = [...priority].filter((node): node is SceneNode => node?.kind === "application").slice(0, 2);
  const positions = new Map<SceneNode, number[]>();
  const occupants = new Map<SceneNode, number>();
  seated.forEach((node,index) => {
    const separate = seated.length <= 2 && sectorOf(node) !== sectorOf(seated[0]);
    const seat = separate ? 2 : index;
    occupants.set(node, seat);
    positions.set(node, desks[seat]);
  });
  apps.forEach((node,index) => positions.set(node, stations[index]));
  const start = from && positions.get(from);
  const end = to && positions.get(to);
  const moving = !!recent && !inspected;
  const time = current?.at ? new Date(current.at).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";
  const eventTitle = current?.taskNumber != null ? "Tarefa #" + current.taskNumber : current?.label;

  useEffect(() => {
    if (!animateIds || !finished.size) return;
    const retained = new Set([...finished].filter(id => animateIds.has(id)));
    if (retained.size !== finished.size) setFinished(retained);
  }, [animateIds, finished]);

  function select(id: string) {
    setFocus(null);
    onSelectNode(id);
  }

  return <section ref={sceneRef} aria-label="Mapa 3D de operações" className="ops-scene">
    <div className="ops-toolbar">
      <label>Setor <select value={effectiveSector} onChange={event => {
        changePrefs({ sector: event.target.value });
        select("");
      }}>
        <option value="">Todos</option>
        {sectorOptions.map(name => <option key={name}>{name}</option>)}
      </select></label>
      <label>Fixar agente <select value={pinnedNode?.id ?? ""} onChange={event => changePrefs({ pinned:event.target.value })}>
        <option value="">Nenhum</option>
        {agents.map(node => <option key={node.id} value={node.id}>{node.name}</option>)}
      </select></label>
      <label><input type="checkbox" checked={applications} onChange={event => {
        changePrefs({ applications:event.target.checked });
        if (active?.kind === "application") select("");
      }}/> Aplicações</label>
      <button type="button" aria-pressed={still} onClick={() => changePrefs({still:!still})}>
        {still ? <Play size={14}/> : <Pause size={14}/>} {still ? "Retomar animação" : "Pausar animação"}
      </button>
      <button type="button" className="ops-fullscreen" onClick={toggleFullscreen}
        aria-label={fullscreen ? "Sair da tela cheia" : "Abrir em tela cheia"} title={fullscreen ? "Sair da tela cheia" : "Abrir em tela cheia"}>
        {fullscreen ? <Minimize size={16}/> : <Expand size={16}/>} <span>{fullscreen ? "Sair da tela cheia" : "Tela cheia"}</span>
      </button>
    </div>
    <div className="ops-layout">
      <div className="ops-world" data-paused={still || paused}>
        <div className="ops-company-sign" aria-label="Darckware" role="img">
          <img src="/brand/darckware-lockup-dark.png" alt="" />
        </div>
        {[...occupants].map(([node, seat]) => (
          <OfficeCharacter key={node.id} node={node} seat={seat} receiving={moving && node === to} />
        ))}
        {[...positions].map(([node,[x,y]]) => {
          const app = node.kind === "application";
          return <button key={node.id} type="button" className={app ? "ops-server" : "ops-desk"}
            title={node.name} aria-pressed={selectedId === node.id} onClick={() => select(node.id)}
            style={{left:x+"%",top:y+"%"}}>
            {!app && <small>{sectorOf(node)}</small>}
            <span className="ops-avatar" data-running={node.running}><Face node={node}/></span>
            <strong>{node.name}</strong>
            {owner === node && <Star className="ops-star" size={16} aria-label="Responsável pela tarefa"/>}
            {node.sectorOwner && <small className="ops-owner">Responsável pelo setor · {node.name}</small>}
            {node.taskNumber != null && <em>Tarefa #{node.taskNumber}</em>}
          </button>;
        })}
        {current && start && end && from && to && from !== to && (() => {
          const app = [from,to].find(node => node.kind === "application");
          const [x,y] = start;
          const [u,v] = end;
          const midX = (x+u)/2;
          const midY = (y+v)/2;
          const bend = Math.abs(y-v) < 15 ? 16 : 0;
          const side = Math.abs(x-u) < 15 ? (x > 60 ? -13 : 13) : 0;
          const style = {
            "--a": x+"%", "--b": (y+6)+"%", "--c": u+"%", "--d": (v+6)+"%",
            "--side": side+"%", "--bend": bend+"%",
            animationPlayState: still || paused ? "paused" : "running",
          } as CSSProperties;
          return <div className="ops-flight" data-app={!!app}>
            <svg viewBox="0 0 150 100" aria-hidden="true">
              <defs><marker id={marker} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 L10 5 L0 10z" fill="currentColor"/></marker></defs>
              <path d={`M${x*1.5} ${y+6} Q${(midX+2*side)*1.5} ${midY+6+2*bend} ${u*1.5} ${v+6}`}
                fill="none" stroke="currentColor" strokeDasharray="1.5 1" strokeWidth=".65" markerEnd={`url(#${marker})`}/>
            </svg>
            <button type="button" key={current.id} className="ops-envelope" data-moving={moving} style={style}
              onAnimationEnd={() => setFinished(previous => new Set(previous).add(current.id))}
              onClick={() => onSelectTransfer(current.id)}
              aria-label={current.label + (current.taskNumber != null ? " · Tarefa #" + current.taskNumber : "")}>
              <span>{app?.icon ?? <Mail/>}</span>
              {current.taskNumber != null && <b>{eventTitle}</b>}
            </button>
          </div>;
        })()}
      </div>
      <aside className="ops-info">
        <h3>{current?.taskNumber != null ? "Detalhes da tarefa" : "Detalhes da interação"}</h3>
        {current ? <>
          <h4>{eventTitle}</h4>
          {current.taskNumber != null && <p>{current.label}</p>}
          <div className="ops-pair">
            {[from,to].map((node,index) => <div key={index}>
              {node && <span className="ops-avatar"><Face node={node}/></span>}
              {node?.name ?? "Desconhecido"}
            </div>)}
            <ArrowRight size={18}/>
          </div>
          {owner && <p>Responsável pela tarefa<br/><strong>{owner.name}</strong></p>}
          <p>{!moving && (inspected ? "Histórico · " : "Mais recente · ")}{time} · {current.delivered ? "Lote registrado" : "Mensagem"}</p>
          {current.status && <strong>{current.status}</strong>}
          {current.detail && <p>{current.detail}</p>}
          <button type="button" className="ops-open" onClick={() => onSelectTransfer(current.id)}>
            {current.type === "routines" ? "Ver execução" : "Ver mensagem"}
          </button>
          {inspected && <button type="button" onClick={() => setFocus(null)}>Voltar ao fluxo</button>}
        </> : <p>Nenhuma carta para a seleção atual.</p>}
      </aside>
    </div>
    <div className="ops-log">
      <h3>Cartas no período · {events.length}</h3>
      <ul>{events.map(event => <li key={event.id}>
        <button type="button" aria-pressed={current === event} onClick={() => setFocus(event.id)}>
          {event.taskNumber != null && <strong>Tarefa #{event.taskNumber}</strong>}
          <span>{allNodes.get(event.from)?.name ?? "Origem desconhecida"} → {allNodes.get(event.to)?.name ?? "Destino desconhecido"}</span>
          <span>{event.label}</span>
          {event.at != null && <time>{new Date(event.at).toLocaleTimeString("pt-BR")}</time>}
        </button>
      </li>)}</ul>
    </div>
  </section>;
}
