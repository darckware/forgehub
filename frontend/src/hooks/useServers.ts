import { useCallback, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { apiClient } from "@/lib/api";

export type HostKind = "server" | "workstation";
export type HostOsFamily = "linux" | "windows" | "macos";

export interface Server {
  id: string;
  name: string;
  ip_address: string;
  remote_user: string;
  ssh_port: number;
  ssh_key_path: string | null;
  public_key: string | null;
  /** An encrypted copy of the identity file is vaulted on the row. The key
   * material itself is never sent to the browser -- see the backend's
   * Server.private_key_encrypted note for why the copy exists at all. */
  private_key_stored: boolean;
  /** A passphrase for that key is on file. Like the key, never sent to the
   * browser -- the form renders "stored" from this boolean alone. */
  key_passphrase_stored: boolean;
  /** "Enroll station" stored the login's password (never sent; see
   * useRevealLoginPassword in useHostInventory.ts). */
  login_password_stored?: boolean;
  /** Password is referenced in ForgeVault rather than legacy encrypted storage. */
  login_password_in_vault?: boolean;
  /** Candidate credentials await application and explicit key validation. */
  preparation_pending?: boolean;
  pending_ssh_port?: number | null;
  /** Exact darckware identity was verified with the active machine key. */
  access_verified_at?: string | null;
  /** RustDesk ID and whether its permanent password is on file (recorded by
   * the RustDesk system scripts after they succeed). */
  rustdesk_id?: string | null;
  rustdesk_password_stored?: boolean;
  /** The SSH key lives in ForgeVault; the terminal asks the backend for the
   * command (it points at the bridge's in-memory agent, no key file). */
  ssh_key_in_vault?: boolean;
  /** List only: other machines already sharing this row's key (public key,
   * ForgeVault secret or key file) -- rows from before rule 3 (one key per
   * machine). Names only. */
  duplicate_key_with?: string[];
  /** List only: the key is in ForgeVault but its public half is missing or
   * unreadable, so rule 3 can't compare it with other machines. */
  key_public_unknown?: boolean;
  /** ForgeHub-side access switch. False parks the server: no status probe, no
   * terminal -- while the key, the vaulted copy and the server itself are all
   * left exactly as they were. */
  access_enabled: boolean;
  environment?: "vps" | "semed" | "client" | string;
  description: string | null;
  /** "workstation" since the Remote Access rework (2026-10-15): a client's
   * computer, maintained over the tailnet. Same row, same key/probe/terminal. */
  kind: HostKind;
  /** Picks the preparation/install script and the shell. Null = not stated. */
  os_family: HostOsFamily | null;
  /** Local administrator login used once to install the key. The password is
   * typed per action and never stored. */
  admin_user: string | null;
  darckware_client_id: string | null;
  darckware_client_name: string | null;
  location: string | null;
  /** Stable Tailscale node ID (set by "Sync from tailnet"). */
  tailnet_node_id: string | null;
  tailnet_name: string | null;
  group_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface ServerDetail extends Server {
  /** Decrypted, admin-only, single-server read only. */
  key_passphrase: string | null;
}

export interface ServerCreate {
  name: string;
  ip_address: string;
  remote_user: string;
  ssh_port?: number;
  /** Write-only. Omit to keep whatever is stored (the form never receives it);
   * send "" to clear it. */
  key_passphrase?: string | null;
  access_enabled?: boolean;
  environment?: "vps" | "semed" | "client" | string;
  description?: string | null;
  kind?: HostKind;
  os_family?: HostOsFamily | null;
  admin_user?: string | null;
  darckware_client_id?: string | null;
  darckware_client_name?: string | null;
  location?: string | null;
  /** Replaces the machine's group memberships when sent. */
  group_ids?: string[];
}

/** Builds the terminal SSH command for a registered server, picking the auth
 * form from whether a key is on file -- the two modes the inventory supports:
 *
 *  - Key on file  -> `ssh -i <key> ...`: key authentication, no password.
 *  - No key on file -> let the host's own ~/.ssh/config decide, and allow a
 *    password prompt as the fallback. The host's HermesOps-managed config
 *    hardens 172.15.* to key-only (`BatchMode yes` + `PasswordAuthentication
 *    no`), which would make a bare `ssh user@ip` fail instantly without ever
 *    prompting, so those two are overridden here -- per connection, never
 *    globally.
 *
 *    `PubkeyAuthentication=no` used to be in that override set, and was the
 *    bug (2026-08-14): "no key *in ForgeHub's row*" is not "no key on the
 *    host". Every row in the inventory has a NULL ssh_key_path (the keys were
 *    installed by HermesOps' own sync, which writes ~/.ssh/config and never
 *    touches this table), so disabling pubkey auth turned a connection that
 *    works from any shell into a password prompt for a password nobody has --
 *    the account is key-only by design. Dropping it costs nothing in the
 *    genuinely keyless case: ssh simply finds no identity and moves on to the
 *    password prompt.
 */
export function buildSshCommand(server: Server): string {
  const parts = ["ssh"];
  parts.push("-o", "PasswordAuthentication=yes", "-o", "BatchMode=no");
  if (server.ssh_port && server.ssh_port !== 22) parts.push("-p", String(server.ssh_port));
  parts.push(`${server.remote_user}@${server.ip_address}`);
  return parts.join(" ");
}

/** Re-reads a row that was captured earlier -- typically the `Server` a dialog
 * was opened with -- from the live list.
 *
 * A dialog that holds the object it was opened with never sees the result of
 * its own mutations (2026-08-14): the key-vault actions invalidate
 * `["servers"]` and the table below updates, but the captured object does not,
 * so the vault section kept reading "No copy stored" (and "Restore to host"
 * stayed disabled) after a key had just been stored, until the dialog was
 * closed and reopened. Same for the public key the "copy public key" button
 * persists.
 *
 * Falls back to the captured row while the list is still loading, and if the
 * row is gone -- an open dialog should keep rendering what it had rather than
 * blank out because the row was deleted in another tab.
 */
export function resolveLiveServer(servers: Server[] | undefined, captured: Server): Server {
  return servers?.find((s) => s.id === captured.id) ?? captured;
}

export type ServerUpdate = Partial<ServerCreate>;

/** Validation for the create/edit form (`ServerForm.tsx`). Colocated with the
 * domain hook, per the coding standard's rule for Zod schemas.
 *
 * `key_passphrase` is intentionally unconstrained: any string is a valid
 * passphrase, and an empty one is the documented way to clear a stored value.
 */
export const serverFormSchema = z.object({
  name: z.string().trim().min(1, "Name is required").max(255),
  ip_address: z.string().trim().min(1, "IP address is required").max(100),
  remote_user: z.string().trim().min(1, "Remote user is required").max(100),
  // Registered with `valueAsNumber`, so the field arrives here already a
  // number (NaN when blank, which fails the type check with the message
  // below) -- no z.coerce, which would leave input and output types different
  // and force a three-generic useForm.
  ssh_port: z
    .number({ error: ({ input }) => input === undefined ? "Required" : "Port must be a number between 1 and 65535" })
    .int()
    .min(1, "Port must be between 1 and 65535")
    .max(65535, "Port must be between 1 and 65535"),
  key_passphrase: z.string().optional(),
  environment: z.enum(["vps", "semed", "client"]).default("semed"),
  description: z.string().optional(),
  kind: z.enum(["server", "workstation"]).default("server"),
  // "" = not stated (the select's empty option); sent as null.
  os_family: z.enum(["", "linux", "windows", "macos"]).default(""),
  admin_user: z.string().trim().max(100).optional(),
  darckware_client_id: z.string().optional(),
  location: z.string().trim().max(255).optional(),
});

export type ServerFormValues = z.infer<typeof serverFormSchema>;

/** Unprepared tailnet-synced (`remote_user === ""`) and waiting-to-join
 * enrolled (`ip_address === ""`) hosts must still allow metadata/name edits
 * without inventing credentials they do not have yet. */
export function buildServerFormSchema(initial: Server | null) {
  if (!initial) return serverFormSchema;
  return serverFormSchema.extend({
    ip_address: initial.ip_address === ""
      ? z.string().trim().max(100)
      : serverFormSchema.shape.ip_address,
    remote_user: initial.remote_user === ""
      ? z.string().trim().max(100)
      : serverFormSchema.shape.remote_user,
  });
}

/** Computes a minimal `ServerUpdate` containing only fields changed from
 * `initial`, so renaming a host never resends or disturbs access settings,
 * passphrases, or group memberships. */
export function buildServerUpdate(
  initial: Server,
  values: ServerFormValues,
  options?: { groupIds?: string[]; clientName?: string | null },
): ServerUpdate {
  const diff: ServerUpdate = {};
  const name = values.name.trim();
  if (name !== initial.name) diff.name = name;
  const ip = values.ip_address.trim();
  if (ip !== initial.ip_address) diff.ip_address = ip;
  const user = values.remote_user.trim();
  if (user !== initial.remote_user) diff.remote_user = user;
  if (values.ssh_port !== initial.ssh_port) diff.ssh_port = values.ssh_port;
  if (values.environment !== initial.environment) diff.environment = values.environment;
  const desc = values.description?.trim() || null;
  if (desc !== (initial.description ?? null)) diff.description = desc;
  if (values.kind !== initial.kind) diff.kind = values.kind;
  const os = values.os_family || null;
  if (os !== (initial.os_family ?? null)) diff.os_family = os;
  const adminUser = values.admin_user?.trim() || null;
  if (adminUser !== (initial.admin_user ?? null)) diff.admin_user = adminUser;
  const clientId = values.darckware_client_id || null;
  if (clientId !== (initial.darckware_client_id ?? null)) {
    diff.darckware_client_id = clientId;
    diff.darckware_client_name = clientId ? (options?.clientName ?? null) : null;
  }
  const loc = values.location?.trim() || null;
  if (loc !== (initial.location ?? null)) diff.location = loc;
  if (options?.groupIds !== undefined) {
    const prev = [...initial.group_ids].sort();
    const next = [...new Set(options.groupIds)].sort();
    if (prev.length !== next.length || prev.some((id, idx) => id !== next[idx])) {
      diff.group_ids = options.groupIds;
    }
  }
  return diff;
}

export interface ServerImportResult {
  created: number;
  updated: number;
  errors: string[];
}

export type ServerCheckStatus = "online" | "offline" | "unreachable" | "auth_failed" | "key_missing" | "no_key" | "disabled" | "probe_error";

export interface ServerCheckResult {
  server_id: string;
  status: ServerCheckStatus;
  detail: string;
}

const SERVERS_KEY = ["servers"] as const;

export function useServers() {
  return useQuery<Server[]>({
    queryKey: SERVERS_KEY,
    queryFn: () => apiClient.get("/api/v1/servers"),
    staleTime: 30_000,
  });
}

/** Single-server read. Admin-only on the backend, and the only response that
 * carries `key_passphrase` decrypted -- the list never does. Mirrors how the
 * agent detail query feeds the ForgeRouter API key card. Not used for the
 * table; only the edit form needs it. */
export function useServer(id: string | undefined) {
  return useQuery<ServerDetail>({
    queryKey: [...SERVERS_KEY, id],
    queryFn: () => apiClient.get(`/api/v1/servers/${id}`),
    enabled: Boolean(id),
    staleTime: 30_000,
  });
}

export function useCreateServer() {
  const qc = useQueryClient();
  return useMutation<Server, Error, ServerCreate>({
    mutationFn: (data) => apiClient.post("/api/v1/servers", data),
    onSuccess: () => qc.invalidateQueries({ queryKey: SERVERS_KEY }),
  });
}

export function useUpdateServer() {
  const qc = useQueryClient();
  return useMutation<Server, Error, { id: string; data: ServerUpdate }>({
    mutationFn: ({ id, data }) => apiClient.put(`/api/v1/servers/${id}`, data),
    onSuccess: () => qc.invalidateQueries({ queryKey: SERVERS_KEY }),
  });
}

export function useDeleteServer() {
  const qc = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: (id) => apiClient.delete(`/api/v1/servers/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: SERVERS_KEY }),
  });
}

export function useImportServers() {
  const qc = useQueryClient();
  return useMutation<ServerImportResult, Error, string>({
    mutationFn: (csv_text) => apiClient.post("/api/v1/servers/import", { csv_text }),
    onSuccess: () => qc.invalidateQueries({ queryKey: SERVERS_KEY }),
  });
}

export interface ServerInstallKeyResult {
  ok: boolean;
  steps: string[];
  error: string | null;
  failed_step: string | null;
  key_path: string | null;
  public_key: string | null;
  /** "switched" (the new key is in ForgeVault and verified) or "failed: …". */
  vault?: string | null;
}

/** One-shot dedicated-key installation (generate on host + ssh-copy-id +
 * verify). The password travels only inside this request. */
export function useInstallServerKey() {
  const qc = useQueryClient();
  return useMutation<
    ServerInstallKeyResult,
    Error,
    { id: string; password: string; remote_user?: string; admin_user?: string | null; ssh_port?: number }
  >({
    mutationFn: async ({ id, password, remote_user, admin_user, ssh_port }) => {
      // Persist first: installation, readiness probes and the terminal all read this port.
      if (ssh_port !== undefined) await apiClient.put(`/api/v1/servers/${id}`, { ssh_port });
      return apiClient.post(`/api/v1/servers/${id}/install-key`, {
        password,
        remote_user: remote_user ?? null,
        admin_user: admin_user ?? null,
      });
    },
    onSettled: () => qc.invalidateQueries({ queryKey: SERVERS_KEY }),
  });
}

export interface ServerKeyVaultResult {
  server_id: string;
  private_key_stored: boolean;
  key_path?: string | null;
  written?: string[];
}

/** Stores a pasted private key directly in ForgeVault. */
export function useStoreServerKey() {
  const qc = useQueryClient();
  return useMutation<ServerKeyVaultResult, Error, { id: string; private_key: string; public_key?: string | null }>({
    mutationFn: ({ id, private_key, public_key }) =>
      apiClient.put(`/api/v1/servers/${id}/key`, { private_key, public_key: public_key || null }),
    onSuccess: () => qc.invalidateQueries({ queryKey: SERVERS_KEY }),
  });
}

/** Fills the public half of a machine's ForgeVault key from the bridge's
 * in-memory agent (public keys only). 409 SSH_KEY_IN_USE when that key is
 * already another machine's; nothing is written then. */
export function useFillServerPublicKey() {
  const qc = useQueryClient();
  return useMutation<{ server_id: string; public_key: string }, Error, string>({
    mutationFn: (id) => apiClient.post(`/api/v1/servers/${id}/public-key:fill`),
    onSuccess: () => qc.invalidateQueries({ queryKey: SERVERS_KEY }),
  });
}

/** Turns ForgeHub's use of a server on or off without deleting anything --
 * no key removed here, nothing revoked on the server itself. Returns the
 * updated row. */
export function useToggleServerAccess() {
  const qc = useQueryClient();
  return useMutation<Server, Error, string>({
    mutationFn: (id) => apiClient.post(`/api/v1/servers/${id}/access:toggle`),
    onSuccess: () => qc.invalidateQueries({ queryKey: SERVERS_KEY }),
  });
}

/** Drops the vaulted copy. Never touches the file on the host. */
export function useClearServerKey() {
  const qc = useQueryClient();
  return useMutation<ServerKeyVaultResult, Error, string>({
    mutationFn: (id) => apiClient.delete(`/api/v1/servers/${id}/key`),
    onSuccess: () => qc.invalidateQueries({ queryKey: SERVERS_KEY }),
  });
}

/** On-demand SSH reachability probe -- not cached/invalidated via react-query
 * since each result is a live, ephemeral snapshot (see backend's
 * ServerCheckResult docstring). Callers track results in local state. */
export function useCheckServer() {
  return useMutation<ServerCheckResult, Error, string>({
    mutationFn: (id) => apiClient.post(`/api/v1/servers/${id}/check`),
  });
}

export interface ServerStatusProbe {
  /** Last result per server id. Absent means "not probed yet". */
  statuses: Record<string, ServerCheckResult>;
  checkingIds: Set<string>;
  isChecking: boolean;
  checkOne: (id: string) => void;
  /** Probes every *enabled* server. A parked one is skipped rather than
   * probed: the backend answers "disabled" without touching the network
   * anyway, and a bulk check should not spend a request per server it was told
   * not to use. */
  checkAll: (servers: Server[]) => void;
  /** Record the parked state without a round trip, for the moment the access
   * switch is flipped. */
  markDisabled: (id: string) => void;
  /** Forget a result, so the row reads "not checked" until re-probed. */
  clearStatus: (id: string) => void;
}

/** Shared probe state for every screen that shows live server status: the
 * Servers page's table and the Workspace toolbar's SSH menu.
 *
 * A hook rather than a copy in each screen because the tricky part is not the
 * request but the bookkeeping around it -- see checkOne's note on mutateAsync,
 * which is a bug the second copy would have had to rediscover.
 */
export function useServerStatusProbe(): ServerStatusProbe {
  const checkServer = useCheckServer();
  const [statuses, setStatuses] = useState<Record<string, ServerCheckResult>>({});
  const [checkingIds, setCheckingIds] = useState<Set<string>>(new Set());

  const checkOne = useCallback(
    (id: string) => {
      setCheckingIds((prev) => new Set(prev).add(id));
      // mutateAsync's returned promise is bound to this specific call, unlike
      // mutate()'s { onSuccess, onSettled } options -- those are stored on the
      // single shared mutation observer, so firing many mutate() calls back to
      // back (checkAll below) would leave only the *last* call's callbacks
      // installed, silently dropping updates for every earlier server.
      checkServer
        .mutateAsync(id)
        .then((result) => setStatuses((prev) => ({ ...prev, [id]: result })))
        .catch((error: unknown) => {
          setStatuses((prev) => ({
            ...prev,
            [id]: {
              server_id: id,
              status: "probe_error",
              detail: error instanceof Error ? error.message : "Server status probe failed",
            },
          }));
        })
        .finally(() =>
          setCheckingIds((prev) => {
            const next = new Set(prev);
            next.delete(id);
            return next;
          }),
        );
    },
    [checkServer],
  );

  const checkAll = useCallback(
    (servers: Server[]) => {
      servers.filter((s) => s.access_enabled).forEach((s) => checkOne(s.id));
    },
    [checkOne],
  );

  const markDisabled = useCallback((id: string) => {
    setStatuses((prev) => ({
      ...prev,
      [id]: {
        server_id: id,
        status: "disabled",
        detail: "Access is turned off in ForgeHub — the key is untouched",
      },
    }));
  }, []);

  const clearStatus = useCallback((id: string) => {
    setStatuses((prev) => {
      const next = { ...prev };
      delete next[id];
      return next;
    });
  }, []);

  return {
    statuses,
    checkingIds,
    isChecking: checkingIds.size > 0,
    checkOne,
    checkAll,
    markDisabled,
    clearStatus,
  };
}


/** The terminal command for a machine: from the backend when its key is in
 * ForgeVault (in-memory agent), else built locally (buildSshCommand). */
export async function resolveSshCommand(server: Server): Promise<string> {
  if (!server.ssh_key_in_vault) return buildSshCommand(server);
  const out = await apiClient.post<{ command: string }>(`/api/v1/servers/${server.id}/terminal-command`, {});
  return out.command;
}
