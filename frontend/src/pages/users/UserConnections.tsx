import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Ban, Bot, Loader2, LogOut, Monitor, Smartphone } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { StatusBadge } from "@/components/ui/status-badge";
import { Table, TableBody } from "@/components/ui/table";
import type { UserConnectionPolicy } from "@/store/authStore";
import { useUserConnections, type UserConnection } from "./useUserConnections";

function parseDeviceLabel(row: UserConnection): {
  title: string;
  kind: "desktop" | "mobile" | "agent";
  raw: string;
} {
  if (row.agent_name) {
    return { title: row.agent_name, kind: "agent", raw: row.user_agent || row.agent_name };
  }
  const ua = row.user_agent || row.device_summary || "";
  if (!ua) {
    return { title: "Desconhecido", kind: "desktop", raw: "" };
  }
  const isAndroid = /Android/i.test(ua);
  const isIOS = /iPhone|iPad|iPod/i.test(ua);
  const isWindows = /Windows NT/i.test(ua);
  const isMac = /Mac OS X/i.test(ua) && !isIOS;
  const isLinux = /Linux/i.test(ua) && !isAndroid;

  const osMatch = ua.match(/Android\s[\d.]+/i);
  const os = isAndroid
    ? osMatch?.[0] ?? "Android"
    : isIOS
      ? "iOS"
      : isWindows
        ? "Windows"
        : isMac
          ? "macOS"
          : isLinux
            ? "Linux"
            : "Dispositivo";

  let client = "";
  if (/ForgeHubAndroid/i.test(ua)) client = "ForgeHub App";
  else if (/OPR\/([\d]+)/i.test(ua)) client = `Opera ${ua.match(/OPR\/([\d]+)/i)?.[1] ?? ""}`.trim();
  else if (/Edg\/([\d]+)/i.test(ua)) client = `Edge ${ua.match(/Edg\/([\d]+)/i)?.[1] ?? ""}`.trim();
  else if (/Firefox\/([\d]+)/i.test(ua)) client = `Firefox ${ua.match(/Firefox\/([\d]+)/i)?.[1] ?? ""}`.trim();
  else if (/Chrome\/([\d]+)/i.test(ua)) client = `Chrome ${ua.match(/Chrome\/([\d]+)/i)?.[1] ?? ""}`.trim();
  else if (/Safari\//i.test(ua)) client = "Safari";

  const title = client ? `${os} · ${client}` : row.device_summary || os;
  const kind = isAndroid || isIOS ? "mobile" : "desktop";
  return { title, kind, raw: ua };
}

function getSessionStatus(row: UserConnection): "current" | "active" | "expired" | "revoked" {
  const expired = new Date(row.expires_at).getTime() <= Date.now();
  if (!row.is_active) return "revoked";
  if (expired) return "expired";
  return row.is_current ? "current" : "active";
}

export default function UserConnections({
  userId,
  blockedIps = [],
  onIpBlocked,
}: {
  userId: string;
  blockedIps?: string[];
  onIpBlocked?: (nextPolicy: UserConnectionPolicy) => void;
}) {
  const { t } = useTranslation("users");
  const { query, revoke, blockIp } = useUserConnections(userId);
  const [filter, setFilter] = useState<"active" | "all">("active");
  const [selected, setSelected] = useState<string | null | undefined>(undefined);
  const [blockingIp, setBlockingIp] = useState<string | null>(null);

  const blockedSet = useMemo(() => new Set(blockedIps.map((ip) => ip.trim())), [blockedIps]);

  const { activeRows, allRows } = useMemo(() => {
    const rows = query.data ?? [];
    const active = rows.filter((row) => {
      const st = getSessionStatus(row);
      return st === "active" || st === "current";
    });
    return { activeRows: active, allRows: rows };
  }, [query.data]);

  const visibleRows = filter === "active" ? activeRows : allRows;

  return (
    <section className="space-y-3 rounded-md border border-border bg-background/60 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-foreground">
            {t("users.connections.sessionsHeading", { defaultValue: "Sessões e IPs Conectados" })}
          </h3>
          <div className="inline-flex rounded-md border border-border bg-muted/40 p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => setFilter("active")}
              className={`rounded px-2 py-0.5 font-medium transition-colors ${
                filter === "active"
                  ? "bg-background text-foreground shadow-xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {t("users.connections.filterActive", {
                count: activeRows.length,
                defaultValue: `Ativas (${activeRows.length})`,
              })}
            </button>
            <button
              type="button"
              onClick={() => setFilter("all")}
              className={`rounded px-2 py-0.5 font-medium transition-colors ${
                filter === "all"
                  ? "bg-background text-foreground shadow-xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {t("users.connections.filterAll", {
                count: allRows.length,
                defaultValue: `Todas (${allRows.length})`,
              })}
            </button>
          </div>
        </div>

        {activeRows.length > 0 && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="h-7 gap-1 text-xs"
            onClick={() => setSelected(null)}
          >
            <LogOut className="h-3.5 w-3.5" />
            {t("users.connections.endAll")}
          </Button>
        )}
      </div>

      {query.isLoading && (
        <div className="flex items-center gap-2 py-4 text-xs text-muted-foreground">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          <span>{t("users.connections.loading")}</span>
        </div>
      )}

      {query.isError && (
        <p role="alert" className="text-xs text-destructive">
          {t("users.connections.error")}
        </p>
      )}

      {query.data && visibleRows.length === 0 && (
        <p className="py-3 text-xs text-muted-foreground">{t("users.connections.empty")}</p>
      )}

      {query.data && visibleRows.length > 0 && (
        <div className="rounded-md border border-border">
          <Table defaultPageSize={10} className="w-full text-xs">
            <thead>
              <tr className="border-b border-border bg-muted/40 text-left text-muted-foreground">
                <th className="px-3 py-2 font-medium whitespace-nowrap">
                  {t("users.connections.column.status", { defaultValue: "Status" })}
                </th>
                <th className="px-3 py-2 font-medium whitespace-nowrap">
                  {t("users.connections.column.device", { defaultValue: "Equipamento / Cliente" })}
                </th>
                <th className="px-3 py-2 font-medium whitespace-nowrap">
                  {t("users.connections.column.ip", { defaultValue: "IP Público" })}
                </th>
                <th className="px-3 py-2 font-medium whitespace-nowrap">
                  {t("users.connections.lastActivity")}
                </th>
                <th className="px-3 py-2 font-medium whitespace-nowrap">
                  {t("users.connections.expires")}
                </th>
                <th className="px-3 py-2 text-right font-medium whitespace-nowrap" data-sortable="false">
                  {t("users.connections.column.actions", { defaultValue: "Ações" })}
                </th>
              </tr>
            </thead>
            <TableBody className="divide-y divide-border/50">
              {visibleRows.map((row) => {
                const st = getSessionStatus(row);
                const isActive = st === "active" || st === "current";
                const dev = parseDeviceLabel(row);
                const ip = row.ip_address?.trim() || "";
                const isBlocked = Boolean(ip && blockedSet.has(ip));

                return (
                  <tr key={row.id} className="hover:bg-muted/20">
                    <td className="px-3 py-2 whitespace-nowrap">
                      {st === "current" ? (
                        <StatusBadge tone="success">
                          {t("users.connections.statusCurrent", { defaultValue: "Ativa · Atual" })}
                        </StatusBadge>
                      ) : st === "active" ? (
                        <StatusBadge tone="info">
                          {t("users.connections.statusActive", { defaultValue: "Ativa" })}
                        </StatusBadge>
                      ) : st === "expired" ? (
                        <StatusBadge tone="muted">
                          {t("users.connections.statusExpired", { defaultValue: "Expirada" })}
                        </StatusBadge>
                      ) : (
                        <StatusBadge tone="destructive">
                          {t("users.connections.statusRevoked", { defaultValue: "Encerrada" })}
                        </StatusBadge>
                      )}
                    </td>
                    <td className="px-3 py-2 max-w-[220px]" title={dev.raw}>
                      <div className="flex items-center gap-1.5 font-medium text-foreground">
                        {dev.kind === "agent" ? (
                          <Bot className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                        ) : dev.kind === "mobile" ? (
                          <Smartphone className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                        ) : (
                          <Monitor className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                        )}
                        <span className="truncate">{dev.title}</span>
                      </div>
                    </td>
                    <td className="px-3 py-2 font-mono whitespace-nowrap">
                      <div className="flex items-center gap-1.5">
                        <span>{ip || "—"}</span>
                        {isBlocked && (
                          <StatusBadge tone="destructive">
                            {t("users.connections.ipBlockedBadge", { defaultValue: "Bloqueado" })}
                          </StatusBadge>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-2 text-muted-foreground whitespace-nowrap">
                      {new Date(row.last_activity_at).toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-muted-foreground whitespace-nowrap">
                      {new Date(row.expires_at).toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <div className="inline-flex items-center justify-end gap-1">
                        {isActive && (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="h-7 gap-1 px-2 text-[11px]"
                            onClick={() => setSelected(row.id)}
                          >
                            <LogOut className="h-3 w-3" />
                            {t("users.connections.end")}
                          </Button>
                        )}
                        {ip && !isBlocked && (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={row.is_current || blockIp.isPending}
                            title={
                              row.is_current
                                ? t("users.connections.cannotBlockCurrent", {
                                    defaultValue: "Não é possível bloquear o IP da sua sessão atual.",
                                  })
                                : t("users.connections.blockIpTitle", {
                                    ip,
                                    defaultValue: `Bloquear IP ${ip} e encerrar sessões deste IP`,
                                  })
                            }
                            className="h-7 gap-1 px-2 text-[11px] text-destructive hover:text-destructive"
                            onClick={() => setBlockingIp(ip)}
                          >
                            <Ban className="h-3 w-3" />
                            {t("users.connections.blockIp", { defaultValue: "Bloquear IP" })}
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}

      <ConfirmDialog
        open={selected !== undefined}
        title={t(selected === null ? "users.connections.confirmAll" : "users.connections.confirmOne")}
        loading={revoke.isPending}
        error={revoke.error?.message}
        onCancel={() => setSelected(undefined)}
        onConfirm={() => {
          if (selected !== undefined) {
            revoke.mutate(selected, { onSuccess: () => setSelected(undefined) });
          }
        }}
      />

      <ConfirmDialog
        open={blockingIp !== null}
        title={t("users.connections.confirmBlockIpTitle", {
          ip: blockingIp ?? "",
          defaultValue: `Bloquear o IP público ${blockingIp ?? ""}?`,
        })}
        description={t("users.connections.confirmBlockIpDesc", {
          defaultValue:
            "Este IP será adicionado à lista de IPs bloqueados da conta e todas as sessões ativas originadas dele serão encerradas imediatamente.",
        })}
        confirmLabel={t("users.connections.blockIp", { defaultValue: "Bloquear IP" })}
        variant="destructive"
        icon="warning"
        loading={blockIp.isPending}
        error={blockIp.error?.message}
        onCancel={() => {
          blockIp.reset();
          setBlockingIp(null);
        }}
        onConfirm={() => {
          if (blockingIp) {
            blockIp.mutate(blockingIp, {
              onSuccess: (res) => {
                onIpBlocked?.(res.connection_policy);
                setBlockingIp(null);
              },
            });
          }
        }}
      />
    </section>
  );
}
