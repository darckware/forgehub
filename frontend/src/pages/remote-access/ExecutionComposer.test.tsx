import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import "@/i18n";
import i18n from "@/i18n";
import { apiClient } from "@/lib/api";
import { ExecutionComposer } from "./ExecutionComposer";

vi.mock("@/lib/api", () => ({ apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }));

const machine = (id: string, name: string, os: string) => ({
  id, name, os_family: os, ip_address: "100.64.0.1", kind: "workstation", group_ids: [],
  darckware_client_id: "c1", darckware_client_name: "Gatling", location: null,
});
const script = (over: Record<string, unknown>) => ({
  id: "s1", name: "Reiniciar spooler", category_id: "cat", description: "desc", platform: "windows", risk: "change",
  timeout_seconds: 60, parameters: [{ name: "SERVICE", label: "Serviço", required: true, default: null, secret: false }],
  content: "x", current_version: 3, is_system: false, system_key: null, archived: false, ...over,
});
const SCRIPTS = [
  script({}),
  script({ id: "rdp", name: "Configurar Área de Trabalho Remota (RDP)", system_key: "rdp_setup:windows", is_system: true,
    parameters: [
      { name: "CLIENTE_AUTORIZOU", label: "O cliente autorizou a Área de Trabalho Remota?", required: true, default: "nao", secret: false, options: ["nao", "sim"] },
      { name: "USUARIO_SUPORTE", label: "Usuário local que receberá acesso RDP", required: true, default: null, secret: false },
    ] }),
  script({ id: "rw", name: "Instalar RustDesk", system_key: "rustdesk_install:windows", parameters: [], is_system: true }),
  script({ id: "rl", name: "Instalar RustDesk", platform: "linux", system_key: "rustdesk_install:linux", parameters: [], is_system: true }),
  script({ id: "pw", name: "Alterar senha de usuário", parameters: [
    { name: "USER_LOGIN", label: "Login do usuário", required: true, default: null, secret: false },
    { name: "ACCOUNT_STATE", label: "Conta", required: false, default: "manter", secret: false, options: ["manter", "ativa", "desativada"] },
  ] }),
  script({ id: "vk", name: "Com cofre", parameters: [
    { name: "RUSTDESK_ID_SERVER", label: "Servidor de ID", required: true, default: null, secret: false, vault_secret: "RUSTDESK_SERVER" },
    { name: "RUSTDESK_KEY", label: "Key", required: true, default: null, secret: true, vault_secret: "RUSTDESK_SERVER" },
  ] }),
  script({ id: "ts", name: "Instalar Tailscale", parameters: [
    { name: "TAILSCALE_AUTHKEY", label: "Chave de autenticação", required: true, default: null, secret: true }] }),
  script({ id: "rs-win", name: "Suporte Remoto — Primeiro Acesso", platform: "windows", system_key: "remote_support_installer:windows", is_system: true, parameters: [
    { name: "TAILSCALE_AUTHKEY", label: "Auth Key do Tailscale", required: false, default: null, secret: true },
    { name: "DARCKWARE_PASSWORD", label: "Senha do usuário darckware", required: false, default: null, secret: true },
  ] }),
  script({ id: "rs-lin", name: "Suporte Remoto — Primeiro Acesso", platform: "linux", system_key: "remote_support_installer:linux", is_system: true, parameters: [
    { name: "TAILSCALE_AUTHKEY", label: "Auth Key do Tailscale", required: false, default: null, secret: true },
    { name: "DARCKWARE_PASSWORD", label: "Senha do usuário darckware", required: false, default: null, secret: true },
  ] }),
  script({ id: "dflt", name: "Com padrão", parameters: [{ name: "ID_SERVER", label: "Servidor de ID", required: true, default: "100.105.235.114", secret: false }] }),
];

function renderComposer(props: Partial<Parameters<typeof ExecutionComposer>[0]> = {}) {
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url === "/api/v1/servers") return [machine("w1", "PC-01", "windows"), machine("l1", "srv-lin", "linux")] as never;
    if (url.startsWith("/api/v1/host-scripts/categories")) return [{ id: "cat", slug: "diag", label: "Diagnóstico", description: null }] as never;
    if (url.startsWith("/api/v1/host-scripts")) return SCRIPTS as never;
    if (url.startsWith("/api/v1/client-ops/work-items")) {
      return { items: [{ kind: "ticket", id: "T-7", title: "Impressora parada", tipo: "servico", status: "aberto", stage: "open" }], total: 1, by_stage: {} } as never;
    }
    if (url.startsWith("/api/v1/servers/readiness")) {
      return { entries: [{ server_id: "w1", readiness: "ready", status: "complete" },
        { server_id: "l1", readiness: "not_prepared", status: "not_prepared" }], tailnet_available: true } as never;
    }
    return [] as never;
  });
  const onRan = vi.fn();
  const onScheduled = vi.fn();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><ExecutionComposer onRan={onRan} onScheduled={onScheduled} {...props} /></QueryClientProvider>);
  return { onRan, onScheduled };
}

