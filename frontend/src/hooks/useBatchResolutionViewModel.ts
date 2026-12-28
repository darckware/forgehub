import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiClient } from "@/lib/api";
import { demandKeys } from "@/hooks/useDemands";

/**
 * MSG-080 (2026-12-28, Marcelo: "criar um botão para que um agente especializado resolva as
 * pendências ... análise única em lote"; "aplicar automático os não críticos e perguntas só
 * propõe"). Backend: core/batch_resolution.py, GET|POST /api/v1/demands/batch-resolution.
 *
 * The bot also starts batches by itself; this view model only shows the latest one, starts one on
 * demand, applies the recommendations that stayed with Marcelo and sends a proposed answer.
 */
export type BatchRow = { number: number; id: string; verb?: string; why?: string; detail?: string; applied_by_owner?: boolean };
export type BatchQuestion = { number: number; id: string; verb: string | null; proposal: string | null; open: boolean };
export type BatchOutcome = {
  status: "completed" | "failed"; error?: string;
  applied: BatchRow[]; owner: BatchRow[]; skipped: BatchRow[]; unanswered: BatchRow[]; questions: BatchQuestion[];
};
export type BatchView = {
  task_id: string; task_number: number; state: "queued" | "running" | "settled" | "failed";
  resolver: string | null; requested_by: string | null; created_at: string;
  item_count: number; question_count: number; summary: string | null; outcome: BatchOutcome | null;
};
export type BatchResolutionState = {
  enabled: boolean; resolvers: string[]; pending_items: number; pending_questions: number; latest: BatchView | null;
};

export const batchResolutionKey = [...demandKeys.all, "batch-resolution"] as const;

export type BatchStatus = "loading" | "ready" | "starting" | "applying" | "error";

export interface BatchResolutionViewModel {
  status: BatchStatus;
  data: BatchResolutionState | undefined;
  enabled: boolean;
  running: boolean;
  resolver: string;
  setResolver: (slug: string) => void;
  start: () => void;
  /** Recommendations of the latest batch that Marcelo can still apply with one click. */
  applicable: BatchRow[];
  apply: (numbers: number[]) => void;
  answer: (questionId: string, text: string) => void;
  answering: string | null;
  error: string | null;
  refresh: () => void;
}

function message(error: unknown): string | null {
  if (!error) return null;
  if (error instanceof ApiError) {
    const detail = (error.body as { detail?: { message?: string } | string } | undefined)?.detail;
    if (typeof detail === "string") return detail;
    if (detail?.message) return detail.message;
  }
  return error instanceof Error ? error.message : String(error);
}

export function useBatchResolutionViewModel(): BatchResolutionViewModel {
  const client = useQueryClient();
  const [resolver, setResolver] = useState("");
  const query = useQuery({
    queryKey: batchResolutionKey,
    queryFn: ({ signal }) => apiClient.get<BatchResolutionState>("/api/v1/demands/batch-resolution", { signal }),
    refetchInterval: (q) => {
      const state = q.state.data?.latest?.state;
      return state === "queued" || state === "running" ? 15_000 : 60_000;
    },
  });
  const refreshAll = () => client.invalidateQueries({ queryKey: demandKeys.all });
  const startMutation = useMutation({
    mutationFn: () => apiClient.post<BatchView>("/api/v1/demands/batch-resolution", resolver ? { agent: resolver } : {}),
    onSuccess: refreshAll,
  });
  const applyMutation = useMutation({
    mutationFn: (numbers: number[]) => apiClient.post(`/api/v1/demands/batch-resolution/${query.data?.latest?.task_id}/apply`, { numbers }),
    onSuccess: refreshAll,
  });
  const answerMutation = useMutation({
    mutationFn: ({ id, text }: { id: string; text: string }) => apiClient.post(`/api/v1/operations/questions/${id}:answer`, { answer: text }),
    onSuccess: () => { refreshAll(); client.invalidateQueries({ queryKey: ["operations"] }); },
  });

  const latest = query.data?.latest ?? null;
  const applicable = (latest?.outcome?.owner ?? []).filter(row => row.verb && row.verb !== "MARCELO" && !row.applied_by_owner);
  const status: BatchStatus = query.isLoading ? "loading"
    : startMutation.isPending ? "starting"
    : applyMutation.isPending || answerMutation.isPending ? "applying"
    : query.isError || startMutation.isError || applyMutation.isError || answerMutation.isError ? "error" : "ready";
  return {
    status,
    data: query.data,
    enabled: Boolean(query.data?.enabled),
    running: latest?.state === "queued" || latest?.state === "running",
    resolver,
    setResolver,
    start: () => startMutation.mutate(),
    applicable,
    apply: numbers => applyMutation.mutate(numbers),
    answer: (id, text) => answerMutation.mutate({ id, text }),
    answering: answerMutation.isPending ? answerMutation.variables?.id ?? null : null,
    error: message(startMutation.error ?? applyMutation.error ?? answerMutation.error ?? query.error),
    refresh: () => { void query.refetch(); },
  };
}
