import { useState } from "react";
import { ArrowLeft, Check, Grid3X3, List, Loader2, Minus, Pencil, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Table, TableBody } from "@/components/ui/table";
import { useProfiles, useDeleteProfile, type Profile } from "@/hooks/useAuth";
import ProfileForm, { PROFILE_MODULES } from "./ProfileForm";
import { useTranslation } from "react-i18next";

function formatDate(iso?: string): string {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat(undefined, { dateStyle: "short" }).format(new Date(iso));
  } catch {
    return iso.slice(0, 10);
  }
}

export default function ProfilesPage() {
  const { t } = useTranslation("profiles");
  const { data: profiles, isLoading } = useProfiles();
  const deleteMut = useDeleteProfile();
  const [editing, setEditing] = useState<Profile | "new" | null>(null);
  const [deleting, setDeleting] = useState<Profile | null>(null);
  const [tab, setTab] = useState<"list" | "matrix">("list");

  const deleteDescription = deleting
    ? (deleting.users_count ?? 0) > 0
      ? t("profiles.delete.descriptionInUse", { count: deleting.users_count })
      : t("profiles.delete.description")
    : undefined;

  return (
    <div className="md:p-6 max-w-6xl mx-auto space-y-4">
      <ConfirmDialog
        open={deleting !== null}
        title={t("profiles.delete.confirm", { name: deleting?.name ?? "" })}
        description={deleteDescription}
        confirmLabel={t("profiles.form.delete")}
        expectedText={deleting?.name}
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
            <ShieldCheck className="h-5 w-5" /> {t("profiles.list.title")}
          </h1>
          <p className="mt-0.5 text-sm text-muted-foreground">{t("profiles.list.subtitle")}</p>
        </div>
        {editing !== null ? (
          <Button size="sm" variant="outline" className="gap-1.5" onClick={() => setEditing(null)}>
            <ArrowLeft className="h-4 w-4" /> {t("profiles.list.back")}
          </Button>
        ) : (
          <Button size="sm" className="gap-1.5" onClick={() => setEditing("new")}>
            <Plus className="h-4 w-4" /> {t("profiles.list.create")}
          </Button>
        )}
      </div>

      {editing !== null ? (
        <Card>
          <CardHeader className="border-b border-border py-4">
            <CardTitle className="text-base">
              {editing === "new"
                ? t("profiles.list.create")
                : t("profiles.list.editTitle", { name: editing.name })}
            </CardTitle>
          </CardHeader>
          <CardContent className="p-5">
            <ProfileForm
              key={editing === "new" ? "new" : editing.id}
              profile={editing === "new" ? undefined : editing}
              onClose={() => setEditing(null)}
            />
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="flex items-center gap-1 border-b border-border">
            <button
              type="button"
              onClick={() => setTab("list")}
              className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium transition-colors ${
                tab === "list"
                  ? "border-primary text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              <List className="h-4 w-4" />
              {t("profiles.tabs.list")}
            </button>
            <button
              type="button"
              onClick={() => setTab("matrix")}
              className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium transition-colors ${
                tab === "matrix"
                  ? "border-primary text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              <Grid3X3 className="h-4 w-4" />
              {t("profiles.tabs.matrix")}
            </button>
          </div>

          {isLoading && (
            <div className="flex justify-center py-12">
              <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            </div>
          )}

          {profiles && tab === "list" && (
            <Card>
              <div className="flex items-center justify-between border-b border-border px-4 py-3">
                <span className="text-sm font-medium">{t("profiles.list.profiles")}</span>
                <span className="text-xs text-muted-foreground">
                  {t("profiles.list.count", { count: profiles.length })}
                </span>
              </div>
              <CardContent className="p-0">
                <Table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border">
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("profiles.column.name")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("profiles.column.description")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("profiles.column.visibleModules")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("profiles.column.users")}</th>
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground">{t("profiles.column.created")}</th>
                      <th className="px-4 py-2.5" />
                    </tr>
                  </thead>
                  <TableBody className="divide-y divide-border/50">
                    {profiles.map((p) => {
                      const visible = p.permissions.filter((perm) => perm.can_view);
                      return (
                        <tr key={p.id} className="hover:bg-muted/30">
                          <td className="px-4 py-2.5 font-medium whitespace-nowrap">{p.name}</td>
                          <td className="px-4 py-2.5 text-muted-foreground">{p.description ?? "—"}</td>
                          <td className="px-4 py-2.5">
                            {visible.length > 0 ? (
                              <div className="flex flex-wrap gap-1">
                                {visible.map((perm) => (
                                  <Badge key={perm.module} variant="secondary" className="text-[11px] font-normal">
                                    {t(`profiles.form.modules.${perm.module}`, { defaultValue: perm.module })}
                                  </Badge>
                                ))}
                              </div>
                            ) : (
                              <span className="italic text-xs text-muted-foreground">
                                {t("profiles.list.noModules")}
                              </span>
                            )}
                          </td>
                          <td className="px-4 py-2.5 text-muted-foreground">{p.users_count ?? 0}</td>
                          <td className="px-4 py-2.5 text-xs text-muted-foreground whitespace-nowrap">
                            {formatDate(p.created_at)}
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="flex items-center justify-end gap-1">
                              <Button
                                size="icon"
                                variant="ghost"
                                className="h-7 w-7"
                                onClick={() => setEditing(p)}
                                title={t("profiles.form.edit")}
                                aria-label={t("profiles.form.edit")}
                              >
                                <Pencil className="h-3.5 w-3.5" />
                              </Button>
                              <Button
                                size="icon"
                                variant="ghost"
                                className="h-7 w-7 text-destructive hover:text-destructive"
                                onClick={() => setDeleting(p)}
                                disabled={deleteMut.isPending}
                                title={t("profiles.form.delete")}
                                aria-label={t("profiles.form.delete")}
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </Button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                    {profiles.length === 0 && (
                      <tr>
                        <td colSpan={6} className="px-4 py-8 text-center text-sm text-muted-foreground">
                          {t("profiles.list.empty")}
                        </td>
                      </tr>
                    )}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}

          {profiles && tab === "matrix" && (
            <Card>
              <div className="flex items-center justify-between border-b border-border px-4 py-3">
                <span className="text-sm font-medium">{t("profiles.tabs.matrix")}</span>
                <span className="text-xs text-muted-foreground">{t("profiles.matrix.legend")}</span>
              </div>
              <CardContent className="p-0">
                <Table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border bg-muted/40">
                      <th className="px-4 py-2.5 text-left font-medium text-muted-foreground sticky left-0 bg-muted/40">
                        {t("profiles.permissions.column.module")}
                      </th>
                      {profiles.map((p) => (
                        <th key={p.id} className="px-3 py-2.5 text-center font-medium text-foreground whitespace-nowrap">
                          {p.name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <TableBody className="divide-y divide-border/40">
                    {PROFILE_MODULES.map((mod) => (
                      <tr key={mod} className="hover:bg-muted/20">
                        <td className="px-4 py-2 font-medium whitespace-nowrap sticky left-0 bg-card">
                          {t(`profiles.form.modules.${mod}`, { defaultValue: mod })}
                        </td>
                        {profiles.map((p) => {
                          const perm = p.permissions.find((item) => item.module === mod);
                          const flags = perm
                            ? [
                                perm.can_view ? "V" : null,
                                perm.can_query ? "Q" : null,
                                perm.can_write ? "W" : null,
                                perm.can_delete ? "D" : null,
                              ].filter(Boolean)
                            : [];
                          return (
                            <td key={p.id} className="px-3 py-2 text-center">
                              {flags.length > 0 ? (
                                <span className="inline-flex items-center gap-1 rounded bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[11px] text-emerald-600 dark:text-emerald-400">
                                  <Check className="h-3 w-3" />
                                  {flags.join("")}
                                </span>
                              ) : (
                                <Minus className="mx-auto h-3.5 w-3.5 text-muted-foreground/40" />
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
