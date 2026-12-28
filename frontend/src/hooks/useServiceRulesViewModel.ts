/**
 * ViewModel for Pessoal -> "Regras de atendimento" (§21 pattern).
 *
 * Manages Lara & Maia documents (`SOUL.md` + `ATENDIMENTO_<CANAL>.md`), SemVer bump type,
 * change summary, immutable revisions list, disk import, optimistic locking (409), and 1-click rollback.
 */
import { useMemo, useState, useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api";
import {
  computeNextVersion,
  serviceRuleKey,
  serviceRulesKey,
  useImportServiceRuleFromDisk,
  useRollbackServiceRule,
  useSaveServiceRule,
  useServiceRuleRevisions,
  useServiceRules,
  type ServiceRule,
  type ServiceRuleBumpType,
  type ServiceRuleRevision,
} from "./useServiceRules";

export type ServiceRulesStatus = "loading" | "idle" | "saving" | "error" | "conflict";

export interface ServiceRulesViewModel {
  status: ServiceRulesStatus;
  loadError: string | null;
  rules: ServiceRule[];
  selectedKey: string | null;
  selected: ServiceRule | null;
  text: string;
  dirty: boolean;
  chars: number;
  maxChars: number;
  overLimit: boolean;
  empty: boolean;
  canSave: boolean;
  bumpType: ServiceRuleBumpType;
  changeSummary: string;
  nextVersionPreview: string;
  error: string | null;
  saved: boolean;
  revisions: ServiceRuleRevision[];
  revisionsLoading: boolean;
  revisionsError: string | null;
  rollingBack: boolean;
  importing: boolean;
  pendingKey: string | null;
  select: (key: string) => void;
  confirmSwitch: () => void;
  cancelSwitch: () => void;
  change: (text: string) => void;
  setBumpType: (bump: ServiceRuleBumpType) => void;
  setChangeSummary: (summary: string) => void;
  discard: () => void;
  clearError: () => void;
  save: () => Promise<void>;
  rollback: (targetRevisionId: string, summary?: string) => Promise<boolean>;
  importFromDisk: () => Promise<boolean>;
  reload: () => Promise<void>;
  keepMine: () => Promise<void>;
}

const DEFAULT_MAX_CHARS = 9000;

function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    const detail = (e.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") {
      return detail.message;
    }
    if (Array.isArray(detail) && detail[0] && typeof detail[0].msg === "string") return detail[0].msg;
  }
  return e instanceof Error ? e.message : String(e);
}

function isConflict(e: unknown): boolean {
  if (!(e instanceof ApiError) || e.status !== 409) return false;
  const detail = (e.body as { detail?: { code?: string } } | null)?.detail;
  return detail?.code === "SERVICE_RULE_CHANGED";
}

