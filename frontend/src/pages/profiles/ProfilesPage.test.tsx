import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ProfilesPage from "./index";

const deleteMutate = vi.fn();
const deleteReset = vi.fn();

const mockProfiles = [
  {
    id: "prof-1",
    name: "Operadores",
    description: "Acesso somente leitura",
    permissions: [
      { module: "product", can_view: true, can_query: true, can_write: false, can_delete: false },
      { module: "projects", can_view: false, can_query: false, can_write: false, can_delete: false },
    ],
    action_permissions: [],
    users_count: 3,
    created_at: "2026-12-01T12:00:00Z",
    updated_at: "2026-12-01T12:00:00Z",
  },
];

vi.mock("@/hooks/useAuth", () => ({
  useProfiles: () => ({ data: mockProfiles, isLoading: false }),
  useCreateProfile: () => ({ isPending: false, mutateAsync: vi.fn(), error: null }),
  useUpdateProfile: () => ({ isPending: false, mutateAsync: vi.fn(), error: null }),
  useDeleteProfile: () => ({ mutate: deleteMutate, reset: deleteReset, isPending: false, error: null }),
}));

describe("ProfilesPage ForgeRouter parity", () => {
  beforeEach(() => {
    deleteMutate.mockReset();
    deleteReset.mockReset();
  });

  it("renders compact table with visible modules and users_count, and opens editor in place of table", () => {
    render(<ProfilesPage />);

    expect(screen.getByText("Operadores")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "profiles.form.edit" }));
    expect(screen.queryByText("Acesso somente leitura")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "profiles.list.back" })).toBeInTheDocument();
  });

  it("uses validated ConfirmDialog instead of window.confirm when deleting a profile", () => {
    const confirmSpy = vi.spyOn(window, "confirm");
    render(<ProfilesPage />);

    fireEvent.click(screen.getByRole("button", { name: "profiles.form.delete" }));
    expect(confirmSpy).not.toHaveBeenCalled();

    const dialog = screen.getByRole("dialog");
    const confirmBtn = within(dialog).getByRole("button", { name: "profiles.form.delete" });
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(within(dialog).getByPlaceholderText("Operadores"), { target: { value: "Operadores" } });
    expect(confirmBtn).not.toBeDisabled();

    fireEvent.click(confirmBtn);
    expect(deleteMutate).toHaveBeenCalledWith("prof-1", expect.any(Object));
    confirmSpy.mockRestore();
  });
});
