import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import i18n from "@/i18n";
import ProfileForm from "./ProfileForm";

const { updateProfile } = vi.hoisted(() => ({ updateProfile: vi.fn() }));

vi.mock("@/hooks/useAuth", () => ({
  useCreateProfile: () => ({ isPending: false, mutateAsync: vi.fn() }),
  useUpdateProfile: () => ({ isPending: false, mutateAsync: updateProfile }),
}));

afterEach(async () => { cleanup(); await i18n.changeLanguage("pt-BR"); });

it("localizes permission labels and sensitive actions", async () => {
  await i18n.changeLanguage("es");
  render(<ProfileForm onClose={() => undefined} />);
  expect(screen.getByText("Permisos para acciones sensibles")).toBeInTheDocument();
  expect(screen.getByText("Crear y revisar conceptos")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Guardar" })).toBeInTheDocument();
});

it("keeps existing permissions outside the displayed catalog when saving", async () => {
  const { fireEvent, waitFor } = await import("@testing-library/react");
  render(<ProfileForm onClose={() => undefined} profile={{
    id: "p", name: "Existing", description: null,
    permissions: [{ module: "legacy_module", can_view: true, can_query: true, can_write: true, can_delete: true }],
    action_permissions: [{ action_key: "legacy.action", allowed: true }],
    users_count: 0,
    created_at: "", updated_at: "",
  }} />);
  fireEvent.click(screen.getByRole("button", { name: "Salvar" }));
  await waitFor(() => expect(updateProfile).toHaveBeenCalledWith(expect.objectContaining({
    body: expect.objectContaining({
      permissions: expect.arrayContaining([expect.objectContaining({ module: "legacy_module", can_delete: true })]),
      action_permissions: expect.arrayContaining([expect.objectContaining({ action_key: "legacy.action", allowed: true })]),
    }),
  })));
});

it("couples can_view with query/write/delete checkboxes", async () => {
  const { fireEvent } = await import("@testing-library/react");
  render(<ProfileForm onClose={() => undefined} profile={{
    id: "p2", name: "Empty", description: null,
    permissions: [], action_permissions: [], users_count: 0, created_at: "", updated_at: "",
  }} />);

  const viewBox = screen.getByLabelText("Ver — Produtos") as HTMLInputElement;
  const writeBox = screen.getByLabelText("Escrever — Produtos") as HTMLInputElement;
  expect(viewBox.checked).toBe(false);
  expect(writeBox.checked).toBe(false);

  // Enabling write automatically enables view
  fireEvent.click(writeBox);
  expect(writeBox.checked).toBe(true);
  expect(viewBox.checked).toBe(true);

  // Disabling view clears write as well
  fireEvent.click(viewBox);
  expect(viewBox.checked).toBe(false);
  expect(writeBox.checked).toBe(false);
});
