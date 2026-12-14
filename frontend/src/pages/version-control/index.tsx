import { useQuery } from "@tanstack/react-query";
import { Database, Download, ExternalLink, GitCommit, Loader2, RefreshCw, Smartphone, Tag } from "lucide-react";
import { apiClient } from "@/lib/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ToolVersionsCard } from "@/components/ToolVersionsCard";

interface SystemVersionResponse {
  app_version: string;
  git_sha: string;
  git_commit_url: string | null;
  build_date: string;
  postgres_version: string | null;
  latest_migration_bundled: string | null;
  current_db_migration: string | null;
  github_repo_url: string;
}

export default function VersionControlPage() {
  const { data, isLoading, isFetching, refetch } = useQuery<SystemVersionResponse>({
    queryKey: ["system-version"],
    queryFn: () => apiClient.get("/api/v1/system/version"),
  });

  const apkAvailable = import.meta.env.VITE_FORGEHUB_APK_AVAILABLE === "true";
  const migrationInSync =
    Boolean(data?.current_db_migration) &&
    Boolean(data?.latest_migration_bundled) &&
    data!.latest_migration_bundled!.includes(data!.current_db_migration!);

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 md:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2.5 text-xl font-semibold sm:text-2xl">
            <Tag className="h-5 w-5 text-sky-400" />
            Controle de Versão
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Versão atual do ForgeHub em execução, migração ativa do banco, APK Android e versões das ferramentas monitoradas.
          </p>
        </div>
        <Button
          type="button"
          size="icon"
          variant="outline"
          onClick={() => void refetch()}
          disabled={isFetching}
          title="Atualizar informações de versão"
          aria-label="Atualizar informações de versão"
        >
          <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} />
        </Button>
      </div>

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
                  <span className="text-muted-foreground">Versão</span>
                  <Badge variant="outline" className="font-mono">
                    {data?.app_version || "unknown"}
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

      {/* Monitored Tools & CLI Versions */}
      <ToolVersionsCard />
    </div>
  );
}
