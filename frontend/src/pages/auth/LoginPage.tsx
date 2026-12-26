import { useEffect, useRef, useState } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import ReCAPTCHA from "react-google-recaptcha";
import { motion } from "framer-motion";
import {
  Loader2,
  LogIn,
  Eye,
  EyeOff,
  ShieldCheck,
  ShieldAlert,
  GitBranch,
  Bot,
  User,
  KeyRound,
  ArrowLeft,
  ChevronDown,
  ChevronUp,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { PwaInstallButton } from "@/components/PwaInstallButton";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { OtpInput, OTP_LENGTH } from "@/components/ui/otp-input";
import { LoginLogo, LogoMark } from "@/components/Logo";
import { useLogin, useVerifyTotp } from "@/hooks/useAuth";
import { getRememberMe, setRememberMe } from "@/store/authStore";

/**
 * Deterministic spark field (module-level so positions don't reshuffle on
 * re-render). Sparks echo the gold traces in the ForgeHub symbol: they rise from
 * the bottom of the screen like embers off an anvil.
 */
const SPARKS = Array.from({ length: 18 }, (_, i) => ({
  left: `${(i * 137.5) % 100}%`, // golden-angle spread, no clumping
  size: 1.5 + ((i * 7) % 4),
  duration: 7 + ((i * 13) % 8),
  delay: (i * 1.7) % 9,
}));

/**
 * Pipeline DAG rendered behind everything: nodes are pipeline stages,
 * amber rings are approval gates, and pulses travelling along edges are
 * work flowing product → pipeline → tasks → agents. Fixed coordinates in
 * a 1440×900 viewBox, scaled with `slice` so it always fills the screen.
 */
const DAG_NODES: Array<{ x: number; y: number; gate?: boolean }> = [
  { x: 120, y: 620 },
  { x: 320, y: 480 },
  { x: 320, y: 740 },
  { x: 560, y: 560, gate: true },
  { x: 800, y: 420 },
  { x: 800, y: 700 },
  { x: 1040, y: 540, gate: true },
  { x: 1260, y: 380 },
  { x: 1260, y: 680 },
  { x: 560, y: 300 },
  { x: 1040, y: 820 },
];

const DAG_EDGES: Array<[number, number]> = [
  [0, 1], [0, 2], [1, 3], [2, 3], [1, 9], [9, 4], [3, 4],
  [3, 5], [4, 6], [5, 6], [6, 7], [6, 8], [5, 10], [10, 8],
];

/** Edges that carry an animated pulse, with stagger so flow looks organic. */
const DAG_PULSES = DAG_EDGES.map((edge, i) => ({
  edge,
  duration: 3 + ((i * 5) % 4),
  delay: (i * 1.9) % 8,
})).filter((_, i) => i % 2 === 0 || i > 8);

function PipelineGraph() {
  return (
    <svg
      viewBox="0 0 1440 900"
      preserveAspectRatio="xMidYMid slice"
      className="absolute inset-0 h-full w-full"
      aria-hidden="true"
    >
      {DAG_EDGES.map(([a, b], i) => (
        <line
          key={i}
          x1={DAG_NODES[a].x}
          y1={DAG_NODES[a].y}
          x2={DAG_NODES[b].x}
          y2={DAG_NODES[b].y}
          stroke="rgba(129,140,248,0.14)"
          strokeWidth={1}
        />
      ))}
      {DAG_NODES.map((n, i) =>
        n.gate ? (
          <motion.circle
            key={i}
            cx={n.x}
            cy={n.y}
            r={7}
            fill="none"
            stroke="rgba(245,158,11,0.45)"
            strokeWidth={1.5}
            animate={{ opacity: [0.4, 1, 0.4] }}
            transition={{ duration: 3, repeat: Infinity, delay: i * 0.7 }}
          />
        ) : (
          <circle key={i} cx={n.x} cy={n.y} r={3.5} fill="rgba(129,140,248,0.4)" />
        ),
      )}
      {DAG_PULSES.map(({ edge: [a, b], duration, delay }, i) => (
        <motion.circle
          key={i}
          r={3}
          fill="#818cf8"
          style={{ filter: "drop-shadow(0 0 4px rgba(129,140,248,0.9))" }}
          initial={{ cx: DAG_NODES[a].x, cy: DAG_NODES[a].y }}
          animate={{
            cx: [DAG_NODES[a].x, DAG_NODES[b].x],
            cy: [DAG_NODES[a].y, DAG_NODES[b].y],
            opacity: [0, 1, 1, 0],
          }}
          transition={{ duration, delay, repeat: Infinity, ease: "easeInOut" }}
        />
      ))}
    </svg>
  );
}

/** Full-viewport animated backdrop: anvil watermark + pipeline DAG + orbs + sparks. */
function ForgeBackdrop() {
  return (
    <div className="absolute inset-0 overflow-hidden" aria-hidden="true">
      {/* Base: deep near-black blue, fixed (login is dark regardless of theme) */}
      <div className="absolute inset-0 bg-[#05070f]" />

      {/* Slow-panning perspective grid */}
      <motion.div
        className="absolute -inset-[100%] opacity-[0.35]"
        style={{
          backgroundImage:
            "linear-gradient(rgba(99,102,241,0.14) 1px, transparent 1px), linear-gradient(90deg, rgba(99,102,241,0.14) 1px, transparent 1px)",
          backgroundSize: "56px 56px",
          maskImage:
            "radial-gradient(ellipse 70% 60% at 40% 45%, black 30%, transparent 75%)",
          WebkitMaskImage:
            "radial-gradient(ellipse 70% 60% at 40% 45%, black 30%, transparent 75%)",
        }}
        animate={{ x: [0, 56], y: [0, 56] }}
        transition={{ duration: 14, repeat: Infinity, ease: "linear" }}
      />

      {/* Giant brand anvil watermark, slowly breathing behind the graph */}
      <motion.div
        className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 opacity-[0.05]"
        animate={{ scale: [1, 1.04, 1] }}
        transition={{ duration: 12, repeat: Infinity, ease: "easeInOut" }}
      >
        <LogoMark className="h-[42rem] w-[42rem]" />
      </motion.div>

      {/* Pipeline DAG: stages, approval gates, work pulses */}
      <PipelineGraph />

      {/* Drifting glow orbs in the ForgeHub palette */}
      <motion.div
        className="absolute h-[34rem] w-[34rem] rounded-full bg-indigo-600/25 blur-[110px]"
        style={{ top: "-10%", left: "-8%" }}
        animate={{ x: [0, 90, 20, 0], y: [0, 50, 110, 0] }}
        transition={{ duration: 26, repeat: Infinity, ease: "easeInOut" }}
      />
      <motion.div
        className="absolute h-[28rem] w-[28rem] rounded-full bg-violet-700/20 blur-[100px]"
        style={{ bottom: "-14%", right: "-6%" }}
        animate={{ x: [0, -80, -20, 0], y: [0, -60, -120, 0] }}
        transition={{ duration: 30, repeat: Infinity, ease: "easeInOut" }}
      />
      <motion.div
        className="absolute h-72 w-72 rounded-full bg-amber-500/15 blur-[90px]"
        style={{ top: "55%", left: "48%" }}
        animate={{ x: [0, -60, 40, 0], y: [0, 40, -50, 0], scale: [1, 1.15, 0.95, 1] }}
        transition={{ duration: 22, repeat: Infinity, ease: "easeInOut" }}
      />

      {/* Rising forge sparks */}
      {SPARKS.map((s, i) => (
        <motion.span
          key={i}
          className="absolute rounded-full bg-amber-400"
          style={{
            left: s.left,
            bottom: -8,
            width: s.size,
            height: s.size,
            boxShadow: "0 0 6px 1px rgba(245,158,11,0.55)",
          }}
          animate={{ y: ["0vh", "-92vh"], opacity: [0, 0.9, 0] }}
          transition={{
            duration: s.duration,
            delay: s.delay,
            repeat: Infinity,
            ease: "linear",
          }}
        />
      ))}

      {/* Vignette so edges fall off and the content stays the focal point */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_35%,rgba(2,4,10,0.85)_100%)]" />
    </div>
  );
}

