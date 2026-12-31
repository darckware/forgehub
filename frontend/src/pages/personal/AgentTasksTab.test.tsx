import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import "@/i18n";
import i18n from "@/i18n";
import { apiClient, ApiError } from "@/lib/api";
import type { Demand } from "@/hooks/useDemands";
import { AgentTasksTab } from "./AgentTasksTab";

const mocks = vi.hoisted(() => ({ demands: vi.fn(), queue: vi.fn(), post: vi.fn(), approvals: vi.fn(), questions: vi.fn(), answerQuestion: vi.fn(), cancelQuestion: vi.fn(), questionAnalysis: vi.fn(), bulkCancel: vi.fn(), refetchAnalysis: vi.fn() }));
vi.mock("@/hooks/useDemands", async importOriginal => ({ ...await importOriginal<object>(), useAgentWork: mocks.demands, useDispatchQueue: mocks.queue }));
vi.mock("@/hooks/useAgent", () => ({ useAgents: () => ({ data: [] }), useStreamTelegramImprovePrompt: () => vi.fn() }));
vi.mock("@/hooks/useProject", () => ({ useProjects: () => ({ data: [] }) }));
vi.mock("@/hooks/useTask", () => ({ useTasks: () => ({ data: [] }), useTaskDependencies: () => ({ data: [] }) }));
vi.mock("@/hooks/useGovernance", () => ({
  useGovernedApprovalRequests: mocks.approvals,
  useDecideGovernedApproval: () => ({ reset: vi.fn() }),
}));
vi.mock("@/hooks/useOperationsViewModel", () => ({ QUESTION_BULK_MAX: 50, useQuestionAnalysis: (enabled: boolean) => mocks.questionAnalysis(enabled), useBulkCancelQuestions: () => ({ mutate: mocks.bulkCancel, isPending: false, error: null, reset: vi.fn() }), usePendingQuestions: () => mocks.questions(), useOperationsViewModel: () => ({ questions: mocks.questions(), answerQuestion: { reset: vi.fn(), mutate: mocks.answerQuestion }, cancelQuestion: { reset: vi.fn(), mutate: mocks.cancelQuestion, isPending: false, error: null } }) }));
vi.mock("@/components/Markdown", () => ({ Markdown: ({ content }: { content: string }) => <div>{content}</div> }));

function item(overrides: Partial<Demand> = {}): Demand {
  return {
    id: "work-1", number: 42, subject: "Revisar backup", body: "Verificar a evidência antes de executar",
    from_agent: "Athos", status: "new", origin_type: "task", origin_id: null,
    target_agent_id: "agent-1", requires_approval: true, approval_status: "pending", dispatch_status: null,
    dispatch_attempts: 0, dispatch_error: null, context_area: "Backup", project_id: null, agent_run_id: null,
    matures_at: null, updated_at: "2026-10-20T00:00:00Z", allowed_actions: ["approve", "reject", "archive", "delete"], ...overrides,
  } as Demand;
}

function questionRow(id: string, text: string) {
  return { id, number: Number(id.split("-")[1]), agent_id: "agent-1", agent_name: "Athos", question: text, context: null,
    blocking: true, status: "pending", origin_demand_id: "work-1", created_at: "2026-11-13T00:00:00Z" };
}

const cards = () => screen.getByRole("group", { name: "Resumo das decisões das tarefas" });
const card = (name: string) => within(cards()).getByRole("button", { name: new RegExp(`^${name}`) });

function open(entry = "/personal?tab=agent-work") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[entry]}><AgentTasksTab /></MemoryRouter></QueryClientProvider>);
}

beforeEach(async () => {
  await i18n.changeLanguage("pt-BR");
  mocks.queue.mockReturnValue({ data: undefined });
  mocks.approvals.mockReturnValue({ data: [] }); mocks.questions.mockReturnValue({ data: [] });
  mocks.bulkCancel.mockReset(); mocks.refetchAnalysis.mockReset();
  mocks.questionAnalysis.mockImplementation((enabled: boolean) => ({ data: undefined, isFetching: false, isError: false, refetch: mocks.refetchAnalysis, enabled }));
  mocks.demands.mockReturnValue({ data: { items: [item()], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] }, isLoading: false, isError: false });
  mocks.post.mockReset(); mocks.post.mockResolvedValue({});
  vi.spyOn(apiClient, "post").mockImplementation(mocks.post);
  vi.spyOn(apiClient, "get").mockResolvedValue([]);
});

