import { useEffect, useId, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Check, Copy, GlobeLock, Loader2, Save, Shuffle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { AvatarPicker } from "@/components/ui/avatar-picker";
import { PasswordInput } from "@/components/ui/password-input";
import { PasswordStrength, isPasswordPolicySatisfied } from "@/components/ui/password-strength";
import { StatusBadge } from "@/components/ui/status-badge";
import { copyText, generateStrongPassword } from "@/lib/passwordGenerator";
import type { AuthUser } from "@/store/authStore";
import { useCreateUser, useUpdateUser, useProfiles } from "@/hooks/useAuth";
import { useTranslation } from "react-i18next";
import UserConnections from "./UserConnections";

const schema = z.object({
  username: z.string().trim().min(1).max(100),
  password: z.string(),
  email: z.union([z.literal(""), z.string().email()]),
  full_name: z.string(),
  user_type: z.enum(["admin", "user", "agent"]),
  profile_id: z.string(),
  is_active: z.boolean(),
  must_change_password: z.boolean(),
});
type Values = z.infer<typeof schema>;

export default function UserForm({ user, onClose }: { user?: AuthUser; onClose: () => void }) {
  const { t } = useTranslation("users");
  const { data: profiles } = useProfiles();
  const create = useCreateUser();
  const update = useUpdateUser();
  const [avatar, setAvatar] = useState<string | null>(user?.avatar_data_url ?? null);
  const [avatarError, setAvatarError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);
  const [passwordCopied, setPasswordCopied] = useState(false);
  const [copyError, setCopyError] = useState<string | null>(null);
  const [weakPassword, setWeakPassword] = useState(false);
  const [concurrency, setConcurrency] = useState<"single" | "multiple">(
    user?.connection_policy?.concurrency ?? "multiple",
  );
  const [timeoutHours, setTimeoutHours] = useState<1 | 8 | 24 | 72>(
    user?.connection_policy?.timeout_hours ?? 8,
  );
  const [revokeOnReset, setRevokeOnReset] = useState<boolean>(
    user?.connection_policy?.revoke_existing_on_reset ?? true,
  );
  const [allowedIpsText, setAllowedIpsText] = useState<string>(
    (user?.connection_policy?.allowed_ip_ranges ?? []).join(", "),
  );
  const [blockedIpsText, setBlockedIpsText] = useState<string>(
    (user?.connection_policy?.blocked_ip_ranges ?? []).join(", "),
  );
  const copyTimerRef = useRef<number | null>(null);
  const passwordInputId = useId();

  const initialType: "admin" | "user" | "agent" =
    user?.user_type ?? (user?.is_admin ? "admin" : "user");

  const { register, handleSubmit, watch, setValue, formState: { errors, dirtyFields } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      username: user?.username ?? "",
      password: "",
      email: user?.email ?? "",
      full_name: user?.full_name ?? "",
      user_type: initialType,
      profile_id: user?.profile_id ?? "",
      is_active: user?.is_active ?? true,
      must_change_password: user ? Boolean(user.must_change_password) : true,
    },
  });

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  const usernameVal = watch("username");
  const passwordVal = watch("password");
  const userTypeVal = watch("user_type");
  const isAdminVal = userTypeVal === "admin";
  const pending = create.isPending || update.isPending;

  function clearCopyTimer() {
    if (copyTimerRef.current !== null) {
      window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = null;
    }
  }

  function handleGeneratePassword() {
    clearCopyTimer();
    const generated = generateStrongPassword(32);
    setValue("password", generated, { shouldDirty: true, shouldValidate: true });
    if (user && !dirtyFields.must_change_password) {
      setValue("must_change_password", true);
    }
    setShowPassword(true);
    setPasswordCopied(false);
    setCopyError(null);
    setWeakPassword(false);
  }

  async function handleCopyPassword() {
    if (!passwordVal) return;
    clearCopyTimer();
    setCopyError(null);
    const ok = await copyText(passwordVal);
    if (ok) {
      setPasswordCopied(true);
      copyTimerRef.current = window.setTimeout(() => {
        setPasswordCopied(false);
        copyTimerRef.current = null;
      }, 1800);
    } else {
      setCopyError(t("users.form.copyError"));
    }
  }

  const passwordValid = user
    ? passwordVal.length === 0 || isPasswordPolicySatisfied(passwordVal)
    : isPasswordPolicySatisfied(passwordVal);

  const onSubmit = handleSubmit(async (values) => {
    if (!passwordValid) {
      setWeakPassword(true);
      return;
    }
    setWeakPassword(false);
    const { password, profile_id, user_type, ...rest } = values;
    const is_admin = user_type === "admin";
    const allowed_ip_ranges = allowedIpsText
      .split(/[\s,;]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    const blocked_ip_ranges = blockedIpsText
      .split(/[\s,;]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    const connection_policy = {
      concurrency,
      timeout_hours: timeoutHours,
      revoke_existing_on_reset: revokeOnReset,
      allowed_ip_ranges,
      blocked_ip_ranges,
    };
    try {
      if (user) {
        await update.mutateAsync({
          id: user.id,
          body: {
            ...rest,
            user_type,
            is_admin,
            password: password || undefined,
            profile_id: is_admin ? null : profile_id || null,
            avatar_data_url: avatar,
            connection_policy,
          },
        });
      } else {
        await create.mutateAsync({
          ...rest,
          user_type,
          is_admin,
          password,
          profile_id: is_admin ? undefined : profile_id || undefined,
          avatar_data_url: avatar,
          connection_policy,
        });
      }
      onClose();
    } catch {
      /* mutation error is shown below */
    }
  });

  const canSave = !pending && usernameVal.trim().length > 0 && passwordValid;

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <div>
        <AvatarPicker
          username={usernameVal || "?"}
          value={avatar}
          onChange={(next) => {
            setAvatarError(null);
            setAvatar(next);
          }}
          onError={setAvatarError}
        />
        {avatarError && <p className="mt-1 text-xs text-destructive">{avatarError}</p>}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {(["username", "full_name", "email"] as const).map((field) => (
          <div className={`flex flex-col gap-1.5 ${field === "email" ? "sm:col-span-2" : ""}`} key={field}>
            <Label htmlFor={`user-${field}`}>
              {t(`users.form.fields.${field}`)}
              {field === "username" ? " *" : ""}
            </Label>
            <Input
              id={`user-${field}`}
              type={field === "email" ? "email" : "text"}
              placeholder={field === "email" ? t("users.form.emailPlaceholder") : undefined}
              {...register(field)}
            />
            {errors[field] && <span className="text-xs text-destructive">{t("users.form.invalid")}</span>}
          </div>
        ))}

        {/* Standard password field: PasswordInput + generator + copy + live PasswordStrength */}
        <div className="flex flex-col gap-2 sm:col-span-2">
          <Label htmlFor={passwordInputId}>
            {user ? t("users.form.newPassword") : t("users.form.passwordLabel")}
          </Label>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex-1 min-w-[200px]">
              <PasswordInput
                id={passwordInputId}
                visible={showPassword}
                onVisibilityChange={setShowPassword}
                autoComplete="new-password"
                className={showPassword ? "font-mono" : undefined}
                placeholder={!user ? t("users.form.passwordMinHint") : ""}
                {...register("password", {
                  onChange: (e: React.ChangeEvent<HTMLInputElement>) => {
                    setPasswordCopied(false);
                    setWeakPassword(false);
                    if (user && e.target.value.length > 0 && !dirtyFields.must_change_password) {
                      setValue("must_change_password", true);
                    }
                  },
                })}
              />
            </div>
            <div className="flex items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="h-9 gap-1.5"
                title={t("users.form.generatePasswordTitle")}
                onClick={handleGeneratePassword}
              >
                <Shuffle className="h-3.5 w-3.5" />
                {t("users.form.generatePassword")}
              </Button>
              <Button
                type="button"
                size="icon"
                variant="outline"
                className="h-9 w-9"
                disabled={!passwordVal}
                title={passwordCopied ? t("users.form.passwordCopied") : t("users.form.copyPassword")}
                aria-label={passwordCopied ? t("users.form.passwordCopied") : t("users.form.copyPassword")}
                onClick={() => void handleCopyPassword()}
              >
                {passwordCopied ? <Check className="h-4 w-4 text-emerald-500" /> : <Copy className="h-4 w-4" />}
              </Button>
            </div>
          </div>
          {(!user || passwordVal.length > 0) && <PasswordStrength password={passwordVal} />}
          {weakPassword && <span className="text-xs text-destructive">{t("users.form.passwordMinHint")}</span>}
          {copyError && <span className="text-xs text-destructive">{copyError}</span>}
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="user-type">{t("users.form.userTypeLabel")} *</Label>
          <select
            id="user-type"
            {...register("user_type")}
            className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          >
            <option value="user">{t("users.type.userOption")}</option>
            <option value="agent">{t("users.type.agentOption")}</option>
            <option value="admin">{t("users.type.adminOption")}</option>
          </select>
        </div>

        {!isAdminVal && (
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="user-profile">{t("users.form.profileLabel")}</Label>
            <select
              id="user-profile"
              {...register("profile_id")}
              className="h-9 rounded-md border border-input bg-background px-3 text-sm"
            >
              <option value="">{t("users.form.profilePlaceholder")}</option>
              {profiles?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
        )}

        {user && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <span>{t("users.form.twoFactor")}:</span>
            <StatusBadge tone={user.totp_enabled ? "success" : "muted"}>
              {t(user.totp_enabled ? "users.status.active" : "users.status.inactive")}
            </StatusBadge>
          </div>
        )}
      </div>

      {/* Controle de Conexão por Conta (padrão Darckware / CoreTI) */}
      <div className="rounded-lg border border-border bg-muted/20 p-4 space-y-4">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <GlobeLock className="h-4 w-4 text-sky-400" />
          <span>{t("users.connectionPolicy.title")}</span>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="rounded-md border border-border bg-background/60 p-3 space-y-2">
            <p className="text-xs font-medium">{t("users.connectionPolicy.concurrencyLabel")}</p>
            <label className="flex items-center gap-2 text-xs cursor-pointer">
              <input
                type="radio"
                name="connection-concurrency"
                checked={concurrency === "single"}
                onChange={() => setConcurrency("single")}
              />
              <span>{t("users.connectionPolicy.singleSession")}</span>
            </label>
            <label className="flex items-center gap-2 text-xs cursor-pointer">
              <input
                type="radio"
                name="connection-concurrency"
                checked={concurrency === "multiple"}
                onChange={() => setConcurrency("multiple")}
              />
              <span>{t("users.connectionPolicy.multipleSessions")}</span>
            </label>
          </div>

          <div className="rounded-md border border-border bg-background/60 p-3 space-y-2">
            <Label htmlFor="user-timeout-hours" className="text-xs font-medium">
              {t("users.connectionPolicy.timeoutLabel")}
            </Label>
            <select
              id="user-timeout-hours"
              value={timeoutHours}
              onChange={(e) => setTimeoutHours(Number(e.target.value) as 1 | 8 | 24 | 72)}
              className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs"
            >
              <option value={1}>{t("users.connectionPolicy.timeout1h")}</option>
              <option value={8}>{t("users.connectionPolicy.timeout8h")}</option>
              <option value={24}>{t("users.connectionPolicy.timeout24h")}</option>
              <option value={72}>{t("users.connectionPolicy.timeout72h")}</option>
            </select>
          </div>

          <div className="rounded-md border border-border bg-background/60 p-3 space-y-1.5 sm:col-span-2">
            <Label htmlFor="user-allowed-ips" className="text-xs font-medium">
              {t("users.connectionPolicy.allowedIpsLabel")}
            </Label>
            <Input
              id="user-allowed-ips"
              value={allowedIpsText}
              onChange={(e) => setAllowedIpsText(e.target.value)}
              placeholder={t("users.connectionPolicy.allowedIpsPlaceholder")}
              className="font-mono text-xs"
            />
            <p className="text-[11px] text-muted-foreground">
              {t("users.connectionPolicy.allowedIpsHelp")}
            </p>
          </div>

          <div className="rounded-md border border-border bg-background/60 p-3 space-y-1.5 sm:col-span-2">
            <Label htmlFor="user-blocked-ips" className="text-xs font-medium">
              {t("users.connectionPolicy.blockedIpsLabel", {
                defaultValue: "IPs Públicos / Faixas CIDR Bloqueados (opcional)",
              })}
            </Label>
            <Input
              id="user-blocked-ips"
              value={blockedIpsText}
              onChange={(e) => setBlockedIpsText(e.target.value)}
              placeholder={t("users.connectionPolicy.blockedIpsPlaceholder", {
                defaultValue: "Ex.: 203.0.113.10, 198.51.100.0/24",
              })}
              className="font-mono text-xs"
            />
            <p className="text-[11px] text-muted-foreground">
              {t("users.connectionPolicy.blockedIpsHelp", {
                defaultValue:
                  "IPs listados aqui são sempre bloqueados (403) e têm suas sessões encerradas imediatamente.",
              })}
            </p>
          </div>

          <label className="flex items-start gap-2.5 rounded-md border border-border bg-background/60 p-3 text-xs cursor-pointer sm:col-span-2">
            <input
              type="checkbox"
              checked={revokeOnReset}
              onChange={(e) => setRevokeOnReset(e.target.checked)}
              className="mt-0.5 h-4 w-4"
            />
            <span>
              <span className="block font-medium">{t("users.connectionPolicy.revokeOnResetLabel")}</span>
              <span className="text-[11px] text-muted-foreground">
                {t("users.connectionPolicy.revokeOnResetHelp")}
              </span>
            </span>
          </label>
        </div>

        {user && (
          <UserConnections
            userId={user.id}
            blockedIps={blockedIpsText
              .split(/[\s,;]+/)
              .map((item) => item.trim())
              .filter(Boolean)}
            onIpBlocked={(nextPolicy) => {
              setBlockedIpsText((nextPolicy.blocked_ip_ranges ?? []).join(", "));
            }}
          />
        )}
      </div>

      <div className="flex flex-col gap-4 border-t border-border pt-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="flex flex-col gap-2">
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input type="checkbox" {...register("must_change_password")} className="h-4 w-4" />
            {t("users.form.mustChangePasswordLabel")}
          </label>
          {user && (
            <label className="flex items-center gap-2 text-sm cursor-pointer">
              <input type="checkbox" {...register("is_active")} className="h-4 w-4" />
              {t("users.form.activeLabel")}
            </label>
          )}
        </div>

        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={onClose}>
            {t("users.form.cancel")}
          </Button>
          <Button type="submit" disabled={!canSave} className="gap-1.5">
            {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {t("users.form.save")}
          </Button>
        </div>
      </div>

      {(create.error || update.error) && (
        <p role="alert" className="text-xs text-destructive">
          {(create.error || update.error)?.message}
        </p>
      )}
    </form>
  );
}
