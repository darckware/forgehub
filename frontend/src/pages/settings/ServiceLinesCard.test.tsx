import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import i18n from "@/i18n";
import { useAuthStore } from "@/store/authStore";
import { ServiceLinesCard } from "./ServiceLinesCard";

const line = {
  id: "l1", slug: "software", name: "Software development", description: null, stages: [], required_documents: [],
  evidence_types: [], default_agents: [], sla_hours: null, darckware_contract_type: null, client_visible: false, is_active: true,
};
vi.mock("@/hooks/useServiceLines", () => ({ useServiceLines: () => ({ data: [line], isError: false }) }));

beforeEach(async () => {
  await i18n.changeLanguage("en");
  useAuthStore.getState().setAuth("token", {
    id: "u1", username: "admin", email: null, full_name: "Admin", avatar_data_url: null, totp_enabled: false,
    is_active: true, is_admin: true, profile_id: null, ui_language: "en",
  }, {});
});

it("opens the edit form in place of the list and returns to it", () => {
  render(<QueryClientProvider client={new QueryClient()}><ServiceLinesCard /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  expect(screen.getByText("Edit service line: Software development")).toBeInTheDocument();
  expect(screen.queryByText("Software development")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "New line" })).not.toBeInTheDocument();
  expect(screen.getByLabelText("Slug")).toHaveValue("software");

  fireEvent.click(screen.getByRole("button", { name: "Back to list" }));
  expect(screen.getByText("Software development")).toBeInTheDocument();
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
});
