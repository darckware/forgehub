import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import "@/i18n";
import { apiClient } from "@/lib/api";
import { OccurrencesTab } from "./OccurrencesTab";

const sample = [
  {
    id: "occ-1",
    title: "Falta de água",
    unit: "E.M. Monteiro Lobato",
    source_kind: "group",
    source_name: "SEMED CI Instrutor",
    status: "registered",
    demand_id: null,
    demand_number: null,
    demand_status: null,
    reports: [
      {
        id: "rep-1",
        author: "Samuel",
        details: "Sem água na unidade.",
        reported_at: "2026-11-30T13:34:00Z",
        message_ref: "msg-1",
      },
    ],
  },
  {
    id: "occ-2",
    title: "Internet fora do ar",
    unit: "E.M. Centro",
    source_kind: "group",
    source_name: "SEMED CI Instrutor",
    status: "closed",
    demand_id: null,
    demand_number: null,
    demand_status: null,
    reports: [],
  },
];

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <OccurrencesTab />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("OccurrencesTab delete actions", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => {
      if (url.startsWith("/api/v1/personal/occurrences")) return sample;
      return [];
    });
  });

  it("allows deleting a single active occurrence after confirmation", async () => {
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({ count: 1 });
    renderTab();
    const deleteButtons = await screen.findAllByRole("button", { name: /^excluir$|^delete$/i });
    expect(screen.queryByRole("button", { name: /acompanhar|follow/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^encerrar$|^close$/i })).not.toBeInTheDocument();
    fireEvent.click(deleteButtons[0]);
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /^excluir$|^delete$/i }));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/personal/occurrences/actions", {
        ids: ["occ-1"],
        action: "delete",
      }),
    );
  });

  it("allows selecting all archived occurrences and bulk-deleting them after confirmation", async () => {
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({ count: 2 });
    renderTab();
    const archivedBtn = await screen.findByRole("button", { name: /arquivadas|archived/i });
    fireEvent.click(archivedBtn);
    const selectAll = await screen.findByRole("checkbox", { name: /selecionar esta página|select this page/i });
    fireEvent.click(selectAll);
    const bulkDelete = await screen.findByRole("button", { name: /excluir 2|delete 2/i });
    fireEvent.click(bulkDelete);
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /^excluir$|^delete$/i }));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/personal/occurrences/actions", {
        ids: ["occ-1", "occ-2"],
        action: "delete",
      }),
    );
  });
});
