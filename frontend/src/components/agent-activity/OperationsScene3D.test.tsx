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
  it("uses the registered character and live state, including neutral and paused views", () => {
    const people: SceneNode[] = [
      { ...nodes[0], sex: "male", liveState: "executing" },
      { id: "two", kind: "agent", name: "Maia", sex: "female", liveState: "thinking" },
      { id: "three", kind: "agent", name: "Aramis", sex: null },
    ];
    const view = render(<OperationsScene3D nodes={people} transfers={[]}
      onSelectNode={vi.fn()} onSelectTransfer={vi.fn()} />);
    const world = view.container.querySelector(".ops-world")!;
    expect(world.querySelectorAll(".office-person")).toHaveLength(3);
    expect(world.querySelector('[data-variant="male"]')).toHaveAttribute("data-typing", "true");
    expect(world.querySelector('[data-variant="female"]')).toHaveAttribute("data-state", "thinking");
    expect(world.querySelector('[data-variant="neutral"]')).toHaveAttribute("data-typing", "false");
    fireEvent.click(screen.getByRole("button", { name: "Pausar animação" }));
    expect(world).toHaveAttribute("data-paused", "true");
  });

  it("shows Darckware on the office wall and toggles fullscreen", async () => {
    const scene = <OperationsScene3D nodes={nodes} transfers={[]} onSelectNode={vi.fn()} onSelectTransfer={vi.fn()} />;
    const view = render(scene);
    const logo = view.container.querySelector<HTMLImageElement>(".ops-company-sign img");
    expect(logo?.getAttribute("src")).toBe("/brand/darckware-lockup-dark.png");

    const fullscreen = vi.fn(async () => {});
    const exitFullscreen = vi.fn(async () => {});
    Object.defineProperty(HTMLElement.prototype, "requestFullscreen", { configurable: true, value: fullscreen });
    Object.defineProperty(document, "exitFullscreen", { configurable: true, value: exitFullscreen });
    fireEvent.click(screen.getByRole("button", { name: "Abrir em tela cheia" }));
    expect(fullscreen).toHaveBeenCalledOnce();
    Object.defineProperty(document, "fullscreenElement", { configurable: true, value: view.container.querySelector(".ops-scene") });
    document.dispatchEvent(new Event("fullscreenchange"));
    const exitButton = await screen.findByRole("button", { name: "Sair da tela cheia" });
    fireEvent.click(exitButton);
    expect(exitFullscreen).toHaveBeenCalledOnce();
    delete (HTMLElement.prototype as {requestFullscreen?: unknown}).requestFullscreen;
    delete (document as {exitFullscreen?: unknown}).exitFullscreen;
    delete (document as {fullscreenElement?: unknown}).fullscreenElement;
  });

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