describe("ExecutionComposer", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    await i18n.changeLanguage("pt-BR");
  });

  it("runs a library script with parameters on the selected machines", async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ id: "e1" } as never);
    const { onRan } = renderComposer();
    fireEvent.click(await screen.findByRole("checkbox", { name: /PC-01/ }));
    fireEvent.change(screen.getByLabelText("Script"), { target: { value: "s1" } });
    expect(screen.getByText("Preencha os parâmetros obrigatórios.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Serviço *"), { target: { value: "spooler" } });
    fireEvent.click(screen.getByRole("button", { name: "Revisar" }));
    expect(screen.getByText("Será executado agora em 1 máquina:")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Executar agora" }));
    await vi.waitFor(() => expect(onRan).toHaveBeenCalled());
    expect(apiClient.post).toHaveBeenCalledWith("/api/v1/host-executions", {
      script_id: "s1", parameter_values: { SERVICE: "spooler" }, server_ids: ["w1"], group_ids: [], timeout_seconds: 60,
    });
  });

  it("schedules a weekly run", async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ id: "sch" } as never);
    const { onScheduled } = renderComposer();
    fireEvent.click(await screen.findByRole("checkbox", { name: /PC-01/ }));
    fireEvent.change(screen.getByLabelText("Script"), { target: { value: "s1" } });
    fireEvent.change(screen.getByLabelText("Serviço *"), { target: { value: "spooler" } });
    fireEvent.click(screen.getByRole("button", { name: "Toda semana" }));
    fireEvent.change(screen.getByLabelText("Nome do agendamento"), { target: { value: "Spooler segunda" } });
    fireEvent.click(screen.getByRole("button", { name: "Seg" }));
    fireEvent.click(screen.getByRole("button", { name: "Revisar" }));
    fireEvent.click(screen.getByRole("button", { name: "Agendar" }));
    await vi.waitFor(() => expect(onScheduled).toHaveBeenCalled());
    expect(apiClient.post).toHaveBeenCalledWith("/api/v1/host-schedules", expect.objectContaining({
      name: "Spooler segunda", script_id: "s1", kind: "weekly", weekdays: [1], time_of_day: "22:00",
      timezone: "America/Sao_Paulo", server_ids: ["w1"],
    }));
  });

  it("picks the system script variant that matches the selected machines", async () => {
    renderComposer({ initialSystem: "rustdesk_install" });
    expect(await screen.findByDisplayValue(/Instalar RustDesk · Windows/)).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("checkbox", { name: /srv-lin/ }));
    expect(await screen.findByDisplayValue(/Instalar RustDesk · Linux/)).toBeInTheDocument();
  });

  it("starts with the machine chosen from its row's Ações menu, and the script variant follows it", async () => {
    renderComposer({ initialSystem: "rustdesk_install", initialMachineIds: ["l1"] });
    expect(await screen.findByRole("checkbox", { name: /srv-lin/ })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: /PC-01/ })).not.toBeChecked();
    expect(await screen.findByDisplayValue(/Instalar RustDesk · Linux/)).toBeInTheDocument();
  });

  it("opens the Windows RDP script with authorization and support-user inputs", async () => {
    renderComposer({ initialSystem: "rdp_setup", initialMachineIds: ["w1"] });
    expect(await screen.findByDisplayValue(/Configurar Área de Trabalho Remota \(RDP\) · Windows/)).toBeInTheDocument();
    expect(screen.getByLabelText("O cliente autorizou a Área de Trabalho Remota? *")).toHaveDisplayValue("Não");
    expect(screen.getByLabelText("Usuário local que receberá acesso RDP *")).toBeInTheDocument();
  });

  it("copies the ready script for a machine without SSH", async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ script_id: "s1", version: 3, shell: "powershell", script: "$SERVICE = 'x'\nRestart" } as never);
    renderComposer();
    await screen.findByRole("option", { name: /Reiniciar spooler/ });
    fireEvent.change(screen.getByLabelText("Script"), { target: { value: "s1" } });
    fireEvent.change(screen.getByLabelText("Serviço *"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: /Copiar script pronto/ }));
    expect(await screen.findByText(/Restart/)).toBeInTheDocument();
    expect(apiClient.post).toHaveBeenCalledWith("/api/v1/host-scripts/s1:render", { parameter_values: { SERVICE: "x" } });
  });

  it("renders a choice parameter as a select and sends the picked value", async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ id: "e2" } as never);
    const { onRan } = renderComposer();
    fireEvent.click(await screen.findByRole("checkbox", { name: /PC-01/ }));
    fireEvent.change(screen.getByLabelText("Script"), { target: { value: "pw" } });
    const state = screen.getByLabelText("Conta");
    expect(state).toHaveDisplayValue("Manter como está");
    fireEvent.change(state, { target: { value: "desativada" } });
    fireEvent.change(screen.getByLabelText("Login do usuário *"), { target: { value: "maria" } });
    fireEvent.click(screen.getByRole("button", { name: "Revisar" }));
    fireEvent.click(screen.getByRole("button", { name: "Executar agora" }));
    await vi.waitFor(() => expect(onRan).toHaveBeenCalled());
    expect(apiClient.post).toHaveBeenCalledWith("/api/v1/host-executions", expect.objectContaining({
      script_id: "pw", parameter_values: { USER_LOGIN: "maria", ACCOUNT_STATE: "desativada" },
    }));
  });

  it("hides ForgeVault-backed parameters and sends none of them", async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ id: "e3" } as never);
    const { onRan } = renderComposer();
    fireEvent.click(await screen.findByRole("checkbox", { name: /PC-01/ }));
    fireEvent.change(screen.getByLabelText("Script"), { target: { value: "vk" } });
    expect(screen.queryByLabelText("Key *")).not.toBeInTheDocument();
    expect(screen.getByText("Servidor de ID, Key: lidos do ForgeVault (RUSTDESK_SERVER) na execução.")).toBeInTheDocument();
    expect(screen.queryByText("Preencha os parâmetros obrigatórios.")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Revisar" }));
    fireEvent.click(screen.getByRole("button", { name: "Executar agora" }));
    await vi.waitFor(() => expect(onRan).toHaveBeenCalled());
    expect(apiClient.post).toHaveBeenCalledWith("/api/v1/host-executions", expect.objectContaining({ script_id: "vk", parameter_values: {} }));
  });

  it("asks a login for a machine without ForgeHub access and sends it with the run", async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ id: "e4" } as never);
    const { onRan } = renderComposer();
    fireEvent.click(await screen.findByRole("checkbox", { name: /srv-lin/ }));
    fireEvent.click(screen.getByRole("radio", { name: "Comando avulso" }));
    fireEvent.change(screen.getByLabelText("Comando"), { target: { value: "uptime" } });
    expect(screen.getByText(/srv-lin ainda não tem o login do ForgeHub/)).toBeInTheDocument();
    expect(screen.getByText("Informe o login e a senha para as máquinas sem acesso do ForgeHub.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Login"), { target: { value: "suporte" } });
    fireEvent.change(screen.getByLabelText("Senha"), { target: { value: "X1!" } });
    fireEvent.click(screen.getByRole("button", { name: "Revisar" }));
    fireEvent.click(screen.getByRole("button", { name: "Executar agora" }));
    await vi.waitFor(() => expect(onRan).toHaveBeenCalled());
    expect(apiClient.post).toHaveBeenCalledWith("/api/v1/host-executions", expect.objectContaining({
      command: "uptime", server_ids: ["l1"], login_user: "suporte", login_password: "X1!",
    }));
  });

  it("records the reason and the client's ticket with the run", async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ id: "e5" } as never);
    const { onRan } = renderComposer();
    fireEvent.click(await screen.findByRole("checkbox", { name: /PC-01/ }));
    fireEvent.change(screen.getByLabelText("Script"), { target: { value: "s1" } });
    fireEvent.change(screen.getByLabelText("Serviço *"), { target: { value: "spooler" } });
    fireEvent.change(screen.getByLabelText("Motivo"), { target: { value: "Fila travada" } });
    fireEvent.change(await screen.findByLabelText("Atendimento do cliente"), { target: { value: "ticket:T-7" } });
    fireEvent.click(screen.getByRole("button", { name: "Revisar" }));
    fireEvent.click(screen.getByRole("button", { name: "Executar agora" }));
    await vi.waitFor(() => expect(onRan).toHaveBeenCalled());
    expect(apiClient.post).toHaveBeenCalledWith("/api/v1/host-executions", expect.objectContaining({
      reason: "Fila travada", darckware_item_kind: "ticket", darckware_item_id: "T-7",
    }));
  });

  it("an ad-hoc command on several machines needs the typed word; canary is sent when chosen", async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ id: "e6" } as never);
    const { onRan } = renderComposer();
    fireEvent.click(await screen.findByRole("checkbox", { name: /PC-01/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: /srv-lin/ }));
    fireEvent.click(screen.getByRole("radio", { name: "Comando avulso" }));
    fireEvent.change(screen.getByLabelText("Comando"), { target: { value: "hostname" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /Canário/ }));
    fireEvent.change(screen.getByLabelText("Login"), { target: { value: "suporte" } });
    fireEvent.change(screen.getByLabelText("Senha"), { target: { value: "X1!" } });
    fireEvent.click(screen.getByRole("button", { name: "Revisar" }));
    const run = screen.getByRole("button", { name: "Executar agora" });
    expect(run).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Digite CONFIRMAR/), { target: { value: "confirmar" } });
    fireEvent.click(run);
    await vi.waitFor(() => expect(onRan).toHaveBeenCalled());
    expect(apiClient.post).toHaveBeenCalledWith("/api/v1/host-executions", expect.objectContaining({
      command: "hostname", canary: true, confirmation: "confirmar",
    }));
  });

  it("links the Tailscale auth key field to the console page where a person generates it", async () => {
    renderComposer();
    fireEvent.click(await screen.findByRole("checkbox", { name: /PC-01/ }));
    fireEvent.change(screen.getByLabelText("Script"), { target: { value: "ts" } });
    const link = screen.getByRole("link", { name: /Gerar auth key no painel da Tailscale/ });
    expect(link).toHaveAttribute("href", "https://login.tailscale.com/admin/settings/keys");
    expect(link).toHaveAttribute("target", "_blank");
  });

  it("never shows a parameter's default value on screen, only that blank uses it", async () => {
    renderComposer();
    fireEvent.click(await screen.findByRole("checkbox", { name: /PC-01/ }));
    fireEvent.change(screen.getByLabelText("Script"), { target: { value: "dflt" } });
    const field = screen.getByLabelText("Servidor de ID *");
    expect(field).toHaveValue("");
    expect(field).not.toHaveAttribute("placeholder", "100.105.235.114");
    expect(screen.queryByText(/100\.105\.235\.114/)).not.toBeInTheDocument();
    expect(screen.getByText("Em branco, usa o valor padrão do script.")).toBeInTheDocument();
    // Blank still counts as filled: the backend applies the default.
    expect(screen.queryByText("Preencha os parâmetros obrigatórios.")).not.toBeInTheDocument();
  });

  it("renders and downloads the first-access script without selecting any machine", async () => {
    const createObjectURL = vi.fn(() => "blob:script");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    vi.mocked(apiClient.post).mockResolvedValue({
      script_id: "rs-lin",
      version: 1,
      shell: "sh",
      script: "#!/usr/bin/env bash\nTAILSCALE_AUTHKEY='tskey-auth-12345678'\nDARCKWARE_PASSWORD='Str0ng!Pass#2026'\necho ok\n",
    } as never);

    renderComposer({ initialSystem: "remote_support_installer", initialPlatform: "linux" });
    expect(await screen.findByText(/Sem máquina selecionada: você já pode baixar/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Auth Key do Tailscale"), { target: { value: "tskey-auth-12345678" } });
    fireEvent.change(screen.getByLabelText("Senha do usuário darckware"), { target: { value: "Str0ng!Pass#2026" } });
    fireEvent.click(screen.getByRole("button", { name: "Baixar .sh" }));

    await vi.waitFor(() =>
      expect(apiClient.post).toHaveBeenCalledWith("/api/v1/host-scripts/rs-lin:render", {
        parameter_values: { TAILSCALE_AUTHKEY: "tskey-auth-12345678", DARCKWARE_PASSWORD: "Str0ng!Pass#2026" },
      }),
    );
    expect(await screen.findByText(/contém credenciais preenchidas/)).toBeInTheDocument();
    expect(screen.getByText(/sudo bash install-linux\.sh/)).toBeInTheDocument();
    expect(createObjectURL).toHaveBeenCalled();
  });
});
