import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Download, Loader2, Smartphone } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { isAndroidBrowser, isAppleMobile, promptPwaInstallation, usePwaInstall } from "@/lib/pwaInstall";

export function PwaInstallButton({ className, compact = false }: { className?: string; compact?: boolean }) {
  const { t } = useTranslation();
  const { available, installing, hasNativePrompt } = usePwaInstall();
  const [showGuide, setShowGuide] = useState(false);
  const guideId = useId();
  const installLabel = t(hasNativePrompt || installing ? "pwa.install" : "pwa.installGuide");
  if (!available) return null;

  async function install() {
    if (await promptPwaInstallation()) {
      setShowGuide(false);
    } else {
      setShowGuide((open) => !open);
    }
  }

  return (
    <>
      <Button
        type="button"
        variant="outline"
        size={compact ? "icon" : "sm"}
        className={cn("gap-2", className)}
        title={installLabel}
        aria-label={installLabel}
        aria-busy={installing}
        aria-expanded={showGuide}
        aria-controls={guideId}
        disabled={installing}
        onClick={() => void install()}
      >
        {installing
          ? <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
          : <Smartphone className="h-4 w-4 shrink-0" aria-hidden="true" />}
        {!compact && installLabel}
      </Button>
      <div id={guideId} hidden={!showGuide}
        className="mt-2 rounded-lg border border-border bg-card p-3 text-xs leading-relaxed text-muted-foreground">
        <ol className="list-decimal space-y-1 pl-4">
          {(isAppleMobile ? ["appleOpen", "appleShare", "appleAdd"] : ["androidMenu", "androidAdd"]).map((step) => (
            <li key={step}>{t(`pwa.${step}`)}</li>
          ))}
        </ol>
      </div>
      {isAndroidBrowser && import.meta.env.VITE_FORGEHUB_APK_AVAILABLE === "true" && (
        <a
          href="/downloads/forgehub.apk"
          download="forgehub.apk"
          aria-label={t("pwa.downloadApk")}
          title={t("pwa.downloadApk")}
          className={cn(
            buttonVariants({ variant: "outline", size: compact ? "icon" : "sm" }),
            className, "mt-2 gap-2",
          )}
        >
          <Download className="h-4 w-4 shrink-0" aria-hidden="true" />
          {!compact && t("pwa.downloadApk")}
        </a>
      )}
    </>
  );
}
