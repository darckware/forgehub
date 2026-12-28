import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PersonalPage from "./index";

const generateTaskMutateAsync = vi.fn().mockResolvedValue({
  task: {
    id: "task-1",
    title: "Investigar por que search_students não retorna vacinação da Lunna Gabrielly (SAEDAS)",
    notes: "O PDF do Prontuário 360º confirma vacinas, mas search_students retorna vaccines: [].",
    list_name: "Darckware",
    priority: "normal",
    status: "done",
    due_at: "2026-11-18T00:00:00",
    due_has_time: false,
    recurrence: "",
    reminders: [],
    completed_at: "2026-11-23T22:15:00Z",
    created_by: "maia",
    created_at: "2026-11-18T10:00:00",
    updated_at: "2026-11-23T22:15:00",
  },
  demand_id: "dem-1",
  demand_number: 42500,
  agent_id: "ag-1",
  agent_name: "Athos",
});

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}:${JSON.stringify(opts)}` : key,
    i18n: { language: "pt-BR" },
  }),
}));

vi.mock("@/hooks/usePersonal", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/hooks/usePersonal")>();
  return {
    ...actual,
    usePersonalTasks: () => ({
      data: [
        {
          id: "task-1",
          title: "Investigar por que search_students não retorna vacinação da Lunna Gabrielly (SAEDAS)",
          notes: "O PDF do Prontuário 360º confirma vacinas, mas search_students retorna vaccines: [].",
          list_name: "Darckware",
          priority: "normal",
          status: "pending",
          due_at: "2026-11-18T00:00:00",
          due_has_time: false,
          recurrence: "",
          reminders: [],
          completed_at: null,
          created_by: "maia",
          created_at: "2026-11-18T10:00:00",
          updated_at: "2026-11-18T10:00:00",
        },
      ],
      isLoading: false,
      isError: false,
    }),
    useCreatePersonalTask: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useUpdatePersonalTask: () => ({ mutate: vi.fn(), isPending: false }),
    useCompletePersonalTask: () => ({ mutate: vi.fn(), isPending: false }),
    useGeneratePersonalTask: () => ({
      mutateAsync: generateTaskMutateAsync,
      isPending: false,
    }),
    useDeletePersonalItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  };
});

vi.mock("./WhatsAppGroupsTab", () => ({ WhatsAppGroupsTab: () => <div /> }));
vi.mock("./ContactsTab", () => ({ ContactsTab: () => <div /> }));
vi.mock("./SuggestionsTab", () => ({ SuggestionsTab: () => <div /> }));
vi.mock("./MaiaTab", () => ({ MaiaTab: () => <div /> }));
vi.mock("./AgentTasksTab", () => ({ AgentTasksTab: () => <div /> }));
vi.mock("./LocationTab", () => ({ LocationTab: () => <div /> }));
vi.mock("./ServiceRulesTab", () => ({ ServiceRulesTab: () => <div /> }));

describe("PersonalPage TasksTab generate agent task", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("opens an inline instruction prompt below the task and sends the generated agent task", async () => {
    render(
      <MemoryRouter initialEntries={["/personal?tab=tasks"]}>
        <PersonalPage />
      </MemoryRouter>,
    );

    expect(
      screen.getByText("Investigar por que search_students não retorna vacinação da Lunna Gabrielly (SAEDAS)"),
    ).toBeInTheDocument();

    const generateBtn = screen.getByRole("button", { name: "tasks.generateTask" });
    fireEvent.click(generateBtn);

    const promptInput = screen.getByPlaceholderText("tasks.instructionPlaceholder");
    expect(promptInput).toBeInTheDocument();

    const sendBtn = screen.getByRole("button", { name: "tasks.sendTask" });
    expect(sendBtn).toBeDisabled();

    fireEvent.change(promptInput, {
      target: { value: "Verifique usp_DashboardNutricaoAluno e corrija o retorno de vaccines." },
    });
    expect(sendBtn).not.toBeDisabled();

    fireEvent.click(sendBtn);

    await waitFor(() => {
      expect(generateTaskMutateAsync).toHaveBeenCalledWith({
        id: "task-1",
        instruction: "Verifique usp_DashboardNutricaoAluno e corrija o retorno de vaccines.",
      });
    });

    await waitFor(() => {
      expect(screen.queryByPlaceholderText("tasks.instructionPlaceholder")).not.toBeInTheDocument();
    });
  });

  it("sends the old Agent tasks tab to the Messages view, keeping its parameters", () => {
    function Where() {
      const location = useLocation();
      return <output data-testid="where">{location.pathname}{location.search}</output>;
    }
    render(
      <MemoryRouter initialEntries={["/personal?tab=agent-work&workTab=approvals&brief=b-1"]}>
        <Routes>
          <Route path="/personal" element={<PersonalPage />} />
          <Route path="/demands" element={<Where />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByTestId("where")).toHaveTextContent("/demands?tab=agent-work&workTab=approvals&brief=b-1");
  });
});