describe("operator deliberation", () => {
  it("shows quota waiting in the task row and detail without error treatment", () => {
    mocks.demands.mockReturnValue({ data: { items: [item({
      dispatch_status: "waiting_quota", requires_approval: false,
      operator_state: "waiting", execution_wait_reason: "quota", execution_wait_until: null,
      message_labels: ["quota_unavailable"], allowed_actions: [],
    } as Partial<Demand>)], total: 1, page: 1, counts: {}, contexts: [] } });
    open("/personal?tab=agent-work&workTab=tasks&taskView=waiting");
    expect(within(screen.getByRole("table")).getByText("Aguardando reset da cota")).toBeInTheDocument();
    expect(screen.getByText("Horário não informado pelo provedor")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    expect(screen.getAllByText("Aguardando reset da cota")).toHaveLength(2);
    expect(screen.getAllByText("Horário não informado pelo provedor")).toHaveLength(2);
    expect(screen.queryByText("Falha")).not.toBeInTheDocument();
  });
  it("opens incubations on every open one while preserving promotion", () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ origin_type: "incubation" })], total: 1, page: 1, counts: {}, contexts: [] } });
    open(); fireEvent.click(card("Incubação"));
    expect(mocks.demands).toHaveBeenLastCalledWith(expect.objectContaining({ group: "incubation", view: "incubation" }), true);
    expect((screen.getByRole("combobox", { name: "Situação" }) as HTMLSelectElement).value).toBe("incubations");
    expect((screen.getByRole("combobox", { name: "Etapa da incubação" }) as HTMLSelectElement).value).toBe("incubation");
    expect(screen.getByRole("option", { name: "Em tratamento" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "Precisam de atenção" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    expect(screen.getByRole("button", { name: "Transformar em tarefa" })).toBeInTheDocument();
  });
  it("shows and answers the exact blocking question in incubation and Moodle destinations", () => {
    const question = { id: "question-42", number: 42, agent_id: "agent-1", agent_name: "Athos", relay_agent_id: null,
      relay_agent_name: null, question: "Which destination should I use?", context: "Current task", recommendation: null,
      blocking: true, urgent: false, status: "pending", notify_after: "2026-11-09T00:00:00Z", telegram_sent_at: null,
      telegram_error: null, answer: null, answered_at: null, answered_via: null, answered_by: null, reply_demand_id: null,
      origin_demand_id: "work-1", created_at: "2026-11-09T00:00:00Z" };
    mocks.questions.mockReturnValue({ data: [question], isLoading: false, isError: false });
    open("/personal?tab=agent-work&workGroup=incubation&incubationView=decision&questionId=question-42");
    const questionCard = screen.getByText("Which destination should I use?").closest("section");
    expect(questionCard).toHaveAttribute("id", "operator-question-question-42");
    expect(within(questionCard!).getByRole("button", { name: "Responder" })).toBeInTheDocument();
  });
  it("keeps the question answer path visible in Moodle approvals", () => {
    mocks.questions.mockReturnValue({ data: [{ id: "question-43", number: 43, agent_id: "agent-1", agent_name: "Athos",
      question: "Confirm the Moodle scope?", blocking: true, status: "pending", origin_demand_id: "work-1", created_at: "2026-11-09T00:00:00Z" }], isLoading: false, isError: false });
    open("/personal?tab=agent-work&workGroup=moodle&questionId=question-43");
    const questionCard = screen.getByText("Confirm the Moodle scope?").closest("section");
    expect(questionCard).toHaveAttribute("id", "operator-question-question-43");
    const trigger = within(questionCard!).getByRole("button", { name: "Responder" });
    trigger.focus();
    fireEvent.click(trigger);
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(trigger).toHaveFocus();
    fireEvent.click(trigger);
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "Use o ambiente de teste" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Responder" }));
    expect(mocks.answerQuestion).toHaveBeenCalledWith({ id: "question-43", answer: "Use o ambiente de teste" }, expect.anything());
  });
  it("preserves explicit legacy incubation URLs", () => {
    open("/personal?tab=agent-work&workGroup=incubation&incubationView=attention");
    expect(mocks.demands).toHaveBeenLastCalledWith(expect.objectContaining({ group: "incubation", view: "attention" }), true);
    expect((screen.getByRole("combobox", { name: "Etapa da incubação" }) as HTMLSelectElement).value).toBe("attention");
  });
  it("uses readable instructor context labels without changing filter identity", () => {
    mocks.demands.mockReturnValue({ data: { items: [item()], total: 1, page: 1, counts: {}, contexts: [{ project_id: null, area: "instructor:bcaa8b44-418a-493d-a55b-f80aa3dbf79f" }] } });
    open();
    const option = screen.getByRole("option", { name: "Contexto de instrutor" });
    expect(option).toHaveValue("area:instructor:bcaa8b44-418a-493d-a55b-f80aa3dbf79f");
    expect(screen.queryByText(/bcaa8b44/)).not.toBeInTheDocument();
  });
  it("offers the summary cards' situations in the select, with the same names and counts", () => {
    mocks.demands.mockReturnValue({ data: { items: [item()], total: 1, page: 1, page_size: 25, counts: { stuck: 1, approvals_queue: 0, incubation: 1, processing: 7, waiting: 3 }, contexts: [] }, isLoading: false, isError: false });
    open("/demands?tab=agent-work&workTab=tasks&incubationView=decision&incubationSearch=antiga");
    const select = screen.getByRole("combobox", { name: "Situação" });
    expect(within(select).getAllByRole("option").map(option => option.textContent)).toEqual(
      ["Travadas (1)", "Aprovações (0)", "Perguntas (0)", "Incubação (1)", "Em andamento (7)", "Aguardando (3)"]);
    const cards = screen.getByRole("group", { name: "Resumo das decisões das tarefas" });
    expect(within(cards).getByRole("button", { name: /Em andamento/ })).toHaveAttribute("aria-pressed", "true");
    // The card counts every open incubation, so it opens them all, without that tab's old filters.
    fireEvent.click(within(cards).getByRole("button", { name: /Incubação/ }));
    expect(mocks.demands).toHaveBeenLastCalledWith(expect.objectContaining({ group: "incubation", view: "incubation", search: "" }), true);
    expect(select).toHaveValue("incubations");
    fireEvent.change(select, { target: { value: "waiting" } });
    expect(mocks.demands).toHaveBeenLastCalledWith(expect.objectContaining({ group: "tasks", view: "waiting" }), true);
    fireEvent.change(select, { target: { value: "stuck" } });
    expect(mocks.demands).toHaveBeenLastCalledWith(expect.objectContaining({ group: "decisions", view: "stuck" }), true);
    fireEvent.change(select, { target: { value: "answers" } });
    expect(select).toHaveValue("answers");
  });
  it("defaults to task handling", () => {
    open();
    expect(mocks.demands).toHaveBeenLastCalledWith(expect.objectContaining({ view: "processing" }), true);
    expect(screen.getByRole("button", { name: "Analisar todas" })).toBeInTheDocument();
  });
  it("analyzes all pending work beyond page/search/date filters", async () => {
    mocks.post.mockResolvedValue({ id: "job-1", status: "queued", total: 90, processed: 0, applied: 0 });
    open("/personal?tab=agent-work&workAgent=agent-7&workContext=area:Backup&workPage=3&workSearch=backup&workFrom=2026-11-01");
    const button = screen.getByRole("button", { name: "Analisar todas" });
    await waitFor(() => expect(button).toBeEnabled()); fireEvent.click(button);
    await waitFor(() => expect(mocks.post).toHaveBeenCalledWith("/api/v1/demands/agent-work/analyze", { agent_id: "agent-7", context: "area:Backup" }));
    expect(button).toBeDisabled();
  });
  it("recovers running progress and prevents duplicate starts", async () => {
    vi.mocked(apiClient.get).mockImplementation(async url => url.includes("/analysis") ? { id: "job-1", status: "running", total: 90, processed: 26, applied: 8 } : []);
    open(); expect(await screen.findByText(/26 de 90/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analisar todas" })).toBeDisabled();
  });
  it("shows provider failure while keeping approvals available", async () => {
    vi.mocked(apiClient.get).mockImplementation(async url => url.includes("/analysis") ? { id: "job-1", status: "failed", total: 90, processed: 26, applied: 8, error: "Provider unavailable" } : []);
    open(); expect(await screen.findByText("Provider unavailable")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analisar todas" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    expect(screen.getByRole("button", { name: "Aprovar e liberar" })).toBeInTheDocument();
  });
  it("polls the durable job until completion and then releases the action", async () => {
    let polls = 0;
    vi.mocked(apiClient.get).mockImplementation(async url => {
      if (url.endsWith("/analysis")) return { id: "poll-job", status: "running", total: 90, processed: 26, applied: 8 };
      if (url.endsWith("/analysis/poll-job")) return { id: "poll-job", status: ++polls > 1 ? "completed" : "running", total: 90, processed: polls > 1 ? 90 : 26, applied: 8 };
      return [];
    });
    open(); expect(await screen.findByText(/26 de 90/)).toBeInTheDocument();
    expect(await screen.findByText(/Análise concluída em .+ · 90 de 90/, {}, { timeout: 4000 })).toBeInTheDocument();
    expect(polls).toBe(2);
    expect(screen.getByRole("button", { name: "Analisar todas" })).toBeEnabled();
  });
  it("refreshes work after analysis completes and reports an empty scope honestly", async () => {
    const invalidate = vi.spyOn(QueryClient.prototype, "invalidateQueries");
    vi.mocked(apiClient.get).mockImplementation(async url => url.includes("/analysis") ? { id: "empty-job", status: "completed", total: 0, processed: 0, applied: 0 } : []);
    open(); expect(await screen.findByText(/Análise concluída em .+ · 0 de 0/)).toBeInTheDocument();
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith(expect.objectContaining({ queryKey: ["demands"] })));
  });
  it("shows an unavailable analysis service without suppressing operator decisions", async () => {
    vi.mocked(apiClient.get).mockImplementation(async url => { if (url.includes("/analysis")) throw new Error("503"); return []; });
    open(); expect(await screen.findByText(/Não foi possível consultar ou iniciar a análise das tarefas/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analisar todas" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Revisar backup/ })).toBeInTheDocument();
  });
  it("says the task analysis is off and shows the last run only as dated history (2026-11-15)", async () => {
    vi.mocked(apiClient.get).mockImplementation(async url => {
      if (url.endsWith("/triage-settings")) return { enabled: false };
      if (url.includes("/analysis")) return { id: "old", status: "completed", total: 17, processed: 17, applied: 6, created_at: "2026-11-09T14:24:00Z", finished_at: "2026-11-09T14:25:00Z" };
      return [];
    });
    open();
    expect(await screen.findByText(/análise automática das tarefas está desligada/)).toBeInTheDocument();
    expect(screen.getByText(/Última análise das tarefas, em .+: 17 de 17 verificadas · 6 encaminhadas/)).toBeInTheDocument();
    expect(screen.queryByText(/^Análise concluída/)).not.toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Analisar todas" });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);
    // Only the questions are analysed: no request that could only answer 503.
    await waitFor(() => expect(mocks.post).not.toHaveBeenCalledWith("/api/v1/demands/agent-work/analyze", expect.anything()));
  });
  it("does not analyse when nothing is pending in the scope (2026-11-15)", async () => {
    vi.mocked(apiClient.get).mockImplementation(async url => {
      if (url.endsWith("/triage-settings")) return { enabled: true, pending_tasks: 0, pending_questions: 0 };
      if (url.includes("/analysis")) return { id: "old", status: "completed", total: 126, processed: 123, applied: 118, created_at: "2026-11-15T03:59:00Z", finished_at: "2026-11-15T04:00:00Z" };
      return [];
    });
    open();
    expect(await screen.findByText(/Nada pendente para analisar neste escopo/)).toBeInTheDocument();
    expect(screen.getByText(/Última análise das tarefas, em .+: 123 de 126/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analisar todas" })).toBeDisabled();
  });
  it("analyses only the part that has something pending", async () => {
    vi.mocked(apiClient.get).mockImplementation(async url => {
      if (url.endsWith("/triage-settings")) return { enabled: true, pending_tasks: 0, pending_questions: 2 };
      if (url.includes("/analysis")) return null;
      return [];
    });
    open();
    const button = screen.getByRole("button", { name: "Analisar todas" });
    await waitFor(() => expect(button).toBeEnabled()); fireEvent.click(button);
    await waitFor(() => expect(mocks.questionAnalysis).toHaveBeenLastCalledWith(true));
    expect(mocks.post).not.toHaveBeenCalledWith("/api/v1/demands/agent-work/analyze", expect.anything());
  });
  it("retry clears a failed start instead of leaving the error on screen", async () => {
    mocks.post.mockRejectedValueOnce(new Error("503"));
    open();
    const button = screen.getByRole("button", { name: "Analisar todas" });
    await waitFor(() => expect(button).toBeEnabled()); fireEvent.click(button);
    expect(await screen.findByText(/Não foi possível consultar ou iniciar/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Tentar novamente" }));
    await waitFor(() => expect(screen.queryByText(/Não foi possível consultar ou iniciar/)).not.toBeInTheDocument());
  });
  it("presents a readable source and recommendation for waiting work", () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ operator_state: "waiting", display_context: "CoreTI · Atendimento", analysis: { summary: "A execução aguarda capacidade", reason: "Janela indisponível", recommendation: "Aguardar a próxima janela" }, dispatch_status: "failed", requires_approval: false, allowed_actions: ["archive"] } as Partial<Demand>)], total: 1, page: 1, counts: {}, contexts: [] } });
    open(); expect(screen.getByText("CoreTI · Atendimento")).toBeInTheDocument();
    expect(screen.getByText("Aguardar a próxima janela")).toBeInTheDocument();
    expect(screen.getByText("Janela indisponível")).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("Aguardando")).toBeInTheDocument();
  });
  it("does not report zero decisions when their sources cannot load", () => {
    mocks.approvals.mockReturnValue({ isError: true }); mocks.questions.mockReturnValue({ isLoading: true });
    open();
    expect(screen.queryByText("Conclusões para revisar (0)")).not.toBeInTheDocument();
    expect(screen.queryByText("Perguntas para responder (0)")).not.toBeInTheDocument();
  });

  it("links a promoted task by identity regardless of whether it has already left the queue", async () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ origin_type: "incubation" })], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] } });
    open(); fireEvent.click(card("Incubação"));
    fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    fireEvent.click(screen.getByRole("button", { name: "Transformar em tarefa" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Transformar em tarefa" }));
    expect(await screen.findByRole("link", { name: /Ver tarefa #42/ })).toHaveAttribute("href", "/demands?message=work-1");
  });
  it("tells running from queued work, with why it waits, and keeps one pager", () => {
    const work = (id: string, number: number, extra: object) => item({ id, number, subject: `Trabalho ${number}`, requires_approval: false, operator_state: "processing", ...extra } as Partial<Demand>);
    mocks.demands.mockReturnValue({ data: { items: [
      work("a", 1, { dispatch_status: "running", work_state: "running" }),
      work("b", 2, { scheduled_at: "2026-12-29T12:00:00Z", work_state: "queued" }),
      work("c", 3, { scheduled_at: null, work_state: "queued" }),
      work("d", 4, { dispatch_status: "failed", work_state: "failed" }),
    ], total: 30, page: 1, page_size: 25, counts: {}, contexts: [] }, isLoading: false, isError: false });
    mocks.queue.mockReturnValue({ data: { queue: [{ id: "b", state: "agent_running", until: null }], running: [{ id: "a", dispatched_at: "2026-12-29T12:00:00Z" }], truncated: false } });
    open();
    const row = (number: number) => screen.getByRole("button", { name: new RegExp(`Trabalho ${number}`) }).closest("tr")!;
    expect(row(1)).toHaveTextContent(/Executando.*29\/12\/2026/);
    expect(row(2)).toHaveTextContent("Na filaAguarda o agente terminar a atual");
    expect(row(3)).toHaveTextContent("Sem data para rodar");
    expect(row(4)).toHaveTextContent("Em tratamento");
    expect(screen.queryByText("Linhas por página")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Próxima" })).toBeEnabled();
  });
  it("filters every source of Aprovações and says how many were left out (MSG-086)", async () => {
    const proposal = (number: number, summary: string, extra: object) => ({ request_id: `r-${number}`, message_id: `m-${number}`, number, summary,
      operation: "core_user_update_users", environment: "prod", host: "moodle.test", params: {}, destructive: false, params_hash: "h",
      message_updated_at: "2026-12-01T00:00:00Z", expires_at: "2026-12-31T00:00:00Z", created_at: "2026-12-10T12:00:00Z", ...extra });
    vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => url === "/api/v1/personal/moodle-approvals"
      ? { items: [proposal(71, "Trocar turma da Ana", { context_area: "Moodle" }), proposal(72, "Reativar Bruno", { context_area: "Escola" })], activity: [] } : []);
    mocks.approvals.mockReturnValue({ data: [{ id: "req-1", target_type: "project_task", target_id: "task-1", requested_by_type: "agent",
      requested_by_id: "agent-9", requested_by_name: "Athos", created_at: "2026-11-13T00:00:00Z" }] });
    mocks.demands.mockImplementation((filters: { search?: string; context?: string }) => {
      const filtered = Boolean(filters.search) || (filters.context ?? "all") !== "all";
      return { data: { items: filtered ? [] : [item()], total: filtered ? 0 : 1, page: 1, page_size: 25, counts: { approvals_queue: filtered ? 0 : 1 },
        contexts: filtered ? [] : [{ project_id: null, area: "Backup" }] }, isLoading: false, isError: false };
    });
    open("/demands?tab=agent-work&workTab=approvals");
    await screen.findByText("Aprovações Moodle (2)");
    expect(screen.queryByRole("button", { name: "Limpar filtros" })).not.toBeInTheDocument();
    const context = screen.getByRole("combobox", { name: "Projeto ou área" });
    expect(within(context).getAllByRole("option").map(option => option.textContent)).toEqual(
      ["Todos os projetos e áreas", "Backup", "Moodle", "Escola", "Sem projeto ou área"]);
    fireEvent.click(screen.getByRole("checkbox", { name: /71/ })); fireEvent.click(screen.getByRole("checkbox", { name: /72/ }));
    expect(screen.getByRole("button", { name: "Aprovar selecionadas (2)" })).toBeInTheDocument();

    fireEvent.change(screen.getByRole("textbox", { name: "Buscar número, assunto ou conteúdo" }), { target: { value: "ana" } });
    expect(await screen.findByText("Mostrando 1 de 4 aprovações; as outras estão fora deste filtro.")).toBeInTheDocument();
    expect(mocks.demands).toHaveBeenLastCalledWith(expect.objectContaining({ view: "approvals_queue", search: "ana" }), true);
    expect(screen.getByText("Aprovações Moodle (1)")).toBeInTheDocument();
    expect(screen.queryByText(/Reativar Bruno/)).not.toBeInTheDocument();
    // A ticked proposal the filter hides can't go in a batch.
    expect(screen.queryByRole("button", { name: /Aprovar selecionadas/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Aprovação da conclusão da tarefa: /)).not.toBeInTheDocument();
    expect(card("Aprovações")).toHaveTextContent("Aprovações4");

    fireEvent.change(screen.getByRole("textbox", { name: "Buscar número, assunto ou conteúdo" }), { target: { value: "nada" } });
    expect(await screen.findByText("Nenhuma das 4 aprovações pendentes está neste filtro.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Limpar filtros" }));
    expect(await screen.findByText("Aprovações Moodle (2)")).toBeInTheDocument();
    fireEvent.change(context, { target: { value: "area:Escola" } });
    expect(await screen.findByText("Aprovações Moodle (1)")).toBeInTheDocument();
    expect(screen.getByText(/Reativar Bruno/)).toBeInTheDocument();
  });
  it("still says a filter is on when the approvals queue fails to load", () => {
    mocks.demands.mockReturnValue({ data: undefined, isLoading: false, isError: true });
    mocks.approvals.mockReturnValue({ data: [{ id: "req-1", target_type: "project_task", target_id: "task-1", requested_by_name: "Athos", created_at: "2026-11-13T00:00:00Z" }] });
    open("/demands?tab=agent-work&workTab=approvals&approvalsSearch=nada");
    expect(screen.getByText("Filtro ligado: algumas aprovações podem não aparecer.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Limpar filtros" })).toBeInTheDocument();
  });
  it("separates tasks, decisions, incubations, approvals and answers, one card each", async () => {
    vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => url === "/api/v1/personal/moodle-approvals" ? { items: [{}, {}], activity: [] } : []);
    mocks.demands.mockReturnValue({ data: { items: [item()], total: 3, page: 1, page_size: 25, counts: { stuck: 4, approvals_queue: 3 }, contexts: [] }, isLoading: false, isError: false });
    mocks.approvals.mockReturnValue({ data: [{ id: "req-1", target_type: "project_task", target_id: "task-1", requested_by_name: "Athos", created_at: "2026-11-13T00:00:00Z" },
      { id: "req-2", target_type: "project_plan", target_id: "plan-1", requested_by_name: "Athos", created_at: "2026-11-13T00:00:00Z" }] });
    mocks.questions.mockReturnValue({ data: [questionRow("question-1", "Which format?")], isLoading: false, isError: false });
    open();
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analisar todas" })).toBeInTheDocument();
    // Aprovações = queue 3 + Moodle 2 + project_task approvals 1 (missions: not admin).
    await waitFor(() => expect(within(cards()).getAllByRole("button").map(entry => entry.textContent)).toEqual(["Travadas4", "Aprovações6", "Perguntas1", "Incubação0", "Em andamento0", "Aguardando0"]));
    expect(card("Em andamento")).toHaveAttribute("aria-pressed", "true");
    const taskView = screen.getByRole("combobox", { name: "Situação" }) as HTMLSelectElement;
    expect(taskView.value).toBe("running");
    expect(within(taskView).queryByRole("option", { name: /Sua decisão/ })).not.toBeInTheDocument();
    // Closed work is not this screen's concern (2026-11-19): no Resolvidas/Arquivadas views.
    expect(within(taskView).queryByRole("option", { name: /Resolvidas|Arquivadas/ })).not.toBeInTheDocument();
    expect(mocks.demands).toHaveBeenCalledWith({ group: "decisions", view: "stuck", page: 1, page_size: 1 }, true);
    expect(mocks.demands).toHaveBeenCalledWith(expect.objectContaining({ group: "tasks", view: "processing" }), true);
    expect(screen.queryByText("Which format?")).not.toBeInTheDocument();
    expect(mocks.demands).toHaveBeenCalledWith({ group: "tasks", view: "approvals_queue", page: 1, page_size: 1 }, true);

    fireEvent.click(card("Travadas"));
    expect(card("Travadas")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("combobox", { name: "Situação" })).toHaveValue("stuck");
    expect(mocks.demands).toHaveBeenLastCalledWith(expect.objectContaining({ group: "decisions", view: "stuck" }), true);

    fireEvent.click(card("Aprovações"));
    expect(mocks.demands).toHaveBeenLastCalledWith(expect.objectContaining({ group: "tasks", view: "approvals_queue", search: "", context: "all", page: 1, page_size: 25 }), true);
    expect(screen.getByText("Tarefas aguardando sua autorização (3)")).toBeInTheDocument();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("Aprovações Moodle (2)")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Aprovações Moodle" })).toBeInTheDocument();
    expect(screen.getByText(/Aprovação da conclusão da tarefa: /)).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Situação" })).toHaveValue("approvals");

    fireEvent.click(card("Perguntas"));
    expect(screen.getByText("Which format?")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it.each([
    ["/personal?tab=agent-work", "Em andamento"],
    ["/personal?tab=agent-work&workGroup=moodle", "Aprovações"],
    ["/personal?tab=agent-work&workGroup=incubation", "Incubação"],
    ["/personal?tab=agent-work&workView=incubation", "Incubação"],
    ["/personal?tab=agent-work&workView=decision", "Travadas"],
    ["/personal?tab=agent-work&workTab=decisions", "Travadas"],
    ["/personal?tab=agent-work&workTab=approvals", "Aprovações"],
    ["/personal?tab=agent-work&workTab=answers", "Perguntas"],
    ["/personal?tab=agent-work&workGroup=tasks&questionId=question-1", "Perguntas"],
  ])("opens %s on the %s card", (entry, tab) => {
    open(entry);
    expect(within(cards()).getByRole("button", { pressed: true }).textContent).toMatch(new RegExp(`^${tab}`));
  });

  it("archives a question without an answer only after confirmation", async () => {
    mocks.questions.mockReturnValue({ data: [questionRow("question-7", "Still needed?")], isLoading: false, isError: false });
    open("/personal?tab=agent-work&workTab=answers");
    fireEvent.click(screen.getByRole("button", { name: "Arquivar pergunta #7" }));
    expect(mocks.cancelQuestion).not.toHaveBeenCalled();
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/nenhuma resposta virá/)).toBeInTheDocument();
    const confirm = within(dialog).getByRole("button", { name: "Arquivar" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByRole("textbox", { name: /Motivo/ }), { target: { value: "  ok " } });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByRole("textbox", { name: /Motivo/ }), { target: { value: "  Já resolvido por outra via. " } });
    fireEvent.click(confirm);
    expect(mocks.cancelQuestion).toHaveBeenCalledWith({ id: "question-7", reason: "Já resolvido por outra via." }, expect.anything());
  });

  it("lists non-blocking questions too, after the blocking ones", () => {
    mocks.questions.mockReturnValue({ data: [
      { ...questionRow("question-3", "Old non-blocking?"), blocking: false, created_at: "2026-10-04T00:00:00Z" },
      questionRow("question-5", "Blocking now?"),
      { ...questionRow("question-4", "Answered already"), status: "answered" },
    ], isLoading: false, isError: false });
    open("/personal?tab=agent-work&workTab=answers");
    expect(card("Perguntas ?2")).toBeInTheDocument();
    const titles = screen.getAllByRole("heading", { level: 3 }).map(h => h.textContent ?? "").filter(text => text.includes("#"));
    expect(titles[0]).toMatch(/^Pergunta bloqueante #5/);
    expect(titles[1]).toMatch(/^Pergunta #3/);
    expect(screen.queryByText("Answered already")).not.toBeInTheDocument();
  });

  it("opens a question link on Perguntas with that card focused", () => {
    mocks.questions.mockReturnValue({ data: [questionRow("question-9", "Which host?")], isLoading: false, isError: false });
    open("/personal?tab=agent-work&workTab=answers&questionId=question-9");
    expect(card("Perguntas ?1")).toHaveAttribute("aria-pressed", "true");
    expect(document.getElementById("operator-question-question-9")).toHaveFocus();
  });

  it("explains a protected task instead of offering delete", () => {
    mocks.demands.mockReturnValue({ data: { items: [item({
      allowed_actions: ["archive"], blocked_actions: { delete: "execution_check_evidence" },
    } as Partial<Demand>)], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] } });
    open();
    fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    expect(screen.queryByRole("button", {name: "Excluir"})).toBeNull();
    expect(screen.getByText(/Faz parte de uma verificação de falha/)).toBeVisible();
  });

  it("translates a deletion refusal when a check is linked after opening the task", async () => {
    vi.spyOn(apiClient, "delete").mockRejectedValueOnce(new ApiError("Request failed with status 409", 409, {
      detail: {code: "EXECUTION_CHECK_EVIDENCE", message: "Protected", number: 42},
    }));
    open();
    fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    fireEvent.click(screen.getByRole("button", { name: "Excluir" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Excluir" }));
    expect(await dialog.findByText(/Faz parte de uma verificação de falha/)).toBeVisible();
  });

  it("says on screen why archive is unavailable", () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ dispatch_status: "failed", dispatch_error: "Dispatch outcome is uncertain", agent_run_id: "run-1",
      allowed_actions: ["reconcile"], blocked_actions: { archive: "reconciliation_required", delete: "reconciliation_required" } } as Partial<Demand>)], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] } });
    open();
    expect(screen.getByRole("button", { name: "Arquivar tarefa #42" })).toBeDisabled();
    expect(screen.getAllByText(/O resultado da última execução é incerto/).length).toBeGreaterThan(0);
  });

  it("shows why a task is stuck and explains it with Analisar (2026-11-19)", async () => {
    const stuckItem = item({ dispatch_status: "failed", dispatch_error: "Dispatch outcome is uncertain", agent_run_id: "run-1", requires_approval: false,
      allowed_actions: ["reconcile", "confirm_inactive"], blocked_actions: { archive: "reconciliation_required" },
      stuck: { reason: "uncertain_run", since: "2026-11-19T10:00:00Z", held: 2 } } as Partial<Demand>);
    mocks.demands.mockReturnValue({ data: { items: [stuckItem], total: 1, page: 1, page_size: 25, counts: { stuck: 1 }, contexts: [] } });
    vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => url === "/api/v1/demands/work-1/brief" ? {
      id: "work-1", number: 42,
      about: { subject: "Revisar backup", summary: "Verificar a evidência", requested_by: "Athos", executor: "Porthus", context: "Backup", working_path: "/root/project/x", origin_type: "task", created_at: "2026-11-18T10:00:00Z" },
      stuck: { reason: "uncertain_run", since: "2026-11-19T10:00:00Z", held: 2 }, held_by: null,
      history: { attempts: 1, retry_limit: 3, last_error: null, last_result: null, replies: [], mentioned_by: [], consolidated_into: null,
        checks: [{ id: "c-1", number: 50, subject: "Checagem", status: "new", dispatch_status: "completed", verdict: "partial" }] },
      options: [{ action: "reconcile", recommended: true }, { action: "confirm_inactive", recommended: false }],
      blocked: { archive: "reconciliation_required" }, thread: [], elsewhere: null, item: stuckItem,
    } : []);
    open("/personal?tab=agent-work&workTab=decisions");
    expect(screen.getAllByText("Execução incerta").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Analisar tarefa #42" }));
    const panel = await screen.findByRole("region", { name: "Analisar" });
    await within(panel).findByText(/2 tarefa\(s\) desse agente esperam atrás dela/);
    expect(within(panel).getByText("Verificar a evidência")).toBeInTheDocument();
    expect(within(panel).getByText("Origem parcial")).toBeInTheDocument();
    expect(within(panel).getByText(/Pergunta de novo ao executor/)).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: /★ Reconciliar execução/ }));
    expect(within(screen.getByRole("dialog")).getByText("#42 · Revisar backup")).toBeInTheDocument();
  });

  it("shows the thread, continues only what is missing and searches other agents (phases 2 and 3)", async () => {
    const failedItem = item({ dispatch_status: "failed", dispatch_error: "The agent run ended as 'failed'.", requires_approval: false,
      allowed_actions: ["continue", "done_by", "close_delivered", "archive"], blocked_actions: {},
      stuck: { reason: "failure_unresolved", since: "2026-11-19T10:00:00Z" } } as Partial<Demand>);
    mocks.demands.mockReturnValue({ data: { items: [failedItem], total: 1, page: 1, page_size: 25, counts: { stuck: 1 }, contexts: [] } });
    const base = {
      id: "work-1", number: 42,
      about: { subject: "Revisar backup", summary: "Verificar", requested_by: "Athos", executor: "Porthus", context: null, working_path: null, origin_type: "task", created_at: "2026-11-18T10:00:00Z" },
      stuck: { reason: "failure_unresolved", since: "2026-11-19T10:00:00Z" }, held_by: null,
      history: { attempts: 1, retry_limit: 3, last_error: null, last_result: null, replies: [], mentioned_by: [], consolidated_into: null, checks: [] },
      options: [{ action: "continue", recommended: true }, { action: "done_by", recommended: false }, { action: "close_delivered", recommended: false }],
      blocked: {}, item: failedItem,
      thread: [
        { id: "work-1", number: 42, subject: "Revisar backup", role: "original", status: "new", dispatch_status: "failed", current: true, verdict: null, created_at: null, decision_reason: null },
        { id: "c-1", number: 50, subject: "Checagem de #42", role: "check", status: "new", dispatch_status: "completed", current: false, verdict: "partial", created_at: null, decision_reason: null },
      ],
      elsewhere: null,
    };
    vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => url === "/api/v1/demands/work-1/brief" ? base : []);
    const search = vi.spyOn(apiClient, "post").mockImplementation(async (url: string) => url.endsWith("/brief/elsewhere") ? {
      status: "done_elsewhere", summary: "Feito na #60", stale: false, checked_at: "2026-11-19T12:00:00Z", requested_by: "marcelo",
      matches: [{ id: "o-1", number: 60, subject: "Backup", quote: "Backup verificado e restaurado com sucesso", explains: "fez" }], candidates: [] } : {});
    open("/personal?tab=agent-work&workTab=decisions");
    fireEvent.click(screen.getByRole("button", { name: "Analisar tarefa #42" }));
    const panel = await screen.findByRole("region", { name: "Analisar" });
    expect(await within(panel).findByText("O fio")).toBeInTheDocument();
    expect(within(panel).getByText("Origem parcial")).toBeInTheDocument();
    expect(within(panel).getByText(/Procura nas tarefas concluídas/)).toBeInTheDocument();

    fireEvent.click(within(panel).getByRole("button", { name: "Procurar em outros agentes" }));
    await waitFor(() => expect(search).toHaveBeenCalledWith("/api/v1/demands/work-1/brief/elsewhere", {}));

    fireEvent.click(within(panel).getByRole("button", { name: /★ Criar continuação/ }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByRole("button", { name: "Criar continuação" })).toBeDisabled();
    fireEvent.change(dialog.getByRole("textbox"), { target: { value: "Falta restaurar o banco" } });
    fireEvent.click(dialog.getByRole("button", { name: "Criar continuação" }));
    await waitFor(() => expect(search).toHaveBeenCalledWith("/api/v1/demands/work-1/decision", expect.objectContaining({ action: "continue", reason: "Falta restaurar o banco" })));
  });

  it("asks which task did the work before closing as done by it", async () => {
    const failedItem = item({ dispatch_status: "failed", requires_approval: false, allowed_actions: ["done_by"], blocked_actions: {} } as Partial<Demand>);
    mocks.demands.mockReturnValue({ data: { items: [failedItem], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] } });
    open("/personal?tab=agent-work&workTab=decisions");
    fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    fireEvent.click(screen.getByRole("button", { name: "Feito por outra tarefa" }));
    const dialog = within(screen.getByRole("dialog"));
    const confirm = dialog.getByRole("button", { name: "Feito por outra tarefa" });
    expect(confirm).toBeDisabled();
    fireEvent.change(dialog.getByPlaceholderText("#"), { target: { value: "#60" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(mocks.post).toHaveBeenCalledWith("/api/v1/demands/work-1/decision", expect.objectContaining({ action: "done_by", related_number: 60 })));
  });

  it("offers archive on the task row before opening its details", async () => {
    open();
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar mensagem #42" }));
    fireEvent.click(screen.getByRole("button", { name: "Arquivar tarefa #42" }));
    expect(mocks.post).not.toHaveBeenCalled();
    const dialog = within(screen.getByRole("dialog"));
    // No silent archive (2026-11-19): the reason is required.
    expect(dialog.getByRole("button", { name: "Arquivar" })).toBeDisabled();
    fireEvent.change(dialog.getByRole("textbox"), { target: { value: "Feito em #50" } });
    fireEvent.click(dialog.getByRole("button", { name: "Arquivar" }));
    await waitFor(() => expect(mocks.post).toHaveBeenCalledWith("/api/v1/demands/work-1/decision", expect.objectContaining({ action: "archive", reason: "Feito em #50" })));
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "Selecionar mensagem #42" })).not.toBeChecked());
  });

  it("calls incubation promotion Transformar em tarefa and explains that it queues work", () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ origin_type: "incubation" })], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] } });
    open();
    fireEvent.click(card("Incubação"));
    fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    fireEvent.click(screen.getByRole("button", { name: "Transformar em tarefa" }));
    expect(within(screen.getByRole("dialog")).getByText(/entrará na fila/)).toBeInTheDocument();
  });
  it("shows pending work and excludes archived history from attention", () => {
    // The server returns only the selected lifecycle view.
    open();
    expect(within(screen.getByRole("table")).getByText("Aguardando sua decisão")).toBeInTheDocument();
    expect(screen.queryByText("Histórico antigo")).not.toBeInTheDocument();
  });

  it("requires confirmation before releasing the selected content", async () => {
    open("/personal?tab=agent-work&workTab=decisions"); fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    fireEvent.click(screen.getByRole("button", { name: "Aprovar e liberar" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/autorizando o conteúdo atual/)).toBeInTheDocument();
    expect(mocks.post).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Aprovar e liberar" }));
    await waitFor(() => expect(mocks.post).toHaveBeenCalledWith("/api/v1/demands/work-1/decision", expect.objectContaining({ action: "approve", expected_updated_at: "2026-10-20T00:00:00Z" })));
  });

  it("cancels a correction decision without changing or dispatching the task", () => {
    open("/personal?tab=agent-work&workTab=decisions");
    fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    fireEvent.click(screen.getByRole("button", { name: "Aprovar e liberar" }));
    const dialog = screen.getByRole("dialog");
    expect(mocks.post).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Revisar backup/ })).toBeInTheDocument();
    expect(mocks.post).not.toHaveBeenCalled();
  });

  it("requires a reason when rejecting and preserves it on failure", async () => {
    mocks.post.mockRejectedValue(new Error("Conflito: a tarefa mudou"));
    open(); fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    fireEvent.click(screen.getByRole("button", { name: "Reprovar" }));
    const dialog = screen.getByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Reprovar" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Motivo ou comentário"), { target: { value: "Falta evidência de restauração" } });
    fireEvent.click(confirm);
    await screen.findByText("Conflito: a tarefa mudou");
    expect(within(dialog).getByLabelText("Motivo ou comentário")).toHaveValue("Falta evidência de restauração");
  });

  it("does not offer deletion or retries for uncertain execution", () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ dispatch_status: "failed", dispatch_error: "Dispatch outcome is uncertain", agent_run_id: "known-run", allowed_actions: ["reconcile", "archive"] } as Partial<Demand>)], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] } });
    open(); fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    expect(screen.getByRole("button", { name: "Reconciliar execução" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Excluir" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tentar novamente" })).not.toBeInTheDocument();
  });

  it("confirms an uncertain run inactive only with evidence and the run identifier typed back", async () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ dispatch_status: "failed", dispatch_error: "Dispatch outcome is uncertain", agent_run_id: "run-7", allowed_actions: ["reconcile", "record_investigation", "confirm_inactive"] } as Partial<Demand>)], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] } });
    open(); fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    fireEvent.click(screen.getByRole("button", { name: "Confirmar execução inativa" }));
    const dialog = screen.getByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Confirmar execução inativa" });
    fireEvent.change(within(dialog).getByLabelText("Motivo ou comentário"), { target: { value: "Processo ausente no host" } });
    fireEvent.change(within(dialog).getByLabelText("Referência da evidência"), { target: { value: "ps aux 11:40" } });
    const typed = within(dialog).getByLabelText(/Digite o identificador/);
    fireEvent.change(typed, { target: { value: "run-8" } });
    expect(confirm).toBeDisabled();
    fireEvent.change(typed, { target: { value: "run-7" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(mocks.post).toHaveBeenCalledWith("/api/v1/demands/work-1/decision", expect.objectContaining({ action: "confirm_inactive", confirmation: "run-7", evidence_ref: "ps aux 11:40" })));
  });

  it("offers an explicit authorization after the retry budget is exhausted", () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ dispatch_status: "failed", dispatch_error: "Known failure", dispatch_attempts: 3, retry_limit: 3, allowed_actions: ["authorize_retry", "archive", "delete"] } as Partial<Demand>)], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] } });
    open(); fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    expect(screen.getByRole("button", { name: "Autorizar nova tentativa" })).toBeInTheDocument();
  });
  it("requires the exact prior run and evidence before reviewing a quota continuation", async () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ dispatch_status: "waiting_quota", agent_run_id: "quota-run-42", requires_approval: false, allowed_actions: ["authorize_retry"] } as Partial<Demand>)], total: 1, page: 1, counts: {}, contexts: [] } });
    open(); fireEvent.click(screen.getByRole("button", { name: /Revisar backup/ }));
    fireEvent.click(screen.getByRole("button", { name: "Revisar retomada após cota" }));
    const dialog = screen.getByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Revisar retomada após cota" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Referência da evidência"), { target: { value: "audit:effects-reviewed" } });
    fireEvent.change(within(dialog).getByLabelText("Motivo ou comentário"), { target: { value: "Efeitos conferidos" } });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText(/quota-run-42/), { target: { value: "quota-run-42" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(mocks.post).toHaveBeenCalledWith("/api/v1/demands/work-1/decision", expect.objectContaining({ action: "authorize_retry", confirmation: "quota-run-42", evidence_ref: "audit:effects-reviewed" })));
  });

  it("exposes server filters and confirms only the selected page items", async () => {
    mocks.post.mockResolvedValue({ results: [{ id: "work-1", status: "blocked", detail: "Execution active" }] });
    open();
    expect(screen.getByLabelText("Agente responsável")).toBeInTheDocument();
    expect(screen.getByLabelText("Criadas a partir de")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar página" }));
    fireEvent.click(screen.getByRole("button", { name: "Arquivar selecionadas (1)" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByRole("button", { name: "Arquivar selecionadas (1)" })).toBeDisabled();
    fireEvent.change(dialog.getByRole("textbox"), { target: { value: "Obsoletas" } });
    fireEvent.click(dialog.getByRole("button", { name: "Arquivar selecionadas (1)" }));
    await screen.findByText(/Execution active/);
    expect(mocks.post).toHaveBeenCalledWith("/api/v1/demands/agent-work/bulk", expect.objectContaining({ action: "archive", reason: "Obsoletas", items: [{ id: "work-1", updated_at: "2026-10-20T00:00:00Z" }] }));
  });
});

describe("Respostas: one analysis for everything, selection and bulk archive (2026-11-14)", () => {
  const rows = [
    { ...questionRow("question-51", "Ainda preciso disso?"), blocking: false },
    { ...questionRow("question-52", "Qual destino uso?"), blocking: true },
    { ...questionRow("question-53", "Posso seguir?"), blocking: false },
  ];
  const analysis = { analyzed_at: "2026-11-14T00:00:00Z", stale_days: 14, total: 3, archive: 2, answer: 1, items: [
    { question_id: "question-51", number: 51, recommendation: "archive", reason_code: "stale", reason: "", days_idle: 40 },
    { question_id: "question-52", number: 52, recommendation: "answer", reason_code: "blocking", reason: "", days_idle: 1 },
    { question_id: "question-53", number: 53, recommendation: "archive", reason_code: "origin_completed", reason: "", days_idle: 2 },
  ] };
  beforeEach(() => {
    mocks.questions.mockReturnValue({ data: rows, isLoading: false, isError: false });
    mocks.questionAnalysis.mockImplementation((enabled: boolean) => ({ data: enabled ? analysis : undefined, isFetching: false, isError: false, refetch: mocks.refetchAnalysis }));
    vi.mocked(apiClient.get).mockImplementation(async url => url.includes("/analysis") ? null : []);
  });

  it("runs the message triage and the question analysis together and reports both", async () => {
    open("/personal?tab=agent-work&workTab=answers");
    expect(screen.getByText(/classifica cada pergunta pendente/)).toBeInTheDocument();
    expect(screen.queryByText("Sugerida para arquivar")).not.toBeInTheDocument();
    mocks.post.mockResolvedValue({ id: "run-1", status: "completed", processed: 17, total: 17, applied: 6 });
    const analyze = screen.getByRole("button", { name: "Analisar todas" });
    await waitFor(() => expect(analyze).toBeEnabled()); fireEvent.click(analyze);
    await waitFor(() => expect(mocks.post).toHaveBeenCalledWith("/api/v1/demands/agent-work/analyze", {}));
    expect(mocks.questionAnalysis).toHaveBeenLastCalledWith(true);
    expect(await screen.findByText(/17 de 17 verificadas · 6 encaminhadas · 3 perguntas analisadas · 2 sugeridas para arquivar/)).toBeInTheDocument();
    expect(screen.getAllByText("Sugerida para arquivar")).toHaveLength(2);
    expect(screen.getByText(/parada há mais de 14 dias/)).toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox", { name: "Filtrar perguntas" }), { target: { value: "answer" } });
    expect(screen.getByText("Qual destino uso?")).toBeInTheDocument();
    expect(screen.queryByText("Posso seguir?")).not.toBeInTheDocument();
  });

  it("selects the suggested ones and archives them with one reason after confirming", async () => {
    open("/personal?tab=agent-work&workTab=answers");
    const analyze = screen.getByRole("button", { name: "Analisar todas" });
    await waitFor(() => expect(analyze).toBeEnabled()); fireEvent.click(analyze);
    fireEvent.click(await screen.findByRole("button", { name: "Selecionar sugeridas para arquivar (2)" }));
    expect(screen.getByRole("checkbox", { name: "Selecionar pergunta #51" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Selecionar pergunta #52" })).not.toBeChecked();
    expect(mocks.bulkCancel).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Arquivar selecionadas (2)" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/Cada pergunta de um agente ativo cria uma tarefa no Messages com o motivo abaixo: até 2 tarefas, ou seja, até 2 execuções de agente/)).toBeInTheDocument();
    const confirm = within(dialog).getByRole("button", { name: "Arquivar selecionadas (2)" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "ab" } });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "  Já resolvidas  " } });
    fireEvent.click(confirm);
    expect(mocks.bulkCancel).toHaveBeenCalledWith({ ids: ["question-51", "question-53"], reason: "Já resolvidas" }, expect.anything());
    const onSuccess = mocks.bulkCancel.mock.calls[0][1].onSuccess;
    await act(async () => onSuccess({ cancelled: 1, results: [
      { id: "question-51", number: 51, status: "cancelled", detail: null, reply_demand_id: "d-1" },
      { id: "question-53", number: 53, status: "already_closed", detail: "x", reply_demand_id: null }] }));
    expect(screen.getByText("1 de 2 arquivadas")).toBeInTheDocument();
    expect(screen.getByText(/#53 · já estava encerrada/)).toBeInTheDocument();
  });

  it("never keeps a question hidden by the filter in the selection", async () => {
    open("/personal?tab=agent-work&workTab=answers");
    const analyze = screen.getByRole("button", { name: "Analisar todas" });
    await waitFor(() => expect(analyze).toBeEnabled()); fireEvent.click(analyze);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Selecionar todas" }));
    expect(screen.getByRole("button", { name: "Arquivar selecionadas (3)" })).toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox", { name: "Filtrar perguntas" }), { target: { value: "archive" } });
    fireEvent.click(screen.getByRole("button", { name: "Arquivar selecionadas (2)" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByText(/Qual destino uso/)).not.toBeInTheDocument();
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "Encerradas" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Arquivar selecionadas (2)" }));
    expect(mocks.bulkCancel).toHaveBeenCalledWith({ ids: ["question-51", "question-53"], reason: "Encerradas" }, expect.anything());
    // Back to all: the hidden one did not come back ticked.
    fireEvent.change(screen.getByRole("combobox", { name: "Filtrar perguntas" }), { target: { value: "all" } });
    expect(screen.getByRole("checkbox", { name: "Selecionar pergunta #52" })).not.toBeChecked();
  });

  it("selects every card manually without any analysis", () => {
    open("/personal?tab=agent-work&workTab=answers");
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar todas" }));
    expect(screen.getByRole("button", { name: "Arquivar selecionadas (3)" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar pergunta #52" }));
    expect(screen.getByRole("button", { name: "Arquivar selecionadas (2)" })).toBeInTheDocument();
  });
});

describe("Decisões: the row opens under itself and bulk follows each task's buttons (29/12/2026)", () => {
  it("toggles the task under its row and offers only the actions every selected task allows", async () => {
    mocks.demands.mockReturnValue({ data: { items: [item({ allowed_actions: ["approve", "reject", "archive"] } as Partial<Demand>)], total: 1, page: 1, page_size: 25, counts: {}, contexts: [] }, isLoading: false, isError: false });
    open();
    expect(screen.queryByText("Ver detalhes")).not.toBeInTheDocument();
    const row = screen.getAllByRole("row")[1];
    fireEvent.click(row);
    expect(await screen.findByLabelText("Detalhes da tarefa")).toBeInTheDocument();
    fireEvent.click(row);
    await waitFor(() => expect(screen.queryByLabelText("Detalhes da tarefa")).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar página" }));
    expect(screen.getByRole("button", { name: "Aprovar selecionadas (1)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Recusar selecionadas (1)" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Restaurar selecionadas (1)" })).not.toBeInTheDocument();
  });
});

