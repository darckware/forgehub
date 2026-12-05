import { useState } from "react";
import { useTranslation } from "react-i18next";
import { QRCodeSVG } from "qrcode.react";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  QrCode,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  WifiOff,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  useCancelWhatsAppPairing,
  useRestartWhatsAppChannel,
  useStartWhatsAppPairing,
  useValidateWhatsAppChannel,
  useWhatsAppChannels,
  type WhatsAppAgentSlug,
  type WhatsAppAgentStatus,
  type WhatsAppConnectionState,
} from "@/hooks/useWhatsAppChannels";

const STATE_BADGE_VARIANT: Record<
  WhatsAppConnectionState,
  "success" | "warning" | "destructive" | "outline"
> = {
  connected: "success",
  connecting: "warning",
  disconnected: "warning",
  logged_out: "destructive",
  bridge_down: "destructive",
};

function formatTime(iso: string | null | undefined, locale: string): string {
  if (!iso) return "";
  try {
    return new Intl.DateTimeFormat(locale, { timeStyle: "medium" }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function formatPhone(raw: string | null | undefined): string {
  if (!raw) return "";
  const digits = raw.replace(/\D/g, "");
  if (digits.length === 13 && digits.startsWith("55")) {
    return `+${digits.slice(0, 2)} (${digits.slice(2, 4)}) ${digits.slice(4, 9)}-${digits.slice(9)}`;
  }
  if (digits.length === 12 && digits.startsWith("55")) {
    return `+${digits.slice(0, 2)} (${digits.slice(2, 4)}) ${digits.slice(4, 8)}-${digits.slice(8)}`;
  }
  return `+${digits || raw}`;
}

function errorMessage(err: unknown): string {
  if (err instanceof Error && err.message) return err.message;
  return String(err);
}

export function WhatsAppChannelsSection() {
  const { t, i18n } = useTranslation("personal");
  const channelsQuery = useWhatsAppChannels();
  const validateMut = useValidateWhatsAppChannel();
  const startPairMut = useStartWhatsAppPairing();
  const cancelPairMut = useCancelWhatsAppPairing();
  const restartMut = useRestartWhatsAppChannel();

  const [actionErrors, setActionErrors] = useState<Partial<Record<WhatsAppAgentSlug, string>>>({});
  const [busyAgent, setBusyAgent] = useState<{
    agent: WhatsAppAgentSlug;
    kind: "validate" | "pair" | "cancel" | "restart";
  } | null>(null);

  const runAction = async (
    agent: WhatsAppAgentSlug,
    kind: "validate" | "pair" | "cancel" | "restart",
    fn: () => Promise<WhatsAppAgentStatus>,
  ) => {
    setActionErrors((prev) => ({ ...prev, [agent]: undefined }));
    setBusyAgent({ agent, kind });
    try {
      await fn();
    } catch (err) {
      setActionErrors((prev) => ({ ...prev, [agent]: errorMessage(err) }));
    } finally {
      setBusyAgent((prev) => (prev?.agent === agent && prev.kind === kind ? null : prev));
    }
  };

  return (
    <section className="space-y-3" aria-label={t("service.whatsapp.sectionTitle")}>
      <div className="flex flex-col gap-0.5">
        <h3 className="text-base font-semibold tracking-tight">{t("service.whatsapp.sectionTitle")}</h3>
        <p className="text-xs text-muted-foreground">{t("service.whatsapp.sectionDescription")}</p>
      </div>

      {channelsQuery.isLoading ? (
        <div className="flex items-center gap-2 rounded-md border p-4 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>{t("service.whatsapp.states.connecting")}</span>
        </div>
      ) : channelsQuery.isError ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive">
          <span className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            {t("service.whatsapp.loadError")}
          </span>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => void channelsQuery.refetch()}
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            {t("service.whatsapp.actions.validate")}
          </Button>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {(channelsQuery.data ?? []).map((ch) => {
            const pairing = ch.pairing;
            const isPairingActive =
              pairing.state === "starting" ||
              pairing.state === "qr_ready" ||
              pairing.state === "paired_activating";
            const isValidating = busyAgent?.agent === ch.agent && busyAgent.kind === "validate";
            const isStartingPair = busyAgent?.agent === ch.agent && busyAgent.kind === "pair";
            const isCancelling = busyAgent?.agent === ch.agent && busyAgent.kind === "cancel";
            const isRestarting = busyAgent?.agent === ch.agent && busyAgent.kind === "restart";
            const anyBusy = busyAgent?.agent === ch.agent;
            const localErr = actionErrors[ch.agent];

            return (
              <Card key={ch.agent} data-testid={`whatsapp-channel-card-${ch.agent}`}>
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <CardTitle className="flex items-center gap-2 text-base">
                        <Smartphone className="h-4 w-4 shrink-0 text-muted-foreground" />
                        <span>{t("service.whatsapp.cardTitle", { agent: ch.label })}</span>
                      </CardTitle>
                      <CardDescription className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs">
                        <span>{t("service.whatsapp.port", { port: ch.bridge_port })}</span>
                        <span>·</span>
                        <span>
                          {ch.account_phone
                            ? `${formatPhone(ch.account_phone)}${ch.account_name ? ` (${ch.account_name})` : ""}`
                            : t("service.whatsapp.noAccount")}
                        </span>
                      </CardDescription>
                    </div>
                    <Badge
                      variant={STATE_BADGE_VARIANT[ch.connection_state]}
                      data-testid={`whatsapp-status-badge-${ch.agent}`}
                    >
                      {t(`service.whatsapp.states.${ch.connection_state}`)}
                    </Badge>
                  </div>
                </CardHeader>

                <CardContent className="space-y-3">
                  {/* Live connection validation banner */}
                  {ch.connected ? (
                    <div
                      className="flex items-start gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 p-2.5 text-xs text-emerald-700 dark:text-emerald-300"
                      data-testid={`whatsapp-connected-banner-${ch.agent}`}
                    >
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                      <div className="min-w-0 flex-1">
                        <p className="font-medium">{t("service.whatsapp.connectedBanner")}</p>
                        <p className="text-[11px] opacity-80">
                          {t("service.whatsapp.checkedAt", {
                            when: formatTime(ch.checked_at, i18n.language),
                          })}
                        </p>
                      </div>
                    </div>
                  ) : (
                    <div
                      className="flex items-start gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 p-2.5 text-xs text-amber-800 dark:text-amber-200"
                      data-testid={`whatsapp-disconnected-banner-${ch.agent}`}
                    >
                      <WifiOff className="mt-0.5 h-4 w-4 shrink-0" />
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <p className="font-medium">
                          {ch.connection_state === "logged_out"
                            ? t("service.whatsapp.loggedOutBanner")
                            : t("service.whatsapp.disconnectedBanner")}
                        </p>
                        {!ch.gateway_active && (
                          <p className="text-[11px] font-medium text-destructive">
                            {t("service.whatsapp.gatewayDownNote")}
                          </p>
                        )}
                        {ch.last_error && (
                          <p className="break-all font-mono text-[11px] opacity-80">
                            {ch.last_error}
                          </p>
                        )}
                      </div>
                    </div>
                  )}

                  {/* Active QR Pairing Panel */}
                  {pairing.state === "starting" && (
                    <div
                      className="flex items-center justify-between gap-2 rounded-md border bg-muted/40 p-3 text-sm"
                      data-testid={`whatsapp-pairing-starting-${ch.agent}`}
                    >
                      <span className="flex items-center gap-2">
                        <Loader2 className="h-4 w-4 animate-spin shrink-0" />
                        <span>{t("service.whatsapp.pairing.starting")}</span>
                      </span>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        disabled={isCancelling}
                        onClick={() =>
                          void runAction(ch.agent, "cancel", () => cancelPairMut.mutateAsync(ch.agent))
                        }
                      >
                        <X className="h-4 w-4" />
                      </Button>
                    </div>
                  )}

                  {pairing.state === "qr_ready" && pairing.qr && (
                    <div
                      className="flex flex-col items-center gap-3 rounded-md border bg-muted/30 p-4 text-center"
                      data-testid={`whatsapp-qr-panel-${ch.agent}`}
                    >
                      <p className="text-sm font-medium">{t("service.whatsapp.pairing.scanTitle")}</p>
                      <div className="inline-flex rounded-lg border bg-white p-3 shadow-sm">
                        <QRCodeSVG value={pairing.qr} size={208} includeMargin={false} />
                      </div>
                      <p className="max-w-sm text-xs text-muted-foreground">
                        {t("service.whatsapp.pairing.scanInstructions")}
                      </p>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={isCancelling}
                        onClick={() =>
                          void runAction(ch.agent, "cancel", () => cancelPairMut.mutateAsync(ch.agent))
                        }
                      >
                        {isCancelling ? (
                          <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <X className="mr-1.5 h-3.5 w-3.5" />
                        )}
                        {t("service.whatsapp.actions.cancelPairing")}
                      </Button>
                    </div>
                  )}

                  {pairing.state === "paired_activating" && (
                    <div
                      className="flex items-center gap-2 rounded-md border border-blue-500/30 bg-blue-500/10 p-3 text-xs text-blue-700 dark:text-blue-300"
                      data-testid={`whatsapp-pairing-activating-${ch.agent}`}
                    >
                      <Loader2 className="h-4 w-4 animate-spin shrink-0" />
                      <span>{pairing.message || t("service.whatsapp.pairing.activating")}</span>
                    </div>
                  )}

                  {pairing.state === "connected" && (
                    <div
                      className="flex items-start gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 p-2.5 text-xs text-emerald-700 dark:text-emerald-300"
                      data-testid={`whatsapp-pairing-success-${ch.agent}`}
                    >
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                      <span>
                        {pairing.message ||
                          t("service.whatsapp.pairing.success", { agent: ch.label })}
                      </span>
                    </div>
                  )}

                  {pairing.state === "failed" && (
                    <div
                      className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive"
                      data-testid={`whatsapp-pairing-failed-${ch.agent}`}
                    >
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                      <span>{pairing.message || t("service.whatsapp.pairing.failed")}</span>
                    </div>
                  )}

                  {localErr && (
                    <p className="text-xs text-destructive" role="alert">
                      {localErr}
                    </p>
                  )}

                  {/* Actions */}
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    {!isPairingActive && (
                      <Button
                        type="button"
                        size="sm"
                        variant={ch.connected ? "outline" : "default"}
                        disabled={anyBusy}
                        onClick={() =>
                          void runAction(ch.agent, "pair", () => startPairMut.mutateAsync(ch.agent))
                        }
                      >
                        {isStartingPair ? (
                          <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <QrCode className="mr-1.5 h-3.5 w-3.5" />
                        )}
                        {ch.connected
                          ? t("service.whatsapp.actions.repair")
                          : t("service.whatsapp.actions.pair")}
                      </Button>
                    )}

                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={anyBusy}
                      onClick={() =>
                        void runAction(ch.agent, "validate", () => validateMut.mutateAsync(ch.agent))
                      }
                    >
                      {isValidating ? (
                        <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <ShieldCheck className="mr-1.5 h-3.5 w-3.5" />
                      )}
                      {t("service.whatsapp.actions.validate")}
                    </Button>

                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={anyBusy || isPairingActive}
                      onClick={() =>
                        void runAction(ch.agent, "restart", () => restartMut.mutateAsync(ch.agent))
                      }
                    >
                      {isRestarting ? (
                        <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
                      )}
                      {t("service.whatsapp.actions.restart")}
                    </Button>
                  </div>

                  <p className="text-[11px] text-muted-foreground">
                    {t("service.whatsapp.restartNote")}
                  </p>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </section>
  );
}
