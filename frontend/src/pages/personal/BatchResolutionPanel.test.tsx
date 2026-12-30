import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import "@/i18n";
import { BatchResolutionView } from "./BatchResolutionPanel";
import type { BatchResolutionViewModel } from "@/hooks/useBatchResolutionViewModel";

vi.mock("@/components/Markdown", () => ({ Markdown: ({ content }: { content: string }) => <div>{content}</div> }));

const owner = [
  { number: 42869, id: "d1", verb: "APROVAR", why: "a correção está revisada", detail: "crítica" },
  { number: 42855, id: "d2", verb: "MARCELO", why: "restaurar banco" },
];
function vm(over: Partial<BatchResolutionViewModel> = {}): BatchResolutionViewModel {
  return {
    status: "ready", enabled: true, running: false, resolver: "", setResolver: vi.fn(), start: vi.fn(),
    applicable: [owner[0]], apply: vi.fn(), answer: vi.fn(), answering: null, error: null, refresh: vi.fn(),
    data: { enabled: true, resolvers: ["porthus", "aramis", "dartan"], pending_items: 13, pending_questions: 4, latest: {
      task_id: "t1", task_number: 43050, state: "settled", resolver: "porthus", requested_by: "user:marcelo",
      created_at: "2026-12-28T22:00:00Z", item_count: 25, question_count: 4, summary: "ForgeAuth é um assunto só.",
      outcome: { status: "completed", owner, skipped: [], unanswered: [],
        applied: [{ number: 42809, id: "d3", verb: "ARQUIVAR", why: "repetição de #42855" }],
        questions: [{ number: 164, id: "q1", verb: "RESPONDER", proposal: "Manter o NO-GO.", open: true }] } } },
    ...over,
  };
}
const open = (model: BatchResolutionViewModel) => render(<MemoryRouter><BatchResolutionView vm={model} /></MemoryRouter>);

describe("BatchResolutionView", () => {
  it("folds a finished batch once nothing in it waits for Marcelo", () => {
    const model = vm();
    const { unmount } = open(model);
    expect(screen.getByText(/^Resultado: /).closest("details")).toHaveAttribute("open");
    unmount();
    const latest = model.data!.latest!;
    open(vm({ applicable: [], data: { ...model.data!, latest: { ...latest, outcome: { ...latest.outcome!, questions: [] } } } }));
    expect(screen.getByText(/^Resultado: .*0 perguntas, 1 aplicadas/).closest("details")).not.toHaveAttribute("open");
  });

  it("starts a batch with the chosen resolver", () => {
    const model = vm();
    open(model);
    expect(screen.getByText("Agora: 13 tarefas e 4 perguntas pendentes.")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox", { name: "Resolvedor" }), { target: { value: "dartan" } });
    expect(model.setResolver).toHaveBeenCalledWith("dartan");
    fireEvent.click(screen.getByRole("button", { name: "Resolver com agente" }));
    expect(model.start).toHaveBeenCalled();
  });

  it("shows what was applied, applies Marcelo's items only after a confirmation, and only proposes answers", () => {
    const model = vm();
    open(model);
    expect(screen.getByText("Lote #43050 de", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("ForgeAuth é um assunto só.")).toBeInTheDocument();
    expect(screen.getByText("Aplicado sozinho (1)")).toBeInTheDocument();
    const forYou = screen.getByText("Para você (2)").parentElement!;
    // A "your decision" item has no button: only a recommendation can be applied.
    expect(within(forYou).getAllByRole("button", { name: "Aplicar recomendação" })).toHaveLength(1);
    fireEvent.click(within(forYou).getByRole("button", { name: "Aplicar recomendação" }));
    expect(model.apply).not.toHaveBeenCalled();
    const list = within(screen.getByRole("dialog")).getByRole("list", { name: "Itens que serão aplicados" });
    expect(within(list).getByText("crítica")).toBeInTheDocument();
    expect(within(list).queryByText(/42855/)).not.toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Aplicar recomendação" }));
    expect(model.apply).toHaveBeenCalledWith([42869]);

    expect(screen.getByText("Manter o NO-GO.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Responder assim" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Responder assim" }));
    expect(model.answer).toHaveBeenCalledWith("q1", "Manter o NO-GO.");
  });

  it("can't start a second batch while one runs, and stays hidden while off with no history", () => {
    const { unmount } = open(vm({ running: true }));
    expect(screen.getByRole("button", { name: "Resolver com agente" })).toBeDisabled();
    unmount();
    const { container } = open(vm({ enabled: false, data: { enabled: false, resolvers: [], pending_items: 3, pending_questions: 0, latest: null } }));
    expect(container).toBeEmptyDOMElement();
  });
});
