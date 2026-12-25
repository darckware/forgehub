import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  Download,
  ExternalLink,
  GitBranch,
  GitCommit,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  Tag,
  Terminal,
} from "lucide-react";
import { apiClient } from "@/lib/api";
import { isNewVersionAvailable } from "@/lib/appVersion";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ToolVersionsCard } from "@/components/ToolVersionsCard";

interface ChangelogSection {
  title: string;
  items: string[];
}

interface ChangelogRelease {
  version: string;
  date: string | null;
  sections: ChangelogSection[];
}

interface SystemVersionResponse {
  app_version: string;
  git_sha: string;
  git_commit_url: string | null;
  build_date: string;
  postgres_version: string | null;
  latest_migration_bundled: string | null;
  current_db_migration: string | null;
  github_repo_url: string;
  release_date?: string | null;
  changelog?: ChangelogRelease[];
}

function formatReleaseDate(dateStr: string | null | undefined): string {
  if (!dateStr) return "sem data";
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : dateStr;
}

function sectionBadgeClass(title: string): string {
  const lower = title.toLowerCase();
  if (lower.includes("seguran")) return "border-red-500/40 bg-red-500/10 text-red-400";
  if (lower.includes("implement") || lower.includes("adicion")) return "border-emerald-500/40 bg-emerald-500/10 text-emerald-400";
  if (lower.includes("corre")) return "border-amber-500/40 bg-amber-500/10 text-amber-400";
  return "border-sky-500/40 bg-sky-500/10 text-sky-400";
}

