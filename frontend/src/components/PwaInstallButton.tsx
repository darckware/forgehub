import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Download, Loader2, Smartphone } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { isAndroidBrowser, isAppleMobile, promptPwaInstallation, usePwaInstall } from "@/lib/pwaInstall";

export function PwaInstallButton({
  className,
  compact = false,
  apkAvailable = import.meta.env.VITE_FORGEHUB_APK_AVAILABLE === "true",
}: {
  className?: string;
  compact?: boolean;
  apkAvailable?: boolean;
}) {
  const { t } = useTranslation();
  const { available, installing } = usePwaInstall();
  const [showGuide, setShowGuide] = useState(false);
  const guideId = useId();

  if (!available) return null;

  const webInstallLabel = isAppleMobile
    ? t("pwa.installIosWeb")
    : isAndroidBrowser
      ? t("pwa.installAndroidWeb")
      : t("pwa.install");
  const apkLabel = t("pwa.installAndroidApk");

  async function install() {
    if (await promptPwaInstallation()) {
      setShowGuide(false);
    } else {
      setShowGuide((open) => !open);
    }
  }

  return (
    <div className={cn("space-y-2", className)}>
      {!isAppleMobile && isAndroidBrowser && apkAvailable && (
        <a
          href="/downloads/forgehub.apk"
          download="forgehub.apk"
          aria-label={apkLabel}
          title={apkLabel}
          className={cn(
            buttonVariants({ variant: "outline", size: compact ? "icon" : "sm" }),
            "w-full gap-2 border-emerald-500/50 bg-emerald-950/35 font-semibold text-emerald-700 hover:bg-emerald-500/15 dark:text-emerald-200 dark:hover:bg-emerald-900/50 dark:hover:text-white",
            compact && "h-9 w-9 p-0",
          )}
        >
          <Download className="h-4 w-4 shrink-0" aria-hidden="true" />
          {!compact && <span className="truncate">{apkLabel}</span>}
        </a>
      )}

      <Button
        type="button"
        variant="outline"
        size={compact ? "icon" : "sm"}
        className={cn(
          "w-full gap-2 border-blue-500/40 bg-blue-950/30 font-medium text-blue-700 hover:bg-blue-500/15 dark:text-blue-200 dark:hover:bg-blue-900/50 dark:hover:text-white",
          compact && "h-9 w-9 p-0",
        )}
        title={webInstallLabel}
        aria-label={webInstallLabel}
        aria-busy={installing}
        aria-expanded={showGuide}
        aria-controls={guideId}
        disabled={installing}
        onClick={() => void install()}
      >
        {installing ? (
          <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
        ) : (
          <Smartphone className="h-4 w-4 shrink-0" aria-hidden="true" />
        )}
        {!compact && <span className="truncate">{webInstallLabel}</span>}
      </Button>

      {showGuide && !compact && (
        <div
          id={guideId}
          className="rounded-lg border border-border bg-card p-3 text-xs leading-relaxed text-muted-foreground"
        >
          <ol className="list-decimal space-y-1 pl-4">
            {(isAppleMobile
              ? ["appleOpen", "appleShare", "appleAdd"]
              : ["androidMenu", "androidAdd"]
            ).map((step) => (
              <li key={step}>{t(`pwa.${step}`)}</li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}
