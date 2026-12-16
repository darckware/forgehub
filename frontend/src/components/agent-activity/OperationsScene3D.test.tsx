import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OperationsScene3D, type SceneNode } from "./OperationsScene3D";

const nodes: SceneNode[] = [
  { id: "agent", name: "Athos", kind: "agent", sector: "Operações", sectorOwner: true, taskNumber: 349 },
  { id: "app", name: "Auditor", kind: "application" },
];
const transfers = [
  { id: "m1", from: "agent", to: "app", taskNumber: 349, label: "Envio" },
  { id: "m2", from: "agent", to: "app", taskNumber: 891, label: "Envio" },
];

describe("OperationsScene3D", () => {
  it("keeps the task number on each active envelope and preserves both records after flight", () => {
    const select = vi.fn();
    const props = { nodes, transfers, onSelectNode: vi.fn(), onSelectTransfer: select };
    const view = render(<OperationsScene3D {...props} animateIds={new Set(["m2"])} />);
    expect(screen.queryByRole("button", { name: "Envio · Tarefa #349" })).toBeNull();
    fireEvent.click(screen.getByRole("button", {name: "Envio · Tarefa #891"}));
    expect(select).toHaveBeenCalledWith("m2");
    expect(screen.getByText("Responsável pelo setor · Athos")).toBeTruthy();
    view.rerender(<OperationsScene3D {...props} animateIds={new Set()}/>);
    expect(screen.getByRole("button", {name: /Tarefa #349 Athos → Auditor/})).toBeTruthy();
    expect(screen.getByRole("button", {name: /Tarefa #891 Athos → Auditor/})).toBeTruthy();
  });
});
