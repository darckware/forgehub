/**
 * Create/edit form for the server inventory.
 *
 * Its own component and its own dialog chrome, replacing the page's shared
 * `ModalShell` for this screen (2026-08-14, Marcelo: "não use o ModalShell,
 * crie um formulario para o cadastro do servidores"). `ModalShell` is a plain
 * centered card with no height budget, so once the key vault and the key
 * fields were added the form outgrew the viewport: the title sat above the top
 * edge and Cancel/Save fell off the bottom, unreachable. Here the dialog is a
 * flex column capped at 85vh -- header and footer stay put, only the field
 * area scrolls, so the actions are always on screen no matter how long the
 * form gets.
 *
 * Validation is React Hook Form + zodResolver over `serverFormSchema`
 * (colocated in `useServers.ts`), the standard the rest of the codebase's
 * forms follow -- the previous version hand-rolled an if-chain.
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import type { z } from "zod";
import { Check, Copy, KeyRound, Loader2, Lock, Power, PowerOff, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { SidePanel } from "@/components/ui/side-panel";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { TokenField } from "@/components/ui/token-field";
import { useDarckwareClients } from "@/hooks/useClientOps";
import { useHostGroups } from "@/hooks/useHostInventory";
import {
  buildServerFormSchema,
  buildServerUpdate,
  resolveLiveServer,
  useCreateServer,
  useServer,
  useServers,
  useToggleServerAccess,
  useUpdateServer,
  type Server,
  type ServerCreate,
  type ServerFormValues,
} from "@/hooks/useServers";
import { apiErrorText } from "@/lib/apiErrorText";
import { useServerKeyVaultViewModel } from "@/hooks/useServerKeyVaultViewModel";

function formatSaveError(error: unknown, fallback: string): string {
  const body = (error as { body?: { detail?: unknown }; status?: unknown } | null | undefined)?.body;
  const status = (error as { status?: unknown } | null | undefined)?.status;
  const detail = body?.detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (item && typeof item === "object" ? (item as { msg?: unknown }).msg : null))
      .filter((msg): msg is string => typeof msg === "string" && msg.length > 0);
    if (messages.length > 0) return messages.join("; ");
  }
  if (typeof status === "number" && status >= 500 && !detail) return fallback;
  const text = apiErrorText(error);
  return text && text !== "undefined" && text !== "null" ? text : fallback;
}

/** Key vault section: keeps an encrypted copy of the identity file on the row
 * and pours it back when the file on the host is gone. Pure render of
 * `useServerKeyVaultViewModel` — no state of its own.
 *
 * Why it exists at all: the row only ever recorded the key's *path*, and a
 * path survives things a key does not. Recreating the Aegis profile directory
 * on 2026-07-07 left the 172.15.2.4/172.15.2.5 identity files behind in a
 * backup directory, and the Workspace terminal simply lost those servers.
 */