export default function VersionControlPage() {
  const { data, isLoading, isFetching, refetch } = useQuery<SystemVersionResponse>({
    queryKey: ["system-version"],
    queryFn: () => apiClient.get("/api/v1/system/version"),
  });

  const [checking, setChecking] = useState(false);
  const [bundleUpdateAvailable, setBundleUpdateAvailable] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [lastCheck, setLastCheck] = useState<string | null>(null);

  const frontendVersion = __APP_VERSION__;
  const backendVersion = data?.app_version && data.app_version !== "unknown" ? data.app_version : frontendVersion;
  const hasDrift = Boolean(data?.app_version && data.app_version !== "unknown" && data.app_version !== frontendVersion);
  const needsReload = hasDrift || bundleUpdateAvailable;
  const changelog = data?.changelog ?? [];

  const apkAvailable = import.meta.env.VITE_FORGEHUB_APK_AVAILABLE === "true";
  const migrationInSync =
    Boolean(data?.current_db_migration) &&
    Boolean(data?.latest_migration_bundled) &&
    data!.latest_migration_bundled!.includes(data!.current_db_migration!);

  async function handleCheckUpdates() {
    setChecking(true);
    setNotice(null);
    try {
      const [res, hasBundleUpdate] = await Promise.all([refetch(), isNewVersionAvailable()]);
      setBundleUpdateAvailable(hasBundleUpdate);
      setLastCheck(new Date().toLocaleTimeString("pt-BR"));
      const srvVersion = res.data?.app_version ?? backendVersion;
      if (hasBundleUpdate || (srvVersion !== "unknown" && srvVersion !== frontendVersion)) {
        setNotice("Nova versão detectada em execução no servidor. Recarregue a página para sincronizar o painel.");
      } else {
        setNotice(`Tudo sincronizado — backend e painel operando em v${srvVersion}.`);
      }
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 md:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2.5 text-xl font-semibold sm:text-2xl">
            <Tag className="h-5 w-5 text-sky-400" />
            Controle de Versão
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Versão atual do ForgeHub em execução, paridade Backend/Web, migração ativa do banco, histórico de releases, APK Android e ferramentas monitoradas.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {lastCheck && <span className="text-xs text-muted-foreground">Checado às {lastCheck}</span>}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void handleCheckUpdates()}
            disabled={isFetching || checking}
            title="Verificar atualizações e recarregar informações de versão"
          >
            <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${isFetching || checking ? "animate-spin" : ""}`} />
            {checking ? "Verificando..." : "Verificar atualização"}
          </Button>
          {needsReload && (
            <Button type="button" size="sm" onClick={() => window.location.reload()}>
              Recarregar painel
            </Button>
          )}
        </div>
      </div>

      {notice && (
        <div className="flex items-center gap-2.5 rounded-lg border border-emerald-500/40 bg-emerald-950/35 px-4 py-2.5 text-sm text-emerald-300">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      {needsReload && (
        <div className="flex items-center gap-2.5 rounded-lg border border-amber-500/40 bg-amber-950/35 px-4 py-2.5 text-sm text-amber-300">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>
            Divergência detectada: painel em <code className="font-mono">v{frontendVersion}</code> e backend em{" "}
            <code className="font-mono">v{backendVersion}</code>. Recarregue a página.
          </span>
        </div>
      )}

      {/* Build & Database Identity */}
      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
              <GitCommit className="h-4 w-4 text-sky-400" />
              Build do ForgeHub
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {isLoading ? (
              <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
            ) : (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-muted-foreground">Versão Backend</span>
                  <Badge variant="outline" className="font-mono">
                    v{backendVersion}
                  </Badge>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-muted-foreground">Versão Painel (SPA)</span>
                  <Badge
                    variant="outline"
                    className={
                      needsReload
                        ? "border-amber-500/40 font-mono text-amber-400"
                        : "border-emerald-500/40 font-mono text-emerald-400"
                    }
                  >
                    v{frontendVersion}
                  </Badge>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-muted-foreground">Commit</span>
                  {data?.git_commit_url ? (
                    <a
                      href={data.git_commit_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-mono text-xs text-sky-400 hover:underline"
                    >
                      {data.git_sha.slice(0, 8)}
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  ) : (
                    <span className="font-mono text-xs">{data?.git_sha || "—"}</span>
                  )}
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-muted-foreground">Build em</span>
                  <span className="font-mono text-xs text-muted-foreground">
                    {data?.build_date && data.build_date !== "unknown" ? data.build_date : "—"}
                  </span>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
              <Database className="h-4 w-4 text-emerald-400" />
              Banco de Dados &amp; Alembic
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {isLoading ? (
              <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
            ) : (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-muted-foreground">Migração ativa</span>
                  <Badge
                    variant="outline"
                    className={
                      migrationInSync
                        ? "border-emerald-500/40 text-emerald-400 font-mono text-xs"
                        : "border-amber-500/40 text-amber-400 font-mono text-xs"
                    }
                  >
                    {data?.current_db_migration || "—"}
                  </Badge>
                </div>
                <div className="space-y-0.5">
                  <span className="text-xs text-muted-foreground">Head empacotado</span>
                  <p className="truncate font-mono text-[11px] text-foreground" title={data?.latest_migration_bundled ?? ""}>
                    {data?.latest_migration_bundled || "—"}
                  </p>
                </div>
                <p className="truncate text-[11px] text-muted-foreground" title={data?.postgres_version ?? ""}>
                  {data?.postgres_version || "PostgreSQL"}
                </p>
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
              <Smartphone className="h-4 w-4 text-violet-400" />
              App Mobile (Android APK)
            </CardTitle>
            <CardDescription className="text-xs">
              Instalador nativo WebView assinado para Android.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <div className="flex items-center justify-between gap-2">
              <span className="text-muted-foreground">Status</span>
              <Badge
                variant="outline"
                className={apkAvailable ? "border-emerald-500/40 text-emerald-400" : "text-muted-foreground"}
              >
                {apkAvailable ? "Publicado" : "Não empacotado"}
              </Badge>
            </div>
            {apkAvailable && (
              <a
                href="/downloads/forgehub.apk"
                download="forgehub.apk"
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-emerald-500/50 bg-emerald-950/35 px-3 py-2 text-xs font-semibold text-emerald-300 hover:bg-emerald-900/50"
              >
                <Download className="h-3.5 w-3.5" />
                Baixar forgehub.apk
              </a>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Release History (CHANGELOG) */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <GitBranch className="h-4 w-4 text-sky-400" />
              Histórico de Releases (CHANGELOG)
            </CardTitle>
            {data?.github_repo_url && (
              <a
                href={data.github_repo_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-xs font-medium text-sky-400 hover:underline"
              >
                GitHub
                <ExternalLink className="h-3 w-3" />
              </a>
            )}
          </div>
          <CardDescription className="text-xs">
            Registro oficial de versões publicadas do ForgeHub em <code className="font-mono">docs/releases/CHANGELOG.md</code>.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {isLoading && !changelog.length ? (
            <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
          ) : !changelog.length ? (
            <p className="text-sm text-muted-foreground">Nenhuma release versionada encontrada.</p>
          ) : (
            changelog.map((release) => {
              const isCurrent = release.version === backendVersion;
              return (
                <article
                  key={release.version}
                  className={`rounded-xl border p-4 ${
                    isCurrent ? "border-sky-500/45 bg-accent/30" : "border-border bg-background/40"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge variant="outline" className="font-mono text-xs font-bold">
                        v{release.version}
                      </Badge>
                      {isCurrent && (
                        <Badge variant="outline" className="border-emerald-500/40 bg-emerald-500/10 text-emerald-400">
                          <ShieldCheck className="mr-1 h-3 w-3" />
                          Versão em execução
                        </Badge>
                      )}
                    </div>
                    <span className="font-mono text-xs text-muted-foreground">{formatReleaseDate(release.date)}</span>
                  </div>
                  <div className="mt-3 space-y-3">
                    {release.sections.map((sec) => (
                      <div key={sec.title} className="space-y-1.5">
                        <span
                          className={`inline-block rounded-full border px-2 py-0.5 text-[11px] font-bold uppercase tracking-wider ${sectionBadgeClass(
                            sec.title
                          )}`}
                        >
                          {sec.title}
                        </span>
                        <ul className="list-disc space-y-1 pl-5 text-sm text-foreground">
                          {sec.items.map((item, idx) => (
                            <li key={idx}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    ))}
                  </div>
                </article>
              );
            })
          )}
        </CardContent>
      </Card>

      {/* Monitored Tools & CLI Versions */}
      <ToolVersionsCard />

      {/* Canonical SemVer Workflow */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
            <Terminal className="h-4 w-4 text-sky-400" />
            Fluxo Canônico de Nova Release (SemVer)
          </CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 md:grid-cols-3">
          <div className="rounded-lg border border-border bg-background/60 p-3">
            <p className="text-xs text-muted-foreground">1. Incrementar versão</p>
            <code className="mt-1 block break-words font-mono text-xs text-foreground">
              python3 scripts/bump_version.py patch --section Correções --note "Descrição"
            </code>
          </div>
          <div className="rounded-lg border border-border bg-background/60 p-3">
            <p className="text-xs text-muted-foreground">2. Validar sincronia</p>
            <code className="mt-1 block break-words font-mono text-xs text-foreground">
              python3 scripts/bump_version.py --check
            </code>
          </div>
          <div className="rounded-lg border border-border bg-background/60 p-3">
            <p className="text-xs text-muted-foreground">3. Build das imagens tagueadas</p>
            <code className="mt-1 block break-words font-mono text-xs text-foreground">
              ./scripts/build.sh
            </code>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
