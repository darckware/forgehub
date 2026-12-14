import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConfirmDialog } from "./confirm-dialog";

describe("ConfirmDialog expectedText guard", () => {
  it("keeps confirm disabled until exact expectedText is typed", () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    const { rerender } = render(
      <ConfirmDialog
        open
        title="Excluir usuário"
        confirmLabel="Excluir usuário"
        expectedText="alice"
        onConfirm={onConfirm}
        onCancel={onCancel}
      />,
    );

    const confirmBtn = screen.getByRole("button", { name: "Excluir usuário" });
    const input = screen.getByPlaceholderText("alice");
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(input, { target: { value: "alic" } });
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(input, { target: { value: "alice" } });
    expect(confirmBtn).not.toBeDisabled();

    fireEvent.click(confirmBtn);
    expect(onConfirm).toHaveBeenCalledTimes(1);

    // Closing and reopening clears the typed confirmation
    rerender(
      <ConfirmDialog
        open={false}
        title="Excluir usuário"
        confirmLabel="Excluir usuário"
        expectedText="alice"
        onConfirm={onConfirm}
        onCancel={onCancel}
      />,
    );
    rerender(
      <ConfirmDialog
        open
        title="Excluir usuário"
        confirmLabel="Excluir usuário"
        expectedText="alice"
        onConfirm={onConfirm}
        onCancel={onCancel}
      />,
    );
    expect(screen.getByPlaceholderText("alice")).toHaveValue("");
    expect(screen.getByRole("button", { name: "Excluir usuário" })).toBeDisabled();
  });
});
