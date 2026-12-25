import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  Globe,
  History,
  KeyRound,
  Loader2,
  Lock,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  XCircle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuthStore } from "@/store/authStore";
import { usePermission } from "@/hooks/usePermission";
import {
  type MonitoredRepo,
  type SecurityAlert,
  useCreateSecurityRepo,
  useDeleteSecurityRepo,
  useDiscoverSecurityRepos,
  useSaveVaultToken,
  useSecurityAlerts,
  useSecurityConfig,
  useSecurityOverview,
  useSecurityRepos,
  useSecuritySyncRuns,
  useTestSecurityConnection,
  useTriggerRepoSync,
  useTriggerSecuritySync,
  useUpdateSecurityConfig,
  useUpdateSecurityRepo,
} from "@/hooks/useSecurityCves";

const CATEGORY_LABELS: Record<MonitoredRepo["category"], string> = {
  site: "Site",
  platform: "Plataforma",
  product: "Produto",
  client: "Cliente",
  other: "Outro",
};

const SEVERITY_BADGE: Record<SecurityAlert["severity"], string> = {
  critical: "border-red-500/40 bg-red-500/15 text-red-400",
  high: "border-orange-500/40 bg-orange-500/15 text-orange-400",
  medium: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  low: "border-sky-500/40 bg-sky-500/15 text-sky-300",
};

const SEVERITY_LABEL: Record<SecurityAlert["severity"], string> = {
  critical: "Crítico",
  high: "Alto",
  medium: "Médio",
  low: "Baixo",
};

const STATE_LABEL: Record<SecurityAlert["state"], string> = {
  open: "Aberto",
  fixed: "Corrigido",
  dismissed: "Dispensado",
  auto_dismissed: "Auto-dispensado",
};

const INTERVAL_PRESETS = [
  { hours: 6, label: "A cada 6 horas" },
  { hours: 24, label: "Diária (24h)" },
  { hours: 168, label: "Semanal (7 dias — padrão)" },
  { hours: 360, label: "Quinzenal (15 dias)" },
  { hours: 720, label: "Mensal (30 dias)" },
];