export function useServiceRulesViewModel(): ServiceRulesViewModel {
  const qc = useQueryClient();
  const list = useServiceRules();
  const saveMut = useSaveServiceRule();
  const rollbackMut = useRollbackServiceRule();
  const importMut = useImportServiceRuleFromDisk();
  const rules = useMemo(() => list.data ?? [], [list.data]);

  const [chosenKey, setChosenKey] = useState<string | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [bumpType, setBumpType] = useState<ServiceRuleBumpType>("patch");
  const [changeSummary, setChangeSummary] = useState("");
  const [pendingKey, setPendingKey] = useState<string | null>(null);
  const [status, setStatus] = useState<"idle" | "error" | "conflict">("idle");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const selected = rules.find((r) => serviceRuleKey(r) === chosenKey) ?? rules[0] ?? null;
  const selectedKey = selected ? serviceRuleKey(selected) : null;
  const revisions = useServiceRuleRevisions(selected?.agent, selected?.channel);

  const text = draft ?? selected?.content ?? "";
  const dirty = draft !== null && selected !== null && draft !== selected.content;
  const maxChars = selected?.max_chars ?? DEFAULT_MAX_CHARS;
  const chars = text.trim().length;
  const overLimit = chars > maxChars;
  const empty = chars === 0;
  const saving = saveMut.isPending || rollbackMut.isPending || importMut.isPending;
  const nextVersionPreview = computeNextVersion(selected?.current_version, bumpType);

  useEffect(() => {
    if (draft === null) return undefined;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [draft]);

  const canSave = Boolean(selected) && dirty && !overLimit && !empty && !saving && status !== "conflict";

  function resetEditor() {
    setDraft(null);
    setBumpType("patch");
    setChangeSummary("");
    setStatus("idle");
    setError(null);
    setSaved(false);
  }

  function open(key: string) {
    setChosenKey(key);
    setPendingKey(null);
    resetEditor();
  }

  return {
    status: list.isLoading ? "loading" : saving ? "saving" : status,
    loadError: list.isError ? errorText(list.error) : null,
    rules,
    selectedKey,
    selected,
    text,
    dirty,
    chars,
    maxChars,
    overLimit,
    empty,
    canSave,
    bumpType,
    changeSummary,
    nextVersionPreview,
    error,
    saved,
    revisions: revisions.data ?? [],
    revisionsLoading: revisions.isLoading,
    revisionsError: revisions.isError ? errorText(revisions.error) : null,
    rollingBack: rollbackMut.isPending,
    importing: importMut.isPending,
    pendingKey,
    select(key) {
      if (key === selectedKey) return;
      if (dirty) setPendingKey(key);
      else open(key);
    },
    confirmSwitch() {
      if (pendingKey) open(pendingKey);
    },
    cancelSwitch: () => setPendingKey(null),
    change(next) {
      setSaved(false);
      if (status === "error") {
        setStatus("idle");
        setError(null);
      }
      setDraft(next);
    },
    setBumpType,
    setChangeSummary,
    discard: resetEditor,
    clearError() {
      if (status === "error") {
        setStatus("idle");
        setError(null);
      }
    },
    async save() {
      if (!selected || !canSave) return;
      try {
        await saveMut.mutateAsync({
          agent: selected.agent,
          channel: selected.channel,
          content: text,
          expected_hash: selected.content_hash,
          bump_type: bumpType,
          change_summary: changeSummary.trim() || undefined,
        });
        setDraft(null);
        setBumpType("patch");
        setChangeSummary("");
        setStatus("idle");
        setError(null);
        setSaved(true);
      } catch (e) {
        setSaved(false);
        if (isConflict(e)) {
          setStatus("conflict");
          setError(null);
        } else {
          setStatus("error");
          setError(errorText(e));
        }
      }
    },
    async rollback(targetRevisionId: string, summary?: string) {
      if (!selected || saving) return false;
      try {
        await rollbackMut.mutateAsync({
          agent: selected.agent,
          channel: selected.channel,
          target_revision_id: targetRevisionId,
          expected_hash: selected.content_hash,
          change_summary: summary,
        });
        setDraft(null);
        setStatus("idle");
        setError(null);
        setSaved(true);
        return true;
      } catch (e) {
        setSaved(false);
        if (isConflict(e)) {
          setStatus("conflict");
          setError(null);
        } else {
          setStatus("error");
          setError(errorText(e));
        }
        return false;
      }
    },
    async importFromDisk() {
      if (!selected || saving) return false;
      try {
        await importMut.mutateAsync({ agent: selected.agent, channel: selected.channel });
        setDraft(null);
        setStatus("idle");
        setError(null);
        setSaved(true);
        return true;
      } catch (e) {
        setSaved(false);
        setStatus("error");
        setError(errorText(e));
        return false;
      }
    },
    async reload() {
      await qc.invalidateQueries({ queryKey: serviceRulesKey });
      resetEditor();
    },
    async keepMine() {
      await qc.invalidateQueries({ queryKey: serviceRulesKey });
      setStatus("idle");
      setError(null);
    },
  };
}
