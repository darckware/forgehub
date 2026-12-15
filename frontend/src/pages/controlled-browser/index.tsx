import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Bot,
  CheckCircle2,
  CheckSquare,
  ClipboardPaste,
  Copy,
  Globe,
  GlobeLock,
  Maximize2,
  Minimize2,
  Monitor,
  Play,
  Plus,
  Power,
  RefreshCw,
  ScrollText,
  Settings,
  ShieldCheck,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import { apiClient, ApiError } from "@/lib/api";
import { AuditMaintenanceBar } from "@/components/audit/AuditMaintenanceBar";
import { Table, TableBody } from "@/components/ui/table";
import { BlocklistsPanel, type BlocklistItem } from "./BlocklistsPanel";

interface AvailableAgent {
  id: string;
  name: string;
  role: string;
  status: string;
}

interface PolicyResponse {
  enabled: boolean;
  policy_mode: "allowlist" | "blocklist";
  allowed_domains: string[];
  blocked_domains: string[];
  allowed_agent_ids: string[];
  session_ttl_seconds: number;
  blocklist_auto_update?: boolean;
  blocklist_update_interval_hours?: number;
  updated_by: string | null;
  updated_at: string | null;
  available_agents?: AvailableAgent[];
}

interface BlocklistsResponse {
  blocklists: BlocklistItem[];
  auto_update: boolean;
  update_interval_hours: number;
  active_lists_count: number;
  total_domains_count: number;
  total_ips_count: number;
}

const DEFAULT_ADDRESS = "https://google.com";

interface BrowserSession {
  interactive?: boolean;
  scope: string;
  agent_name: string;
  current_url: string;
  created_at: number;
  expires_at: number;
  expires_in_seconds: number;
}

interface ScreenshotResponse {
  document?: string;
  scope: string;
  current_url: string;
  title: string;
  mime_type: string;
  image_base64: string;
}

interface AuditEntry {
  id: string;
  entity_type: string;
  event_type: string;
  actor: string;
  payload: Record<string, unknown>;
  created_at: string | null;
}

type ActiveTab = "browser" | "settings";

function extractErrorDetail(err: unknown, fallback: string): string {
  if (err instanceof ApiError && typeof err.body === "object" && err.body && "detail" in err.body) {
    return String((err.body as { detail: unknown }).detail);
  }
  return err instanceof Error ? err.message : fallback;
}

type PreviewEvent = { kind: "click" | "scroll"; x: number; y: number; delta?: number; count?: number }
  | { kind: "drag"; x: number; y: number; x2: number; y2: number }
  | { kind: "nav"; direction: "back" | "forward" | "reload" }
  | { kind: "copy" | "selectAll" }
  | { kind: "text"; text: string } | { kind: "key"; key: string; shift?: boolean };

interface PreviewControlsHandle {
  selectAll: () => void;
  copy: () => void;
  paste: () => void;
  nav: (direction: "back" | "forward" | "reload") => void;
}

