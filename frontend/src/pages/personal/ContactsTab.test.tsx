import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ContactsTab } from "./ContactsTab";

const upsertMutateAsync = vi.fn().mockResolvedValue({});
const deleteMutateAsync = vi.fn().mockResolvedValue(undefined);
const listMock = vi.fn();

const ACTIVE_CONTACT = {
  id: "c-1",
  phone: "5521999990001",
  phone_display: "+55 21 99999-0001",
  name: "Erika Ammon",
  category: "trabalho_semed",
  relation: "Chefe na SEMED",
  birthday: "",
  observations: "",
  who_is: "",
  how_to_treat: "",
  other_data: {},
  blocked: false,
  last_contact_at: "2026-11-25T11:35:00Z",
  created_by: "marcelo",
  created_at: "2026-11-01T10:00:00Z",
  updated_at: "2026-11-25T11:35:00Z",
  pending_suggestions: 0,
  message_count: 1,
};

const BLOCKED_CONTACT = {
  ...ACTIVE_CONTACT,
  id: "c-2",
  phone: "5521998100032",
  phone_display: "+55 21 99810-0032",
  name: "Doppler Eco-som (Bot)",
  category: "a_classificar",
  relation: "",
  blocked: true,
};

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown> | string) =>
      typeof opts === "string" ? opts : opts ? `${key}:${JSON.stringify(opts)}` : key,
    i18n: { language: "pt-BR" },
  }),
}));

vi.mock("@/hooks/usePersonalContacts", () => ({
  usePersonalContacts: (q: string, category: string, blocked?: boolean) => {
    listMock(q, category, blocked);
    return {
      data: blocked ? [BLOCKED_CONTACT] : [ACTIVE_CONTACT],
      isLoading: false,
      isError: false,
    };
  },
  usePersonalContact: (phone?: string) => ({
    data: phone === ACTIVE_CONTACT.phone ? ACTIVE_CONTACT : undefined,
    isLoading: false,
  }),
  useContactMessages: () => ({
    data: { pages: [[]] },
    isLoading: false,
    hasNextPage: false,
    isFetchingNextPage: false,
    fetchNextPage: vi.fn(),
  }),
  useContactSuggestions: () => ({ data: [] }),
  useContactCategories: () => ({ data: ["trabalho_semed", "a_classificar"] }),
  useUpsertContact: () => ({ mutateAsync: upsertMutateAsync, isPending: false }),
  useAddContactNote: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useAcceptSuggestion: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDismissSuggestion: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useReprocessMessage: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDeleteContact: () => ({ mutateAsync: deleteMutateAsync, isPending: false }),
}));

describe("ContactsTab Registry and Blocklist", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("separates Registry and Blocked tabs and supports blocking and unblocking by phone", async () => {
    render(<ContactsTab />);

    // Starts on Registry tab (blocked=false)
    expect(screen.getByRole("tab", { name: "contacts.tabs.registry" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Erika Ammon")).toBeInTheDocument();
    expect(screen.queryByText("Doppler Eco-som (Bot)")).not.toBeInTheDocument();

    // Quick block from contact detail
    fireEvent.click(screen.getByText("Erika Ammon"));
    fireEvent.click(screen.getByRole("button", { name: "contacts.blocklist.blockAction" }));
    await waitFor(() => {
      expect(upsertMutateAsync).toHaveBeenCalledWith({
        phone: ACTIVE_CONTACT.phone,
        body: { blocked: true },
      });
    });

    // Switch to Blocked tab
    fireEvent.click(screen.getByRole("tab", { name: "contacts.tabs.blocked" }));
    expect(screen.getByText("Doppler Eco-som (Bot)")).toBeInTheDocument();

    // Add a phone number directly to the blocklist
    fireEvent.change(screen.getByPlaceholderText("contacts.blocklist.phonePlaceholder"), {
      target: { value: "+55 21 97019-6326" },
    });
    fireEvent.change(screen.getByPlaceholderText("contacts.blocklist.reasonPlaceholder"), {
      target: { value: "Bot laboratorio" },
    });
    fireEvent.click(screen.getByRole("button", { name: "contacts.blocklist.add" }));

    await waitFor(() => {
      expect(upsertMutateAsync).toHaveBeenCalledWith({
        phone: "+55 21 97019-6326",
        body: { blocked: true, name: "Bot laboratorio" },
      });
    });

    // Unblock an existing blocked number
    fireEvent.click(screen.getByRole("button", { name: "contacts.blocklist.unblock" }));
    await waitFor(() => {
      expect(upsertMutateAsync).toHaveBeenCalledWith({
        phone: BLOCKED_CONTACT.phone,
        body: { blocked: false },
      });
    });
  });
});
