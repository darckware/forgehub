import { useEffect, useState } from "react";
import { Clock, Download, FileJson, Loader2, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { apiClient } from "@/lib/api";
import { useAuthStore } from "@/store/authStore";

export type AuditScope = "user_access" | "controlled_browser";

interface RetentionResponse {
  scope: string;
  retention_days: number;
  last_purged_at: string | null;
  updated_by: string | null;
  updated_at: string | null;
}

interface PurgeResponse {
  scope: string;
  deleted_count: number;
  older_than_days: number | null;
  purged_at: string;
}

interface AuditMaintenanceBarProps {
  scope: AuditScope;
  actorFilter?: string;
  eventFilter?: string;
  onPurged?: () => void;
}

const RETENTION_OPTIONS = [
  { value: 0, label: "Retenção: Desativada" },
  { value: 30, label: "Retenção: 30 dias" },
  { value: 60, label: "Retenção: 60 dias" },
  { value: 90, label: "Retenção: 90 dias" },
  { value: 180, label: "Retenção: 180 dias" },
  { value: 365, label: "Retenção: 365 dias" },
];

const PURGE_PERIOD_OPTIONS = [
  { value: "7", label: "Mais antigos que 7 dias" },
  { value: "30", label: "Mais antigos que 30 dias" },
  { value: "90", label: "Mais antigos que 90 dias" },
  { value: "all", label: "Todos os registros deste escopo" },
];

export function AuditMaintenanceBar({
  scope,
  actorFilter,
  eventFilter,
  onPurged,
}: AuditMaintenanceBarProps) {
  const [retentionDays, setRetentionDays] = useState<number>(0);
  const [savingRetention, setSavingRetention] = useState(false);
  const [exporting, setExporting] = useState<"csv" | "json" | null>(null);
  const [purgeOpen, setPurgeOpen] = useState(false);
  const [purgePeriod, setPurgePeriod] = useState<string>("30");
  const [exportBeforePurge, setExportBeforePurge] = useState(true);
  const [purging, setPurging] = useState(false);
  const [purgeError, setPurgeError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    apiClient
      .get<RetentionResponse>(`/api/v1/audit-maintenance/${scope}/retention`)
      .then((res) => {
        if (active) setRetentionDays(res.retention_days ?? 0);
      })
      .catch(() => {
        // Non-blocking: leave default 0 if unavailable
      });
    return () => {
      active = false;
    };
  }, [scope]);

  function showFeedback(msg: string) {
    setFeedback(msg);
    window.setTimeout(() => setFeedback(null), 4000);
  }

  async function downloadExport(format: "csv" | "json", olderThanDays?: number | null) {
    setExporting(format);
    try {
      const params = new URLSearchParams({ format });
      if (actorFilter?.trim()) params.set("actor", actorFilter.trim());
      if (eventFilter?.trim()) params.set("event", eventFilter.trim());
      if (olderThanDays && olderThanDays > 0) params.set("older_than_days", String(olderThanDays));

      const base = (import.meta.env.VITE_API_URL as string | undefined) || window.location.origin;
      const token = useAuthStore.getState().token;
      const res = await fetch(`${base}/api/v1/audit-maintenance/${scope}/export?${params.toString()}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) {
        throw new Error(`Falha ao exportar (${res.status})`);
      }
      const blob = await res.blob();
      const cd = res.headers.get("content-disposition") || "";
      const match = cd.match(/filename="([^"]+)"/);
      const filename = match ? match[1] : `forgehub-audit-${scope}.${format}`;

      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } finally {
      setExporting(null);
    }
  }

  async function handleRetentionChange(nextDays: number) {
    setSavingRetention(true);
    try {
      const res = await apiClient.put<RetentionResponse>(`/api/v1/audit-maintenance/${scope}/retention`, {
        retention_days: nextDays,
      });
      setRetentionDays(res.retention_days);
      showFeedback(
        res.retention_days > 0
          ? `Retenção automática definida para ${res.retention_days} dias.`
          : "Retenção automática desativada.",
      );
    } catch (err) {
      showFeedback(err instanceof Error ? err.message : "Erro ao salvar retenção.");
    } finally {
      setSavingRetention(false);
    }
  }

  async function handleConfirmPurge(justification?: string) {
    if (!justification) return;
    setPurging(true);
    setPurgeError(null);
    const olderThan = purgePeriod === "all" ? null : Number(purgePeriod);
    try {
      if (exportBeforePurge) {
        await downloadExport("json", olderThan);
      }
      const res = await apiClient.post<PurgeResponse>(`/api/v1/audit-maintenance/${scope}/purge`, {
        older_than_days: olderThan,
        justification,
      });
      setPurgeOpen(false);
      showFeedback(
        res.deleted_count === 1
          ? "1 registro removido (evento de auditoria preservado)."
          : `${res.deleted_count} registros removidos (evento de auditoria preservado).`,
      );
      onPurged?.();
    } catch (err) {
      setPurgeError(err instanceof Error ? err.message : "Erro ao limpar registros de auditoria.");
    } finally {
      setPurging(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="inline-flex items-center gap-1.5 rounded-md border border-border bg-background px-2 h-8 text-xs text-muted-foreground">
        <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <select
          aria-label="Retenção automática da auditoria"
          value={retentionDays}
          disabled={savingRetention}
          onChange={(e) => void handleRetentionChange(Number(e.target.value))}
          className="bg-transparent text-xs text-foreground focus:outline-none cursor-pointer"
        >
          {RETENTION_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value} className="bg-card text-foreground">
              {opt.label}
            </option>
          ))}
        </select>
      </div>

      <Button
        type="button"
        size="sm"
        variant="outline"
        className="h-8 gap-1.5 text-xs"
        disabled={exporting !== null}
        onClick={() => void downloadExport("csv")}
        title="Exportar auditoria em CSV (Excel)"
      >
        {exporting === "csv" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
        Exportar CSV
      </Button>

      <Button
        type="button"
        size="sm"
        variant="outline"
        className="h-8 gap-1.5 text-xs"
        disabled={exporting !== null}
        onClick={() => void downloadExport("json")}
        title="Exportar auditoria em JSON"
      >
        {exporting === "json" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileJson className="h-3.5 w-3.5" />}
        Exportar JSON
      </Button>

      <Button
        type="button"
        size="sm"
        variant="outline"
        className="h-8 gap-1.5 text-xs border-rose-500/30 text-rose-400 hover:bg-rose-500/10 hover:text-rose-300"
        onClick={() => {
          setPurgeError(null);
          setPurgeOpen(true);
        }}
        title="Limpar registros antigos de auditoria"
      >
        <Trash2 className="h-3.5 w-3.5" />
        Limpar dados
      </Button>

      {feedback && (
        <span role="status" className="text-xs text-emerald-400">
          {feedback}
        </span>
      )}

      <ConfirmDialog
        open={purgeOpen}
        title="Limpar registros de auditoria?"
        description="Os registros selecionados serão removidos permanentemente. Um evento residual de auditoria será mantido registrando esta limpeza."
        confirmLabel="Confirmar limpeza"
        variant="destructive"
        icon="trash"
        expectedText="LIMPAR"
        reasonLabel="Justificativa (registrada na auditoria)"
        reasonPlaceholder="Ex.: Limpeza periódica após exportação de backup mensal"
        reasonRequired
        loading={purging}
        error={purgeError}
        onConfirm={(reason) => void handleConfirmPurge(reason)}
        onCancel={() => {
          setPurgeOpen(false);
          setPurgeError(null);
        }}
      >
        <div className="space-y-3 rounded-lg border border-border bg-muted/30 p-3 text-xs">
          <div className="space-y-1">
            <label htmlFor={`purge-period-${scope}`} className="font-medium text-foreground">
              Período a remover
            </label>
            <select
              id={`purge-period-${scope}`}
              value={purgePeriod}
              onChange={(e) => setPurgePeriod(e.target.value)}
              className="h-8 w-full rounded-md border border-input bg-background px-2.5 text-xs"
            >
              {PURGE_PERIOD_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
          <label className="flex items-center gap-2 cursor-pointer text-foreground">
            <input
              type="checkbox"
              checked={exportBeforePurge}
              onChange={(e) => setExportBeforePurge(e.target.checked)}
              className="h-3.5 w-3.5"
            />
            Exportar backup (JSON) automaticamente antes de limpar
          </label>
        </div>
      </ConfirmDialog>
    </div>
  );
}
