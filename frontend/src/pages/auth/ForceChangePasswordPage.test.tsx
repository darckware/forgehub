import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ForceChangePasswordPage from "./ForceChangePasswordPage";

const mutateAsync = vi.fn();
const clearAuth = vi.fn();
const clearCache = vi.fn();

vi.mock("@/hooks/useAuth", () => ({
  useChangeMyPassword: () => ({ mutateAsync, isPending: false, error: null }),
  useClearQueryCacheOnLogout: () => clearCache,
}));

vi.mock("@/store/authStore", () => ({
  useAuthStore: (selector: (s: { user: { username: string }; clearAuth: typeof clearAuth }) => unknown) =>
    selector({ user: { username: "alice" }, clearAuth }),
}));

describe("ForceChangePasswordPage", () => {
  beforeEach(() => {
    mutateAsync.mockReset();
    clearAuth.mockReset();
    clearCache.mockReset();
  });

  it("rejects mismatched passwords and submits when valid", () => {
    render(<ForceChangePasswordPage />);

    const currentInput = screen.getByLabelText("forceChangePassword.currentPassword");
    const newInput = screen.getByLabelText("forceChangePassword.newPassword");
    const confirmInput = screen.getByLabelText("forceChangePassword.confirmPassword");
    const submitBtn = screen.getByRole("button", { name: "forceChangePassword.submit" });

    fireEvent.change(currentInput, { target: { value: "temp-pass" } });
    fireEvent.change(newInput, { target: { value: "new-pass-123" } });
    fireEvent.change(confirmInput, { target: { value: "different-pass" } });
    fireEvent.click(submitBtn);

    expect(screen.getByRole("alert")).toHaveTextContent("forceChangePassword.mismatch");
    expect(mutateAsync).not.toHaveBeenCalled();

    fireEvent.change(confirmInput, { target: { value: "new-pass-123" } });
    fireEvent.click(submitBtn);

    expect(mutateAsync).toHaveBeenCalledWith({
      current_password: "temp-pass",
      new_password: "new-pass-123",
    });
  });

  it("clears cache and auth state when clicking logout", () => {
    render(<ForceChangePasswordPage />);
    fireEvent.click(screen.getByRole("button", { name: "forceChangePassword.logout" }));
    expect(clearCache).toHaveBeenCalledTimes(1);
    expect(clearAuth).toHaveBeenCalledTimes(1);
  });
});