const PILLARS = [
  {
    icon: GitBranch,
    title: "pillarGovernedTitle",
    text: "pillarGovernedText",
  },
  {
    icon: Bot,
    title: "pillarExecutionTitle",
    text: "pillarExecutionText",
  },
  {
    icon: ShieldCheck,
    title: "pillarTraceabilityTitle",
    text: "pillarTraceabilityText",
  },
];

// Unset until the key pair is provisioned for this domain (see CLAUDE.md's
// reCAPTCHA note) -- the widget below only renders once a site key exists,
// so login keeps working exactly as before in the meantime.
const RECAPTCHA_SITE_KEY = import.meta.env.VITE_RECAPTCHA_SITE_KEY as string | undefined;

export default function LoginPage() {
  const { t } = useTranslation("common");
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string })?.from ?? "/";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  // Pre-fills from the last choice (defaults true -- see authStore's
  // getRememberMe docstring for why an unset preference isn't "false").
  const [rememberMe, setRememberMeChecked] = useState(getRememberMe);
  const [recaptchaToken, setRecaptchaToken] = useState<string | null>(null);
  const recaptchaRef = useRef<ReCAPTCHA>(null);
  const login = useLogin();

  const [totpStep, setTotpStep] = useState(false);
  const [totpCode, setTotpCode] = useState("");
  const [totpPendingToken, setTotpPendingToken] = useState("");
  const [useRecoveryCode, setUseRecoveryCode] = useState(false);
  const verifyTotp = useVerifyTotp();

  const [ssoEnabled, setSsoEnabled] = useState(false);
  const [ssoIssuer, setSsoIssuer] = useState<string | null>(null);
  const [showLocalForm, setShowLocalForm] = useState(true);
  const [ssoPending, setSsoPending] = useState(false);
  const [ssoError, setSsoError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const base = (import.meta.env.VITE_API_URL as string | undefined) || window.location.origin;
    fetch(`${base}/api/v1/auth/forgeauth/config`, { credentials: "include" })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { enabled?: boolean; issuer?: string | null } | null) => {
        if (!active || !data?.enabled || !data.issuer) return;
        setSsoEnabled(true);
        setSsoIssuer(data.issuer);
        setShowLocalForm(false);
      })
      .catch(() => {
        // Falha silenciosa: mantém o login local acessível.
      });
    return () => {
      active = false;
    };
  }, []);

  const handleForgeAuthLogin = async () => {
    setSsoError(null);
    setSsoPending(true);
    try {
      setRememberMe(rememberMe);
      const base = (import.meta.env.VITE_API_URL as string | undefined) || window.location.origin;
      const res = await fetch(`${base}/api/v1/auth/forgeauth/start`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ remember_me: rememberMe }),
      });
      const body = (await res.json().catch(() => ({}))) as { authorize_url?: string; detail?: string };
      if (!res.ok || !body.authorize_url || !ssoIssuer) {
        throw new Error(body.detail || t("auth.ssoErrorFallback"));
      }
      const target = new URL(body.authorize_url);
      const expected = new URL(ssoIssuer);
      const isLoopback = target.hostname === "localhost" || target.hostname === "127.0.0.1" || target.hostname === "[::1]";
      const allowedScheme = target.protocol === "https:" || (target.protocol === "http:" && isLoopback);
      if (!allowedScheme || target.origin !== expected.origin || target.pathname !== "/oauth/authorize") {
        throw new Error(t("auth.ssoErrorFallback"));
      }
      window.location.assign(target.toString());
    } catch (err: unknown) {
      setSsoError(err instanceof Error ? err.message : t("auth.ssoErrorFallback"));
      setSsoPending(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (RECAPTCHA_SITE_KEY && !recaptchaToken) return;
    try {
      setRememberMe(rememberMe);
      const result = await login.mutateAsync({ username, password, recaptchaToken, rememberMe });
      if (result.requires_totp && result.totp_pending_token) {
        setTotpPendingToken(result.totp_pending_token);
        setTotpStep(true);
        return;
      }
      navigate(from, { replace: true });
    } catch {
      recaptchaRef.current?.reset();
      setRecaptchaToken(null);
    }
  };

  const handleTotpSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await verifyTotp.mutateAsync({ totp_pending_token: totpPendingToken, code: totpCode });
      navigate(from, { replace: true });
    } catch {
      // Error shown via verifyTotp.error
    }
  };

  return (
    <div className="dark relative min-h-screen text-foreground">
      <ForgeBackdrop />

      <div className="relative z-10 grid min-h-screen lg:grid-cols-[1.15fr_1fr]">
        {/* Left: branding / product panel (desktop only) */}
        <div className="hidden flex-col justify-between p-12 lg:flex">
          <div className="flex flex-col items-start gap-3.5">
            <LoginLogo />
            <p className="inline-flex items-center gap-2 rounded-full border border-indigo-400/25 bg-indigo-500/10 px-3 py-1 text-xs font-medium tracking-wide text-indigo-300">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
              {t("auth.tagline")}
            </p>
          </div>

          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease: "easeOut" }}
            className="max-w-lg"
          >
            <h1 className="text-4xl font-semibold leading-tight tracking-tight">
              {t("auth.heroTitle")}
            </h1>

            <div className="mt-10 flex flex-col gap-6">
              {PILLARS.map((p, i) => (
                <motion.div
                  key={p.title}
                  initial={{ opacity: 0, x: -16 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ duration: 0.5, delay: 0.2 + i * 0.12 }}
                  className="flex items-start gap-4"
                >
                  <div className="rounded-lg border border-white/10 bg-white/[0.04] p-2.5">
                    <p.icon className="h-5 w-5 text-indigo-300" />
                  </div>
                  <div>
                    <p className="font-medium">{t(`auth.${p.title}`)}</p>
                    <p className="text-sm text-muted-foreground">{t(`auth.${p.text}`)}</p>
                  </div>
                </motion.div>
              ))}
            </div>
          </motion.div>

          <p className="font-mono text-xs text-muted-foreground/70">
            {t("auth.footer")}
          </p>
        </div>

        {/* Right: sign-in panel */}
        <div className="flex items-center justify-center p-6 lg:border-l lg:border-white/[0.06] lg:bg-black/30 lg:backdrop-blur-md">
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, ease: "easeOut" }}
            className="w-full max-w-sm"
          >
            {/* Mobile-only brand header (left panel is hidden) */}
            <div className="mb-8 flex flex-col items-center gap-2 lg:hidden">
              <LoginLogo />
            </div>

            <div className="rounded-xl border border-white/10 bg-card/60 p-8 shadow-2xl shadow-indigo-950/40 backdrop-blur-xl">
              <div className="mb-6">
                <h2 className="text-2xl font-semibold tracking-tight">{t("auth.welcomeBack")}</h2>
                <p className="mt-1 text-sm text-muted-foreground">
                  {t("auth.signInToWorkspace")}
                </p>
              </div>

              {totpStep ? (
                <form noValidate onSubmit={handleTotpSubmit} className="flex flex-col gap-4">
                  <div className="flex flex-col items-center gap-2 text-center">
                    <ShieldAlert className="h-8 w-8 text-amber-400" />
                    <p className="text-sm font-medium text-foreground">
                      {t("auth.twoFactorTitle")}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {useRecoveryCode
                        ? t("auth.recoveryInstructions")
                        : t("auth.authenticatorInstructions")}
                    </p>
                  </div>
                  <div className="flex flex-col gap-2">
                    <Label htmlFor="totp-code" className="text-center">
                      {useRecoveryCode ? t("auth.recoveryCode") : t("auth.authenticatorCode")}
                    </Label>
                    {useRecoveryCode ? (
                      <Input
                        id="totp-code"
                        autoFocus
                        autoComplete="one-time-code"
                        value={totpCode}
                        onChange={(e) => setTotpCode(e.target.value)}
                        placeholder="XXXXXXXX"
                        maxLength={32}
                        className="text-center font-mono text-lg tracking-widest uppercase"
                      />
                    ) : (
                      <div className="py-2">
                        <OtpInput
                          value={totpCode}
                          onChange={setTotpCode}
                          autoFocus
                          disabled={verifyTotp.isPending}
                        />
                      </div>
                    )}
                    <p className="text-[11px] text-muted-foreground/80 text-center">
                      {useRecoveryCode
                        ? t("auth.recoveryCodeOnce")
                        : t("auth.authenticatorCodeHelp")}
                    </p>
                  </div>
                  <div className="flex items-center justify-between pt-1">
                    <button
                      type="button"
                      className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
                      onClick={() => {
                        setTotpStep(false);
                        setTotpCode("");
                        setTotpPendingToken("");
                        setUseRecoveryCode(false);
                      }}
                    >
                      <ArrowLeft className="h-3 w-3" />
                      {t("auth.backToSignIn")}
                    </button>
                    <button
                      type="button"
                      className="text-xs text-primary hover:underline transition-colors"
                      onClick={() => {
                        setUseRecoveryCode((v) => !v);
                        setTotpCode("");
                      }}
                    >
                      {useRecoveryCode ? t("auth.useAuthenticator") : t("auth.useRecoveryCode")}
                    </button>
                  </div>
                  {verifyTotp.error && (
                    <div className="flex flex-col items-center gap-1 text-center">
                      <p className="text-xs text-destructive">{verifyTotp.error.message}</p>
                      {verifyTotp.error.message.toLowerCase().includes("pending token") && (
                        <button
                          type="button"
                          className="text-xs font-semibold text-primary hover:underline"
                          onClick={() => {
                            setTotpStep(false);
                            setTotpCode("");
                            setTotpPendingToken("");
                            setUseRecoveryCode(false);
                          }}
                        >
                          {t("auth.restartSignIn")}
                        </button>
                      )}
                    </div>
                  )}
                  <Button
                    type="submit"
                    disabled={
                      verifyTotp.isPending ||
                      (useRecoveryCode ? !totpCode.trim() : totpCode.length !== OTP_LENGTH)
                    }
                    className="mt-2 gap-2"
                  >
                    {verifyTotp.isPending ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <ShieldCheck className="h-4 w-4" />
                    )}
                    {t("auth.verifyAndSignIn")}
                  </Button>
                </form>
              ) : (
                <div className="flex flex-col gap-4">
                  {ssoEnabled && (
                    <div className="flex flex-col gap-3">
                      <Button
                        type="button"
                        disabled={ssoPending}
                        onClick={handleForgeAuthLogin}
                        className="w-full gap-2"
                      >
                        {ssoPending ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <ShieldCheck className="h-4 w-4" />
                        )}
                        {t("auth.signInWithForgeAuth")}
                      </Button>

                      {ssoError && (
                        <p className="text-xs text-destructive text-center">{ssoError}</p>
                      )}

                      <button
                        type="button"
                        onClick={() => setShowLocalForm((v) => !v)}
                        className="inline-flex items-center justify-center gap-1.5 pt-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
                      >
                        {showLocalForm ? (
                          <>
                            <ChevronUp className="h-3.5 w-3.5" />
                            {t("auth.hideLocalAccess")}
                          </>
                        ) : (
                          <>
                            <ChevronDown className="h-3.5 w-3.5" />
                            {t("auth.localEmergencyAccess")}
                          </>
                        )}
                      </button>
                    </div>
                  )}

                  {showLocalForm && (
                <form noValidate onSubmit={handleSubmit} className="flex flex-col gap-4">
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor="username">{t("auth.username")}</Label>
                    <div className="relative">
                      <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                      <Input
                        id="username"
                        autoFocus
                        autoComplete="username"
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                        placeholder={t("auth.enterUsername")}
                        className="login-input pl-9"
                      />
                    </div>
                  </div>
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor="password">{t("auth.password")}</Label>
                    <div className="relative">
                      <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                      <Input
                        id="password"
                        type={showPassword ? "text" : "password"}
                        autoComplete="current-password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        className="login-input pl-9 pr-9"
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((s) => !s)}
                        className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground transition-colors"
                        tabIndex={-1}
                      >
                        {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                  </div>

                  <label className="flex items-center gap-2 text-sm text-muted-foreground select-none">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMeChecked(e.target.checked)}
                      className="h-3.5 w-3.5 rounded border-white/20 bg-white/5 accent-indigo-500"
                    />
                    {t("auth.stayLoggedIn")}
                  </label>

                  {RECAPTCHA_SITE_KEY && (
                    <div className="flex justify-center">
                      <ReCAPTCHA
                        ref={recaptchaRef}
                        sitekey={RECAPTCHA_SITE_KEY}
                        theme="dark"
                        onChange={(token) => setRecaptchaToken(token)}
                        onExpired={() => setRecaptchaToken(null)}
                      />
                    </div>
                  )}

                  {login.error && (
                    <p className="text-xs text-destructive">{login.error.message}</p>
                  )}

                  <Button
                    type="submit"
                    disabled={login.isPending || !username || !password || (Boolean(RECAPTCHA_SITE_KEY) && !recaptchaToken)}
                    className="mt-2 gap-2"
                  >
                    {login.isPending ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <LogIn className="h-4 w-4" />
                    )}
                    {t("auth.signIn")}
                  </Button>
                </form>
                  )}
                </div>
              )}
            </div>

            <PwaInstallButton className="mt-4 w-full" />
            <p className="mt-6 text-center text-xs text-muted-foreground/70">
              {t("auth.restrictedAccess")}
            </p>
          </motion.div>
        </div>
      </div>
    </div>
  );
}
