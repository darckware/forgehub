import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Loader2, RefreshCw, ScrollText } from "lucide-react";
import { useTranslation } from "react-i18next";
import { apiClient } from "@/lib/api";
import { AuditMaintenanceBar } from "@/components/audit/AuditMaintenanceBar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody } from "@/components/ui/table";

type AuditEventRow = {
  id: string;
  event: string;
  actor: string;
  created_at: string;
  details: { ip_address?: string; user_agent?: string; justification?: string };
};

const EVENT_KINDS = [
  "login_accepted",
  "login_refused",
  "login_locked",
  "login_ip_blocked",
  "ip_blocked",
  "logout",
  "session_revoked",
  "sessions_revoked",
  "profile_changed",
  "password_changed",
  "password_admin_reset",
  "two_factor_enabled",
  "two_factor_disabled",
  "two_factor_recovery_codes_regenerated",
  "two_factor_admin_reset",
  "user_created",
  "user_updated",
  "user_deleted",
  "user_activated",
  "user_deactivated",
  "user_unlocked",
  "profile_created",
  "profile_updated",
  "profile_deleted",
  "audit_purged",
] as const;

export default function AccessAuditPage() {
  const { t } = useTranslation("users");
  const [actor, setActor] = useState("");
  const [event, setEvent] = useState("");

  const { data, isLoading, isError, isFetching, refetch } = useQuery<AuditEventRow[]>({
    queryKey: ["users", "audit", actor, event],
    queryFn: () =>
      apiClient.get<AuditEventRow[]>("/api/v1/users/audit/events", {
        params: { actor: actor.trim() || undefined, event: event || undefined },
      }),
  });

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4 md:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-semibold">
            <ScrollText className="h-5 w-5 text-sky-400" />
            {t("users.audit.title")}
          </h1>
          <p className="mt-0.5 text-sm text-muted-foreground">
            {t("users.audit.subtitle", {
              defaultValue: "Histórico de autenticações, alterações de senha/perfil, 2FA e encerramento de sessões.",
            })}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <AuditMaintenanceBar
            scope="user_access"
            actorFilter={actor}
            eventFilter={event}
            onPurged={() => void refetch()}
          />
          <Button
            type="button"
            size="icon"
            variant="outline"
            className="h-8 w-8"
            disabled={isFetching}
            onClick={() => void refetch()}
            title={t("users.audit.refresh", { defaultValue: "Atualizar" })}
            aria-label={t("users.audit.refresh", { defaultValue: "Atualizar" })}
          >
            <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} />
          </Button>
        </div>
      </div>

      <Card>
        <div className="grid gap-3 border-b border-border p-4 sm:grid-cols-2">
          <Input
            aria-label={t("users.audit.actor")}
            placeholder={t("users.audit.actor")}
            value={actor}
            onChange={(e) => setActor(e.target.value)}
          />
          <select
            className="h-10 rounded-md border border-input bg-background px-3 text-sm"
            aria-label={t("users.audit.event")}
            value={event}
            onChange={(e) => setEvent(e.target.value)}
          >
            <option value="">{t("users.audit.all")}</option>
            {EVENT_KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {t(`users.audit.events.${kind}`)}
              </option>
            ))}
          </select>
        </div>

        <CardContent className="p-0">
          {isLoading ? (
            <div className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              {t("users.audit.loading")}
            </div>
          ) : isError ? (
            <p role="alert" className="p-6 text-sm text-destructive">
              {t("users.audit.error")}
            </p>
          ) : !data || data.length === 0 ? (
            <p className="p-8 text-center text-sm text-muted-foreground">
              {t("users.audit.empty", { defaultValue: "Nenhum evento de acesso encontrado." })}
            </p>
          ) : (
            <Table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-foreground">
                  <th className="px-4 py-2.5 font-medium whitespace-nowrap">
                    {t("users.audit.column.when", { defaultValue: "Data / Hora" })}
                  </th>
                  <th className="px-4 py-2.5 font-medium">{t("users.audit.event")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("users.audit.actor")}</th>
                  <th className="px-4 py-2.5 font-medium">IP</th>
                  <th className="px-4 py-2.5 font-medium">
                    {t("users.audit.column.device", { defaultValue: "Dispositivo / User-Agent" })}
                  </th>
                </tr>
              </thead>
              <TableBody className="divide-y divide-border/50">
                {data.map((row) => {
                  const isRefused = row.event === "login_refused";
                  return (
                    <tr key={row.id} className="hover:bg-muted/30">
                      <td className="px-4 py-2.5 text-xs text-muted-foreground whitespace-nowrap">
                        {new Date(row.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-2.5 whitespace-nowrap">
                        <Badge
                          variant="outline"
                          className={
                            isRefused
                              ? "border-rose-500/40 text-rose-400"
                              : "border-sky-500/30 text-sky-300"
                          }
                        >
                          {t(`users.audit.events.${row.event}`, { defaultValue: row.event })}
                        </Badge>
                      </td>
                      <td className="px-4 py-2.5 font-mono text-xs font-medium">{row.actor}</td>
                      <td className="px-4 py-2.5 font-mono text-xs text-muted-foreground whitespace-nowrap">
                        {row.details?.ip_address || "—"}
                      </td>
                      <td className="px-4 py-2.5 text-xs text-muted-foreground break-all max-w-md">
                        {row.details?.justification && (
                          <div className="mb-0.5 font-medium text-foreground break-words">
                            {row.details.justification}
                          </div>
                        )}
                        {row.details?.user_agent || "—"}
                      </td>
                    </tr>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
