import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import UsersPage from "./index";

const deleteMutate = vi.fn();
const deleteReset = vi.fn();
const createMutateAsync = vi.fn();
const updateMutateAsync = vi.fn();

const mockUsers = [
  {
    id: "u-admin",
    username: "admin",
    email: "admin@example.com",
    full_name: "Admin User",
    avatar_data_url: null,
    totp_enabled: false,
    is_active: true,
    is_admin: true,
    must_change_password: false,
    profile_id: null,
    ui_language: "pt-BR",
    created_at: "2026-12-01T12:00:00Z",
  },
  {
    id: "u-alice",
    username: "alice",
    email: "alice@example.com",
    full_name: "Alice Silva",
    avatar_data_url: null,
    totp_enabled: false,
    is_active: true,
    is_admin: false,
    must_change_password: true,
    profile_id: "p-1",
    ui_language: "pt-BR",
    created_at: "2026-12-10T12:00:00Z",
  },
];

vi.mock("@/hooks/useAuth", () => ({
  useUsers: () => ({ data: mockUsers, isLoading: false }),
  useProfiles: () => ({ data: [{ id: "p-1", name: "Operadores", description: null, permissions: [], action_permissions: [], users_count: 1, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z" }] }),
  useCreateUser: () => ({ mutateAsync: createMutateAsync, isPending: false, error: null }),
  useUpdateUser: () => ({ mutateAsync: updateMutateAsync, isPending: false, error: null }),
  useDeleteUser: () => ({ mutate: deleteMutate, reset: deleteReset, isPending: false, error: null }),
}));

vi.mock("@/store/authStore", () => ({
  useAuthStore: (selector: (s: { user: typeof mockUsers[0] }) => unknown) =>
    selector({ user: mockUsers[0] }),
}));

vi.mock("./UserAudit", () => ({ default: () => <div data-testid="user-audit" /> }));
vi.mock("./UserConnections", () => ({ default: () => <div data-testid="user-connections" /> }));

describe("UsersPage ForgeRouter parity", () => {
  beforeEach(() => {
    deleteMutate.mockReset();
    deleteReset.mockReset();
    createMutateAsync.mockReset();
    updateMutateAsync.mockReset();
  });

  it("renders editor in place of table, generates strong password, and defaults must_change_password to true", () => {
    render(<UsersPage />);

    expect(screen.getByText("alice")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /users\.list\.create|novo usuário|new user/i }));

    // Table is replaced by editor and Back button appears
    expect(screen.queryByText("Alice Silva")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /users\.list\.back|voltar/i })).toBeInTheDocument();

    // must_change_password checkbox defaults to checked
    const mcpCheckbox = screen.getByRole("checkbox", { name: /mustChangePassword|próximo login|next login/i });
    expect(mcpCheckbox).toBeChecked();

    // Strong password generator fills and reveals password
    fireEvent.click(screen.getByRole("button", { name: /generatePassword/i }));
    const pwInput = screen.getByLabelText("users.form.passwordLabel") as HTMLInputElement;
    expect(pwInput.type).toBe("text");
    expect(pwInput.value.length).toBeGreaterThanOrEqual(16);
  });

  it("requires typing exact username in ConfirmDialog before deleting a user", () => {
    render(<UsersPage />);

    const deleteButtons = screen.getAllByRole("button", { name: "users.action.delete" });
    fireEvent.click(deleteButtons[0]);

    const dialog = screen.getByRole("dialog");
    const confirmInput = within(dialog).getByPlaceholderText("alice");
    const confirmBtn = within(dialog).getByRole("button", { name: "users.action.delete" });
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(confirmInput, { target: { value: "alice" } });
    expect(confirmBtn).not.toBeDisabled();

    fireEvent.click(confirmBtn);
    expect(deleteMutate).toHaveBeenCalledWith("u-alice", expect.any(Object));
  });
});
