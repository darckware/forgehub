import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  Globe,
  GlobeLock,
  Plus,
  Power,
  RefreshCw,
  ScrollText,
  ShieldCheck,
  Trash2,
  XCircle,
} from "lucide-react";
import { apiClient, ApiError } from "@/lib/api";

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
  updated_by: string | null;
  updated_at: string | null;
  available_agents: AvailableAgent[];
}

interface BrowserSession {
  scope: string;
  agent_name: string;
  current_url: string;
  created_at: number;
  expires_at: number;
  expires_in_seconds: number;
}

interface AuditEntry {
  id: string;
  entity_type: string;
  event_type: string;
  actor: string;
  payload: Record<string, unknown>;
  created_at: string | null;
}

export default function ControlledBrowserPage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const [enabled, setEnabled] = useState(false);
  const [policyMode, setPolicyMode] = useState<"allowlist" | "blocklist">("allowlist");
  const [allowedDomains, setAllowedDomains] = useState<string[]>([]);
  const [blockedDomains, setBlockedDomains] = useState<string[]>([]);
  const [allowedAgentIds, setAllowedAgentIds] = useState<string[]>([]);
  const [ttlSeconds, setTtlSeconds] = useState(1800);
  const [updatedBy, setUpdatedBy] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [availableAgents, setAvailableAgents] = useState<AvailableAgent[]>([]);

  const [newDomain, setNewDomain] = useState("");
  const [sessions, setSessions] = useState<BrowserSession[]>([]);
  const [bridgeAvailable, setBridgeAvailable] = useState(true);
  const [auditEvents, setAuditEvents] = useState<AuditEntry[]>([]);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [policy, sess, audit] = await Promise.all([
        apiClient.get<PolicyResponse>("/api/v1/controlled-browser/policy"),
        apiClient.get<{ sessions: BrowserSession[]; bridge_available: boolean }>("/api/v1/controlled-browser/sessions"),
        apiClient.get<{ events: AuditEntry[] }>("/api/v1/controlled-browser/audit?limit=30"),
      ]);
      setEnabled(policy.enabled);
      setPolicyMode(policy.policy_mode || "allowlist");
      setAllowedDomains(policy.allowed_domains);
      setBlockedDomains(policy.blocked_domains || []);
      setAllowedAgentIds(policy.allowed_agent_ids);
      setTtlSeconds(policy.session_ttl_seconds);
      setUpdatedBy(policy.updated_by);
      setUpdatedAt(policy.updated_at);
      setAvailableAgents(policy.available_agents);
      setSessions(sess.sessions);
      setBridgeAvailable(sess.bridge_available);
      setAuditEvents(audit.events);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Erro ao carregar configuração do Navegador Controlado.";
      setError(msg);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function persistPolicy(next: {
    enabled: boolean;
    policy_mode: "allowlist" | "blocklist";
    allowed_domains: string[];
    blocked_domains: string[];
    allowed_agent_ids: string[];
    session_ttl_seconds: number;
  }) {
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const updated = await apiClient.put<PolicyResponse>("/api/v1/controlled-browser/policy", next);
      setEnabled(updated.enabled);
      setPolicyMode(updated.policy_mode || "allowlist");
      setAllowedDomains(updated.allowed_domains);
      setBlockedDomains(updated.blocked_domains || []);
      setAllowedAgentIds(updated.allowed_agent_ids);
      setTtlSeconds(updated.session_ttl_seconds);
      setUpdatedBy(updated.updated_by);
      setUpdatedAt(updated.updated_at);
      setSavedMsg("Política salva com sucesso.");
      setTimeout(() => setSavedMsg(null), 2500);
      const audit = await apiClient.get<{ events: AuditEntry[] }>("/api/v1/controlled-browser/audit?limit=30");
      setAuditEvents(audit.events);
    } catch (err) {
      const detail =
        err instanceof ApiError && typeof err.body === "object" && err.body && "detail" in err.body
          ? String((err.body as { detail: unknown }).detail)
          : err instanceof Error
            ? err.message
            : "Erro ao salvar política.";
      setError(detail);
    } finally {
      setSaving(false);
    }
  }

  function handleAddDomain(e: React.FormEvent) {
    e.preventDefault();
    const cleaned = newDomain
      .trim()
      .toLowerCase()
      .replace(/^https?:\/\//, "")
      .split("/")[0]
      .replace(/\.$/, "");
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

  async function handleCloseSession(scope: string) {
    setError(null);
    try {
      await apiClient.post(`/api/v1/controlled-browser/sessions/${encodeURIComponent(scope)}/close`, {});
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao encerrar sessão.");
    }
  }

  if (loading) {
    return (
      <div className="p-6 text-sm text-muted-foreground">
        Carregando política do Navegador Controlado...
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2.5 text-xl font-semibold sm:text-2xl">
            <GlobeLock className="h-6 w-6 text-sky-400" />
            Navegador Controlado
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Navegador anônimo e isolado na VPS para agentes autorizados (separado do navegador do Workspace).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={loadAll}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-2 text-xs font-medium hover:bg-accent"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Atualizar
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleToggleEnabled}
            className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition-colors ${
              enabled
                ? "bg-emerald-600 text-white hover:bg-emerald-500"
                : "bg-rose-600/90 text-white hover:bg-rose-500"
            }`}
          >
            <Power className="h-4 w-4" />
            {enabled ? "Ativado (clique para bloquear)" : "Desativado (Kill-switch OFF)"}
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs text-rose-200">
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {savedMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          <span>{savedMsg}</span>
        </div>
      )}

      {/* Status summary */}
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-border bg-card p-4">
          <div className="text-xs text-muted-foreground">Estado Global</div>
          <div className="mt-1 flex items-center gap-2 text-sm font-semibold">
            <span className={`h-2.5 w-2.5 rounded-full ${enabled ? "bg-emerald-400" : "bg-rose-500"}`} />
            {enabled ? "Liberado conforme allowlists" : "Bloqueado (fail-closed)"}
          </div>
          {updatedBy && (
            <div className="mt-1 text-[11px] text-muted-foreground">
              Atualizado por {updatedBy}
              {updatedAt ? ` · ${new Date(updatedAt).toLocaleString("pt-BR")}` : ""}
            </div>
          )}
        </div>
        <div className="rounded-xl border border-border bg-card p-4">
          <div className="text-xs text-muted-foreground">Domínios &amp; Agentes Autorizados</div>
          <div className="mt-1 text-sm font-semibold">
            {allowedDomains.length} domínio(s) · {allowedAgentIds.length} agente(s)
          </div>
          <div className="mt-1 text-[11px] text-muted-foreground">
            Somente HTTPS público; IPs internos e plataformas Darckware são bloqueados.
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
                {policyMode === "allowlist" ? "Domínios Autorizados (Lista Branca)" : "Domínios Bloqueados (Lista Negra)"}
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
                        checked
                          ? "bg-emerald-500/15 text-emerald-300"
                          : "bg-muted text-muted-foreground"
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

      {/* Active Sessions */}
      <section className="rounded-xl border border-border bg-card p-5 space-y-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <ShieldCheck className="h-4 w-4 text-sky-400" />
          Sessões Ativas (Contextos Incognito)
        </h2>
        {sessions.length === 0 ? (
          <p className="text-xs text-muted-foreground">Nenhuma sessão ativa no momento.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="py-2 pr-3">Agente</th>
                  <th className="py-2 pr-3">URL Atual</th>
                  <th className="py-2 pr-3">Expira em</th>
                  <th className="py-2 text-right">Ação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {sessions.map((s) => (
                  <tr key={s.scope}>
                    <td className="py-2.5 pr-3 font-medium">{s.agent_name || s.scope}</td>
                    <td className="py-2.5 pr-3 font-mono text-sky-300 break-all">{s.current_url}</td>
                    <td className="py-2.5 pr-3 text-muted-foreground">{Math.ceil(s.expires_in_seconds / 60)} min</td>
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
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Audit Log */}
      <section className="rounded-xl border border-border bg-card p-5 space-y-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <ScrollText className="h-4 w-4 text-sky-400" />
          Auditoria Recente
        </h2>
        {auditEvents.length === 0 ? (
          <p className="text-xs text-muted-foreground">Nenhum evento registrado ainda.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="py-2 pr-3">Horário</th>
                  <th className="py-2 pr-3">Ator</th>
                  <th className="py-2 pr-3">Evento</th>
                  <th className="py-2">Detalhes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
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
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
