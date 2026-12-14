import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "@/i18n";
import { PwaInstallButton } from "./PwaInstallButton";

const mockState = vi.hoisted(() => ({
  available: true,
  installing: false,
  hasNativePrompt: false,
  isAndroidBrowser: true,
  isAppleMobile: false,
  promptResult: false,
}));

vi.mock("@/lib/pwaInstall", () => ({
  get isAndroidBrowser() {
    return mockState.isAndroidBrowser;
  },
  get isAppleMobile() {
    return mockState.isAppleMobile;
  },
  usePwaInstall: () => ({
    available: mockState.available,
    installing: mockState.installing,
    hasNativePrompt: mockState.hasNativePrompt,
  }),
  promptPwaInstallation: vi.fn(async () => mockState.promptResult),
}));

describe("PwaInstallButton (CoreTI style)", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("pt-BR");
    mockState.available = true;
    mockState.installing = false;
    mockState.hasNativePrompt = false;
    mockState.isAndroidBrowser = true;
    mockState.isAppleMobile = false;
    mockState.promptResult = false;
  });

  it("renders CoreTI-style Android APK + Web install buttons and never shows 'Como instalar o PWA'", async () => {
    render(<PwaInstallButton apkAvailable />);

    expect(screen.queryByText(/Como instalar o PWA/i)).not.toBeInTheDocument();

    const apkLink = screen.getByRole("link", { name: "Instalar App Android (com APK)" });
    expect(apkLink).toHaveAttribute("href", "/downloads/forgehub.apk");
    expect(apkLink).toHaveAttribute("download", "forgehub.apk");

    const webBtn = screen.getByRole("button", { name: "Instalar App Android (sem APK · Web)" });
    expect(webBtn).toBeInTheDocument();

    // Clicking when native prompt is unavailable toggles fallback steps
    fireEvent.click(webBtn);
    await waitFor(() => {
      expect(screen.getByText(/Abra o menu ⋮ do navegador/i)).toBeInTheDocument();
    });
  });

  it("renders iOS Web install button without APK link on Apple mobile", async () => {
    mockState.isAndroidBrowser = false;
    mockState.isAppleMobile = true;

    render(<PwaInstallButton apkAvailable />);

    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    const iosBtn = screen.getByRole("button", { name: "Instalar no iOS (sem APK · Tela de Início)" });
    fireEvent.click(iosBtn);
    await waitFor(() => {
      expect(screen.getByText(/Abra o ForgeHub no Safari/i)).toBeInTheDocument();
    });
  });

  it("returns null when installation is not available (already installed / desktop)", () => {
    mockState.available = false;
    const { container } = render(<PwaInstallButton apkAvailable />);
    expect(container.firstChild).toBeNull();
  });
});