function formatDateTime(iso: string | null): string {
  if (!iso) return "Nunca";
  try {
    return new Intl.DateTimeFormat("pt-BR", {
      dateStyle: "short",
      timeStyle: "short",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function formatInterval(hours: number): string {
  if (hours === 168) return "Semanal (7d)";
  if (hours % 24 === 0) return `A cada ${hours / 24} dia(s)`;
  return `A cada ${hours}h`;
}

function isSafeGitHubUrl(url: string | null | undefined): url is string {
  return typeof url === "string" && /^https:\/\/github\.com\//.test(url);
}

export default function SecurityCvesPage() {
  const isAdmin = useAuthStore((s) => s.user?.is_admin === true);
  const perm = usePermission("security_cves");
  const canWrite = isAdmin || perm.can_write;

  const [activeTab, setActiveTab] = useState("repos");
  const [selectedRepoId, setSelectedRepoId] = useState<string>("all");
  const [alertState, setAlertState] = useState<string>("open");
  const [alertSeverity, setAlertSeverity] = useState<string>("all");
  const [alertEcosystem, setAlertEcosystem] = useState<string>("all");
  const [alertSearch, setAlertSearch] = useState<string>("");
  const [selectedAlert, setSelectedAlert] = useState<SecurityAlert | null>(null);
  const [syncingRepoId, setSyncingRepoId] = useState<string | null>(null);

  // Add repo inline form
  const [showAddForm, setShowAddForm] = useState(false);
  const [newOwner, setNewOwner] = useState("darckware");
  const [newRepo, setNewRepo] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newCategory, setNewCategory] = useState<MonitoredRepo["category"]>("product");

  // Vault token form
  const [vaultSecretNameInput, setVaultSecretNameInput] = useState("");
  const [vaultTokenValue, setVaultTokenValue] = useState("");
  const [vaultSavedMsg, setVaultSavedMsg] = useState<string | null>(null);

  const { data: overview, isLoading: overviewLoading } = useSecurityOverview(true);
  const { data: repos = [], isLoading: reposLoading } = useSecurityRepos();
  const { data: alertsPage, isLoading: alertsLoading } = useSecurityAlerts({
    repoId: selectedRepoId,
    state: alertState,
    severity: alertSeverity,
    ecosystem: alertEcosystem,
    search: alertSearch,
    limit: 100,
    offset: 0,
  });
  const { data: syncRuns = [] } = useSecuritySyncRuns(25);
  const { data: config } = useSecurityConfig(true);

  const triggerSync = useTriggerSecuritySync();
  const triggerRepoSync = useTriggerRepoSync();
  const createRepo = useCreateSecurityRepo();
  const updateRepo = useUpdateSecurityRepo();
  const deleteRepo = useDeleteSecurityRepo();
  const discoverRepos = useDiscoverSecurityRepos();
  const updateConfig = useUpdateSecurityConfig();
  const saveVaultToken = useSaveVaultToken();
  const testConnection = useTestSecurityConnection();

  const sortedRepos = useMemo(() => {
    return [...repos].sort((a, b) => {
      if (b.critical_count !== a.critical_count) return b.critical_count - a.critical_count;
      if (b.high_count !== a.high_count) return b.high_count - a.high_count;
      if (b.open_count !== a.open_count) return b.open_count - a.open_count;
      if (a.category === "site" && b.category !== "site") return -1;
      if (b.category === "site" && a.category !== "site") return 1;
      return a.display_name.localeCompare(b.display_name);
    });
  }, [repos]);

  async function handleSyncSingleRepo(id: string) {
    setSyncingRepoId(id);
    try {
      await triggerRepoSync.mutateAsync(id);
    } finally {
      setSyncingRepoId(null);
    }
  }

  async function handleAddRepo(e: React.FormEvent) {
    e.preventDefault();
    if (!newOwner.trim() || !newRepo.trim()) return;
    await createRepo.mutateAsync({
      owner: newOwner.trim(),
      repo: newRepo.trim(),
      display_name: newDisplayName.trim() || newRepo.trim(),
      category: newCategory,
    });
    setNewRepo("");
    setNewDisplayName("");
    setShowAddForm(false);
  }

  async function handleSaveToken(e: React.FormEvent) {
    e.preventDefault();
    setVaultSavedMsg(null);
    const targetName = (vaultSecretNameInput || config?.vault_secret_name || "GITHUB_DEPENDABOT_TOKEN").trim();
    const res = await saveVaultToken.mutateAsync({
      token: vaultTokenValue.trim(),
      vault_secret_name: targetName,
    });
    setVaultTokenValue("");
    setVaultSavedMsg(`Segredo '${res.vault_secret_name}' gravado no ForgeVault (ID: ${res.vault_secret_id}).`);
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold tracking-tight sm:text-3xl">
            <ShieldAlert className="h-7 w-7 shrink-0 text-primary" />
            CVEs &amp; Dependabot
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Monitoramento centralizado de vulnerabilidades e alertas GitHub Dependabot das aplicações e do site Darckware.
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1 rounded-md border border-border bg-card px-2 py-0.5">
              <Clock className="h-3.5 w-3.5" />
              Última varredura: <strong className="text-foreground">{formatDateTime(overview?.last_sync_at ?? null)}</strong>
            </span>
            <span className="inline-flex items-center gap-1 rounded-md border border-border bg-card px-2 py-0.5">
              <KeyRound className="h-3.5 w-3.5" />
              ForgeVault: <code className="font-mono text-foreground">{overview?.vault_secret_name ?? "GITHUB_DEPENDABOT_TOKEN"}</code>
            </span>
            <span className="inline-flex items-center gap-1 rounded-md border border-border bg-card px-2 py-0.5">
              Agenda:{" "}
              <strong className="text-foreground">
                {overview?.auto_sync_enabled ? formatInterval(overview.sync_interval_hours) : "Pausada"}
              </strong>
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isAdmin && (
            <Link to="/settings">
              <Button variant="outline" size="sm" className="gap-1.5">
                <Settings2 className="h-4 w-4" />
                Configurações
              </Button>
            </Link>
          )}
          {canWrite && (
            <Button
              size="sm"
              className="gap-1.5"
              disabled={triggerSync.isPending}
              onClick={() => triggerSync.mutate()}
            >
              {triggerSync.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <RefreshCw className="h-4 w-4" />
              )}
              Sincronizar GitHub agora
            </Button>
          )}
        </div>
      </div>

      {triggerSync.isError && (
        <div className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          {triggerSync.error.message}
        </div>
      )}

      {triggerSync.data && triggerSync.data.status === "failed" && (
        <div className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          <strong>Falha na sincronização:</strong> {triggerSync.data.error_summary}
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Críticos abertos</p>
            <p className={`mt-1 text-3xl font-bold ${(overview?.critical_open ?? 0) > 0 ? "text-red-400" : "text-emerald-400"}`}>
              {overviewLoading ? "…" : overview?.critical_open ?? 0}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">Prioridade imediata</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Altos abertos</p>
            <p className={`mt-1 text-3xl font-bold ${(overview?.high_open ?? 0) > 0 ? "text-orange-400" : "text-emerald-400"}`}>
              {overviewLoading ? "…" : overview?.high_open ?? 0}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">Notifica no sino</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Médios / Baixos</p>
            <p className="mt-1 text-3xl font-bold text-foreground">
              {overviewLoading ? "…" : (overview?.medium_open ?? 0) + (overview?.low_open ?? 0)}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {overview?.medium_open ?? 0} médios · {overview?.low_open ?? 0} baixos
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Apps 100% limpas</p>
            <p className="mt-1 text-3xl font-bold text-emerald-400">
              {overviewLoading ? "…" : `${overview?.clean_repos ?? 0}/${overview?.enabled_repos ?? 0}`}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {overview?.affected_repos ?? 0} com alerta · {overview?.error_repos ?? 0} com erro
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Histórico corrigido</p>
            <p className="mt-1 text-3xl font-bold text-sky-400">
              {overviewLoading ? "…" : overview?.fixed_total ?? 0}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {overview?.dismissed_total ?? 0} dispensados no GitHub
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Main Tabs */}
      <Tabs value={activeTab} onValueChange={setActiveTab} className="space-y-4">
        <TabsList className="flex h-auto flex-wrap justify-start gap-1">
          <TabsTrigger value="repos" className="gap-1.5">
            <ShieldCheck className="h-4 w-4" />
            Aplicações ({repos.length})
          </TabsTrigger>
          <TabsTrigger value="alerts" className="gap-1.5">
            <AlertTriangle className="h-4 w-4" />
            Alertas &amp; CVEs ({overview?.open_total ?? 0})
          </TabsTrigger>
          <TabsTrigger value="history" className="gap-1.5">
            <History className="h-4 w-4" />
            Histórico de Varreduras
          </TabsTrigger>
          {isAdmin && (
            <TabsTrigger value="config" className="gap-1.5">
              <KeyRound className="h-4 w-4" />
              ForgeVault &amp; Agenda
            </TabsTrigger>
          )}
        </TabsList>

        {/* Tab 1: Applications */}
        <TabsContent value="repos" className="space-y-4">
          {isAdmin && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs text-muted-foreground">
                Inclui o site <code>darckware/darckware</code> e as aplicações da Darckware (<code>Hermes</code> excluído).
              </p>
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="gap-1.5"
                  disabled={discoverRepos.isPending}
                  onClick={() => discoverRepos.mutate(config?.github_org)}
                >
                  {discoverRepos.isPending ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5" />
                  )}
                  Descobrir repos ({config?.github_org ?? "darckware"})
                </Button>
                <Button
                  type="button"
                  size="sm"
                  className="gap-1.5"
                  onClick={() => setShowAddForm((v) => !v)}
                >
                  <Plus className="h-3.5 w-3.5" />
                  Adicionar repositório
                </Button>
              </div>
            </div>
          )}

          {showAddForm && isAdmin && (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">Cadastrar repositório GitHub para monitoramento</CardTitle>
              </CardHeader>
              <CardContent>
                <form onSubmit={(e) => void handleAddRepo(e)} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                  <div className="space-y-1">
                    <Label htmlFor="new-owner">Owner / Org</Label>
                    <Input id="new-owner" value={newOwner} onChange={(e) => setNewOwner(e.target.value)} required />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="new-repo">Repositório</Label>
                    <Input id="new-repo" value={newRepo} onChange={(e) => setNewRepo(e.target.value)} placeholder="ex: darckware" required />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="new-display">Nome de exibição</Label>
                    <Input id="new-display" value={newDisplayName} onChange={(e) => setNewDisplayName(e.target.value)} placeholder="ex: Site Darckware" />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="new-category">Categoria</Label>
                    <Select
                      id="new-category"
                      value={newCategory}
                      onChange={(e) => setNewCategory(e.target.value as MonitoredRepo["category"])}
                    >
                      <option value="site">Site</option>
                      <option value="platform">Plataforma</option>
                      <option value="product">Produto</option>
                      <option value="client">Cliente</option>
                      <option value="other">Outro</option>
                    </Select>
                  </div>
                  <div className="flex items-end gap-2">
                    <Button type="submit" size="sm" disabled={createRepo.isPending} className="w-full">
                      {createRepo.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : "Salvar"}
                    </Button>
                  </div>
                </form>
                {createRepo.isError && (
                  <p className="mt-2 text-xs text-destructive">{createRepo.error.message}</p>
                )}
              </CardContent>
            </Card>
          )}

          {discoverRepos.isError && (
            <div className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
              {discoverRepos.error.message}
            </div>
          )}

          {discoverRepos.data && discoverRepos.data.length > 0 && (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">
                  Repositórios encontrados em {config?.github_org ?? "darckware"} ({discoverRepos.data.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {discoverRepos.data.map((d) => (
                  <div
                    key={d.full_name}
                    className="flex items-center justify-between gap-2 rounded-md border border-border bg-background/50 p-2.5 text-sm"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-medium">{d.repo}</p>
                      <p className="text-xs text-muted-foreground">{d.visibility}</p>
                    </div>
                    {d.already_monitored ? (
                      <span className="shrink-0 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-400">
                        Monitorado
                      </span>
                    ) : (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={createRepo.isPending}
                        onClick={() =>
                          createRepo.mutate({
                            owner: d.owner,
                            repo: d.repo,
                            display_name: d.repo,
                            category: "product",
                            visibility: d.visibility,
                          })
                        }
                      >
                        + Adicionar
                      </Button>
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          {reposLoading ? (
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              Carregando aplicações monitoradas...
            </div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {sortedRepos.map((repo) => {
                const isClean = repo.last_sync_status === "ok" && repo.open_count === 0;
                const isError = repo.last_sync_status === "error";
                const isNever = repo.last_sync_status === "never";
                return (
                  <Card
                    key={repo.id}
                    className={`transition-colors ${!repo.enabled ? "opacity-60" : ""} ${
                      repo.critical_count > 0
                        ? "border-red-500/40"
                        : repo.high_count > 0
                          ? "border-orange-500/40"
                          : isClean
                            ? "border-emerald-500/25"
                            : ""
                    }`}
                  >
                    <CardContent className="space-y-3 p-4">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <h3 className="truncate font-semibold text-foreground">{repo.display_name}</h3>
                            <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium uppercase text-muted-foreground">
                              {CATEGORY_LABELS[repo.category]}
                            </span>
                            <span className="inline-flex items-center gap-1 rounded border border-border px-1.5 py-0.5 text-[10px] text-muted-foreground">
                              {repo.visibility === "private" ? (
                                <Lock className="h-2.5 w-2.5" />
                              ) : (
                                <Globe className="h-2.5 w-2.5" />
                              )}
                              {repo.visibility === "private" ? "Privado" : repo.visibility === "public" ? "Público" : "—"}
                            </span>
                          </div>
                          <p className="mt-0.5 truncate font-mono text-xs text-muted-foreground">{repo.full_name}</p>
                        </div>

                        {isError ? (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-destructive/40 bg-destructive/15 px-2.5 py-0.5 text-xs font-medium text-destructive">
                            <XCircle className="h-3.5 w-3.5" />
                            Erro
                          </span>
                        ) : isNever ? (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-border bg-muted px-2.5 py-0.5 text-xs font-medium text-muted-foreground">
                            Aguardando sync
                          </span>
                        ) : isClean ? (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-400">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            Limpo (0)
                          </span>
                        ) : (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-red-500/40 bg-red-500/15 px-2.5 py-0.5 text-xs font-medium text-red-400">
                            <AlertTriangle className="h-3.5 w-3.5" />
                            {repo.open_count} aberto(s)
                          </span>
                        )}
                      </div>

                      {/* Severity breakdown */}
                      <div className="flex flex-wrap gap-1.5 text-xs">
                        <span className="rounded border border-red-500/30 bg-red-500/10 px-2 py-0.5 text-red-400">
                          Crítico: <strong>{repo.critical_count}</strong>
                        </span>
                        <span className="rounded border border-orange-500/30 bg-orange-500/10 px-2 py-0.5 text-orange-400">
                          Alto: <strong>{repo.high_count}</strong>
                        </span>
                        <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-amber-300">
                          Médio: <strong>{repo.medium_count}</strong>
                        </span>
                        <span className="rounded border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-sky-300">
                          Baixo: <strong>{repo.low_count}</strong>
                        </span>
                        <span className="rounded border border-border px-2 py-0.5 text-muted-foreground">
                          Corrigidos: <strong>{repo.fixed_count}</strong>
                        </span>
                      </div>

                      {repo.last_error && (
                        <p className="rounded border border-destructive/30 bg-destructive/10 p-2 text-xs text-destructive">
                          {repo.last_error}
                        </p>
                      )}

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5 text-xs text-muted-foreground">
                        <span>Sync: {formatDateTime(repo.last_synced_at)}</span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            className="h-7 px-2 text-xs"
                            onClick={() => {
                              setSelectedRepoId(repo.id);
                              setAlertState(repo.open_count > 0 ? "open" : "all");
                              setActiveTab("alerts");
                            }}
                          >
                            Ver alertas
                          </Button>
                          <a
                            href={repo.github_dependabot_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex h-7 items-center gap-1 rounded-md border border-border px-2 text-xs text-foreground hover:bg-accent"
                          >
                            GitHub
                            <ExternalLink className="h-3 w-3" />
                          </a>
                          {canWrite && (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 gap-1 px-2 text-xs"
                              disabled={syncingRepoId === repo.id}
                              onClick={() => void handleSyncSingleRepo(repo.id)}
                            >
                              {syncingRepoId === repo.id ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : (
                                <RefreshCw className="h-3 w-3" />
                              )}
                              Sync
                            </Button>
                          )}
                          {isAdmin && (
                            <>
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                className="h-7 px-2 text-xs"
                                onClick={() =>
                                  updateRepo.mutate({ id: repo.id, enabled: !repo.enabled })
                                }
                              >
                                {repo.enabled ? "Pausar" : "Ativar"}
                              </Button>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                className="h-7 w-7 text-muted-foreground hover:text-destructive"
                                title="Remover do monitoramento"
                                onClick={() => {
                                  if (window.confirm(`Remover ${repo.full_name} do monitoramento?`)) {
                                    deleteRepo.mutate(repo.id);
                                  }
                                }}
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </Button>
                            </>
                          )}
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}
        </TabsContent>

        {/* Tab 2: Alerts & CVEs */}
        <TabsContent value="alerts" className="space-y-4">
          <Card>
            <CardContent className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
              <div className="relative lg:col-span-2">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                <Input
                  value={alertSearch}
                  onChange={(e) => setAlertSearch(e.target.value)}
                  placeholder="Buscar por CVE, GHSA, pacote ou manifesto..."
                  className="pl-8"
                />
              </div>

              <Select value={selectedRepoId} onChange={(e) => setSelectedRepoId(e.target.value)}>
                <option value="all">Todas as aplicações</option>
                {sortedRepos.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.display_name} ({r.open_count})
                  </option>
                ))}
              </Select>

              <Select value={alertState} onChange={(e) => setAlertState(e.target.value)}>
                <option value="open">Apenas abertos</option>
                <option value="fixed">Corrigidos</option>
                <option value="dismissed">Dispensados</option>
                <option value="all">Todos os estados</option>
              </Select>

              <div className="grid grid-cols-2 gap-2">
                <Select value={alertSeverity} onChange={(e) => setAlertSeverity(e.target.value)}>
                  <option value="all">Severidade</option>
                  <option value="critical">Crítico</option>
                  <option value="high">Alto</option>
                  <option value="medium">Médio</option>
                  <option value="low">Baixo</option>
                </Select>

                <Select value={alertEcosystem} onChange={(e) => setAlertEcosystem(e.target.value)}>
                  <option value="all">Ecossistema</option>
                  <option value="npm">npm</option>
                  <option value="pip">pip</option>
                  <option value="nuget">nuget</option>
                  <option value="actions">actions</option>
                </Select>
              </div>
            </CardContent>
          </Card>

          {alertsLoading ? (
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              Carregando alertas...
            </div>
          ) : (alertsPage?.items.length ?? 0) === 0 ? (
            <Card>
              <CardContent className="flex flex-col items-center justify-center gap-2 py-12 text-center">
                <CheckCircle2 className="h-10 w-10 text-emerald-400" />
                <p className="font-medium">Nenhum alerta encontrado com esses filtros</p>
                <p className="text-xs text-muted-foreground">
                  {alertState === "open"
                    ? "Ótimo sinal: zero vulnerabilidades abertas neste recorte."
                    : "Ajuste os filtros ou execute uma nova sincronização com o GitHub."}
                </p>
              </CardContent>
            </Card>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-border bg-card">
              <table className="w-full min-w-[780px] text-left text-sm">
                <thead className="border-b border-border bg-muted/40 text-xs uppercase text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2.5">Severidade</th>
                    <th className="px-3 py-2.5">Aplicação</th>
                    <th className="px-3 py-2.5">Pacote / Manifesto</th>
                    <th className="px-3 py-2.5">CVE / GHSA</th>
                    <th className="px-3 py-2.5">Correção</th>
                    <th className="px-3 py-2.5">Estado</th>
                    <th className="px-3 py-2.5 text-right">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {alertsPage?.items.map((alert) => (
                    <tr
                      key={alert.id}
                      className="cursor-pointer hover:bg-muted/30"
                      onClick={() => setSelectedAlert(alert)}
                    >
                      <td className="px-3 py-2.5">
                        <span
                          className={`inline-flex rounded-full border px-2 py-0.5 text-xs font-medium ${
                            SEVERITY_BADGE[alert.severity]
                          }`}
                        >
                          {SEVERITY_LABEL[alert.severity]}
                          {alert.cvss_score != null ? ` (${alert.cvss_score.toFixed(1)})` : ""}
                        </span>
                      </td>
                      <td className="px-3 py-2.5">
                        <p className="font-medium">{alert.repo_display_name}</p>
                        <p className="font-mono text-xs text-muted-foreground">{alert.repo_full_name}</p>
                      </td>
                      <td className="px-3 py-2.5">
                        <p className="font-mono text-xs font-semibold">
                          {alert.package_name}{" "}
                          <span className="rounded bg-muted px-1 py-0.5 font-normal text-muted-foreground">
                            {alert.ecosystem}
                          </span>
                        </p>
                        {alert.manifest_path && (
                          <p className="max-w-[240px] truncate font-mono text-[11px] text-muted-foreground">
                            {alert.manifest_path}
                          </p>
                        )}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-xs">
                        <div>{alert.cve_id || "—"}</div>
                        <div className="text-[11px] text-muted-foreground">{alert.ghsa_id || `#${alert.github_alert_number}`}</div>
                      </td>
                      <td className="px-3 py-2.5 font-mono text-xs">
                        {alert.patched_version ? (
                          <span className="text-emerald-400">{alert.patched_version}</span>
                        ) : (
                          <span className="text-muted-foreground">Sem patch</span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-xs">{STATE_LABEL[alert.state]}</td>
                      <td className="px-3 py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                        {isSafeGitHubUrl(alert.html_url) && (
                          <a
                            href={alert.html_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 rounded border border-border px-2 py-1 text-xs hover:bg-accent"
                          >
                            Advisory
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {selectedAlert && (
            <Card className="border-primary/40">
              <CardHeader className="flex flex-row items-start justify-between gap-2 pb-2">
                <div>
                  <CardTitle className="text-base">
                    {selectedAlert.repo_display_name} · {selectedAlert.package_name} ({selectedAlert.cve_id || selectedAlert.ghsa_id})
                  </CardTitle>
                  <CardDescription>{selectedAlert.summary || "Sem descrição adicional."}</CardDescription>
                </div>
                <Button type="button" variant="ghost" size="sm" onClick={() => setSelectedAlert(null)}>
                  Fechar
                </Button>
              </CardHeader>
              <CardContent className="grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <span className="text-muted-foreground">Faixa vulnerável:</span>{" "}
                  <code className="font-mono">{selectedAlert.vulnerable_range || "—"}</code>
                </div>
                <div>
                  <span className="text-muted-foreground">Versão corrigida:</span>{" "}
                  <code className="font-mono text-emerald-400">{selectedAlert.patched_version || "Sem patch"}</code>
                </div>
                <div>
                  <span className="text-muted-foreground">Detectado em:</span>{" "}
                  {formatDateTime(selectedAlert.first_detected_at)}
                </div>
                <div>
                  <span className="text-muted-foreground">Corrigido em:</span>{" "}
                  {formatDateTime(selectedAlert.fixed_at)}
                </div>
              </CardContent>
            </Card>
          )}
        </TabsContent>

        {/* Tab 3: Sync History */}
        <TabsContent value="history">
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full min-w-[700px] text-left text-sm">
              <thead className="border-b border-border bg-muted/40 text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="px-3 py-2.5">Início</th>
                  <th className="px-3 py-2.5">Origem</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Repos OK / Erro</th>
                  <th className="px-3 py-2.5">Abertos</th>
                  <th className="px-3 py-2.5">Novos / Corrigidos</th>
                  <th className="px-3 py-2.5">Duração</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {syncRuns.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-3 py-8 text-center text-muted-foreground">
                      Nenhuma varredura executada ainda. Clique em &ldquo;Sincronizar GitHub agora&rdquo;.
                    </td>
                  </tr>
                ) : (
                  syncRuns.map((run) => (
                    <tr key={run.id}>
                      <td className="px-3 py-2.5 text-xs">{formatDateTime(run.started_at)}</td>
                      <td className="px-3 py-2.5 text-xs">
                        {run.trigger === "scheduled" ? "Agendada" : run.trigger === "repo" ? "Repositório" : "Manual"}
                        {run.triggered_by ? ` (${run.triggered_by})` : ""}
                      </td>
                      <td className="px-3 py-2.5 text-xs font-medium">{run.status}</td>
                      <td className="px-3 py-2.5 text-xs">
                        {run.repos_synced} ok · {run.repos_failed} erro(s)
                      </td>
                      <td className="px-3 py-2.5 text-xs font-semibold">{run.alerts_total_open}</td>
                      <td className="px-3 py-2.5 text-xs">
                        <span className="text-orange-400">+{run.new_alerts_count}</span> /{" "}
                        <span className="text-emerald-400">-{run.fixed_alerts_count}</span>
                      </td>
                      <td className="px-3 py-2.5 text-xs text-muted-foreground">
                        {run.duration_ms != null ? `${(run.duration_ms / 1000).toFixed(1)}s` : "—"}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </TabsContent>

        {/* Tab 4: ForgeVault & Schedule Config (Admin) */}
        {isAdmin && (
          <TabsContent value="config" className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-lg">
                  <KeyRound className="h-5 w-5 text-primary" />
                  Token GitHub via ForgeVault
                </CardTitle>
                <CardDescription>
                  O Fine-Grained PAT do GitHub (permissão <strong>Dependabot alerts: Read-only</strong> +{" "}
                  <strong>Metadata: Read-only</strong>) é gravado e lido exclusivamente no <strong>ForgeVault</strong>,
                  nunca armazenado no banco do ForgeHub.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <form onSubmit={(e) => void handleSaveToken(e)} className="space-y-3">
                  <div className="space-y-1.5">
                    <Label htmlFor="fv-secret-name">Nome do segredo no ForgeVault</Label>
                    <Input
                      id="fv-secret-name"
                      value={vaultSecretNameInput || config?.vault_secret_name || "GITHUB_DEPENDABOT_TOKEN"}
                      onChange={(e) => setVaultSecretNameInput(e.target.value.toUpperCase())}
                      className="font-mono"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="fv-pat-token">Novo GitHub PAT (opcional — grava/rotaciona no ForgeVault)</Label>
                    <Input
                      id="fv-pat-token"
                      type="password"
                      autoComplete="new-password"
                      value={vaultTokenValue}
                      onChange={(e) => setVaultTokenValue(e.target.value)}
                      placeholder="github_pat_..."
                      className="font-mono"
                    />
                  </div>

                  {saveVaultToken.isError && (
                    <p className="text-xs text-destructive">{saveVaultToken.error.message}</p>
                  )}
                  {vaultSavedMsg && <p className="text-xs text-emerald-400">{vaultSavedMsg}</p>}

                  <div className="flex flex-wrap gap-2">
                    <Button type="submit" size="sm" disabled={saveVaultToken.isPending || vaultTokenValue.trim().length < 10}>
                      {saveVaultToken.isPending && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}
                      Gravar no ForgeVault
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={testConnection.isPending}
                      onClick={() => testConnection.mutate()}
                    >
                      {testConnection.isPending && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}
                      Testar conexão ForgeVault + GitHub
                    </Button>
                  </div>
                </form>

                {(testConnection.data || config?.last_test_message) && (
                  <div
                    className={`rounded-md border p-3 text-xs ${
                      (testConnection.data ? testConnection.data.ok : config?.last_test_ok)
                        ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                        : "border-destructive/30 bg-destructive/10 text-destructive"
                    }`}
                  >
                    {testConnection.data?.message || config?.last_test_message}
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-lg">
                  <Clock className="h-5 w-5 text-primary" />
                  Agenda Automática &amp; Alertas
                </CardTitle>
                <CardDescription>
                  Padrão semanal (168h). Também disponível em{" "}
                  <Link to="/settings" className="text-primary underline">
                    Configurações do ForgeHub
                  </Link>
                  .
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="tab-interval">Periodicidade</Label>
                  <Select
                    id="tab-interval"
                    value={
                      INTERVAL_PRESETS.some((p) => p.hours === (config?.sync_interval_hours ?? 168))
                        ? String(config?.sync_interval_hours ?? 168)
                        : "168"
                    }
                    onChange={(e) =>
                      updateConfig.mutate({ sync_interval_hours: Number(e.target.value) })
                    }
                  >
                    {INTERVAL_PRESETS.map((p) => (
                      <option key={p.hours} value={p.hours}>
                        {p.label}
                      </option>
                    ))}
                  </Select>
                </div>

                <label className="flex cursor-pointer items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={config?.auto_sync_enabled ?? true}
                    onChange={(e) => updateConfig.mutate({ auto_sync_enabled: e.target.checked })}
                    className="h-4 w-4"
                  />
                  Varredura automática ativa
                </label>

                <label className="flex cursor-pointer items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={config?.notify_on_critical_high ?? true}
                    onChange={(e) => updateConfig.mutate({ notify_on_critical_high: e.target.checked })}
                    className="h-4 w-4"
                  />
                  Gerar notificação no sino para novos CVEs Críticos ou Altos
                </label>

                <p className="text-xs text-muted-foreground">
                  Última varredura automática: <strong>{formatDateTime(config?.last_auto_sync_at ?? null)}</strong>
                </p>
              </CardContent>
            </Card>
          </TabsContent>
        )}
      </Tabs>
    </div>
  );
}
