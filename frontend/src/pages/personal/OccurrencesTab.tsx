import { useState } from "react";
import { Archive, ArchiveRestore, ClipboardPlus, ExternalLink, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { SidePanel } from "@/components/ui/side-panel";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAgents } from "@/hooks/useAgent";
import { useOccurrenceActions, usePersonalOccurrences, type Occurrence } from "@/hooks/usePersonalOccurrences";

const selectClass = "h-9 min-w-0 max-w-full rounded-md border bg-background px-2 text-sm";

export function OccurrencesTab() {
  const { t, i18n } = useTranslation("personal", { keyPrefix: "occurrences" });
  const [archived, setArchived] = useState(false);
  const [source, setSource] = useState("");
  const [unit, setUnit] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [draft, setDraft] = useState<Occurrence | null>(null);
  const [deleteTargetIds, setDeleteTargetIds] = useState<string[] | null>(null);
  const [agent, setAgent] = useState("");
  const [instruction, setInstruction] = useState("");
  const query = usePersonalOccurrences({ archived, source, unit, offset });
  const { data: agents, isError: agentsError } = useAgents();
  const { action, generate } = useOccurrenceActions();
  const rows = query.data?.slice(0, 50) ?? [];
  const selection = selected.filter((id) => rows.some((row) => row.id === id));
  const busy = action.isPending || generate.isPending;
  const resetPage = () => { setSelected([]); setOffset(0); action.reset(); };
  const change = (ids: string[], value: "follow" | "close" | "archive" | "restore" | "delete", onDone?: () => void) => {
    action.mutate({ ids, action: value }, {
      onSuccess: () => {
        setSelected((old) => old.filter((id) => !ids.includes(id)));
        if ((value === "archive" || value === "restore" || value === "delete") && ids.length === rows.length && offset > 0) {
          setOffset(Math.max(0, offset - 50));
        }
        onDone?.();
      },
    });
  };

  function openDraft(row: Occurrence) {
    setAgent("");
    setInstruction(t("draftIntro"));
    generate.reset();
    setDraft(row);
  }

  return <section className="space-y-4 pt-3">
    <div className="flex flex-wrap items-center gap-2">
      <Button variant={archived ? "outline" : "default"} size="sm" aria-pressed={!archived}
        onClick={() => { setArchived(false); resetPage(); }}>{t("active")}</Button>
      <Button variant={archived ? "default" : "outline"} size="sm" aria-pressed={archived}
        onClick={() => { setArchived(true); resetPage(); }}>{t("archived")}</Button>
      <select className={selectClass} aria-label={t("source")} value={source}
        onChange={(event) => { setSource(event.target.value); resetPage(); }}>
        <option value="">{t("allSources")}</option>
        <option value="contact">{t("contact")}</option>
        <option value="group">{t("group")}</option>
      </select>
      <Input className="w-full sm:w-48" value={unit} aria-label={t("unit")} placeholder={t("unit")}
        onChange={(event) => { setUnit(event.target.value); resetPage(); }} />
    </div>
    {query.isPending && <p role="status" className="text-sm text-muted-foreground">{t("loading")}</p>}
    {query.isError && <p role="alert" className="text-sm">{t("loadError")} <Button size="sm" variant="outline"
      onClick={() => void query.refetch()}>{t("retry")}</Button></p>}
    {action.isError && <p role="alert" className="text-sm text-destructive">{t("actionError")}</p>}
    {query.isSuccess && rows.length === 0 && <p className="rounded-md border p-4 text-sm text-muted-foreground">{t("empty")}</p>}
    {rows.length > 0 && <div className="flex flex-wrap items-center gap-3 text-sm">
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={selection.length === rows.length}
          onChange={(event) => setSelected(event.target.checked ? rows.map((row) => row.id) : [])} />
        {t("selectPage")}
      </label>
      {selection.length > 0 && <Button variant="outline" size="sm" disabled={busy} aria-busy={action.isPending}
        onClick={() => change(selection, archived ? "restore" : "archive")}>
        {archived ? <ArchiveRestore className="mr-2 size-4" /> : <Archive className="mr-2 size-4" />}
        {t(archived ? "bulkRestore" : "bulkArchive", { count: selection.length })}
      </Button>}
      {archived && selection.length > 0 && <Button variant="destructive" size="sm" disabled={busy} aria-busy={action.isPending}
        onClick={() => setDeleteTargetIds(selection)}>
        <Trash2 className="mr-2 size-4" />
        {t("bulkDelete", { count: selection.length })}
      </Button>}
    </div>}
    <ul className="space-y-2">
      {rows.map((row) => <li key={row.id} className="min-w-0 rounded-md border bg-card p-3">
        <div className="flex flex-wrap items-start gap-3">
          <input type="checkbox" className="mt-1.5" aria-label={t("selectRow", { title: row.title })}
            checked={selection.includes(row.id)} onChange={(event) => setSelected((old) => event.target.checked
              ? [...old, row.id] : old.filter((id) => id !== row.id))} />
          <div className="min-w-0 flex-1 break-words">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold">{row.title}</h3>
              <Badge variant="outline">{t(row.status)}</Badge>
            </div>
            <p className="mt-1 text-sm text-muted-foreground">
              {[t(row.source_kind), row.source_name, row.unit].filter(Boolean).join(" · ")}
            </p>
            {row.reports.at(-1) && <p className="mt-2 whitespace-pre-wrap text-sm">{row.reports.at(-1)?.details}</p>}
          </div>
          <div className="flex flex-wrap gap-1 max-sm:w-full max-sm:justify-end">
            {row.demand_id ? <Link className="inline-flex h-9 items-center rounded-md border px-3 text-sm hover:bg-accent" to={`/demands?message=${row.demand_id}`} title={t("viewDemand")}>
                <ExternalLink className="mr-1.5 size-4" /> #{row.demand_number}
                <span className="sr-only">{t("viewDemand")}</span>
              </Link> : !archived && row.status !== "closed" && <Button variant="ghost" size="icon" disabled={busy}
              title={t("generate")} aria-label={t("generate")} onClick={() => openDraft(row)}><ClipboardPlus className="size-4" /></Button>}
            <Button variant="ghost" size="icon" disabled={busy} title={t(archived ? "restore" : "archive")}
              aria-label={t(archived ? "restore" : "archive")} onClick={() => change([row.id], archived ? "restore" : "archive")}>
              {archived ? <ArchiveRestore className="size-4" /> : <Archive className="size-4" />}
            </Button>
            <Button variant="ghost" size="icon" disabled={busy} title={t("delete")}
              aria-label={t("delete")} className="text-muted-foreground hover:text-destructive"
              onClick={() => setDeleteTargetIds([row.id])}>
              <Trash2 className="size-4" />
            </Button>
          </div>
        </div>
        {row.demand_status && <p className="mt-2 text-xs text-muted-foreground">{t("demandStatus", { status: t(`demandStates.${row.demand_status}`, { defaultValue: row.demand_status }) })}</p>}
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-muted-foreground">{t("history")}</summary>
          <ul className="mt-2 space-y-2 border-l pl-3">
            {row.reports.map((report) => <li key={report.id} className="break-words">
              <div className="text-xs text-muted-foreground">{new Date(report.reported_at).toLocaleString(i18n.language)}
                {report.author && ` · ${report.author}`}</div>
              <p className="whitespace-pre-wrap">{report.details}</p>
              <p className="break-all text-xs text-muted-foreground">{t("reference")} {report.message_ref}</p>
            </li>)}
          </ul>
        </details>
      </li>)}
    </ul>
    {(offset > 0 || (query.data?.length ?? 0) > 50) && <div className="flex gap-2">
      <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => { setSelected([]); setOffset(offset - 50); }}>{t("previous")}</Button>
      <Button variant="outline" size="sm" disabled={(query.data?.length ?? 0) <= 50}
        onClick={() => { setSelected([]); setOffset(offset + 50); }}>{t("next")}</Button>
    </div>}
    {draft && <SidePanel title={t("generate")} onClose={() => setDraft(null)} busy={generate.isPending}>
        <form className="space-y-3" onSubmit={(event) => {
          event.preventDefault();
          const report = draft.reports.at(-1);
          if (report && agent && instruction.trim() && !generate.isPending) {
            generate.mutate({ id: draft.id, agent_id: agent, report_id: report.id, instruction }, { onSuccess: () => setDraft(null) });
          }
        }}>
          <p className="break-words text-sm font-medium">{draft.title}</p>
          <p className="whitespace-pre-wrap break-words rounded-md border p-3 text-sm">{draft.reports.at(-1)?.details}</p>
          <label className="flex flex-col gap-1 text-sm">{t("agent")}
            <select className={selectClass} value={agent} onChange={(event) => setAgent(event.target.value)} disabled={generate.isPending}>
              <option value="">{t("chooseAgent")}</option>
              {agents?.filter((item) => item.is_active).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          {agentsError && <p role="alert" className="text-sm text-destructive">{t("agentError")}</p>}
          <label className="flex flex-col gap-1 text-sm">{t("instruction")}
            <Textarea rows={5} maxLength={4000} value={instruction} disabled={generate.isPending}
              onChange={(event) => setInstruction(event.target.value)} />
          </label>
          {generate.isError && <p role="alert" className="text-sm text-destructive">{t("actionError")}</p>}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" disabled={generate.isPending} onClick={() => setDraft(null)}>{t("cancel")}</Button>
            <Button type="submit" disabled={!draft.reports.length || !agent || !instruction.trim() || generate.isPending} aria-busy={generate.isPending}>{t("send")}</Button>
          </div>
        </form>
    </SidePanel>}
    <ConfirmDialog
      open={Boolean(deleteTargetIds && deleteTargetIds.length > 0)}
      variant="destructive"
      icon="trash"
      title={deleteTargetIds && deleteTargetIds.length > 1
        ? t("deleteConfirmTitleBulk", { count: deleteTargetIds.length })
        : t("deleteConfirmTitle")}
      description={t("deleteConfirmDescription")}
      confirmLabel={t("delete")}
      cancelLabel={t("cancel")}
      loading={action.isPending}
      onConfirm={() => {
        if (deleteTargetIds && deleteTargetIds.length > 0) {
          change(deleteTargetIds, "delete", () => setDeleteTargetIds(null));
        }
      }}
      onCancel={() => setDeleteTargetIds(null)}
    />
  </section>;
}
