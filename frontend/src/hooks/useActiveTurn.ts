import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { apiClient } from "@/lib/api";

/**
 * O turno que está rodando agora, perguntado ao servidor em vez de lembrado
 * pelo navegador (2026-08-13, Marcelo: "não posso perder o contexto e o
 * processamento por um erro ou congelamento do frontend").
 *
 * É o `tmux has-session` do chat. O TerminalPane já resolvia isto há tempos:
 * a sessão vive no host, o id é estável, e reconectar re-anexa. Aqui a
 * pergunta é a mesma -- "há algo rodando nesta sessão, e o que já
 * aconteceu?" -- e a resposta vem do backend, então sobrevive a um F5, a um
 * crash da aba e a abrir em outra máquina.
 *
 * Nasceu como um hook para chat e canal (Marcelo: "um helper para os dois
 * chats conversation e channel"); os Canais saíram em 2026-12-11, e só o
 * chat ficou.
 */

const activeTurnStepSchema = z.object({
  id: z.string(),
  name: z.string().nullable().optional(),
  label: z.string().nullable().optional(),
  status: z.string().nullable().optional(),
  /** Qual agente executou este passo. */
  agent_id: z.string().nullable().optional(),
  /** Set on a step a Claude Code subagent ran (the launching tool call's
   * id) -- the main trail leaves those out, like the live stream does. */
  parent_id: z.string().nullable().optional(),
});

const activeTurnSchema = z.object({
  id: z.string(),
  stream_id: z.string(),
  /** O que o usuário pediu. Vem junto porque, enquanto o turno roda, ainda
   * não existe mensagem persistida a que o balão pendente possa se ancorar. */
  prompt: z.string(),
  agent_id: z.string().nullable(),
  steps: z.array(activeTurnStepSchema).default([]),
  live_text: z.string().default(""),
  /** Channel replies are concurrent; keep each agent's partial text apart. */
  live_text_by_agent: z.record(z.string(), z.string()).default({}),
  /** Só o chat pausa no meio esperando um sim/não. Sem isto, quem reconecta
   * durante a pausa não vê o pedido e o turno espera para sempre. */
  pending_approval: z.record(z.string(), z.unknown()).nullable().default(null),
  started_at: z.string(),
  deadline_at: z.string().nullable(),
});

export type ActiveTurn = z.infer<typeof activeTurnSchema>;

const responseSchema = z.object({
  turn: activeTurnSchema.nullable(),
  turns: z.array(activeTurnSchema).optional(),
});

function resourceFor(sessionId: string): string {
  return `/api/v1/chat/sessions/${sessionId}/active-turn`;
}

export const activeTurnKeys = {
  detail: (sessionId: string) => ["active-turn", "chat", sessionId] as const,
};

/** The turns running now in one chat session: one independently stoppable
 * turn per agent, all sharing the same ForgeHub conversation transcript.
 *
 * @param scopeId  id da sessão de chat; `null` desabilita.
 * @param isBusy   se este cliente já está transmitindo o turno. Quando true,
 *                 o polling para: quem tem o stream aberto recebe tudo ao
 *                 vivo. O valor continua sendo buscado uma vez na montagem,
 *                 que é justamente o caso de quem acabou de voltar. */
export function useActiveTurns(scopeId: string | null, isBusy = false) {
  return useQuery({
    queryKey: activeTurnKeys.detail(scopeId ?? ""),
    queryFn: async () => {
      const response = responseSchema.parse(
        await apiClient.get<unknown>(resourceFor(scopeId!))
      );
      return response.turns ?? (response.turn ? [response.turn] : []);
    },
    enabled: Boolean(scopeId),
    refetchInterval: (query) => (!isBusy && query.state.data?.length ? 3_000 : false),
    refetchOnWindowFocus: true,
    staleTime: 0,
  });
}
