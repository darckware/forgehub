import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  ArrowLeft,
  ChevronDown,
  ChevronRight,
  Download,
  FileDiff,
  FileText,
  GitBranch,
  History,
  Loader2,
  RefreshCw,
  RotateCcw,
  Save,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { usePhoneListDetail } from "@/hooks/useIsPhone";
import {
  SERVICE_RULE_BUMP_TYPES,
  serviceRuleKey,
  useServiceRuleDiff,
  type ServiceRule,
  type ServiceRuleFileState,
  type ServiceRuleRevision,
  type ServiceRuleRevisionBumpType,
} from "@/hooks/useServiceRules";
import { useServiceRulesViewModel } from "@/hooks/useServiceRulesViewModel";
import { cn } from "@/lib/utils";

function when(iso: string | null | undefined, locale: string): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat(locale, { dateStyle: "short", timeStyle: "short" }).format(new Date(iso));
}

const BADGE_VARIANT: Record<ServiceRuleFileState, "success" | "warning" | "outline"> = {
  in_sync: "success",
  differs: "warning",
  missing: "warning",
  unknown: "outline",
};

const BUMP_BADGE_VARIANT: Record<ServiceRuleRevisionBumpType, "default" | "secondary" | "warning" | "outline"> = {
  baseline: "outline",
  patch: "secondary",
  minor: "default",
  major: "warning",
  rollback: "warning",
};

function FileStateBadge({ state }: { state: ServiceRuleFileState }) {
  const { t } = useTranslation("personal");
  return <Badge variant={BADGE_VARIANT[state]}>{t(`serviceRules.fileState.${state}`)}</Badge>;
}

