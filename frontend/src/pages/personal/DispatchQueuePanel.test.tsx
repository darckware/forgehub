import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import "@/i18n";
import { DispatchQueuePanel } from "./DispatchQueuePanel";

const base = { project_id: null, context_area: null, dispatch_attempts: 0, is_review: false, agent_id: "a", scheduled_at: "2026-12-28T20:00:00Z" };
const data = {
  generated_at: "2026-12-28T20:00:00Z", max_concurrent: 5, free_slots: 4, truncated: false,
  running: [{ ...base, id: "r1", number: 42780, subject: "Correção ECO-066", agent_name: "Porthus", dispatched_at: "2026-12-28T19:51:00Z", deadline_at: "2026-12-28T20:36:00Z", uncertain: false }],
  queue: [
    { ...base, id: "q1", number: 42992, subject: "Verificar autorização #42828", agent_name: "Aramis", position: 1, state: "next", is_review: true },
    { ...base, id: "q2", number: 42872, subject: "ECO-003", agent_name: "Porthus", position: 2, state: "agent_running" },
    { ...base, id: "q3", number: 42950, subject: "Dependente", agent_name: "Aramis", position: 3, state: "blocked", reason: "Task dependencies not satisfied" },
  ],
};
const hook = vi.hoisted(() => ({ value: {} as unknown }));
vi.mock("@/hooks/useDemands", async importOriginal => ({ ...await importOriginal<object>(), useDispatchQueue: () => hook.value }));

function open() {
  return render(<MemoryRouter><DispatchQueuePanel /></MemoryRouter>);
}

describe("DispatchQueuePanel", () => {
  it("shows what runs now and the queue in the backend's order, with why each waits", () => {
    hook.value = { isLoading: false, isError: false, data };
    open();
    expect(screen.getByText("1 em execução de 5 vagas; 4 livre(s).")).toBeInTheDocument();
    const running = screen.getByRole("region", { name: "Executando agora" });
    expect(within(running).getByRole("link", { name: "#42780" })).toHaveAttribute("href", "/demands?message=r1");
    const rows = within(screen.getByRole("region", { name: "Na fila" })).getAllByRole("row").slice(1);
    expect(rows.map(row => within(row).getAllByRole("cell")[0].textContent)).toEqual(["1", "2", "3"]);
    expect(rows[0]).toHaveTextContent("Começa na próxima passada");
    expect(rows[0]).toHaveTextContent("Verificação");
    expect(rows[1]).toHaveTextContent("Aguarda o agente terminar a atual");
    expect(rows[2]).toHaveTextContent("Bloqueada");
    expect(rows[2]).toHaveTextContent("Task dependencies not satisfied");
  });

  it("says so when the queue cannot be loaded", () => {
    hook.value = { isLoading: false, isError: true, data: undefined };
    open();
    expect(screen.getByRole("alert")).toHaveTextContent("Não foi possível carregar a fila de execução.");
  });
});
