import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import i18n from "@/i18n";
import LoginPage from "./LoginPage";

afterEach(async () => {
  vi.restoreAllMocks();
  cleanup();
  await i18n.changeLanguage("pt-BR");
});

it("renders login controls in the selected language", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
    new Response(JSON.stringify({ enabled: false, issuer: null }), { status: 200 }),
  );
  await i18n.changeLanguage("pt-BR");
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter><LoginPage /></MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByRole("heading", { name: "Bem-vindo de volta" })).toBeInTheDocument();
  expect(screen.getByLabelText("Usuário")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Entrar" })).toBeInTheDocument();
});

it("shows ForgeAuth SSO primary CTA and collapsible local emergency access when enabled", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
    new Response(JSON.stringify({ enabled: true, issuer: "https://forgeauth.darckware.net" }), { status: 200 }),
  );
  await i18n.changeLanguage("pt-BR");
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter><LoginPage /></MemoryRouter>
    </QueryClientProvider>,
  );
  expect(await screen.findByRole("button", { name: "Entrar com ForgeAuth" })).toBeInTheDocument();
  expect(screen.queryByLabelText("Usuário")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Acesso local de emergência" }));
  expect(screen.getByLabelText("Usuário")).toBeInTheDocument();
});
