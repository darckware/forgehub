import { useEffect, useId, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { ArrowRight, Box, Mail, Pause, Play, UserRound } from "lucide-react";
import { useAuthStore } from "@/store/authStore";
import "./OperationsScene3D.css";

export interface SceneNode {
  id: string;
  name: string;
  kind: "agent" | "application";
  sector?: string | null;
  portrait?: string | null;
  icon?: ReactNode;
  running?: boolean;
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

function layoutScene(nodes: SceneNode[], compact: boolean) {
  const groups = new Map<string, SceneNode[]>();
  for (const node of [...nodes].sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id))) {
    const sector = sectorOf(node);
    const group = groups.get(sector) ?? [];
    group.push(node);
    groups.set(sector, group);
  }
  const positions = new Map<string, { x: number; y: number; node: SceneNode }>();
  const columns = compact ? 2 : 4;
  const spacing = compact ? 135 : 168;
  let y = 16;
  const sectors = [...groups].sort(([a], [b]) => a.localeCompare(b)).map(([name, members]) => {
    const top = y;
    const height = 60 + Math.ceil(members.length / columns) * 112;
    members.forEach((node, i) => positions.set(node.id, {
      x: (compact ? 145 : 350) + spacing * ((i % columns) -
        (Math.min(columns, members.length - Math.floor(i / columns) * columns) - 1) / 2),
      y: top + 92 + Math.floor(i / columns) * 112, node,
    }));
    y += height + 12;
    return { name, top, height, owner: members.find(n => n.sectorOwner), hasAgents: members.some(n => n.kind === "agent") };
  });
  return { sectors, positions, height: y };
}

type Preferences = { sector: string; pinned: string; applications: boolean; still: boolean };
const defaults: Preferences = { sector: "", pinned: "", applications: true, still: false };

export function OperationsScene3D(props: Props) {
  const userId = useAuthStore(state => state.user?.id);
  return <Scene key={userId} {...props} storageKey={userId ? "forgehub:operations-scene:" + userId : null}/>;
}

