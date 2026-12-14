import { useEffect, useId, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Check, Copy, Eye, EyeOff, Loader2, Save, Shuffle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { AvatarPicker } from "@/components/ui/avatar-picker";
import { copyText, generateStrongPassword } from "@/lib/passwordGenerator";
import type { AuthUser } from "@/store/authStore";
import { useCreateUser, useUpdateUser, useProfiles } from "@/hooks/useAuth";
import { useTranslation } from "react-i18next";

const schema = z.object({
  username: z.string().trim().min(1).max(100),
  password: z.string(),
  email: z.union([z.literal(""), z.string().email()]),
  full_name: z.string(),
  phone: z.string().max(255),
  job_title: z.string().max(255),
  department: z.string().max(255),
  profile_id: z.string(),
  is_admin: z.boolean(),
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
  const [shortPassword, setShortPassword] = useState(false);
  const copyTimerRef = useRef<number | null>(null);
  const passwordInputId = useId();

  const { register, handleSubmit, watch, setValue, formState: { errors, dirtyFields } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      username: user?.username ?? "",
      password: "",
      email: user?.email ?? "",
      full_name: user?.full_name ?? "",
      phone: user?.phone ?? "",
      job_title: user?.job_title ?? "",
      department: user?.department ?? "",
      profile_id: user?.profile_id ?? "",
      is_admin: user?.is_admin ?? false,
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
  const isAdminVal = watch("is_admin");
  const pending = create.isPending || update.isPending;

  function clearCopyTimer() {
    if (copyTimerRef.current !== null) {
      window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = null;
    }
  }

  function handleGeneratePassword() {
    clearCopyTimer();
    const generated = generateStrongPassword(16);
    setValue("password", generated, { shouldDirty: true, shouldValidate: true });
    if (user && !dirtyFields.must_change_password) {
      setValue("must_change_password", true);
    }
    setShowPassword(true);
    setPasswordCopied(false);
    setCopyError(null);
    setShortPassword(false);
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

  const onSubmit = handleSubmit(async (values) => {
    if ((!user && values.password.length < 4) || (user && values.password.length > 0 && values.password.length < 4)) {
      setShortPassword(true);
      return;
    }
    setShortPassword(false);
    const { password, profile_id, ...rest } = values;
    try {
      if (user) {
        await update.mutateAsync({
          id: user.id,
          body: {
            ...rest,
            password: password || undefined,
            profile_id: values.is_admin ? null : profile_id || null,
            avatar_data_url: avatar,
          },
        });
      } else {
        await create.mutateAsync({
          ...rest,
          password,
          profile_id: values.is_admin ? undefined : profile_id || undefined,
          avatar_data_url: avatar,
        });
      }
      onClose();
    } catch {
      /* mutation error is shown below */
    }
  });

  const canSave =
    !pending &&
    usernameVal.trim().length > 0 &&
    (user ? passwordVal.length === 0 || passwordVal.length >= 4 : passwordVal.length >= 4);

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
        {(["username", "full_name", "email", "phone", "job_title", "department"] as const).map((field) => (
          <div className="flex flex-col gap-1.5" key={field}>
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

        {/* ForgeRouter-style password field: show/hide + strong generator + copy */}
        <div className="flex flex-col gap-1.5 sm:col-span-2">
          <Label htmlFor={passwordInputId}>
            {user ? t("users.form.newPassword") : t("users.form.passwordLabel")}
          </Label>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Input
                id={passwordInputId}
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                className={showPassword ? "pr-9 font-mono" : "pr-9"}
                placeholder={!user ? t("users.form.passwordMinHint") : ""}
                {...register("password", {
                  onChange: (e: React.ChangeEvent<HTMLInputElement>) => {
                    setPasswordCopied(false);
                    setShortPassword(false);
                    if (user && e.target.value.length > 0 && !dirtyFields.must_change_password) {
                      setValue("must_change_password", true);
                    }
                  },
                })}
              />
              <button
                type="button"
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                aria-label={showPassword ? t("users.form.hidePassword") : t("users.form.showPassword")}
                title={showPassword ? t("users.form.hidePassword") : t("users.form.showPassword")}
                onClick={() => setShowPassword((v) => !v)}
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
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
          {shortPassword && <span className="text-xs text-destructive">{t("users.form.passwordMinHint")}</span>}
          {copyError && <span className="text-xs text-destructive">{copyError}</span>}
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
          <div className="flex items-center text-sm text-muted-foreground">
            {t("users.form.twoFactor")}:{" "}
            <span className="ml-1.5 font-medium text-foreground">
              {t(user.totp_enabled ? "users.status.active" : "users.status.inactive")}
            </span>
          </div>
        )}
      </div>

      <div className="flex flex-col gap-4 border-t border-border pt-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="flex flex-col gap-2">
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input type="checkbox" {...register("must_change_password")} className="h-4 w-4" />
            {t("users.form.mustChangePasswordLabel")}
          </label>
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input type="checkbox" {...register("is_admin")} className="h-4 w-4" />
            <span>
              {t("users.form.superAdminLabel")}{" "}
              <span className="text-xs text-muted-foreground">({t("users.form.superAdminDesc")})</span>
            </span>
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
