import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api";
import type { WhatsAppAgentStatus } from "@/hooks/useWhatsAppChannels";
import { WhatsAppChannelsSection } from "./WhatsAppChannelsSection";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: "pt-BR" } }),
}));

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ApiError: actual.ApiError,
    apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
  };
});

function makeStatus(
  agent: "maia" | "lara",
  overrides: Partial<WhatsAppAgentStatus> = {},
): WhatsAppAgentStatus {
  const isMaia = agent === "maia";
  return {
    agent,
    label: isMaia ? "Maia" : "Lara",
    bridge_port: isMaia ? 30303 : 3005,
    gateway_active: true,
    bridge_reachable: isMaia,
    connection_state: isMaia ? "connected" : "logged_out",
    connected: isMaia,
    uptime_seconds: isMaia ? 240 : null,
    session_present: true,
    account_phone: isMaia ? "5521964988986" : "5521998481032",
    account_name: isMaia ? "Marcelo" : "Darckware",
    last_log_line: isMaia ? "WhatsApp connected!" : "Logged out",
    last_error: isMaia ? null : "Logged out. Delete session and restart.",
    pairing: {
      state: "idle",
      qr: null,
      qr_updated_at: null,
      started_at: null,
      finished_at: null,
      paired_user_id: null,
      paired_user_name: null,
      message: null,
      backup_path: null,
    },
    checked_at: "2026-12-05T19:35:00+00:00",
    ...overrides,
  };
}

function Wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("WhatsAppChannelsSection", () => {
  it("renders both Maia and Lara cards with live connection and logged-out banners", async () => {
    vi.mocked(apiClient.get).mockResolvedValueOnce([
      makeStatus("maia"),
      makeStatus("lara"),
    ]);

    render(
      <Wrapper>
        <WhatsAppChannelsSection />
      </Wrapper>,
    );

    const maiaCard = await screen.findByTestId("whatsapp-channel-card-maia");
    const laraCard = screen.getByTestId("whatsapp-channel-card-lara");

    expect(within(maiaCard).getByTestId("whatsapp-status-badge-maia")).toHaveTextContent(
      "service.whatsapp.states.connected",
    );
    expect(within(maiaCard).getByTestId("whatsapp-connected-banner-maia")).toBeInTheDocument();

    expect(within(laraCard).getByTestId("whatsapp-status-badge-lara")).toHaveTextContent(
      "service.whatsapp.states.logged_out",
    );
    expect(within(laraCard).getByTestId("whatsapp-disconnected-banner-lara")).toBeInTheDocument();
  });

  it("starts QR pairing for Lara and renders the QR code SVG", async () => {
    vi.mocked(apiClient.get).mockResolvedValueOnce([
      makeStatus("maia"),
      makeStatus("lara"),
    ]);
    vi.mocked(apiClient.post).mockResolvedValueOnce(
      makeStatus("lara", {
        pairing: {
          state: "qr_ready",
          qr: "2@FAKE-QR-VALUE-FOR-LARA",
          qr_updated_at: "2026-12-05T19:36:00+00:00",
          started_at: "2026-12-05T19:35:58+00:00",
          finished_at: null,
          paired_user_id: null,
          paired_user_name: null,
          message: "Escaneie o QR Code",
          backup_path: null,
        },
      }),
    );

    render(
      <Wrapper>
        <WhatsAppChannelsSection />
      </Wrapper>,
    );

    const laraCard = await screen.findByTestId("whatsapp-channel-card-lara");
    fireEvent.click(within(laraCard).getByRole("button", { name: "service.whatsapp.actions.pair" }));

    await waitFor(() => {
      expect(apiClient.post).toHaveBeenCalledWith(
        "/api/v1/personal/whatsapp-channels/lara/pair/start",
        {},
      );
    });

    const qrPanel = await screen.findByTestId("whatsapp-qr-panel-lara");
    expect(qrPanel.querySelector("svg")).not.toBeNull();
  });

  it("validates and restarts Maia connection", async () => {
    vi.mocked(apiClient.get)
      .mockResolvedValueOnce([makeStatus("maia"), makeStatus("lara")])
      .mockResolvedValueOnce(makeStatus("maia", { checked_at: "2026-12-05T19:40:00+00:00" }));
    vi.mocked(apiClient.post).mockResolvedValueOnce(makeStatus("maia"));

    render(
      <Wrapper>
        <WhatsAppChannelsSection />
      </Wrapper>,
    );

    const maiaCard = await screen.findByTestId("whatsapp-channel-card-maia");
    fireEvent.click(
      within(maiaCard).getByRole("button", { name: "service.whatsapp.actions.validate" }),
    );
    await waitFor(() => {
      expect(apiClient.get).toHaveBeenCalledWith("/api/v1/personal/whatsapp-channels/maia");
    });

    fireEvent.click(
      within(maiaCard).getByRole("button", { name: "service.whatsapp.actions.restart" }),
    );
    await waitFor(() => {
      expect(apiClient.post).toHaveBeenCalledWith(
        "/api/v1/personal/whatsapp-channels/maia/restart",
        {},
      );
    });
  });
});
