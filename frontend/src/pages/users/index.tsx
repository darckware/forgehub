import { useState } from "react";
import { ArrowLeft, Laptop, Loader2, Pencil, Plus, ShieldCheck, ShieldOff, Trash2, UsersRound } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { UserAvatar } from "@/components/ui/avatar-picker";
import { useUsers, useDeleteUser, useProfiles } from "@/hooks/useAuth";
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
  const currentUser = useAuthStore((s) => s.user);
  const [editing, setEditing] = useState<AuthUser | "new" | null>(null);
  const [connections, setConnections] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<{ id: string; username: string } | null>(null);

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
              <div className="flex items-center justify-between border-b border-border px-4 py-3">
                <span className="text-sm font-medium">{t("users.list.accounts")}</span>
                <span className="text-xs text-muted-foreground">
                  {t("users.list.count", { count: users.length })}
                </span>
              </div>
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border">
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.user")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.name")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.email")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.profile")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.role")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.status")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("users.column.created")}</th>
                      <th className="px-4 py-2.5" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {users.map((u) => (
                      <tr key={u.id} className="hover:bg-muted/30">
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
                          {u.is_admin ? (
                            <Badge variant="outline" className="gap-1 text-amber-600 border-amber-500/30">
                              <ShieldCheck className="h-3 w-3" /> {t("users.badge.admin")}
                            </Badge>
                          ) : (
                            <Badge variant="outline" className="gap-1 text-muted-foreground">
                              <ShieldOff className="h-3 w-3" /> {t("users.badge.user")}
                            </Badge>
                          )}
                        </td>
                        <td className="px-4 py-2.5">
                          <Badge
                            variant={u.is_active ? "outline" : "secondary"}
                            className={u.is_active ? "text-emerald-600 border-emerald-500/30" : ""}
                          >
                            {u.is_active ? t("users.status.active") : t("users.status.inactive")}
                          </Badge>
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
                  </tbody>
                </table>
              </CardContent>
            </Card>
          )}
          {connections && <UserConnections userId={connections} />}
        </>
      )}
    </div>
  );
}
