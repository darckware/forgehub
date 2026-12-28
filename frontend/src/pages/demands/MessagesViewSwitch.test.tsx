import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import "@/i18n";
import { MessagesViewSwitch, isAgentWorkView } from "./MessagesViewSwitch";

vi.mock("@/hooks/useDemands", async importOriginal => ({
  ...await importOriginal<object>(),
  useAgentWork: () => ({ data: { total: 3, items: [], counts: {}, contexts: [], page: 1, page_size: 1 } }),
}));

function Where() {
  const location = useLocation();
  return <output data-testid="where">{location.pathname}{location.search}</output>;
}

function open(entry: string, onSearch = vi.fn(), search = "") {
  render(<MemoryRouter initialEntries={[entry]}><Routes><Route path="*" element={<>
    <MessagesViewSwitch search={search} onSearch={onSearch} /><Where />
  </>} /></Routes></MemoryRouter>);
  return onSearch;
}

describe("MessagesViewSwitch", () => {
  it("opens Agent tasks carrying the context and the search, with the pending count", () => {
    open("/demands?context=area:Backup&message=m-1", vi.fn(), " backup ");
    expect(screen.getByRole("tab", { name: /Tarefas dos agentes/ })).toHaveTextContent("3");
    fireEvent.click(screen.getByRole("tab", { name: /Tarefas dos agentes/ }));
    const where = new URLSearchParams(screen.getByTestId("where").textContent!.split("?")[1]);
    expect(where.get("tab")).toBe("agent-work");
    expect(where.get("workContext")).toBe("area:Backup");
    expect(where.get("workSearch")).toBe("backup");
    expect(where.get("message")).toBeNull();
    expect(where.get("context")).toBeNull();
  });

  it("goes back to the mailbox dropping every Agent tasks parameter", () => {
    const onSearch = open("/demands?tab=agent-work&workTab=decisions&brief=b-1&workContext=project:p-1&workSearch=nfe");
    expect(screen.getByRole("tab", { name: /Tarefas dos agentes/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: /Caixa/ }));
    expect(screen.getByTestId("where")).toHaveTextContent("/demands?context=project%3Ap-1");
    expect(onSearch).toHaveBeenCalledWith("nfe");
  });

  it("reads the view from the URL", () => {
    expect(isAgentWorkView(new URLSearchParams("tab=agent-work"))).toBe(true);
    expect(isAgentWorkView(new URLSearchParams("message=x"))).toBe(false);
  });
});
