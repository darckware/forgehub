import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/api";

const path = "/api/v1/personal/occurrences";
const key = ["personal", "occurrences"];

export interface Occurrence {
  id: string;
  title: string;
  unit: string;
  source_kind: "contact" | "group";
  source_name: string;
  status: "registered" | "following" | "closed";
  demand_id: string | null;
  demand_number: number | null;
  demand_status: string | null;
  reports: { id: string; author: string; details: string; reported_at: string; message_ref: string }[];
}

export function usePersonalOccurrences(filters: { archived: boolean; source: string; unit: string; offset: number }) {
  const query = new URLSearchParams({ archived: String(filters.archived), offset: String(filters.offset) });
  if (filters.source) query.set("source", filters.source);
  if (filters.unit) query.set("unit", filters.unit);
  return useQuery({
    queryKey: [...key, filters],
    refetchInterval: 30_000,
    queryFn: () => apiClient.get<Occurrence[]>(`${path}?${query}`),
  });
}

export function useOccurrenceActions() {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const action = useMutation({
    mutationFn: (data: { ids: string[]; action: "follow" | "close" | "archive" | "restore" | "delete" }) =>
      apiClient.post(`${path}/actions`, data),
    onSuccess: refresh,
  });
  const generate = useMutation({
    mutationFn: ({ id, ...data }: { id: string; instruction: string; agent_id: string; report_id: string }) =>
      apiClient.post(`${path}/${id}:generate-demand`, data),
    onSuccess: async () => {
      await Promise.all([refresh(), client.invalidateQueries({ queryKey: ["demands"] })]);
    },
  });
  return { action, generate };
}