function PreviewScreen({ shot, interactive, refresh, report, controlsRef }: {
  shot: ScreenshotResponse; interactive: boolean; refresh: (scope: string) => Promise<void>;
  report: (message: string | null) => void;
  controlsRef?: React.MutableRefObject<PreviewControlsHandle | null>;
}) {
  const image = useRef<HTMLImageElement>(null);
  const keyboard = useRef<HTMLTextAreaElement>(null);
  const focus = useRef<string | null>(null);
  const generation = useRef(0);
  const queue = useRef(Promise.resolve());
  const timer = useRef<number>();
  const start = useRef<{ x: number; y: number; pointerType: string }>();
  const lastTap = useRef({ x: 0, y: 0, time: 0, count: 0 });
  const cancel = useCallback(() => {
    generation.current++;
    focus.current = null;
    window.clearTimeout(timer.current);
  }, []);
  useEffect(() => cancel, [cancel, interactive]);

  const send = useCallback((event: PreviewEvent) => {
    if (!interactive) return;
    const version = generation.current;
    queue.current = queue.current.then(async () => {
      if (version !== generation.current) return;
      const typing = event.kind === "text" || event.kind === "key";
      if (typing && !focus.current) throw new Error("Clique novamente no campo para digitar.");
      const result = await apiClient.post<{ focus: string | null; selection?: string }>(
        `/api/v1/controlled-browser/sessions/${encodeURIComponent(shot.scope)}/input`,
        { document: shot.document, event: typing ? { ...event, focus: focus.current } : event },
      );
      if (version !== generation.current) return;
      if (event.kind === "copy") {
        if (!result.selection) {
          report("Selecione um texto para copiar. Campos de senha são protegidos.");
          return;
        }
        await navigator.clipboard.writeText(result.selection);
      }
      if (event.kind === "click" || event.kind === "drag" || (event.kind === "key" && event.key === "Tab")) {
        focus.current = result.focus;
      }
      if (event.kind === "nav") {
        focus.current = null;
      }
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void refresh(shot.scope), event.kind === "nav" ? 500 : 120);
    }).catch(err => {
      if (version !== generation.current) return;
      cancel();
      report(extractErrorDetail(err, "Falha ao controlar o navegador."));
      void refresh(shot.scope);
    });
  }, [interactive, shot.scope, shot.document, cancel, refresh, report]);

  const toNormalized = useCallback((clientX: number, clientY: number) => {
    const rect = image.current?.getBoundingClientRect();
    if (!rect || !rect.width || !rect.height) return null;
    const clamp = (n: number) => Math.min(0.99999, Math.max(0, n));
    return { x: clamp((clientX - rect.left) / rect.width), y: clamp((clientY - rect.top) / rect.height) };
  }, []);

  const point = useCallback((x: number, y: number, delta?: number) => {
    const norm = toNormalized(x, y);
    if (!norm) return;
    const last = lastTap.current;
    const now = performance.now();
    const isMulti = delta === undefined && last.time && now - last.time < 450 && Math.hypot(last.x - x, last.y - y) < 8;
    const count = isMulti ? Math.min(3, last.count + 1) : 1;
    lastTap.current = { x, y, time: delta === undefined ? now : 0, count };
    send({ kind: delta === undefined ? "click" : "scroll", count, x: norm.x, y: norm.y, delta });
  }, [send, toNormalized]);

  useEffect(() => {
    const img = image.current;
    if (!interactive || !img) return;
    const wheel = (e: WheelEvent) => {
      if (e.ctrlKey || !e.deltaY) return;
      e.preventDefault();
      point(e.clientX, e.clientY, Math.max(-2000, Math.min(2000, e.deltaY * (e.deltaMode ? 30 : 1))));
    };
    img.addEventListener("wheel", wheel, { passive: false });
    return () => img.removeEventListener("wheel", wheel);
  }, [interactive, point]);

  const paste = useCallback(async () => {
    const version = generation.current;
    keyboard.current?.focus({ preventScroll: true });
    try {
      const text = await navigator.clipboard.readText();
      if (text && version === generation.current) send({ kind: "text", text });
    } catch {
      report("Permita o acesso à área de transferência ou use Ctrl+V.");
    }
  }, [send, report]);

  useEffect(() => {
    if (!controlsRef) return;
    controlsRef.current = interactive
      ? {
          selectAll: () => { report(null); send({ kind: "selectAll" }); },
          copy: () => { report(null); send({ kind: "copy" }); },
          paste: () => { report(null); void paste(); },
          nav: (direction) => { report(null); send({ kind: "nav", direction }); },
        }
      : null;
    return () => {
      if (controlsRef) controlsRef.current = null;
    };
  }, [controlsRef, interactive, send, paste, report]);

  return <div className="relative">
    <img ref={image} draggable={false} src={`data:${shot.mime_type};base64,${shot.image_base64}`}
      alt="Tela ao vivo do Navegador Controlado"
      className={`w-full rounded-lg border border-slate-800 shadow-lg select-none ${interactive ? "cursor-default touch-pinch-zoom" : ""}`}
      onPointerDown={e => {
        if (!interactive || !e.isPrimary || e.button !== 0) return;
        e.preventDefault();
        start.current = { x: e.clientX, y: e.clientY, pointerType: e.pointerType };
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerCancel={() => { start.current = undefined; }}
      onPointerUp={e => {
        if (!interactive || !e.isPrimary || start.current === undefined) return;
        const origin = start.current;
        start.current = undefined;
        report(null);
        const dx = e.clientX - origin.x;
        const dy = origin.y - e.clientY;
        const dist = Math.hypot(dx, dy);
        if (origin.pointerType === "touch" && Math.abs(dy) > 8) {
          point(e.clientX, e.clientY, Math.max(-2000, Math.min(2000, dy * 2)));
          return;
        }
        keyboard.current?.focus({ preventScroll: true });
        if (origin.pointerType !== "touch" && dist > 5) {
          const p1 = toNormalized(origin.x, origin.y);
          const p2 = toNormalized(e.clientX, e.clientY);
          if (p1 && p2) {
            send({ kind: "drag", x: p1.x, y: p1.y, x2: p2.x, y2: p2.y });
            return;
          }
        }
        point(e.clientX, e.clientY);
      }}
    />
    {interactive && <textarea ref={keyboard} className="absolute left-0 top-0 h-px w-px opacity-0 pointer-events-none"
      aria-label="Teclado do navegador controlado" autoComplete="off" autoCorrect="off" autoCapitalize="off"
      spellCheck={false} onBlur={cancel}
      onPaste={e => {
        e.preventDefault();
        const text = e.clipboardData.getData("text/plain");
        if (text) send({ kind: "text", text });
      }}
      onKeyDown={e => {
        if ((e.ctrlKey || e.metaKey) && ["a", "c"].includes(e.key.toLowerCase())) {
          e.preventDefault();
          send({ kind: e.key.toLowerCase() === "a" ? "selectAll" : "copy" });
          return;
        }
        if (e.key === "Escape") { e.stopPropagation(); e.currentTarget.blur(); return; }
        if (e.nativeEvent.isComposing || e.ctrlKey || e.metaKey || e.altKey) return;
        if (["Enter","Backspace","Delete","Tab","ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Escape","Home","End"].includes(e.key)) {
          e.preventDefault();
          send({ kind: "key", key: e.key, shift: e.shiftKey });
        }
      }}
      onInput={e => {
        const native = e.nativeEvent as InputEvent;
        if (native.isComposing) return;
        const text = e.currentTarget.value;
        e.currentTarget.value = "";
        if (text) send({ kind: "text", text });
      }}
    />}
    <p className="mt-1 text-xs text-slate-400">{interactive
      ? "Clique para focar, arraste para selecionar texto (Ctrl+C/Ctrl+V ou botões da barra). Esc libera o teclado."
      : "Somente visualização"}</p>
  </div>;
}

export default function ControlledBrowserPage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("browser");
  const addressInputRef = useRef<HTMLInputElement>(null);
  const previewControlsRef = useRef<PreviewControlsHandle | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  // Policy state
  const [enabled, setEnabled] = useState(false);
  const [policyMode, setPolicyMode] = useState<"allowlist" | "blocklist">("allowlist");
  const [allowedDomains, setAllowedDomains] = useState<string[]>([]);
  const [blockedDomains, setBlockedDomains] = useState<string[]>([]);
  const [allowedAgentIds, setAllowedAgentIds] = useState<string[]>([]);
  const [ttlSeconds, setTtlSeconds] = useState(1800);
  const [blocklistAutoUpdate, setBlocklistAutoUpdate] = useState(true);
  const [blocklistUpdateIntervalHours, setBlocklistUpdateIntervalHours] = useState(12);
  const [updatedBy, setUpdatedBy] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [availableAgents, setAvailableAgents] = useState<AvailableAgent[]>([]);
  const [blocklists, setBlocklists] = useState<BlocklistItem[]>([]);
  const [syncingBlocklistId, setSyncingBlocklistId] = useState<string | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);

  const [newDomain, setNewDomain] = useState("");
  const [sessions, setSessions] = useState<BrowserSession[]>([]);
  const [bridgeAvailable, setBridgeAvailable] = useState(true);
  const [auditEvents, setAuditEvents] = useState<AuditEntry[]>([]);

  // Live browser viewer state
  const [selectedScope, setSelectedScope] = useState<string>("");
  const observing = !!selectedScope && !sessions.find(s => s.scope === selectedScope)?.interactive;
  const [addressUrl, setAddressUrl] = useState(DEFAULT_ADDRESS);
  useEffect(() => {
    const current = sessions.find((session) => session.scope === selectedScope)?.current_url;
    setAddressUrl(current && current !== "about:blank" ? current : DEFAULT_ADDRESS);
  }, [selectedScope]);
  const [screenshot, setScreenshot] = useState<ScreenshotResponse | null>(null);
  const [viewerBusy, setViewerBusy] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [policy, sess, audit, bl] = await Promise.all([
        apiClient.get<PolicyResponse>("/api/v1/controlled-browser/policy"),
        apiClient.get<{ sessions: BrowserSession[]; bridge_available: boolean }>("/api/v1/controlled-browser/sessions"),
        apiClient.get<{ events: AuditEntry[] }>("/api/v1/controlled-browser/audit?limit=30"),
        apiClient.get<BlocklistsResponse>("/api/v1/controlled-browser/blocklists"),
      ]);
      setEnabled(policy.enabled);
      setPolicyMode(policy.policy_mode || "allowlist");
      setAllowedDomains(policy.allowed_domains);
      setBlockedDomains(policy.blocked_domains || []);
      setAllowedAgentIds(policy.allowed_agent_ids);
      setTtlSeconds(policy.session_ttl_seconds);
      setBlocklistAutoUpdate(policy.blocklist_auto_update ?? bl.auto_update ?? true);
      setBlocklistUpdateIntervalHours(policy.blocklist_update_interval_hours ?? bl.update_interval_hours ?? 12);
      setUpdatedBy(policy.updated_by);
      setUpdatedAt(policy.updated_at);
      setAvailableAgents(policy.available_agents ?? []);
      setBlocklists(bl.blocklists ?? []);
      setSessions(sess.sessions);
      setBridgeAvailable(sess.bridge_available);
      setAuditEvents(audit.events);

      setSelectedScope((prev) => {
        if (prev && sess.sessions.some((s) => s.scope === prev)) return prev;
        return sess.sessions[0]?.scope ?? "";
      });
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao carregar configuração do Navegador Controlado."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!isFullscreen) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setIsFullscreen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isFullscreen]);

  useEffect(() => {
    if (activeTab === "settings" && !loading && availableAgents.length === 0) {
      void loadAll();
    }
  }, [activeTab, loading, availableAgents.length, loadAll]);

  const fetchScreenshot = useCallback(async (scope: string) => {
    if (!scope) {
      setScreenshot(null);
      return;
    }
    try {
      const shot = await apiClient.get<ScreenshotResponse>(
        `/api/v1/controlled-browser/sessions/${encodeURIComponent(scope)}/screenshot`,
      );
      setScreenshot(shot);
      if (shot.current_url && shot.current_url !== "about:blank") {
        setAddressUrl((prev) => (prev === "" || prev === "about:blank" ? shot.current_url : prev));
      }
    } catch {
      // Session may have closed/expired; refresh session list cleanly on next poll
    }
  }, []);

  useEffect(() => {
    if (activeTab !== "browser" || !selectedScope) {
      return;
    }
    fetchScreenshot(selectedScope);
    if (!autoRefresh) return;
    const timer = window.setInterval(() => {
      fetchScreenshot(selectedScope);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [activeTab, selectedScope, autoRefresh, fetchScreenshot]);

  async function persistPolicy(next: {
    enabled: boolean;
    policy_mode: "allowlist" | "blocklist";
    allowed_domains: string[];
    blocked_domains: string[];
    allowed_agent_ids: string[];
    session_ttl_seconds: number;
    blocklist_auto_update?: boolean;
    blocklist_update_interval_hours?: number;
  }) {
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const updated = await apiClient.put<PolicyResponse>("/api/v1/controlled-browser/policy", {
        blocklist_auto_update: blocklistAutoUpdate,
        blocklist_update_interval_hours: blocklistUpdateIntervalHours,
        ...next,
      });
      setEnabled(updated.enabled);
      setPolicyMode(updated.policy_mode || "allowlist");
      setAllowedDomains(updated.allowed_domains);
      setBlockedDomains(updated.blocked_domains || []);
      setAllowedAgentIds(updated.allowed_agent_ids);
      setTtlSeconds(updated.session_ttl_seconds);
      if (typeof updated.blocklist_auto_update === "boolean") {
        setBlocklistAutoUpdate(updated.blocklist_auto_update);
      }
      if (typeof updated.blocklist_update_interval_hours === "number") {
        setBlocklistUpdateIntervalHours(updated.blocklist_update_interval_hours);
      }
      if (Array.isArray(updated.available_agents)) {
        setAvailableAgents(updated.available_agents);
      }
      setUpdatedBy(updated.updated_by);
      setUpdatedAt(updated.updated_at);
      setSavedMsg("Política salva com sucesso.");
      setTimeout(() => setSavedMsg(null), 2500);
      const audit = await apiClient.get<{ events: AuditEntry[] }>("/api/v1/controlled-browser/audit?limit=30");
      setAuditEvents(audit.events);
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao salvar política."));
    } finally {
      setSaving(false);
    }
  }

  function handleAddDomain(e: React.FormEvent) {
    e.preventDefault();
    const raw = newDomain.trim().toLowerCase();
    if (!raw) return;
    const isCidrOrIpv6 =
      !raw.startsWith("http://") &&
      !raw.startsWith("https://") &&
      (/^\d{1,3}(?:\.\d{1,3}){3}\/\d{1,2}$/.test(raw) || raw.includes("::"));
    const cleaned =
      policyMode === "blocklist" && isCidrOrIpv6
        ? raw
        : raw.replace(/^https?:\/\//, "").split("/")[0].replace(/\.$/, "");
    if (!cleaned) return;
    if (policyMode === "allowlist") {
      if (allowedDomains.includes(cleaned)) {
        setNewDomain("");
        return;
      }
      setNewDomain("");
      persistPolicy({
        enabled,
        policy_mode: policyMode,
        allowed_domains: [...allowedDomains, cleaned],
        blocked_domains: blockedDomains,
        allowed_agent_ids: allowedAgentIds,
        session_ttl_seconds: ttlSeconds,
      });
    } else {
      if (blockedDomains.includes(cleaned)) {
        setNewDomain("");
        return;
      }
      setNewDomain("");
      persistPolicy({
        enabled,
        policy_mode: policyMode,
        allowed_domains: allowedDomains,
        blocked_domains: [...blockedDomains, cleaned],
        allowed_agent_ids: allowedAgentIds,
        session_ttl_seconds: ttlSeconds,
      });
    }
  }

  function handleRemoveDomain(domain: string) {
    if (policyMode === "allowlist") {
      persistPolicy({
        enabled,
        policy_mode: policyMode,
        allowed_domains: allowedDomains.filter((d) => d !== domain),
        blocked_domains: blockedDomains,
        allowed_agent_ids: allowedAgentIds,
        session_ttl_seconds: ttlSeconds,
      });
    } else {
      persistPolicy({
        enabled,
        policy_mode: policyMode,
        allowed_domains: allowedDomains,
        blocked_domains: blockedDomains.filter((d) => d !== domain),
        allowed_agent_ids: allowedAgentIds,
        session_ttl_seconds: ttlSeconds,
      });
    }
  }

  function handleChangePolicyMode(nextMode: "allowlist" | "blocklist") {
    if (nextMode === policyMode) return;
    persistPolicy({
      enabled,
      policy_mode: nextMode,
      allowed_domains: allowedDomains,
      blocked_domains: blockedDomains,
      allowed_agent_ids: allowedAgentIds,
      session_ttl_seconds: ttlSeconds,
    });
  }

  function handleToggleAgent(agentId: string) {
    const exists = allowedAgentIds.includes(agentId);
    const nextAgents = exists ? allowedAgentIds.filter((id) => id !== agentId) : [...allowedAgentIds, agentId];
    persistPolicy({
      enabled,
      policy_mode: policyMode,
      allowed_domains: allowedDomains,
      blocked_domains: blockedDomains,
      allowed_agent_ids: nextAgents,
      session_ttl_seconds: ttlSeconds,
    });
  }

  function handleToggleEnabled() {
    persistPolicy({
      enabled: !enabled,
      policy_mode: policyMode,
      allowed_domains: allowedDomains,
      blocked_domains: blockedDomains,
      allowed_agent_ids: allowedAgentIds,
      session_ttl_seconds: ttlSeconds,
    });
  }

  function handleToggleAutoUpdate(nextAuto: boolean, nextInterval: number) {
    persistPolicy({
      enabled,
      policy_mode: policyMode,
      allowed_domains: allowedDomains,
      blocked_domains: blockedDomains,
      allowed_agent_ids: allowedAgentIds,
      session_ttl_seconds: ttlSeconds,
      blocklist_auto_update: nextAuto,
      blocklist_update_interval_hours: nextInterval,
    });
  }

  async function handleSyncAllBlocklists() {
    setSyncingBlocklistId("all");
    setError(null);
    try {
      const res = await apiClient.post<{ blocklists: BlocklistItem[] }>("/api/v1/controlled-browser/blocklists/sync-all", {});
      setBlocklists(res.blocklists ?? []);
      setSavedMsg("Listas negras sincronizadas com sucesso.");
      setTimeout(() => setSavedMsg(null), 2500);
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao sincronizar listas negras."));
    } finally {
      setSyncingBlocklistId(null);
    }
  }

  async function handleSyncSingleBlocklist(id: string) {
    setSyncingBlocklistId(id);
    setError(null);
    try {
      const res = await apiClient.post<{ blocklist: BlocklistItem }>(`/api/v1/controlled-browser/blocklists/${id}/sync`, {});
      setBlocklists((prev) => prev.map((b) => (b.id === id ? res.blocklist : b)));
      setSavedMsg(`Lista "${res.blocklist.name}" sincronizada.`);
      setTimeout(() => setSavedMsg(null), 2500);
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao sincronizar lista negra."));
    } finally {
      setSyncingBlocklistId(null);
    }
  }

  async function handleToggleBlocklist(id: string, nextEnabled: boolean) {
    setSaving(true);
    setError(null);
    try {
      const res = await apiClient.patch<{ blocklist: BlocklistItem }>(`/api/v1/controlled-browser/blocklists/${id}`, {
        enabled: nextEnabled,
      });
      setBlocklists((prev) => prev.map((b) => (b.id === id ? res.blocklist : b)));
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao atualizar lista negra."));
    } finally {
      setSaving(false);
    }
  }

  async function handleUploadTxtBlocklist(name: string, content: string) {
    setError(null);
    try {
      const res = await apiClient.post<{ blocklist: BlocklistItem }>("/api/v1/controlled-browser/blocklists/upload", {
        name,
        content,
      });
      setBlocklists((prev) => [...prev, res.blocklist]);
      setSavedMsg(`Lista "${res.blocklist.name}" importada (${res.blocklist.domains_count} domínios, ${res.blocklist.ips_count} IPs/CIDRs).`);
      setTimeout(() => setSavedMsg(null), 3000);
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao importar arquivo .txt."));
    }
  }

  async function handleAddFeedUrlBlocklist(name: string, url: string) {
    setError(null);
    try {
      const res = await apiClient.post<{ blocklist: BlocklistItem }>("/api/v1/controlled-browser/blocklists/feed", {
        name,
        url,
      });
      setBlocklists((prev) => [...prev, res.blocklist]);
      setSavedMsg(`Feed "${res.blocklist.name}" adicionado (${res.blocklist.domains_count} domínios, ${res.blocklist.ips_count} IPs/CIDRs).`);
      setTimeout(() => setSavedMsg(null), 3500);
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao adicionar link de lista negra."));
    }
  }

  async function handleDeleteBlocklist(id: string) {
    setSaving(true);
    setError(null);
    try {
      await apiClient.delete(`/api/v1/controlled-browser/blocklists/${id}`);
      setBlocklists((prev) => prev.filter((b) => b.id !== id));
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao remover lista negra."));
    } finally {
      setSaving(false);
    }
  }

  function normalizeAndValidateUrl(raw: string): string | null {
    const trimmed = raw.trim();
    if (!trimmed) {
      setError(`Informe um endereço para iniciar a sessão (ex.: ${DEFAULT_ADDRESS}).`);
      addressInputRef.current?.focus();
      return null;
    }
    const candidate = trimmed.startsWith("https://") || trimmed.startsWith("http://")
      ? trimmed
      : `https://${trimmed}`;
    try {
      const parsed = new URL(candidate);
      if ((parsed.protocol !== "https:" && parsed.protocol !== "http:") || !parsed.hostname || (!parsed.hostname.includes(".") && parsed.hostname !== "localhost")) {
        throw new Error("invalid");
      }
      return candidate;
    } catch {
      setError(`Link inválido. Informe uma URL válida (ex.: ${DEFAULT_ADDRESS}).`);
      addressInputRef.current?.focus();
      return null;
    }
  }

  async function handleOpenPreviewSession() {
    const targetUrl = normalizeAndValidateUrl(addressUrl);
    if (!targetUrl) return;
    setViewerBusy(true);
    setError(null);
    try {
      const res = await apiClient.post<{ scope: string }>("/api/v1/controlled-browser/sessions/open", {
        url: targetUrl,
      });
      setAddressUrl(targetUrl);
      await loadAll();
      setSelectedScope(res.scope);
      setTimeout(() => fetchScreenshot(res.scope), 700);
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao abrir sessão do navegador controlado."));
    } finally {
      setViewerBusy(false);
    }
  }

  async function handleNavigate(e: React.FormEvent) {
    e.preventDefault();
    if (viewerBusy || observing) return;
    if (!selectedScope) {
      await handleOpenPreviewSession();
      return;
    }
    const targetUrl = normalizeAndValidateUrl(addressUrl);
    if (!targetUrl) return;
    setViewerBusy(true);
    setError(null);
    try {
      await apiClient.post(`/api/v1/controlled-browser/sessions/${encodeURIComponent(selectedScope)}/navigate`, {
        url: targetUrl,
      });
      setAddressUrl(targetUrl);
      setTimeout(() => fetchScreenshot(selectedScope), 900);
    } catch (err) {
      setError(extractErrorDetail(err, "Navegação bloqueada ou falhou."));
    } finally {
      setViewerBusy(false);
    }
  }

  async function handleCloseSession(scope: string) {
    setError(null);
    try {
      await apiClient.post(`/api/v1/controlled-browser/sessions/${encodeURIComponent(scope)}/close`, {});
      if (scope === selectedScope) {
        setScreenshot(null);
      }
      await loadAll();
    } catch (err) {
      setError(extractErrorDetail(err, "Erro ao encerrar sessão."));
    }
  }

  if (loading) {
    return (
      <div className="p-6 text-sm text-muted-foreground">
        Carregando Navegador Controlado...
      </div>
    );
  }

  const powerLabel = enabled ? "Ativado (clique para bloquear)" : "Desativado (Kill-switch OFF — clique para ativar)";
  const fullscreenLabel = isFullscreen ? "Sair da tela cheia (Esc)" : "Tela cheia";
  const canInteract =
    enabled &&
    !viewerBusy &&
    screenshot?.scope === selectedScope &&
    !!screenshot?.document &&
    !!sessions.find((s) => s.scope === selectedScope)?.interactive;

  return (
    <div
      data-testid="controlled-browser-root"
      className="mx-auto max-w-6xl space-y-5 p-4 sm:p-6"
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="flex items-center gap-2.5 text-xl font-semibold sm:text-2xl">
            <GlobeLock className="h-6 w-6 shrink-0 text-sky-400" />
            Navegador Controlado
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Navegador anônimo e isolado na VPS para agentes autorizados (separado do navegador do Workspace).
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={loadAll}
            title="Atualizar"
            aria-label="Atualizar"
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-border bg-card text-foreground hover:bg-accent"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleToggleEnabled}
            title={powerLabel}
            aria-label={powerLabel}
            className={`inline-flex h-9 w-9 items-center justify-center rounded-lg transition-colors disabled:opacity-50 ${
              enabled
                ? "bg-emerald-600 text-white hover:bg-emerald-500"
                : "bg-rose-600/90 text-white hover:bg-rose-500"
            }`}
          >
            <Power className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-1 border-b border-border">
        <button
          type="button"
          onClick={() => setActiveTab("browser")}
          className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
            activeTab === "browser"
              ? "border-sky-500 text-sky-400"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          <Monitor className="h-4 w-4" />
          Navegador
          {sessions.length > 0 && (
            <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
              {sessions.length}
            </span>
          )}
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("settings")}
          className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
            activeTab === "settings"
              ? "border-sky-500 text-sky-400"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          <Settings className="h-4 w-4" />
          Configurações
        </button>
      </div>

      {error && (
        <div role="alert" className="flex items-start justify-between gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs text-rose-200">
          <div className="flex items-start gap-2.5 min-w-0">
            <AlertCircle className="h-4 w-4 shrink-0 text-rose-400 mt-0.5" />
            <span className="break-words">{error}</span>
          </div>
          <button
            type="button"
            onClick={() => setError(null)}
            title="Fechar alerta"
            aria-label="Fechar alerta"
            className="rounded-md p-0.5 text-rose-300 hover:bg-rose-500/20 hover:text-rose-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {savedMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          <span>{savedMsg}</span>
        </div>
      )}

      {/* TAB 1: LIVE BROWSER VIEWER */}
      {activeTab === "browser" && (
        <section
          data-testid="controlled-browser-viewer"
          className={
            isFullscreen
              ? "fixed inset-0 z-50 flex h-dvh w-screen flex-col overflow-hidden bg-card"
              : "rounded-xl border border-border bg-card overflow-hidden"
          }
        >
          {/* Toolbar */}
          <div className="flex flex-col gap-3 border-b border-border bg-background/60 p-3.5 lg:flex-row lg:items-center">
            <div className="flex flex-wrap items-center gap-2">
              {sessions.length > 0 ? (
                <select
                  value={selectedScope}
                  onChange={(e) => setSelectedScope(e.target.value)}
                  className="rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-medium focus:border-sky-500 focus:outline-none"
                >
                  {sessions.map((s) => (
                    <option key={s.scope} value={s.scope}>
                      {s.agent_name || s.scope}
                    </option>
                  ))}
                </select>
              ) : (
                <button
                  type="button"
                  disabled={viewerBusy}
                  onClick={handleOpenPreviewSession}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500 disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" />
                  {viewerBusy ? "Abrindo Chromium..." : "Abrir sessão"}
                </button>
              )}

              {selectedScope && (
                <>
                  <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={autoRefresh}
                      onChange={(e) => setAutoRefresh(e.target.checked)}
                      className="h-3.5 w-3.5 accent-sky-500"
                    />
                    Ao vivo
                  </label>
                  <button
                    type="button"
                    onClick={() => handleCloseSession(selectedScope)}
                    className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20"
                  >
                    <XCircle className="h-3.5 w-3.5" />
                    Encerrar
                  </button>
                </>
              )}
            </div>

            <form onSubmit={handleNavigate} className="flex flex-1 flex-wrap items-center gap-1.5">
              {canInteract && (
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => previewControlsRef.current?.nav("back")}
                    title="Voltar"
                    aria-label="Voltar"
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground hover:bg-accent"
                  >
                    <ArrowLeft className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => previewControlsRef.current?.nav("forward")}
                    title="Avançar"
                    aria-label="Avançar"
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground hover:bg-accent"
                  >
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              )}
              <input
                ref={addressInputRef}
                type="text"
                value={addressUrl}
                onChange={(e) => setAddressUrl(e.target.value)}
                disabled={viewerBusy || observing}
                placeholder={DEFAULT_ADDRESS}
                className="min-w-[160px] flex-1 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-mono focus:border-sky-500 focus:outline-none disabled:opacity-50"
              />
              <button
                type="submit"
                disabled={viewerBusy || observing || !addressUrl.trim()}
                className="inline-flex items-center gap-1 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500 disabled:opacity-50"
              >
                Ir
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  if (canInteract) {
                    previewControlsRef.current?.nav("reload");
                  } else if (selectedScope) {
                    void fetchScreenshot(selectedScope);
                  } else {
                    void loadAll();
                  }
                }}
                title="Atualizar navegador"
                aria-label="Atualizar navegador"
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground hover:bg-accent"
              >
                <RefreshCw className="h-4 w-4" />
              </button>
              {canInteract && (
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onPointerDown={(e) => e.preventDefault()}
                    onClick={() => previewControlsRef.current?.selectAll()}
                    title="Selecionar tudo (Ctrl+A)"
                    aria-label="Selecionar tudo"
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground hover:bg-accent"
                  >
                    <CheckSquare className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onPointerDown={(e) => e.preventDefault()}
                    onClick={() => previewControlsRef.current?.copy()}
                    title="Copiar seleção (Ctrl+C)"
                    aria-label="Copiar"
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground hover:bg-accent"
                  >
                    <Copy className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onPointerDown={(e) => e.preventDefault()}
                    onClick={() => previewControlsRef.current?.paste()}
                    title="Colar (Ctrl+V)"
                    aria-label="Colar"
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground hover:bg-accent"
                  >
                    <ClipboardPaste className="h-4 w-4" />
                  </button>
                </div>
              )}
              <button
                type="button"
                onClick={() => setIsFullscreen((v) => !v)}
                title={fullscreenLabel}
                aria-label={fullscreenLabel}
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground hover:bg-accent"
              >
                {isFullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
              </button>
            </form>
          </div>

          {/* Live Viewport */}
          <div
            className={`bg-slate-950 flex flex-col p-3 ${
              !selectedScope ? "items-center justify-center" : "items-stretch justify-start"
            } ${isFullscreen ? "flex-1 min-h-0 overflow-auto" : "min-h-[480px]"}`}
          >
            {!selectedScope ? (
              <div className="max-w-md text-center space-y-3 py-16">
                <Monitor className="h-10 w-10 text-slate-600 mx-auto" />
                <p className="text-sm font-medium text-slate-200">
                  Nenhuma sessão ativa no Navegador Controlado
                </p>
                <p className="text-xs text-slate-400">
                  Quando um agente autorizado (como a <strong>Lia / Muse</strong>) iniciar uma navegação via MCP, a
                  tela aparece aqui ao vivo. Você também pode clicar em <strong>Abrir sessão</strong> acima para
                  testar os domínios permitidos.
                </p>
              </div>
            ) : screenshot?.scope === selectedScope ? (
              <div className="w-full space-y-2">
                <div className="flex items-center justify-between text-[11px] text-slate-400 px-1">
                  <span className="truncate font-mono">{screenshot.current_url}</span>
                  <span className="truncate ml-3">{screenshot.title}</span>
                </div>
                <PreviewScreen key={selectedScope + screenshot.document} shot={screenshot}
                  interactive={canInteract}
                  refresh={fetchScreenshot} report={setError} controlsRef={previewControlsRef} />
              </div>
            ) : (
              <div className="text-xs text-slate-400 py-16">
                Carregando captura da tela do navegador isolado...
              </div>
            )}
          </div>
        </section>
      )}

      {/* TAB 2: SETTINGS & GOVERNANCE */}
      {activeTab === "settings" && (
        <div className="space-y-6">
          {/* Status summary */}
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-xl border border-border bg-card p-4">
              <div className="text-xs text-muted-foreground">Estado Global</div>
              <div className="mt-1 flex items-center gap-2 text-sm font-semibold">
                <span className={`h-2.5 w-2.5 rounded-full ${enabled ? "bg-emerald-400" : "bg-rose-500"}`} />
                {enabled ? "Liberado conforme política" : "Bloqueado (fail-closed)"}
              </div>
              {updatedBy && (
                <div className="mt-1 text-[11px] text-muted-foreground">
                  Atualizado por {updatedBy}
                  {updatedAt ? ` · ${new Date(updatedAt).toLocaleString("pt-BR")}` : ""}
                </div>
              )}
            </div>
            <div className="rounded-xl border border-border bg-card p-4">
              <div className="text-xs text-muted-foreground">Modo &amp; Agentes Autorizados</div>
              <div className="mt-1 text-sm font-semibold">
                {policyMode === "allowlist"
                  ? `Lista Branca (${allowedDomains.length})`
                  : `Lista Negra (${blockedDomains.length})`}{" "}
                · {allowedAgentIds.length} agente(s)
              </div>
              <div className="mt-1 text-[11px] text-muted-foreground">
                Somente HTTPS público; IPs internos e plataformas *.darckware.net são sempre bloqueados.
              </div>
            </div>
            <div className="rounded-xl border border-border bg-card p-4">
              <div className="text-xs text-muted-foreground">Bridge Chromium (VPS)</div>
              <div className="mt-1 flex items-center gap-2 text-sm font-semibold">
                <span className={`h-2.5 w-2.5 rounded-full ${bridgeAvailable ? "bg-emerald-400" : "bg-amber-400"}`} />
                {bridgeAvailable ? `${sessions.length} sessão(ões) ativa(s)` : "Bridge indisponível"}
              </div>
              <div className="mt-1 text-[11px] text-muted-foreground">
                TTL da sessão: {Math.round(ttlSeconds / 60)} min (incognito descartável)
              </div>
            </div>
          </div>

          {/* Main governance panels */}
          <div className="grid gap-6 lg:grid-cols-2">
            {/* Domain Governance (Allowlist / Blocklist) */}
            <section className="rounded-xl border border-border bg-card p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="flex items-center gap-2 text-sm font-semibold">
                    <Globe className="h-4 w-4 text-sky-400" />
                    {policyMode === "allowlist"
                      ? "Domínios Autorizados (Lista Branca)"
                      : "Domínios Bloqueados (Lista Negra)"}
                  </h2>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {policyMode === "allowlist"
                      ? "Restrito: só navega nos domínios aprovados abaixo (ex.: console.groq.com, openrouter.ai)."
                      : "Pesquisa livre (HTTPS público), bloqueando sempre rede interna, *.darckware.net e os domínios abaixo."}
                  </p>
                </div>
                <div className="inline-flex rounded-lg border border-border bg-background p-0.5 text-xs">
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => handleChangePolicyMode("allowlist")}
                    className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                      policyMode === "allowlist"
                        ? "bg-sky-600 text-white"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    Lista Branca
                  </button>
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => handleChangePolicyMode("blocklist")}
                    className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                      policyMode === "blocklist"
                        ? "bg-amber-600 text-white"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    Lista Negra
                  </button>
                </div>
              </div>

              <form onSubmit={handleAddDomain} className="flex flex-col gap-2 sm:flex-row">
                <input
                  type="text"
                  value={newDomain}
                  onChange={(e) => setNewDomain(e.target.value)}
                  placeholder={policyMode === "allowlist" ? "Ex.: console.groq.com" : "Ex.: bancodobrasil.com.br"}
                  className="flex-1 rounded-lg border border-border bg-background px-3 py-2 text-sm focus:border-sky-500 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={saving || !newDomain.trim()}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-sky-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-sky-500 disabled:opacity-50"
                >
                  <Plus className="h-4 w-4" />
                  Adicionar
                </button>
              </form>

              {(policyMode === "allowlist" ? allowedDomains : blockedDomains).length === 0 ? (
                <div className="rounded-lg border border-dashed border-border p-4 text-center text-xs text-muted-foreground">
                  {policyMode === "allowlist"
                    ? "Nenhum domínio autorizado. Todas as navegações estão bloqueadas."
                    : "Nenhum domínio extra bloqueado (rede interna e *.darckware.net continuam sempre bloqueados)."}
                </div>
              ) : (
                <ul className="divide-y divide-border rounded-lg border border-border">
                  {(policyMode === "allowlist" ? allowedDomains : blockedDomains).map((domain) => (
                    <li key={domain} className="flex items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                      <span
                        className={`font-mono break-all ${
                          policyMode === "allowlist" ? "text-sky-300" : "text-rose-300"
                        }`}
                      >
                        {domain}
                      </span>
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() => handleRemoveDomain(domain)}
                        aria-label={`Remover ${domain}`}
                        className="rounded-md p-1.5 text-muted-foreground hover:bg-rose-500/15 hover:text-rose-400"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {/* Authorized Agents */}
            <section className="rounded-xl border border-border bg-card p-5 space-y-4">
              <div>
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <Bot className="h-4 w-4 text-sky-400" />
                  Agentes Autorizados
                </h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  Selecione explicitamente quais usuários agentes podem controlar este navegador via MCP.
                </p>
              </div>

              {availableAgents.length === 0 ? (
                <div className="rounded-lg border border-dashed border-border p-4 text-center text-xs text-muted-foreground">
                  Nenhum agente ativo encontrado.
                </div>
              ) : (
                <ul className="divide-y divide-border rounded-lg border border-border max-h-80 overflow-y-auto">
                  {availableAgents.map((agent) => {
                    const checked = allowedAgentIds.includes(agent.id);
                    return (
                      <li key={agent.id} className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs">
                        <label className="flex items-center gap-2.5 cursor-pointer flex-1 min-w-0">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={saving}
                            onChange={() => handleToggleAgent(agent.id)}
                            className="h-4 w-4 rounded border-border accent-sky-500"
                          />
                          <span className="font-medium truncate">{agent.name}</span>
                          <span className="text-[11px] text-muted-foreground truncate">({agent.role})</span>
                        </label>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                            checked ? "bg-emerald-500/15 text-emerald-300" : "bg-muted text-muted-foreground"
                          }`}
                        >
                          {checked ? "Autorizado" : "Bloqueado"}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          </div>

          {/* Blocklist Feeds & Custom .txt Lists */}
          <BlocklistsPanel
            blocklists={blocklists}
            autoUpdate={blocklistAutoUpdate}
            updateIntervalHours={blocklistUpdateIntervalHours}
            busy={saving}
            syncingId={syncingBlocklistId}
            onToggleAutoUpdate={handleToggleAutoUpdate}
            onSyncAll={handleSyncAllBlocklists}
            onSyncOne={handleSyncSingleBlocklist}
            onToggleBlocklist={handleToggleBlocklist}
            onUploadTxt={handleUploadTxtBlocklist}
            onAddFeedUrl={handleAddFeedUrlBlocklist}
            onDeleteBlocklist={handleDeleteBlocklist}
          />

          {/* Active Sessions */}
          <section className="rounded-xl border border-border bg-card p-5 space-y-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <ShieldCheck className="h-4 w-4 text-sky-400" />
              Sessões Ativas (Contextos Incognito)
            </h2>
            {sessions.length === 0 ? (
              <p className="text-xs text-muted-foreground">Nenhuma sessão ativa no momento.</p>
            ) : (
              <Table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-3">Agente</th>
                    <th className="py-2 pr-3">URL Atual</th>
                    <th className="py-2 pr-3">Expira em</th>
                    <th className="py-2 text-right">Ação</th>
                  </tr>
                </thead>
                <TableBody className="divide-y divide-border">
                  {sessions.map((s) => (
                    <tr key={s.scope}>
                      <td className="py-2.5 pr-3 font-medium">{s.agent_name || s.scope}</td>
                      <td className="py-2.5 pr-3 font-mono text-sky-300 break-all">{s.current_url}</td>
                      <td className="py-2.5 pr-3 text-muted-foreground">
                        {Math.ceil(s.expires_in_seconds / 60)} min
                      </td>
                      <td className="py-2.5 text-right">
                        <button
                          type="button"
                          onClick={() => handleCloseSession(s.scope)}
                          className="inline-flex items-center gap-1 rounded-md border border-rose-500/30 bg-rose-500/10 px-2.5 py-1 text-xs font-medium text-rose-300 hover:bg-rose-500/20"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Encerrar
                        </button>
                      </td>
                    </tr>
                  ))}
                </TableBody>
              </Table>
            )}
          </section>

          {/* Audit Log */}
          <section className="rounded-xl border border-border bg-card p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <ScrollText className="h-4 w-4 text-sky-400" />
                Auditoria Recente
              </h2>
              <AuditMaintenanceBar
                scope="controlled_browser"
                onPurged={() => {
                  void apiClient
                    .get<{ events: AuditEntry[] }>("/api/v1/controlled-browser/audit?limit=30")
                    .then((res) => setAuditEvents(res.events))
                    .catch(() => {});
                }}
              />
            </div>
            {auditEvents.length === 0 ? (
              <p className="text-xs text-muted-foreground">Nenhum evento registrado ainda.</p>
            ) : (
              <Table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-3">Horário</th>
                    <th className="py-2 pr-3">Ator</th>
                    <th className="py-2 pr-3">Evento</th>
                    <th className="py-2">Detalhes</th>
                  </tr>
                </thead>
                <TableBody className="divide-y divide-border">
                  {auditEvents.map((ev) => (
                    <tr key={ev.id}>
                      <td className="py-2 pr-3 whitespace-nowrap text-muted-foreground">
                        {ev.created_at ? new Date(ev.created_at).toLocaleString("pt-BR") : "-"}
                      </td>
                      <td className="py-2 pr-3 font-medium">{ev.actor}</td>
                      <td className="py-2 pr-3 font-mono text-sky-300">{ev.event_type}</td>
                      <td className="py-2 font-mono text-[11px] text-muted-foreground break-all">
                        {JSON.stringify(ev.payload)}
                      </td>
                    </tr>
                  ))}
                </TableBody>
              </Table>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