function KeyVaultSection({ server }: { server: Server }) {
  const { t } = useTranslation("remoteAccess", { keyPrefix: "servers" });
  const vm = useServerKeyVaultViewModel(server);

  return (
    <div className="space-y-2 rounded-md border border-border/60 p-3">
      <div className="flex items-center justify-between">
        <Label className="flex items-center gap-1.5">
          <Lock className="h-3.5 w-3.5" />
          {t("form.vault.title")}
        </Label>
        <Badge variant={vm.vaulted ? "default" : "outline"} className="text-[10px]">
          {vm.vaulted ? t("form.vault.stored") : t("form.vault.notStored")}
        </Badge>
      </div>
      <p className="text-[11px] text-muted-foreground">
        {t("form.vault.description")}
      </p>
      <div className="space-y-1">
        <Textarea
          value={vm.pastedKey}
          onChange={(e) => vm.setPastedKey(e.target.value)}
          placeholder={t("form.vault.pastePlaceholder")}
          className="resize-none min-h-[56px] font-mono text-[10px]"
          disabled={vm.isBusy}
        />
        <Textarea
          value={vm.pastedPublicKey}
          onChange={(e) => vm.setPastedPublicKey(e.target.value)}
          placeholder={t("form.vault.publicKeyPlaceholder")}
          aria-label={t("form.vault.publicKeyPlaceholder")}
          className="resize-none min-h-[40px] font-mono text-[10px]"
          disabled={vm.isBusy}
        />
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!vm.pastedKey.trim() || vm.isBusy}
          onClick={vm.storePasted}
        >
          {vm.status === "storing" && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}
          {t("form.vault.storePasted")}
        </Button>
      </div>
      {vm.duplicateKeyWith.length > 0 && (
        <p role="status" className="text-[11px] text-amber-700 dark:text-amber-400">
          {t("form.vault.sharedWith", { names: vm.duplicateKeyWith.join(", ") })}
        </p>
      )}
      {vm.publicKeyUnknown && (
        <div role="status" className="flex flex-wrap items-center gap-2 text-[11px] text-amber-700 dark:text-amber-400">
          <span>{t("form.vault.publicUnknown")}</span>
          <Button type="button" variant="outline" size="sm" disabled={vm.isBusy} onClick={vm.fillPublicKey}
            className="max-md:h-auto max-md:whitespace-normal">
            {vm.status === "filling" && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}
            {t("form.vault.fillPublic")}
          </Button>
        </div>
      )}
      {vm.message && <p className="text-[11px] text-emerald-600">{vm.message}</p>}
      {vm.error && <p role="alert" className="text-[11px] text-destructive">{vm.error}</p>}
      <ConfirmDialog
        open={vm.status === "confirming_clear"}
        title={t("form.vault.removeTitle")}
        description={t("form.vault.removeDescription", { name: server.name })}
        confirmLabel={t("form.vault.removeCopy")}
        loading={vm.status === "clearing"}
        onConfirm={vm.confirmClear}
        onCancel={vm.cancelClear}
      />
    </div>
  );
}

/** Key passphrase, built like the agent page's ForgeRouter API key card
 * (2026-08-14, Marcelo: "pode colocar o campo igual a api key do agente"):
 * a Configured/Not set badge, the current value behind an eye toggle, its own
 * Save button and a trash button that clears it after a confirmation.
 *
 * Saving here rather than with the form's Save is what makes the card work
 * like that one: the value is fetched by the admin-only single-server read
 * (`useServer`), so it does not belong to the form's seeded state, and a
 * passphrase can be stored or cleared without validating the rest of the form.
 */
function PassphraseSection({ server }: { server: Server }) {
  const { t } = useTranslation("remoteAccess", { keyPrefix: "servers" });
  const { data: detail, isLoading } = useServer(server.id);
  const updateServer = useUpdateServer();
  const [value, setValue] = useState("");
  const [seededFor, setSeededFor] = useState<string | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);

  // Seed once per server, and again whenever a save brings a new stored value
  // back -- but never on every render, or typing would be overwritten by the
  // value already on file.
  const seedKey = `${server.id}:${detail?.key_passphrase ?? ""}`;
  if (detail && seededFor !== seedKey) {
    setSeededFor(seedKey);
    setValue(detail.key_passphrase ?? "");
  }

  function save(next: string) {
    updateServer.mutate({ id: server.id, data: { key_passphrase: next } });
  }

  return (
    <div className="space-y-2 rounded-md border border-border/60 p-3">
      <div className="flex items-center justify-between">
        <Label className="flex items-center gap-1.5">
          <KeyRound className="h-3.5 w-3.5" />
          {t("form.passphrase.title")}
        </Label>
        <Badge variant={server.key_passphrase_stored ? "default" : "outline"} className="text-[10px]">
          {server.key_passphrase_stored ? t("form.passphrase.configured") : t("form.passphrase.notSet")}
        </Badge>
      </div>
      <p className="text-[11px] text-muted-foreground">
        {t("form.passphrase.description")}
      </p>
      <div className="flex gap-2">
        <div className="flex-1">
          <TokenField
            value={value}
            onChange={setValue}
            placeholder={isLoading ? t("form.loading") : t("form.passphrase.leaveBlank")}
            disabled={isLoading || updateServer.isPending}
          />
        </div>
        <Button
          type="button"
          size="sm"
          disabled={!value || updateServer.isPending}
          onClick={() => save(value)}
        >
          {updateServer.isPending ? (
            <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
          ) : (
            <KeyRound className="mr-1.5 h-3.5 w-3.5" />
          )}
          {t("form.save")}
        </Button>
        {server.key_passphrase_stored && (
          <Button
            type="button"
            variant="outline"
            size="icon"
            className="h-9 w-9"
            title={t("form.passphrase.remove")}
            aria-label={t("form.passphrase.remove")}
            disabled={updateServer.isPending}
            onClick={() => setConfirmRemove(true)}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        )}
      </div>
      {updateServer.isError && <p className="text-[11px] text-destructive">{apiErrorText(updateServer.error)}</p>}
      <ConfirmDialog
        open={confirmRemove}
        title={t("form.passphrase.removeTitle")}
        description={t("form.passphrase.removeDescription", { name: server.name })}
        confirmLabel={t("form.passphrase.removeAction")}
        loading={updateServer.isPending}
        error={updateServer.isError ? apiErrorText(updateServer.error) : null}
        onConfirm={() => {
          updateServer.mutate(
            { id: server.id, data: { key_passphrase: "" } },
            {
              onSuccess: () => {
                setValue("");
                setConfirmRemove(false);
              },
            },
          );
        }}
        onCancel={() => {
          updateServer.reset();
          setConfirmRemove(false);
        }}
      />
    </div>
  );
}

