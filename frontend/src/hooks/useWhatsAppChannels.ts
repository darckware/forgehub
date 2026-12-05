/** Hermes WhatsApp channel status, validation, QR pairing, and restart for Maia and Lara.
 * API: `/api/v1/personal/whatsapp-channels`. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { apiClient } from "@/lib/api";

const BASE = "/api/v1/personal/whatsapp-channels";

export const WHATSAPP_AGENTS = ["maia", "lara"] as const;
export const WHATSAPP_CONNECTION_STATES = [
  "connected",
  "connecting",
  "disconnected",
  "logged_out",
  "bridge_down",
] as const;
export const WHATSAPP_PAIRING_STATES = [
  "idle",
  "starting",
  "qr_ready",
  "paired_activating",
  "connected",
  "failed",
  "cancelled",
] as const;

export const whatsAppPairingStatusSchema = z.object({
  state: z.enum(WHATSAPP_PAIRING_STATES),
  qr: z.string().nullable(),
  qr_updated_at: z.string().nullable(),
  started_at: z.string().nullable(),
  finished_at: z.string().nullable(),
  paired_user_id: z.string().nullable(),
  paired_user_name: z.string().nullable(),
  message: z.string().nullable(),
  backup_path: z.string().nullable(),
});

export const whatsAppAgentStatusSchema = z.object({
  agent: z.enum(WHATSAPP_AGENTS),
  label: z.string(),
  bridge_port: z.number(),
  gateway_active: z.boolean(),
  bridge_reachable: z.boolean(),
  connection_state: z.enum(WHATSAPP_CONNECTION_STATES),
  connected: z.boolean(),
  uptime_seconds: z.number().nullable(),
  session_present: z.boolean(),
  account_phone: z.string().nullable(),
  account_name: z.string().nullable(),
  last_log_line: z.string().nullable(),
  last_error: z.string().nullable(),
  pairing: whatsAppPairingStatusSchema,
  checked_at: z.string(),
});

export type WhatsAppAgentSlug = (typeof WHATSAPP_AGENTS)[number];
export type WhatsAppConnectionState = (typeof WHATSAPP_CONNECTION_STATES)[number];
export type WhatsAppPairingState = (typeof WHATSAPP_PAIRING_STATES)[number];
export type WhatsAppAgentStatus = z.infer<typeof whatsAppAgentStatusSchema>;

export const whatsAppChannelsKey = ["personal", "whatsapp-channels"] as const;

const ACTIVE_PAIRING_STATES = new Set<WhatsAppPairingState>([
  "starting",
  "qr_ready",
  "paired_activating",
]);

function patchAgentInList(
  list: WhatsAppAgentStatus[] | undefined,
  updated: WhatsAppAgentStatus,
): WhatsAppAgentStatus[] {
  if (!list) return [updated];
  const exists = list.some((item) => item.agent === updated.agent);
  return exists
    ? list.map((item) => (item.agent === updated.agent ? updated : item))
    : [...list, updated];
}

export function useWhatsAppChannels() {
  return useQuery({
    queryKey: whatsAppChannelsKey,
    queryFn: async () =>
      z.array(whatsAppAgentStatusSchema).parse(await apiClient.get(BASE)),
    refetchInterval: (query) => {
      const items = query.state.data;
      if (items?.some((item) => ACTIVE_PAIRING_STATES.has(item.pairing.state))) {
        return 2000;
      }
      return 30000;
    },
  });
}

export function useValidateWhatsAppChannel() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (agent: WhatsAppAgentSlug) =>
      whatsAppAgentStatusSchema.parse(await apiClient.get(`${BASE}/${agent}`)),
    onSuccess: (updated) => {
      qc.setQueryData<WhatsAppAgentStatus[]>(whatsAppChannelsKey, (prev) =>
        patchAgentInList(prev, updated),
      );
    },
  });
}

export function useStartWhatsAppPairing() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (agent: WhatsAppAgentSlug) =>
      whatsAppAgentStatusSchema.parse(await apiClient.post(`${BASE}/${agent}/pair/start`, {})),
    onSuccess: (updated) => {
      qc.setQueryData<WhatsAppAgentStatus[]>(whatsAppChannelsKey, (prev) =>
        patchAgentInList(prev, updated),
      );
    },
  });
}

export function useCancelWhatsAppPairing() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (agent: WhatsAppAgentSlug) =>
      whatsAppAgentStatusSchema.parse(await apiClient.post(`${BASE}/${agent}/pair/cancel`, {})),
    onSuccess: (updated) => {
      qc.setQueryData<WhatsAppAgentStatus[]>(whatsAppChannelsKey, (prev) =>
        patchAgentInList(prev, updated),
      );
    },
  });
}

export function useRestartWhatsAppChannel() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (agent: WhatsAppAgentSlug) =>
      whatsAppAgentStatusSchema.parse(await apiClient.post(`${BASE}/${agent}/restart`, {})),
    onSuccess: (updated) => {
      qc.setQueryData<WhatsAppAgentStatus[]>(whatsAppChannelsKey, (prev) =>
        patchAgentInList(prev, updated),
      );
      void qc.invalidateQueries({ queryKey: whatsAppChannelsKey });
    },
  });
}
