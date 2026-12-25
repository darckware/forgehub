import { useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, KeyRound, Loader2, Save, ShieldAlert, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import {
  useSecurityConfig,
  useTestSecurityConnection,
  useUpdateSecurityConfig,
} from "@/hooks/useSecurityCves";

const INTERVAL_PRESETS = [
  { hours: 6, label: "A cada 6 horas" },
  { hours: 24, label: "Diária (24h)" },
  { hours: 168, label: "Semanal (7 dias — padrão)" },
  { hours: 360, label: "Quinzenal (15 dias)" },
  { hours: 720, label: "Mensal (30 dias)" },
];

export function SecurityCveSettingsCard() {
  const { data: cfg, isLoading } = useSecurityConfig();
  const updateCfg = useUpdateSecurityConfig();
  const testConn = useTestSecurityConnection();

  const [autoSync, setAutoSync] = useState(true);
  const [intervalHours, setIntervalHours] = useState(168);
  const [notifyCritHigh, setNotifyCritHigh] = useState(true);
  const [vaultSecretName, setVaultSecretName] = useState("GITHUB_DEPENDABOT_TOKEN");
  const [githubOrg, setGithubOrg] = useState("darckware");
  const [savedNotice, setSavedNotice] = useState(false);

  useEffect(() => {
    if (!cfg) return;
    setAutoSync(cfg.auto_sync_enabled);
    setIntervalHours(cfg.sync_interval_hours);
    setNotifyCritHigh(cfg.notify_on_critical_high);
    setVaultSecretName(cfg.vault_secret_name);
    setGithubOrg(cfg.github_org);
  }, [cfg]);

  async function handleSave() {
    setSavedNotice(false);
    await updateCfg.mutateAsync({
      auto_sync_enabled: autoSync,
      sync_interval_hours: Math.max(1, Math.min(720, Number(intervalHours) || 168)),
      notify_on_critical_high: notifyCritHigh,
      vault_secret_name: vaultSecretName.trim(),
      github_org: githubOrg.trim(),
    });
    setSavedNotice(true);
    setTimeout(() => setSavedNotice(false), 3000);
  }

  return (
    <Card>
      <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <CardTitle className="flex items-center gap-2 text-xl">
            <ShieldAlert className="h-5 w-5 text-primary" />
            Monitoramento de CVEs & Dependabot (GitHub)
          </CardTitle>
          <CardDescription>
            Periodicidade de varredura automática das aplicações e referência do token no ForgeVault.
          </CardDescription>
        </div>
        <a href="/security-cves">
          <Button type="button" variant="outline" size="sm" className="gap-1.5">
            Abrir painel CVEs
            <ExternalLink className="h-3.5 w-3.5" />
          </Button>
        </a>
      </CardHeader>

      <CardContent className="space-y-4">
        {isLoading ? (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />
            Carregando configuração de monitoramento...
          </div>
        ) : (
          <>
            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="cve-interval-preset">Frequência da varredura automática</Label>
                <Select
                  id="cve-interval-preset"
                  value={
                    INTERVAL_PRESETS.some((p) => p.hours === intervalHours)
                      ? String(intervalHours)
                      : "custom"
                  }
                  onChange={(e) => {
                    if (e.target.value !== "custom") {
                      setIntervalHours(Number(e.target.value));
                    }
                  }}
                >
                  {INTERVAL_PRESETS.map((p) => (
                    <option key={p.hours} value={p.hours}>
                      {p.label}
                    </option>
                  ))}
                  <option value="custom">Personalizado ({intervalHours}h)</option>
                </Select>
              </div>

              <div className="space-y-2">
                <Label htmlFor="cve-interval-hours">Intervalo exato (horas, 1 a 720)</Label>
                <Input
                  id="cve-interval-hours"
                  type="number"
                  min={1}
                  max={720}
                  value={intervalHours}
                  onChange={(e) => setIntervalHours(Number(e.target.value))}
                />
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="cve-vault-secret" className="flex items-center gap-1.5">
                  <KeyRound className="h-3.5 w-3.5 text-muted-foreground" />
                  Nome do segredo no ForgeVault
                </Label>
                <Input
                  id="cve-vault-secret"
                  value={vaultSecretName}
                  onChange={(e) => setVaultSecretName(e.target.value.toUpperCase())}
                  placeholder="GITHUB_DEPENDABOT_TOKEN"
                  className="font-mono"
                />
                <p className="text-xs text-muted-foreground">
                  O PAT do GitHub fica exclusivamente no ForgeVault (nunca salvo no banco do ForgeHub).
                </p>
              </div>

              <div className="space-y-2">
                <Label htmlFor="cve-github-org">Conta / Organização GitHub padrão</Label>
                <Input
                  id="cve-github-org"
                  value={githubOrg}
                  onChange={(e) => setGithubOrg(e.target.value)}
                  placeholder="darckware"
                />
              </div>
            </div>

            <div className="flex flex-col gap-3 rounded-lg border border-border/60 bg-muted/20 p-3 sm:flex-row sm:items-center sm:justify-between">
              <label className="flex cursor-pointer items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={autoSync}
                  onChange={(e) => setAutoSync(e.target.checked)}
                  className="h-4 w-4 rounded border-border"
                />
                Habilitar sincronização automática periódica
              </label>

              <label className="flex cursor-pointer items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={notifyCritHigh}
                  onChange={(e) => setNotifyCritHigh(e.target.checked)}
                  className="h-4 w-4 rounded border-border"
                />
                Notificar no sino ao surgir CVE Crítico ou Alto novo
              </label>
            </div>

            {updateCfg.isError && (
              <div className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
                {updateCfg.error.message}
              </div>
            )}

            {savedNotice && (
              <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 p-3 text-sm text-emerald-400">
                Configurações de monitoramento CVEs & Dependabot salvas.
              </div>
            )}

            {testConn.data && (
              <div
                className={`flex items-center gap-2 rounded-md border p-3 text-sm ${
                  testConn.data.ok
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                    : "border-destructive/30 bg-destructive/10 text-destructive"
                }`}
              >
                {testConn.data.ok ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                ) : (
                  <XCircle className="h-4 w-4 shrink-0" />
                )}
                <span>{testConn.data.message}</span>
              </div>
            )}

            <div className="flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={testConn.isPending}
                onClick={() => testConn.mutate()}
                className="gap-1.5"
              >
                {testConn.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Testar ForgeVault + GitHub
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={updateCfg.isPending}
                onClick={() => void handleSave()}
                className="gap-1.5"
              >
                {updateCfg.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Save className="h-3.5 w-3.5" />
                )}
                Salvar monitoramento CVEs
              </Button>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
