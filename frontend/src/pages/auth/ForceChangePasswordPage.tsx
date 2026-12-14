import { useState } from "react";
import { Eye, EyeOff, KeyRound, Loader2, LogOut } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useChangeMyPassword, useClearQueryCacheOnLogout } from "@/hooks/useAuth";
import { apiClient } from "@/lib/api";
import { useAuthStore } from "@/store/authStore";

export default function ForceChangePasswordPage() {
  const { t } = useTranslation("common");
  const user = useAuthStore((s) => s.user);
  const clearAuth = useAuthStore((s) => s.clearAuth);
  const clearCache = useClearQueryCacheOnLogout();
  const changePassword = useChangeMyPassword();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setValidationError(null);
    if (newPassword.length < 4) {
      setValidationError(t("forceChangePassword.minLength"));
      return;
    }
    if (newPassword !== confirmPassword) {
      setValidationError(t("forceChangePassword.mismatch"));
      return;
    }
    try {
      await changePassword.mutateAsync({
        current_password: currentPassword,
        new_password: newPassword,
      });
    } catch {
      // mutation error shown below
    }
  }

  function handleLogout() {
    void apiClient.post("/api/v1/auth/logout").catch(() => {});
    clearCache();
    clearAuth();
  }

  const errorMessage = validationError ?? changePassword.error?.message ?? null;

  return (
    <div className="flex min-h-dvh items-center justify-center bg-background p-4">
      <Card className="w-full max-w-md shadow-xl">
        <CardHeader className="space-y-1.5 border-b border-border">
          <CardTitle className="flex items-center gap-2 text-lg">
            <KeyRound className="h-5 w-5 text-primary" />
            {t("forceChangePassword.title")}
          </CardTitle>
          <p className="text-sm text-muted-foreground">
            {t("forceChangePassword.subtitle")}
            {user?.username ? ` (${user.username})` : ""}
          </p>
        </CardHeader>
        <CardContent className="pt-5">
          <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="fcp-current">{t("forceChangePassword.currentPassword")}</Label>
              <Input
                id="fcp-current"
                type="password"
                autoComplete="current-password"
                autoFocus
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="fcp-new">{t("forceChangePassword.newPassword")}</Label>
              <div className="relative">
                <Input
                  id="fcp-new"
                  type={showNew ? "text" : "password"}
                  autoComplete="new-password"
                  className="pr-9"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
                <button
                  type="button"
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  onClick={() => setShowNew((v) => !v)}
                  aria-label={showNew ? "Hide password" : "Show password"}
                >
                  {showNew ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="fcp-confirm">{t("forceChangePassword.confirmPassword")}</Label>
              <Input
                id="fcp-confirm"
                type={showNew ? "text" : "password"}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
              />
            </div>

            {errorMessage && (
              <p role="alert" className="text-xs text-destructive">
                {errorMessage}
              </p>
            )}

            <div className="flex items-center justify-between gap-2 pt-2">
              <Button type="button" variant="ghost" size="sm" className="gap-1.5" onClick={handleLogout}>
                <LogOut className="h-4 w-4" />
                {t("forceChangePassword.logout")}
              </Button>
              <Button
                type="submit"
                size="sm"
                disabled={changePassword.isPending || !currentPassword || !newPassword || !confirmPassword}
                className="gap-1.5"
              >
                {changePassword.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                {t("forceChangePassword.submit")}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