function RevisionDiffViewer({
  agent,
  channel,
  revision,
}: {
  agent: ServiceRule["agent"];
  channel: ServiceRule["channel"];
  revision: ServiceRuleRevision;
}) {
  const { t } = useTranslation("personal");
  const [compareTo, setCompareTo] = useState<"previous" | "current">("previous");
  const diffQuery = useServiceRuleDiff(agent, channel, revision.id, compareTo);

  return (
    <div className="mt-2 rounded-md border bg-muted/30 p-3 text-xs" data-testid="service-rule-diff-viewer">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            size="sm"
            variant={compareTo === "previous" ? "default" : "outline"}
            className="h-7 px-2 text-xs"
            onClick={() => setCompareTo("previous")}
          >
            {t("serviceRules.diff.vsPrevious")}
          </Button>
          <Button
            type="button"
            size="sm"
            variant={compareTo === "current" ? "default" : "outline"}
            className="h-7 px-2 text-xs"
            onClick={() => setCompareTo("current")}
          >
            {t("serviceRules.diff.vsCurrent")}
          </Button>
        </div>
        {diffQuery.data && (
          <div className="flex items-center gap-2 font-mono text-[11px]">
            <span className="text-muted-foreground">
              {diffQuery.data.from_label} → {diffQuery.data.to_label}
            </span>
            <span className="font-semibold text-emerald-600 dark:text-emerald-400">
              +{diffQuery.data.added_lines}
            </span>
            <span className="font-semibold text-rose-600 dark:text-rose-400">
              -{diffQuery.data.removed_lines}
            </span>
          </div>
        )}
      </div>

      {diffQuery.isLoading ? (
        <div className="py-3">
          <Loader2 className="mx-auto h-4 w-4 animate-spin" />
        </div>
      ) : diffQuery.isError ? (
        <p className="text-destructive">{t("serviceRules.diff.error")}</p>
      ) : !diffQuery.data || diffQuery.data.lines.length === 0 ? (
        <p className="text-muted-foreground">{t("serviceRules.diff.noChanges")}</p>
      ) : (
        <div className="max-h-72 overflow-auto rounded border bg-background font-mono text-[11px] leading-relaxed">
          {diffQuery.data.lines.map((line, idx) => (
            <div
              key={idx}
              className={cn(
                "flex gap-2 whitespace-pre-wrap break-words px-2 py-0.5",
                line.kind === "hunk" && "bg-muted font-semibold text-muted-foreground",
                line.kind === "added" && "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
                line.kind === "removed" && "bg-rose-500/10 text-rose-700 dark:text-rose-300",
              )}
            >
              <span className="w-8 shrink-0 select-none text-right opacity-50">
                {line.old_line ?? ""}
              </span>
              <span className="w-8 shrink-0 select-none text-right opacity-50">
                {line.new_line ?? ""}
              </span>
              <span className="w-3 shrink-0 select-none font-bold">
                {line.kind === "added" ? "+" : line.kind === "removed" ? "-" : " "}
              </span>
              <span className="min-w-0 flex-1">{line.text}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * Pessoal -> "Regras de atendimento" & Controle de Versões (Lara e Maia).
 * Manages SOUL.md and ATENDIMENTO_<CANAL>.md with SemVer bumps, immutable snapshots,
 * line-by-line diff, disk import, and 1-click rollback.
 */
export function ServiceRulesTab() {
  const { t, i18n } = useTranslation("personal");
  const vm = useServiceRulesViewModel();
  const phone = usePhoneListDetail(false);
  const [historyOpen, setHistoryOpen] = useState(true);
  const [diffRevisionId, setDiffRevisionId] = useState<string | null>(null);
  const [rollbackTarget, setRollbackTarget] = useState<ServiceRuleRevision | null>(null);
  const [importConfirmOpen, setImportConfirmOpen] = useState(false);
  const rule = vm.selected;

  const pairLabel = (r: Pick<ServiceRule, "agent" | "channel">) =>
    `${t(`serviceRules.agents.${r.agent}`)} · ${t(`serviceRules.channels.${r.channel}`)}`;

  function pick(key: string) {
    const asksFirst = key !== vm.selectedKey && vm.dirty;
    setDiffRevisionId(null);
    vm.select(key);
    if (!asksFirst) phone.openDetail();
  }

  if (vm.status === "loading") {
    return (
      <div className="pt-4">
        <Loader2 className="mx-auto h-5 w-5 animate-spin" />
      </div>
    );
  }
  if (vm.loadError) {
    return (
      <p className="pt-4 text-sm text-destructive">
        {t("serviceRules.loadError")} {vm.loadError}
      </p>
    );
  }
  if (vm.rules.length === 0) {
    return <p className="pt-4 text-sm text-muted-foreground">{t("serviceRules.empty")}</p>;
  }

  return (
    <div className="flex flex-col gap-4 pt-4">
      <p className="text-sm text-muted-foreground">{t("serviceRules.description")}</p>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-[19rem_minmax(0,1fr)]">
        {phone.showList && (
          <Card className="h-fit">
            <CardHeader className="pb-2">
              <CardTitle className="text-base">{t("serviceRules.pairs")}</CardTitle>
            </CardHeader>
            <CardContent className="p-2 pt-0">
              <ul className="flex flex-col gap-1" aria-label={t("serviceRules.pairs")}>
                {vm.rules.map((r) => {
                  const key = serviceRuleKey(r);
                  const active = key === vm.selectedKey;
                  return (
                    <li key={key}>
                      <button
                        type="button"
                        aria-current={active ? "true" : undefined}
                        onClick={() => pick(key)}
                        className={cn(
                          "flex w-full flex-col gap-1 rounded-md border px-3 py-2 text-left text-sm transition-colors hover:bg-muted",
                          active ? "border-primary bg-muted" : "border-transparent",
                        )}
                      >
                        <span className="flex flex-wrap items-center justify-between gap-1.5">
                          <span className="font-medium">{pairLabel(r)}</span>
                          <span className="flex items-center gap-1">
                            {r.current_version && (
                              <Badge variant="outline" className="font-mono text-[10px]">
                                v{r.current_version}
                              </Badge>
                            )}
                            <FileStateBadge state={r.file_state} />
                          </span>
                        </span>
                        <span className="text-xs text-muted-foreground">
                          {r.updated_at
                            ? r.updated_by
                              ? t("serviceRules.updatedBy", { when: when(r.updated_at, i18n.language), who: r.updated_by })
                              : t("serviceRules.updated", { when: when(r.updated_at, i18n.language) })
                            : t("serviceRules.neverUpdated")}
                        </span>
                        {active && vm.dirty && (
                          <span className="text-xs text-amber-600">{t("serviceRules.unsaved")}</span>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </CardContent>
          </Card>
        )}

        {phone.showDetail && rule && (
          <Card className="min-w-0">
            {phone.isPhone && (
              <div className="border-b p-2 md:hidden">
                <Button size="sm" variant="ghost" onClick={phone.backToList}>
                  <ArrowLeft className="mr-1 h-4 w-4" />
                  {t("serviceRules.back")}
                </Button>
              </div>
            )}
            <CardHeader className="flex flex-col gap-3 space-y-0 sm:flex-row sm:items-start sm:justify-between">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle className="text-lg">
                    {t("serviceRules.editor", {
                      agent: t(`serviceRules.agents.${rule.agent}`),
                      channel: t(`serviceRules.channels.${rule.channel}`),
                    })}
                  </CardTitle>
                  {rule.current_version && (
                    <Badge variant="secondary" className="gap-1 font-mono text-xs" data-testid="service-rule-version">
                      <GitBranch className="h-3 w-3" />v{rule.current_version}
                    </Badge>
                  )}
                </div>
                <CardDescription className="flex items-start gap-1 break-all">
                  <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>
                    {t("serviceRules.filePath")}:{" "}
                    <code className="text-xs" data-testid="service-rule-file-path">
                      {rule.file_path}
                    </code>
                  </span>
                </CardDescription>
              </div>
              <FileStateBadge state={rule.file_state} />
            </CardHeader>
            <CardContent className="space-y-3">
              {rule.file_state !== "in_sync" && (
                <div className="flex flex-col gap-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-200 sm:flex-row sm:items-center sm:justify-between">
                  <span>{t(`serviceRules.fileStateHelp.${rule.file_state}`)}</span>
                  {rule.file_state === "differs" && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={vm.importing}
                      onClick={() => {
                        vm.clearError();
                        setImportConfirmOpen(true);
                      }}
                      className="shrink-0 gap-1.5"
                    >
                      {vm.importing ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Download className="h-3.5 w-3.5" />
                      )}
                      {t("serviceRules.importDisk")}
                    </Button>
                  )}
                </div>
              )}

              <form
                className="space-y-3"
                onSubmit={(e) => {
                  e.preventDefault();
                  void vm.save();
                }}
              >
                <Label htmlFor="service-rule-text" className="sr-only">
                  {pairLabel(rule)}
                </Label>
                <Textarea
                  id="service-rule-text"
                  rows={18}
                  spellCheck={false}
                  className="font-mono text-xs max-md:text-base"
                  value={vm.text}
                  onChange={(e) => vm.change(e.target.value)}
                  aria-invalid={vm.overLimit || undefined}
                />
                <p className={cn("text-xs", vm.overLimit ? "font-medium text-destructive" : "text-muted-foreground")}>
                  {t("serviceRules.chars", { count: vm.chars, max: vm.maxChars })}
                  {vm.overLimit && <> — {t("serviceRules.overLimit", { max: vm.maxChars })}</>}
                </p>

                {/* SemVer bump selector + change summary */}
                <div className="grid grid-cols-1 gap-3 rounded-md border bg-muted/30 p-3 sm:grid-cols-[auto_minmax(0,1fr)] sm:items-end">
                  <div className="space-y-1">
                    <span className="block text-xs font-medium text-muted-foreground">
                      {t("serviceRules.versioning.bumpLabel")}
                    </span>
                    <div className="flex flex-wrap gap-1" role="group" aria-label={t("serviceRules.versioning.bumpLabel")}>
                      {SERVICE_RULE_BUMP_TYPES.map((bt) => (
                        <Button
                          key={bt}
                          type="button"
                          size="sm"
                          variant={vm.bumpType === bt ? "default" : "outline"}
                          className="h-8 px-2.5 text-xs"
                          disabled={!rule.current_version}
                          onClick={() => vm.setBumpType(bt)}
                        >
                          {t(`serviceRules.versioning.bump.${bt}`)}
                        </Button>
                      ))}
                    </div>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="service-rule-summary" className="text-xs text-muted-foreground">
                      {t("serviceRules.versioning.summaryLabel")}
                    </Label>
                    <Input
                      id="service-rule-summary"
                      maxLength={500}
                      placeholder={t("serviceRules.versioning.summaryPlaceholder")}
                      value={vm.changeSummary}
                      onChange={(e) => vm.setChangeSummary(e.target.value)}
                      className="h-8 text-xs max-md:text-base"
                    />
                  </div>
                </div>

                {vm.dirty && vm.empty && <p className="text-xs text-destructive">{t("serviceRules.emptyText")}</p>}
                {vm.status === "error" && vm.error && <p className="text-sm text-destructive">{vm.error}</p>}
                {vm.status === "conflict" && (
                  <div className="flex flex-col gap-2 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:bg-amber-950/40 dark:text-amber-100 sm:flex-row sm:items-center sm:justify-between">
                    <span>{t("serviceRules.conflict")}</span>
                    <div className="flex flex-wrap gap-2">
                      <Button type="button" size="sm" variant="outline" onClick={() => void vm.keepMine()}>
                        {t("serviceRules.keepMine")}
                      </Button>
                      <Button type="button" size="sm" variant="outline" onClick={() => void vm.reload()}>
                        <RefreshCw className="mr-1 h-4 w-4" />
                        {t("serviceRules.reload")}
                      </Button>
                    </div>
                  </div>
                )}
                {vm.saved && <p className="text-sm text-emerald-600">{t("serviceRules.saved")}</p>}
                <div className="flex flex-wrap items-center gap-2">
                  <Button type="submit" disabled={!vm.canSave}>
                    {vm.status === "saving" ? (
                      <Loader2 className="mr-1 h-4 w-4 animate-spin" />
                    ) : (
                      <Save className="mr-1 h-4 w-4" />
                    )}
                    {t("actions.save")}
                    {vm.dirty && (
                      <span className="ml-1.5 rounded bg-background/20 px-1.5 py-0.5 font-mono text-[10px]">
                        → v{vm.nextVersionPreview}
                      </span>
                    )}
                  </Button>
                  {vm.dirty && (
                    <Button type="button" variant="outline" onClick={vm.discard} disabled={vm.status === "saving"}>
                      {t("actions.cancel")}
                    </Button>
                  )}
                  {rule.updated_at && (
                    <span className="text-xs text-muted-foreground">
                      {rule.updated_by
                        ? t("serviceRules.updatedBy", { when: when(rule.updated_at, i18n.language), who: rule.updated_by })
                        : t("serviceRules.updated", { when: when(rule.updated_at, i18n.language) })}
                    </span>
                  )}
                </div>
              </form>

              {/* Immutable Revision History with Diff Viewer & 1-Click Rollback */}
              <div className="border-t pt-3">
                <button
                  type="button"
                  className="flex items-center gap-1.5 text-sm font-medium"
                  aria-expanded={historyOpen}
                  onClick={() => setHistoryOpen((o) => !o)}
                >
                  {historyOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  <History className="h-4 w-4" />
                  {t("serviceRules.versioning.revisionsTitle", {
                    count: Math.max(rule.revisions_count, vm.revisions.length),
                  })}
                </button>
                {historyOpen && (
                  <div className="mt-2">
                    {vm.revisionsLoading ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : vm.revisionsError ? (
                      <p className="text-sm text-destructive">{t("serviceRules.historyError")}</p>
                    ) : vm.revisions.length === 0 ? (
                      <p className="text-sm text-muted-foreground">{t("serviceRules.historyEmpty")}</p>
                    ) : (
                      <ul className="divide-y text-sm">
                        {vm.revisions.map((rev) => {
                          const isCurrent = rev.content_hash === rule.content_hash && rev.version === rule.current_version;
                          const isSameContent = rev.content_hash === rule.content_hash;
                          const showingDiff = diffRevisionId === rev.id;
                          return (
                            <li key={rev.id} className="py-2.5">
                              <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                                <div className="min-w-0 space-y-1">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <Badge variant="outline" className="font-mono text-xs">
                                      v{rev.version}
                                    </Badge>
                                    <Badge variant={BUMP_BADGE_VARIANT[rev.bump_type]} className="text-[10px] uppercase">
                                      {t(`serviceRules.versioning.bump.${rev.bump_type}`)}
                                    </Badge>
                                    {isCurrent && (
                                      <Badge variant="success" className="text-[10px]">
                                        {t("serviceRules.versioning.active")}
                                      </Badge>
                                    )}
                                    {rev.rolled_back_from_version && (
                                      <span className="text-xs text-muted-foreground">
                                        ({t("serviceRules.rollback.fromVersion", { version: rev.rolled_back_from_version })})
                                      </span>
                                    )}
                                  </div>
                                  {rev.change_summary && (
                                    <p className="break-words text-xs text-foreground">{rev.change_summary}</p>
                                  )}
                                  <p className="text-xs text-muted-foreground">
                                    {when(rev.created_at, i18n.language)} · {rev.actor} ·{" "}
                                    {t("serviceRules.historyEntry", { chars: rev.chars })}
                                  </p>
                                </div>

                                <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant={showingDiff ? "default" : "outline"}
                                    className="h-7 gap-1 px-2 text-xs"
                                    onClick={() => setDiffRevisionId(showingDiff ? null : rev.id)}
                                  >
                                    <FileDiff className="h-3.5 w-3.5" />
                                    {showingDiff ? t("serviceRules.diff.hide") : t("serviceRules.diff.show")}
                                  </Button>
                                  {!isSameContent && (
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="outline"
                                      className="h-7 gap-1 px-2 text-xs"
                                      disabled={vm.rollingBack}
                                      onClick={() => {
                                        vm.clearError();
                                        setRollbackTarget(rev);
                                      }}
                                    >
                                      <RotateCcw className="h-3.5 w-3.5" />
                                      {t("serviceRules.rollback.button")}
                                    </Button>
                                  )}
                                </div>
                              </div>
                              {showingDiff && (
                                <RevisionDiffViewer
                                  agent={rule.agent}
                                  channel={rule.channel}
                                  revision={rev}
                                />
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            </CardContent>
          </Card>
        )}
      </div>

      <ConfirmDialog
        open={Boolean(vm.pendingKey)}
        variant="default"
        icon="warning"
        title={t("serviceRules.switch.title")}
        description={t("serviceRules.switch.description", { pair: rule ? pairLabel(rule) : "" })}
        confirmLabel={t("serviceRules.switch.confirm")}
        onConfirm={() => {
          vm.confirmSwitch();
          phone.openDetail();
        }}
        onCancel={vm.cancelSwitch}
      />

      <ConfirmDialog
        open={Boolean(rollbackTarget)}
        variant="default"
        icon="warning"
        loading={vm.rollingBack}
        dismissDisabled={vm.rollingBack}
        error={vm.status === "conflict" ? t("serviceRules.conflict") : vm.error}
        title={t("serviceRules.rollback.confirmTitle", { version: rollbackTarget?.version ?? "" })}
        description={[
          t("serviceRules.rollback.confirmDescription", {
            pair: rule ? pairLabel(rule) : "",
            version: rollbackTarget?.version ?? "",
          }),
          vm.dirty ? t("serviceRules.unsavedDiscardWarning") : null,
        ]
          .filter(Boolean)
          .join(" ")}
        confirmLabel={t("serviceRules.rollback.confirmAction")}
        onConfirm={() => {
          if (!rollbackTarget) return;
          void vm.rollback(rollbackTarget.id).then((ok) => {
            if (ok) setRollbackTarget(null);
          });
        }}
        onCancel={() => {
          vm.clearError();
          setRollbackTarget(null);
        }}
      />

      <ConfirmDialog
        open={importConfirmOpen}
        variant="default"
        icon="warning"
        loading={vm.importing}
        dismissDisabled={vm.importing}
        error={vm.error}
        title={t("serviceRules.importConfirm.title")}
        description={[
          rule?.current_version
            ? t("serviceRules.importConfirm.descriptionExisting", {
                pair: pairLabel(rule),
                version: rule.current_version,
              })
            : t("serviceRules.importConfirm.descriptionInitial", {
                pair: rule ? pairLabel(rule) : "",
              }),
          vm.dirty ? t("serviceRules.unsavedDiscardWarning") : null,
        ]
          .filter(Boolean)
          .join(" ")}
        confirmLabel={t("serviceRules.importConfirm.confirmAction")}
        onConfirm={() => {
          void vm.importFromDisk().then((ok) => {
            if (ok) setImportConfirmOpen(false);
          });
        }}
        onCancel={() => {
          vm.clearError();
          setImportConfirmOpen(false);
        }}
      />
    </div>
  );
}
