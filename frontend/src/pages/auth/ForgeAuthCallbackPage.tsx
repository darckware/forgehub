import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Loader2, ShieldAlert, ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LoginLogo } from "@/components/Logo";
import { useAuthStore, type ActionPermissionMap, type AuthUser, type PermissionMap } from "@/store/authStore";

interface ExchangeResponse {
  access_token: string;
  token_type: string;
  user: AuthUser | null;
  permissions: PermissionMap | null;
  actions: ActionPermissionMap;
}

export default function ForgeAuthCallbackPage() {
  const { t } = useTranslation("common");
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const setAuth = useAuthStore((s) => s.setAuth);
  const [error, setError] = useState<string | null>(null);
  const exchangedRef = useRef(false);

  useEffect(() => {
    if (exchangedRef.current) return;
    exchangedRef.current = true;

    // Nunca exibe `error_description` cru da query string (previne spoofing via link malicioso).
    if (params.get("error")) {
      setError(t("auth.ssoErrorFallback"));
      return;
    }

    const code = params.get("code");
    const state = params.get("state");
    if (!code || !state) {
      setError(t("auth.ssoErrorFallback"));
      return;
    }

    const base = (import.meta.env.VITE_API_URL as string | undefined) || window.location.origin;
    fetch(`${base}/api/v1/auth/forgeauth/exchange`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, state }),
    })
      .then(async (res) => {
        const body = (await res.json().catch(() => ({}))) as Partial<ExchangeResponse> & { detail?: string };
        if (!res.ok) {
          throw new Error(body.detail || t("auth.ssoErrorFallback"));
        }
        if (body.access_token && body.user) {
          setAuth(body.access_token, body.user, body.permissions ?? {}, body.actions ?? {});
          navigate("/", { replace: true });
          return;
        }
        throw new Error(t("auth.ssoErrorFallback"));
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : t("auth.ssoErrorFallback"));
      });
  }, [navigate, params, setAuth, t]);

  return (
    <div className="dark flex min-h-screen items-center justify-center bg-[#060913] p-6 text-foreground">
      <div className="w-full max-w-sm rounded-xl border border-white/10 bg-card/70 p-8 text-center shadow-2xl backdrop-blur-xl">
        <div className="mb-6 flex justify-center">
          <LoginLogo />
        </div>
        {error ? (
          <div className="flex flex-col items-center gap-4">
            <ShieldAlert className="h-9 w-9 text-rose-400" />
            <p className="text-sm text-rose-200">{error}</p>
            <Button
              type="button"
              variant="outline"
              className="w-full gap-2"
              onClick={() => navigate("/login", { replace: true })}
            >
              <ArrowLeft className="h-4 w-4" />
              {t("auth.backToSignIn")}
            </Button>
          </div>
        ) : (
          <div className="flex flex-col items-center gap-3 py-4" role="status">
            <Loader2 className="h-7 w-7 animate-spin text-indigo-400" />
            <p className="text-sm text-muted-foreground">{t("auth.ssoCompleting")}</p>
          </div>
        )}
      </div>
    </div>
  );
}
