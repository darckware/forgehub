import { useMemo, useState } from "react";
import { ArrowLeft, Bot, KeyRound, Laptop, Loader2, LockOpen, Pencil, Plus, Search, ShieldCheck, Trash2, User as UserIcon, UsersRound } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { StatusBadge } from "@/components/ui/status-badge";
import { Table, TableBody } from "@/components/ui/table";
import { UserAvatar } from "@/components/ui/avatar-picker";
import { useUsers, useDeleteUser, useProfiles, useAdminReset2FA, useUnlockUser } from "@/hooks/useAuth";
import { useAuthStore, type AuthUser } from "@/store/authStore";
import UserForm from "./UserForm";
import UserConnections from "./UserConnections";
import { useTranslation } from "react-i18next";

function formatDate(iso?: string): string {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat(undefined, { dateStyle: "short" }).format(new Date(iso));
  } catch {
    return iso.slice(0, 10);
  }
}

export default function UsersPage() {
  const { t } = useTranslation("users");
  const { data: users, isLoading } = useUsers();
  const { data: profiles } = useProfiles();
  const profileMap = Object.fromEntries((profiles ?? []).map((p) => [p.id, p.name]));
  const deleteMut = useDeleteUser();
  const reset2faMut = useAdminReset2FA();
  const unlockMut = useUnlockUser();
  const currentUser = useAuthStore((s) => s.user);
  const [editing, setEditing] = useState<AuthUser | "new" | null>(null);
  const [connections, setConnections] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<{ id: string; username: string } | null>(null);
  const [resetting2FA, setResetting2FA] = useState<{ id: string; username: string } | null>(null);
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState<"all" | "admin" | "user" | "agent">("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive" | "locked" | "must_change_password">("all");
  const [profileFilter, setProfileFilter] = useState<string>("all");

  const filteredUsers = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (users ?? []).filter((u) => {
      const effectiveType = u.user_type ?? (u.is_admin ? "admin" : "user");
      if (q) {
        const hay = `${u.username} ${u.full_name ?? ""} ${u.email ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (typeFilter !== "all" && effectiveType !== typeFilter) return false;
      if (statusFilter === "active" && (!u.is_active || u.is_locked)) return false;
      if (statusFilter === "inactive" && u.is_active) return false;
      if (statusFilter === "locked" && !u.is_locked) return false;
      if (statusFilter === "must_change_password" && !u.must_change_password) return false;
      if (profileFilter === "__admin__" && effectiveType !== "admin") return false;
      if (profileFilter === "__none__" && (effectiveType === "admin" || u.profile_id)) return false;
      if (profileFilter !== "all" && profileFilter !== "__admin__" && profileFilter !== "__none__" && u.profile_id !== profileFilter) {
        return false;
      }
      return true;
    });
  }, [users, search, typeFilter, statusFilter, profileFilter]);

  return (
    <div className="md:p-6 max-w-6xl mx-auto space-y-4">
      <ConfirmDialog
        open={deleting !== null}
        title={t("users.delete.confirm", { username: deleting?.username ?? "" })}
        description={t("users.delete.description")}
        confirmLabel={t("users.action.delete")}
        expectedText={deleting?.username}
        loading={deleteMut.isPending}
        error={deleteMut.error?.message}
        onConfirm={() => {
          if (deleting) {
            deleteMut.mutate(deleting.id, { onSuccess: () => setDeleting(null) });
          }
        }}
        onCancel={() => {
          deleteMut.reset();
          setDeleting(null);
        }}
      />

      <ConfirmDialog
        open={resetting2FA !== null}
        title={t("users.reset2fa.title", { username: resetting2FA?.username ?? "" })}
        description={t("users.reset2fa.description")}
        confirmLabel={t("users.reset2fa.confirm")}
        variant="destructive"
        icon="warning"
        reasonLabel={t("users.reset2fa.reasonLabel")}
        reasonPlaceholder={t("users.reset2fa.reasonPlaceholder")}
        reasonRequired
        loading={reset2faMut.isPending}
        error={reset2faMut.error?.message}
        onConfirm={(justification) => {
          if (resetting2FA && justification) {
            reset2faMut.mutate(
              { id: resetting2FA.id, justification },
              { onSuccess: () => setResetting2FA(null) },
            );
          }
        }}
        onCancel={() => {
          reset2faMut.reset();
          setResetting2FA(null);
        }}
      />

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold flex items-center gap-2">
            <UsersRound className="h-5 w-5" /> {t("users.list.title")}
          </h1>
          <p className="mt-0.5 text-sm text-muted-foreground">{t("users.list.subtitle")}</p>
        </div>
        {editing !== null ? (
          <Button size="sm" variant="outline" className="gap-1.5" onClick={() => setEditing(null)}>
            <ArrowLeft className="h-4 w-4" /> {t("users.list.back")}
          </Button>
        ) : (
          <Button size="sm" className="gap-1.5" onClick={() => setEditing("new")}>
            <Plus className="h-4 w-4" /> {t("users.list.create")}
          </Button>
        )}
      </div>

      {editing !== null ? (
        <Card>
          <CardHeader className="border-b border-border py-4">
            <CardTitle className="text-base">
              {editing === "new"
                ? t("users.list.create")
                : t("users.list.editTitle", { username: editing.username })}
            </CardTitle>
          </CardHeader>
          <CardContent className="p-5">
            <UserForm
              key={editing === "new" ? "new" : editing.id}
              user={editing === "new" ? undefined : editing}
              onClose={() => setEditing(null)}
            />
          </CardContent>
        </Card>
      ) : (
        <>
          {isLoading && (
            <div className="flex justify-center py-12">
              <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            </div>
          )}

          {users && (
            <Card>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
                <div className="flex flex-wrap items-center gap-2 flex-1 min-w-[220px]">
                  <div className="relative flex-1 min-w-[180px] max-w-xs">
                    <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                    <Input
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                      placeholder={t("users.filter.searchPlaceholder")}
                      aria-label={t("users.filter.searchPlaceholder")}
                      className="h-8 pl-8 text-xs"
                    />
                  </div>
                  <select
                    value={typeFilter}
                    onChange={(e) => setTypeFilter(e.target.value as typeof typeFilter)}
                    aria-label={t("users.column.role")}
                    className="h-8 rounded-md border border-input bg-background px-2.5 text-xs"
                  >
                    <option value="all">{t("users.filter.allTypes")}</option>
                    <option value="admin">{t("users.badge.admin")}</option>
                    <option value="user">{t("users.badge.user")}</option>
                    <option value="agent">{t("users.badge.agent")}</option>
                  </select>
                  <select
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
                    aria-label={t("users.column.status")}
                    className="h-8 rounded-md border border-input bg-background px-2.5 text-xs"
                  >
                    <option value="all">{t("users.filter.allStatuses")}</option>
                    <option value="active">{t("users.status.active")}</option>
                    <option value="inactive">{t("users.status.inactive")}</option>
                    <option value="locked">{t("users.status.locked")}</option>
                    <option value="must_change_password">{t("users.status.mustChangePassword")}</option>
                  </select>
                  <select
                    value={profileFilter}
                    onChange={(e) => setProfileFilter(e.target.value)}
                    aria-label={t("users.column.profile")}
                    className="h-8 rounded-md border border-input bg-background px-2.5 text-xs"
                  >
                    <option value="all">{t("users.filter.allProfiles")}</option>
                    <option value="__admin__">{t("users.profile.superAdmin")}</option>
                    <option value="__none__">{t("users.profile.none")}</option>
                    {profiles?.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>
                <span className="text-xs text-muted-foreground whitespace-nowrap">
                  {t("users.list.count", { count: filteredUsers.length })}
                </span>
              </div>
              <CardContent className="p-0">
                <Table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border">
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.user")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.name")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.email")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.profile")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.role")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.twoFactor")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.status")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.created")}</th>
                      <th className="px-4 py-2.5" />
                    </tr>
                  </thead>
                  <TableBody className="divide-y divide-border/50">
                    {filteredUsers.map((u) => (
                      <tr key={u.id} className={`hover:bg-muted/30 ${!u.is_active ? "opacity-60" : ""}`}>
                        <td className="px-4 py-2.5 font-mono font-medium">
                          <div className="flex items-center gap-2.5">
                            <UserAvatar username={u.username} avatarUrl={u.avatar_data_url} size="sm" />
                            <span>
                              {u.username}
                              {u.id === currentUser?.id && (
                                <span className="ml-1.5 text-[11px] font-sans text-muted-foreground">
                                  {t("users.list.you")}
                                </span>
                              )}
                            </span>
                          </div>
                        </td>
                        <td className="px-4 py-2.5 text-muted-foreground">{u.full_name ?? "—"}</td>
                        <td className="px-4 py-2.5 text-muted-foreground">{u.email ?? "—"}</td>
                        <td className="px-4 py-2.5 text-muted-foreground text-sm whitespace-nowrap">
                          {u.is_admin ? (
                            <span className="italic text-xs">{t("users.profile.superAdmin")}</span>
                          ) : u.profile_id ? (
                            profileMap[u.profile_id] ?? (
                              <span className="italic text-xs text-muted-foreground/60">
                                {t("users.profile.loading")}
                              </span>
                            )
                          ) : (
                            <span className="italic text-xs text-muted-foreground/60">
                              {t("users.profile.none")}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-2.5">
                          {(u.user_type ?? (u.is_admin ? "admin" : "user")) === "admin" ? (
                            <Badge variant="outline" className="gap-1 text-amber-500 border-amber-500/30 whitespace-nowrap">
                              <ShieldCheck className="h-3 w-3" /> {t("users.badge.admin")}
                            </Badge>
                          ) : (u.user_type ?? "user") === "agent" ? (
                            <Badge variant="outline" className="gap-1 text-sky-400 border-sky-500/30 whitespace-nowrap">
                              <Bot className="h-3 w-3" /> {t("users.badge.agent")}
                            </Badge>
                          ) : (
                            <Badge variant="outline" className="gap-1 text-muted-foreground whitespace-nowrap">
                              <UserIcon className="h-3 w-3" /> {t("users.badge.user")}
                            </Badge>
                          )}
                        </td>
                        <td className="px-4 py-2.5">
                          <StatusBadge tone={u.totp_enabled ? "success" : "muted"}>
                            {u.totp_enabled ? t("users.status.active") : t("users.status.inactive")}
                          </StatusBadge>
                        </td>
                        <td className="px-4 py-2.5">
                          {!u.is_active ? (
                            <StatusBadge tone="muted">{t("users.status.inactive")}</StatusBadge>
                          ) : u.is_locked ? (
                            <StatusBadge tone="destructive">{t("users.status.locked")}</StatusBadge>
                          ) : u.must_change_password ? (
                            <StatusBadge tone="warning">{t("users.status.mustChangePassword")}</StatusBadge>
                          ) : (
                            <StatusBadge tone="success">{t("users.status.active")}</StatusBadge>
                          )}
                        </td>
                        <td className="px-4 py-2.5 text-xs text-muted-foreground whitespace-nowrap">
                          {formatDate(u.created_at)}
                        </td>
                        <td className="px-4 py-2.5">
                          <div className="flex items-center gap-1 justify-end">
                            <Button
                              size="icon"
                              variant="ghost"
                              className="h-7 w-7"
                              onClick={() => setEditing(u)}
                              title={t("users.action.edit")}
                              aria-label={t("users.action.edit")}
                            >
                              <Pencil className="h-3.5 w-3.5" />
                            </Button>
                            <Button
                              size="icon"
                              variant="ghost"
                              className="h-7 w-7"
                              onClick={() => setConnections(connections === u.id ? null : u.id)}
                              title={t("users.connections.title")}
                              aria-label={t("users.connections.title")}
                            >
                              <Laptop className="h-3.5 w-3.5" />
                            </Button>
                            {u.is_locked && (
                              <Button
                                size="icon"
                                variant="ghost"
                                className="h-7 w-7 text-emerald-500 hover:text-emerald-500"
                                onClick={() => unlockMut.mutate(u.id)}
                                disabled={unlockMut.isPending}
                                title={t("users.action.unlock")}
                                aria-label={t("users.action.unlock")}
                              >
                                <LockOpen className="h-3.5 w-3.5" />
                              </Button>
                            )}
                            {u.totp_enabled && (
                              <Button
                                size="icon"
                                variant="ghost"
                                className="h-7 w-7 text-amber-500 hover:text-amber-500"
                                onClick={() => setResetting2FA({ id: u.id, username: u.username })}
                                title={t("users.action.reset2fa")}
                                aria-label={t("users.action.reset2fa")}
                              >
                                <KeyRound className="h-3.5 w-3.5" />
                              </Button>
                            )}
                            {u.id !== currentUser?.id && (
                              <Button
                                size="icon"
                                variant="ghost"
                                className="h-7 w-7 text-destructive hover:text-destructive"
                                onClick={() => setDeleting({ id: u.id, username: u.username })}
                                disabled={deleteMut.isPending}
                                title={t("users.action.delete")}
                                aria-label={t("users.action.delete")}
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                    {filteredUsers.length === 0 && (
                      <tr>
                        <td colSpan={9} className="px-4 py-8 text-center text-sm text-muted-foreground">
                          {t("users.filter.empty")}
                        </td>
                      </tr>
                    )}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}
          {connections && <UserConnections userId={connections} />}
        </>
      )}
    </div>
  );
}