/** The access switch, mirroring the row-level icon in the list. Its own
 * mutation rather than part of the form submit: parking a server is one click
 * with nothing to validate, and it must work whether or not the rest of the
 * form is currently valid. */
function AccessSection({ server }: { server: Server }) {
  const { t } = useTranslation("remoteAccess", { keyPrefix: "servers" });
  const toggleAccess = useToggleServerAccess();
  const enabled = server.access_enabled;

  return (
    <div className="flex items-start justify-between gap-3 rounded-md border border-border/60 p-3">
      <div className="space-y-0.5">
        <Label className="flex items-center gap-1.5">
          {enabled ? <Power className="h-3.5 w-3.5 text-emerald-500" /> : <PowerOff className="h-3.5 w-3.5 text-muted-foreground" />}
          {t("form.access.title")}
        </Label>
        <p className="text-[11px] text-muted-foreground">
          {enabled
            ? t("form.access.enabledDescription")
            : t("form.access.disabledDescription")}
        </p>
      </div>
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={toggleAccess.isPending}
        onClick={() => toggleAccess.mutate(server.id)}
      >
        {toggleAccess.isPending && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}
        {enabled ? t("form.access.turnOff") : t("form.access.turnOn")}
      </Button>
    </div>
  );
}

export function ServerForm({ initial, onClose }: { initial: Server | null; onClose: () => void }) {
  const { t } = useTranslation("remoteAccess", { keyPrefix: "servers" });
  const [saveError, setSaveError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [passphrase, setPassphrase] = useState("");
  const [passphraseTouched, setPassphraseTouched] = useState(false);
  const [groupIds, setGroupIds] = useState<string[]>(initial?.group_ids ?? []);
  const { data: clientList } = useDarckwareClients();
  const { data: hostGroups } = useHostGroups();

  const createServer = useCreateServer();
  const updateServer = useUpdateServer();
  const pending = createServer.isPending || updateServer.isPending;

  // `initial` is the row as it was when the dialog opened. The read-only
  // blocks below (key vault, access switch, stored public key) must show what
  // the row *is* now, or an action taken inside this dialog appears not to
  // have happened -- see resolveLiveServer. The editable fields keep their own
  // form state, seeded once, so a refetch never overwrites typing.
  const { data: servers } = useServers();
  const live = initial ? resolveLiveServer(servers, initial) : null;

  const {
    register,
    handleSubmit,
    watch,
    formState: { errors },
  } = useForm<z.input<ReturnType<typeof buildServerFormSchema>>, unknown, ServerFormValues>({
    resolver: zodResolver(buildServerFormSchema(initial)),
    defaultValues: {
      name: initial?.name ?? "",
      ip_address: initial?.ip_address ?? "",
      remote_user: initial?.remote_user ?? "darckware",
      ssh_port: initial?.ssh_port ?? 22,
      environment: (initial?.environment as "vps" | "semed" | "client") ?? "semed",
      description: initial?.description ?? "",
      kind: initial?.kind ?? "server",
      os_family: initial?.os_family ?? "",
      admin_user: initial?.admin_user ?? "",
      darckware_client_id: initial?.darckware_client_id ?? "",
      location: initial?.location ?? "",
    },
  });
  const kind = watch("kind");
  const selectedClientId = watch("darckware_client_id");
  // Groups offered: the selected client's, plus groups with no client.
  const groupChoices = (hostGroups ?? []).filter(
    (g) => !g.darckware_client_id || g.darckware_client_id === (selectedClientId || null),
  );

  function onSubmit(values: ServerFormValues) {
    setSaveError(null);
    const selectedClientName =
      clientList?.items.find((c) => c.id === values.darckware_client_id)?.company_name
      ?? (values.darckware_client_id === initial?.darckware_client_id ? initial?.darckware_client_name : null)
      ?? null;
    const filteredGroupIds = hostGroups !== undefined
      ? groupIds.filter((id) => groupChoices.some((g) => g.id === id))
      : undefined;

    if (initial) {
      const diff = buildServerUpdate(initial, values, {
        groupIds: values.kind === "workstation" ? filteredGroupIds : undefined,
        clientName: selectedClientName,
      });
      if (passphraseTouched) diff.key_passphrase = passphrase;
      updateServer.mutate(
        { id: initial.id, data: diff },
        {
          onSuccess: onClose,
          onError: (error) => setSaveError(formatSaveError(error, t("form.saveFailed"))),
        },
      );
      return;
    }

    const payload: ServerCreate = {
      name: values.name,
      ip_address: values.ip_address,
      remote_user: values.remote_user,
      ssh_port: values.ssh_port,
      environment: values.environment,
      description: values.description?.trim() || null,
      kind: values.kind,
      os_family: values.os_family || null,
      admin_user: values.admin_user?.trim() || null,
      darckware_client_id: values.darckware_client_id || null,
      darckware_client_name: selectedClientName,
      location: values.location?.trim() || null,
      group_ids: filteredGroupIds ?? [],
    };
    // Only send the passphrase when the field was actually touched: an
    // untouched field is empty because the form never receives the stored
    // value, and sending "" would clear a passphrase nobody meant to remove.
    if (passphraseTouched) payload.key_passphrase = passphrase;

    createServer.mutate(payload, {
      onSuccess: onClose,
      onError: (error) => setSaveError(formatSaveError(error, t("form.createFailed"))),
    });
  }

  return (
    // A right-hand panel, not a centered modal (2026-10-18, Marcelo: "remover a
    // tela de editar servidor do modal, adicione a tela a direita"): full
    // height, the machine list still visible beside it; full width on a phone.
    // Header and actions stay fixed; only the fields scroll (SidePanel).
    <SidePanel
      as="form"
      noValidate
      onSubmit={handleSubmit(onSubmit)}
      onClose={onClose}
      busy={pending}
      titleId="server-form-title"
      title={initial ? t("form.editTitle") : t("form.newTitle")}
      closeLabel={t("form.cancel")}
      footer={
        <>
          {saveError && <p className="mr-auto text-xs text-destructive">{saveError}</p>}
          <Button type="button" variant="outline" size="sm" onClick={onClose} disabled={pending}>
            {t("form.cancel")}
          </Button>
          <Button type="submit" size="sm" disabled={pending}>
            {pending && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}
            {t("form.save")}
          </Button>
        </>
      }
    >
      <div className="space-y-1">
        <Label htmlFor="server-name">{t("form.name")}</Label>
        <Input id="server-name" {...register("name")} placeholder="srv-app01" />
        {errors.name && <p className="text-[11px] text-destructive">{errors.name.message}</p>}
      </div>

      <div className="grid grid-cols-3 gap-3">
        <div className="col-span-2 space-y-1">
          <Label>{t("form.ipAddress")}</Label>
          <Input {...register("ip_address")} placeholder="172.15.2.2" />
          {errors.ip_address && <p className="text-[11px] text-destructive">{errors.ip_address.message}</p>}
        </div>
        <div className="space-y-1">
          <Label>{t("form.sshPort")}</Label>
          <Input type="number" {...register("ssh_port", { valueAsNumber: true })} />
          {errors.ssh_port && <p className="text-[11px] text-destructive">{errors.ssh_port.message}</p>}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <Label>{t("form.remoteUser")}</Label>
          <Input {...register("remote_user")} placeholder="darckware" />
          {errors.remote_user && <p className="text-[11px] text-destructive">{errors.remote_user.message}</p>}
        </div>
        <div className="space-y-1">
          <Label>{t("form.group")}</Label>
          <select
            {...register("environment")}
            className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
          >
            <option value="vps">{t("form.groups.vps")}</option>
            <option value="semed">{t("form.groups.semed")}</option>
            <option value="client">{t("form.groups.client")}</option>
          </select>
          {errors.environment && <p className="text-[11px] text-destructive">{errors.environment.message}</p>}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <Label>{t("form.kind")}</Label>
          <select {...register("kind")} className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring">
            <option value="server">{t("form.kinds.server")}</option>
            <option value="workstation">{t("form.kinds.workstation")}</option>
          </select>
        </div>
        <div className="space-y-1">
          <Label>{t("form.os")}</Label>
          <select {...register("os_family")} className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring">
            <option value="">{t("form.osNotSet")}</option>
            <option value="windows">Windows</option>
            <option value="linux">Linux</option>
            <option value="macos">macOS</option>
          </select>
        </div>
      </div>

      {kind === "workstation" && (
        <div className="space-y-4 rounded-md border border-border p-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label>{t("form.client")}</Label>
              <select {...register("darckware_client_id")} className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring">
                <option value="">{t("form.noClient")}</option>
                {initial?.darckware_client_id
                  && !clientList?.items.some((c) => c.id === initial.darckware_client_id) && (
                  <option value={initial.darckware_client_id}>
                    {initial.darckware_client_name ?? initial.darckware_client_id}
                  </option>
                )}
                {clientList?.items.map((c) => (
                  <option key={c.id} value={c.id}>{c.company_name}</option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <Label>{t("form.adminUser")}</Label>
              <Input {...register("admin_user")} placeholder="Administrador" className="max-md:text-base" />
              <p className="text-[11px] text-muted-foreground">{t("form.adminUserHelp")}</p>
            </div>
          </div>
          <div className="space-y-1">
            <Label>{t("form.location")}</Label>
            <Input {...register("location")} placeholder={t("form.locationExample")} className="max-md:text-base" />
          </div>
          <fieldset className="space-y-1">
            <legend className="text-sm font-medium">{t("form.hostGroups")}</legend>
            {groupChoices.length === 0 ? (
              <p className="text-[11px] text-muted-foreground">{t("form.noHostGroups")}</p>
            ) : (
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                {groupChoices.map((g) => (
                  <label key={g.id} className="flex items-center gap-1.5 text-sm">
                    <input
                      type="checkbox"
                      checked={groupIds.includes(g.id)}
                      onChange={(e) =>
                        setGroupIds((cur) => (e.target.checked ? [...cur, g.id] : cur.filter((id) => id !== g.id)))
                      }
                    />
                    {g.name}
                  </label>
                ))}
              </div>
            )}
          </fieldset>
          {initial?.tailnet_name && (
            <p className="text-[11px] text-muted-foreground">
              {t("form.tailnetLinked", { name: initial.tailnet_name })}
            </p>
          )}
        </div>
      )}

      {live ? <PassphraseSection server={live} /> : (
        // No row yet, so there is nothing to save a passphrase against --
        // it rides along with the create payload instead.
        <div className="space-y-1">
          <Label className="flex items-center gap-1.5">
            <KeyRound className="h-3.5 w-3.5" />
            {t("form.passphrase.title")}
          </Label>
          <TokenField
            value={passphrase}
            onChange={(v) => {
              setPassphrase(v);
              setPassphraseTouched(true);
            }}
            placeholder={t("form.passphrase.leaveBlank")}
            disabled={pending}
          />
          <p className="text-[11px] text-muted-foreground">{t("form.passphrase.encrypted")}</p>
        </div>
      )}

      {live && <AccessSection server={live} />}
      {live && <KeyVaultSection server={live} />}

      <div className="space-y-1">
        <Label>{t("form.description")}</Label>
        <Textarea className="resize-none" {...register("description")} placeholder={t("form.descriptionExample")} />
      </div>

      {live?.public_key && (
        <div className="space-y-1">
          <Label>{t("form.publicKey")}</Label>
          <div className="flex items-start gap-2">
            <Textarea readOnly value={live.public_key} className="resize-none min-h-[56px] flex-1 font-mono text-[10px]" />
            <Button
              type="button"
              variant="outline"
              size="icon"
              title={t("form.copyPublicKey")}
              onClick={() => {
                void navigator.clipboard.writeText(live.public_key ?? "");
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }}
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
            </Button>
          </div>
          <p className="text-[11px] text-muted-foreground">
            {t("form.publicKeyHelp")}
          </p>
        </div>
      )}
    </SidePanel>
  );
}