function Scene({ nodes, transfers, selectedId, onSelectNode, onSelectTransfer, paused = false, animateIds, storageKey }: Props & {storageKey: string | null}) {
  const [compact, setCompact] = useState(() => window.innerWidth < 768);
  useEffect(() => {
    const resize = () => setCompact(window.innerWidth < 768);
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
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
  const scene = useMemo(() => layoutScene(nodes.filter(n => (applications || n.kind !== "application") && (!effectiveSector || sectorOf(n) === effectiveSector || n.id === pinned)), compact), [nodes, effectiveSector, applications, pinned, compact]);
  const allNodes = useMemo(() => new Map(nodes.map(n => [n.id, n])), [nodes]);
  const events = transfers.filter(e => (scene.positions.has(e.from) || scene.positions.has(e.to)) &&
    (!selectedId || e.from === selectedId || e.to === selectedId));
  // Serialize flights so two task numbers never cover each other.
  const [finished, setFinished] = useState<Set<string>>(() => new Set());
  const flight = events.find(event => !finished.has(event.id) && (animateIds?.has(event.id) ?? true)
    && scene.positions.has(event.from) && scene.positions.has(event.to));
  useEffect(() => {
    if (!animateIds || !finished.size) return;
    const retained = new Set([...finished].filter(id => animateIds.has(id)));
    if (retained.size !== finished.size) setFinished(retained);
  }, [animateIds, finished]);

  return <section aria-label="Mapa 3D de operações" className="ops-scene rounded-lg border bg-card">
    <div className="flex flex-wrap items-center gap-3 border-b p-3 text-xs">
      <label>Setor <select className="ml-1 rounded border bg-background p-1" value={effectiveSector} onChange={e => changePrefs({sector:e.target.value})}>
        <option value="">Todos</option>{sectorOptions.map(name => <option key={name}>{name}</option>)}
      </select></label>
      <label>Fixar agente <select className="ml-1 rounded border bg-background p-1" value={nodes.some(n => n.id === pinned) ? pinned : ""} onChange={e => changePrefs({pinned:e.target.value})}>
        <option value="">Nenhum</option>{nodes.filter(n => n.kind === "agent").map(n => <option key={n.id} value={n.id}>{n.name}</option>)}
      </select></label>
      <label className="inline-flex items-center gap-1"><input type="checkbox" checked={applications} onChange={e => changePrefs({applications:e.target.checked})}/>Aplicações</label>
      <button type="button" className="ml-auto inline-flex items-center gap-1" aria-pressed={still} onClick={() => changePrefs({still:!still})}>
        {still ? <Play size={14}/> : <Pause size={14}/>} {still ? "Retomar animação" : "Pausar animação"}
      </button>
    </div>
    {!nodes.length && <p className="p-3 text-sm">Nenhum participante disponível neste período.</p>}
    {!!nodes.length && <div className="ops-viewport" tabIndex={0} aria-label="Área navegável do mapa">
      <div className="ops-world" style={{height: scene.height, width: compact ? 290 : 700}}>
        {scene.sectors.map(group => <div key={group.name} className="ops-floor" style={{top:group.top, height:group.height}}>
          <strong>{group.name}</strong>
          {group.hasAgents && <span>{group.owner?.portrait && <img className="ops-owner" src={group.owner.portrait} alt=""/>}{group.owner ? 'Responsável pelo setor · ' + group.owner.name : 'Responsável a definir'}</span>}
        </div>)}
        <svg aria-hidden="true" className="ops-routes" width={compact ? 290 : 700} height={scene.height}>
          <defs><marker id={marker} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10z" fill="currentColor"/></marker></defs>
          {events.map(e => {
            const a = scene.positions.get(e.from), b = scene.positions.get(e.to);
            if (!a || !b) return null;
            return <line key={e.id} x1={a.x} y1={a.y-17} x2={b.x+(a.x-b.x)*0.18} y2={b.y-17+(a.y-b.y)*0.18} markerEnd={'url(#'+marker+')'}/>;
          })}
        </svg>
        {[...scene.positions.values()].map(({node,x,y}) => <button key={node.id} type="button" className="ops-station" aria-pressed={selectedId === node.id} onClick={() => onSelectNode(node.id)} style={{left:x, top:y}}>
          <span className="ops-avatar" data-running={node.running} data-app={node.kind === "application"}><Face node={node}/></span>
          <strong>{node.name}</strong>
          {node.running && <small>Em execução</small>}
          {node.taskNumber != null && <small>Tarefa #{node.taskNumber}</small>}
        </button>)}
        {(flight ? [flight] : []).map((event) => {
          const a = scene.positions.get(event.from), b = scene.positions.get(event.to);
          if (!a || !b) return null;
          const style = {left:a.x, top:a.y-36, "--dx":(b.x-a.x)+"px", "--dy":(b.y-a.y)+"px", "--rise":"-18px", animationPlayState: still || paused ? "paused" : "running"} as CSSProperties;
          return <button key={event.id} type="button" className="ops-envelope" style={style}
            onAnimationEnd={() => setFinished(previous => new Set(previous).add(event.id))} onClick={() => onSelectTransfer(event.id)} aria-label={event.label + (event.taskNumber != null ? ' · Tarefa #' + event.taskNumber : '')}>
            <Face node={a.node}/><Mail size={14}/><ArrowRight size={10}/><Face node={b.node}/>
            {event.taskNumber != null && <b>Tarefa #{event.taskNumber}</b>}
          </button>;
        })}
      </div>
    </div>}
    <div className="border-t p-3"><h3 className="mb-2 text-sm font-medium">Cartas no período</h3>
      {!events.length && <p className="text-xs text-muted-foreground">Nenhuma carta para a seleção atual.</p>}
      <ul className="max-h-52 space-y-1 overflow-auto">{events.map(event => <li key={event.id}><button type="button" className="flex w-full flex-wrap items-center gap-x-2 rounded border px-2 py-1 text-left text-xs hover:bg-muted" onClick={() => onSelectTransfer(event.id)}>
        {event.taskNumber != null && <strong>Tarefa #{event.taskNumber}</strong>}
        {event.at != null && <time className="font-mono text-muted-foreground">{new Date(event.at).toLocaleTimeString()}</time>}
        <span>{allNodes.get(event.from)?.name ?? "Origem desconhecida"} → {allNodes.get(event.to)?.name ?? "Destino desconhecido"}</span>
        <span className="text-muted-foreground">{event.label}{event.delivered && " · Entregue"}</span>
      </button></li>)}</ul>
    </div>
  </section>;
}
