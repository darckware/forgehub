import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import "@/i18n";
import { MessagesViewSwitch, isAgentWorkView } from "./MessagesViewSwitch";

// The badge is everything waiting on a decision (2026-12-29): stuck + approvals + questions.
vi.mock("@/hooks/useDemands", () => ({ useDispatchQueue: () => ({ data: { running: [{}], queue: [{}, {}] } }) }));
vi.mock("@/hooks/useDecisionsTotal", () => ({
  useDecisionsTotal: () => ({ stuck: 2, approvals: 1, questions: 0, incubations: 9, total: 3 }),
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
  it("opens Agent tasks carrying the search, with the pending count", () => {
    open("/demands?context=area:Backup&message=m-1", vi.fn(), " backup ");
    expect(screen.getByRole("tab", { name: /Decisões das tarefas/ })).toHaveTextContent("3");
    fireEvent.click(screen.getByRole("tab", { name: /Decisões das tarefas/ }));
    const where = new URLSearchParams(screen.getByTestId("where").textContent!.split("?")[1]);
    expect(where.get("tab")).toBe("agent-work");
    expect(where.get("workContext")).toBeNull();
    expect(where.get("workSearch")).toBe("backup");
    expect(where.get("message")).toBeNull();
    expect(where.get("context")).toBeNull();
  });

  it("goes back to the mailbox dropping every Agent tasks parameter", () => {
    const onSearch = open("/demands?tab=agent-work&workTab=decisions&brief=b-1&workContext=project:p-1&workSearch=nfe");
    expect(screen.getByRole("tab", { name: /Decisões das tarefas/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: /Caixa/ }));
    expect(screen.getByTestId("where").textContent).toBe("/demands");
    expect(onSearch).toHaveBeenCalledWith("nfe");
  });

  it("reads the view from the URL", () => {
    expect(isAgentWorkView(new URLSearchParams("tab=agent-work"))).toBe(true);
    expect(isAgentWorkView(new URLSearchParams("message=x"))).toBe(false);
  });
});
