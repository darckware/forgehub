import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import "@/i18n";
import { apiClient } from "@/lib/api";
import { AgentIdentityForm } from "./AgentIdentityForm";

afterEach(() => { vi.restoreAllMocks(); });

it("registers an agent without inferring sex from the name", async () => {
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ id: "new" });
  const created = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}>
    <AgentIdentityForm onCreated={created} onCancel={vi.fn()} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Nome do agente"), { target: { value: " Maia " } });
  fireEvent.click(screen.getByText("Salvar"));
  await waitFor(() => expect(created).toHaveBeenCalledWith("new"));
  expect(post).toHaveBeenCalledWith("/api/v1/agents", { name: "Maia", sex: null });
});

it("saves the chosen character with a rename and allows clearing it", async () => {
  const patch = vi.spyOn(apiClient, "patch").mockResolvedValue({ id: "1" });
  render(<QueryClientProvider client={new QueryClient()}>
    <AgentIdentityForm agent={{ id: "1", name: "Aramis", sex: "male" }} />
  </QueryClientProvider>);
  const select = screen.getByLabelText("Sexo do personagem");
  expect(select).toHaveValue("male");
  fireEvent.change(select, { target: { value: "female" } });
  fireEvent.change(screen.getByLabelText("Nome do agente"), { target: { value: "Maia" } });
  fireEvent.click(screen.getByText("Salvar"));
  await screen.findByText("Alterações salvas.");
  expect(patch).toHaveBeenCalledWith("/api/v1/agents/1", { name: "Maia", sex: "female" });
  fireEvent.change(select, { target: { value: "" } });
  fireEvent.click(screen.getByText("Salvar"));
  await waitFor(() => expect(patch).toHaveBeenLastCalledWith("/api/v1/agents/1", { sex: null }));
});
