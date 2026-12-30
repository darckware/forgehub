import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import "@/i18n";
import i18n from "@/i18n";
import { apiClient } from "@/lib/api";
import { InstallersPanel } from "./InstallersPanel";

vi.mock("@/lib/api", () => ({
  apiClient: {
    get: vi.fn(),
    downloadFile: vi.fn(),
  },
}));

const INFO = {
  version: "1.0.0",
  checksums_valid: true,
  files: [
    {
      key: "install-windows",
      filename: "install-windows.ps1",
      relative_path: "installers/windows/install-windows.ps1",
      platform: "windows",
      kind: "installer",
      title: "Instalador Windows (PowerShell)",
      description: "Tailscale + OpenSSH + darckware",
      size_bytes: 12000,
      sha256: "a".repeat(64),
      checksum_valid: true,
    },
    {
      key: "install-linux",
      filename: "install-linux.sh",
      relative_path: "installers/linux/install-linux.sh",
      platform: "linux",
      kind: "installer",
      title: "Instalador Linux (Bash)",
      description: "Tailscale + OpenSSH + darckware",
      size_bytes: 11000,
      sha256: "b".repeat(64),
      checksum_valid: true,
    },
    {
      key: "rollback-windows",
      filename: "rollback-windows.ps1",
      relative_path: "rollback/rollback-windows.ps1",
      platform: "windows",
      kind: "rollback",
      title: "Rollback Windows (PowerShell)",
      description: "Reverte regras",
      size_bytes: 3200,
      sha256: "c".repeat(64),
      checksum_valid: true,
    },
    {
      key: "rollback-linux",
      filename: "rollback-linux.sh",
      relative_path: "rollback/rollback-linux.sh",
      platform: "linux",
      kind: "rollback",
      title: "Rollback Linux (Bash)",
      description: "Reverte regras",
      size_bytes: 3100,
      sha256: "d".repeat(64),
      checksum_valid: true,
    },
  ],
  docs: [
    { key: "installation", title: "Instruções de Instalação", filename: "INSTALLATION.md" },
    { key: "security", title: "Segurança", filename: "SECURITY.md" },
    { key: "troubleshooting", title: "Troubleshooting", filename: "TROUBLESHOOTING.md" },
    { key: "rollback", title: "Rollback", filename: "ROLLBACK.md" },
  ],
  changelog: "## [1.0.0] — 2026-12-29\nInicial",
};

function renderPanel(onOpenGenerator = vi.fn()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <InstallersPanel onOpenGenerator={onOpenGenerator} />
    </QueryClientProvider>,
  );
  return { onOpenGenerator };
}

describe("InstallersPanel", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    await i18n.changeLanguage("pt-BR");
    vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
      if (url === "/api/v1/remote-support/info") return INFO as never;
      if (url === "/api/v1/remote-support/docs/installation") {
        return { key: "installation", title: "Instruções de Instalação", filename: "INSTALLATION.md", content: "# Como instalar" } as never;
      }
      if (url === "/api/v1/remote-support/docs/troubleshooting") {
        return { key: "troubleshooting", title: "Troubleshooting", filename: "TROUBLESHOOTING.md", content: "# Erro 401" } as never;
      }
      return { key: "doc", title: "Doc", filename: "DOC.md", content: "# Doc" } as never;
    });
  });

  it("shows version, SHA-256 hashes, downloads, docs, changelog and generator shortcuts", async () => {
    const createObjectURL = vi.fn(() => "blob:test");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    vi.mocked(apiClient.downloadFile).mockResolvedValue({
      blob: new Blob(["# script"]),
      filename: "install-windows.ps1",
    });

    const { onOpenGenerator } = renderPanel();
    expect(await screen.findByText("v1.0.0")).toBeInTheDocument();
    expect(screen.getByText("SHA-256 verificado")).toBeInTheDocument();
    expect(screen.getByText(`SHA-256: ${"a".repeat(64)}`)).toBeInTheDocument();
    expect(await screen.findByText("# Como instalar")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Baixar install-windows.ps1" }));
    await vi.waitFor(() => expect(apiClient.downloadFile).toHaveBeenCalledWith("/api/v1/remote-support/files/install-windows"));

    fireEvent.click(screen.getByRole("tab", { name: "Troubleshooting" }));
    expect(await screen.findByText("# Erro 401")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Histórico de versões" }));
    expect(screen.getByText(/Inicial/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Gerar \.ps1/ }));
    expect(onOpenGenerator).toHaveBeenCalledWith("windows");

    fireEvent.click(screen.getByRole("button", { name: /Gerar \.sh/ }));
    expect(onOpenGenerator).toHaveBeenCalledWith("linux");
  });
});
