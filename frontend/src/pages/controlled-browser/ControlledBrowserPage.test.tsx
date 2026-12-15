import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ControlledBrowserPage from "./index";

const getMock = vi.fn();
const putMock = vi.fn();
const postMock = vi.fn();
const patchMock = vi.fn();
const deleteMock = vi.fn();

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {
    body: unknown;
    constructor(msg: string, body?: unknown) {
      super(msg);
      this.body = body;
    }
  },
  apiClient: {
    get: (...args: unknown[]) => getMock(...args),
    put: (...args: unknown[]) => putMock(...args),
    post: (...args: unknown[]) => postMock(...args),
    patch: (...args: unknown[]) => patchMock(...args),
    delete: (...args: unknown[]) => deleteMock(...args),
  },
}));

const basePolicy = {
  enabled: false,
  policy_mode: "allowlist",
  allowed_domains: ["google.com"],
  blocked_domains: [],
  allowed_agent_ids: [],
  session_ttl_seconds: 1800,
  blocklist_auto_update: true,
  blocklist_update_interval_hours: 12,
  updated_by: "marcelodarck",
  updated_at: "2026-12-14T14:00:00Z",
  available_agents: [
    { id: "ag-1", name: "Athos", role: "coordinator", status: "active" },
    { id: "ag-2", name: "Muse", role: "executor", status: "active" },
  ],
};

const baseBlocklists = {
  blocklists: [
    {
      id: "bl-1",
      slug: "urlhaus-domains",
      name: "URLhaus Malware Domains (abuse.ch)",
      category: "domains",
      source_type: "feed",
      source_url: "https://malware-filter.gitlab.io/malware-filter/urlhaus-filter-domains.txt",
      enabled: true,
      domains_count: 1200,
      ips_count: 0,
      last_synced_at: null,
      last_error: null,
      created_at: "2026-12-14T14:00:00Z",
    },
  ],
  auto_update: true,
  update_interval_hours: 12,
  active_lists_count: 1,
  total_domains_count: 1200,
  total_ips_count: 0,
};

describe("ControlledBrowserPage", () => {
  beforeEach(() => {
    getMock.mockReset();
    putMock.mockReset();
    postMock.mockReset();
    patchMock.mockReset();
    deleteMock.mockReset();

    getMock.mockImplementation((path: string) => {
      if (path.includes("/policy")) return Promise.resolve(basePolicy);
      if (path.includes("/sessions")) return Promise.resolve({ sessions: [], bridge_available: true });
      if (path.includes("/audit")) return Promise.resolve({ events: [] });
      if (path.includes("/blocklists")) return Promise.resolve(baseBlocklists);
      return Promise.resolve({});
    });
  });

  it.each([true, false])("limits controls to the owner's session (interactive=%s)", async interactive => {
    const scope = "controlled:admin:abc";
    getMock.mockImplementation(async (path: string) => {
      if (path.endsWith("/policy")) return { ...basePolicy, enabled: true };
      if (path.endsWith("/screenshot")) return { scope, document: "a".repeat(64), image_base64: "aA==" };
      if (path.endsWith("/sessions")) return { sessions: [{ scope, agent_name: "Admin", interactive, expires_in_seconds: 1800 }] };
      return { events: [], blocklists: [] };
    });
    render(<ControlledBrowserPage />);
    await screen.findByAltText("Tela ao vivo do Navegador Controlado");
    expect(screen.getByRole("option", {name: "Admin"})).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ir" })).toHaveProperty("disabled", !interactive);
    if (!interactive) {
      expect(screen.queryByRole("button", { name: "Colar" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Voltar" })).toBeNull();
      return;
    }
    postMock.mockResolvedValue({});
    fireEvent.click(screen.getByRole("button", { name: "Selecionar tudo" }));
    await waitFor(() => expect(postMock).toHaveBeenCalledWith(
      expect.stringContaining("/input"), {document: "a".repeat(64), event: {kind: "selectAll"}}));
    fireEvent.click(screen.getByRole("button", { name: "Voltar" }));
    await waitFor(() => expect(postMock).toHaveBeenCalledWith(
      expect.stringContaining("/input"), {document: "a".repeat(64), event: {kind: "nav", direction: "back"}}));
  });

  it("defaults to Google and opens the session only on request", async () => {
    render(<ControlledBrowserPage />);
    const address = await screen.findByDisplayValue("https://google.com");
    expect(postMock).not.toHaveBeenCalled();
    fireEvent.change(address, { target: { value: "https://example.org" } });
    expect(address).toHaveValue("https://example.org");
    fireEvent.change(address, { target: { value: "https://google.com" } });
    postMock.mockRejectedValueOnce(new Error("offline"));
    fireEvent.click(screen.getByRole("button", { name: "Ir" }));
    await waitFor(() => expect(postMock).toHaveBeenCalledWith(
      "/api/v1/controlled-browser/sessions/open", { url: "https://google.com" }));
  });

  it("places fullscreen inside browser toolbar, removes duplicate empty-state buttons, and exits with Escape", async () => {
    render(<ControlledBrowserPage />);
    await waitFor(() => expect(screen.getByText("Navegador Controlado")).toBeInTheDocument());

    expect(screen.getByRole("button", { name: "Atualizar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Desativado \(Kill-switch OFF/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Abrir sessão de teste" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ir para Configurações" })).not.toBeInTheDocument();

    const viewer = screen.getByTestId("controlled-browser-viewer");
    const refreshViewerBtn = screen.getByRole("button", { name: "Atualizar navegador" });
    const fsBtn = screen.getByRole("button", { name: "Tela cheia" });
    expect(viewer).toContainElement(refreshViewerBtn);
    expect(viewer).toContainElement(fsBtn);
    expect(viewer.className).not.toContain("fixed inset-0");

    fireEvent.click(fsBtn);
    expect(viewer.className).toContain("fixed inset-0");
    expect(screen.getByRole("button", { name: "Sair da tela cheia (Esc)" })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(viewer.className).not.toContain("fixed inset-0");
  });

  it("shows active agents, blocklist feeds, and auto-update controls in Configurações tab", async () => {
    render(<ControlledBrowserPage />);
    await waitFor(() => expect(screen.getByText("Navegador Controlado")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Configurações" }));

    expect(screen.getByText("Athos")).toBeInTheDocument();
    expect(screen.getByText("Muse")).toBeInTheDocument();
    expect(screen.getByText("URLhaus Malware Domains (abuse.ch)")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Atualização automática" })).toBeChecked();
  });
});
