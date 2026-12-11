import { useId, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Download, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { isAppleMobile, promptPwaInstallation, usePwaInstall } from "@/lib/pwaInstall";

export function PwaInstallButton({ className, compact = false }: { className?: string; compact?: boolean }) {
  const { t } = useTranslation();
  const { available, installing } = usePwaInstall();
  const guide = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  if (!available) return null;

  async function install() {
    if (await promptPwaInstallation()) return;
    if (isAppleMobile && guide.current && !guide.current.open) guide.current.showModal();
  }

  return (
    <>
      <Button
        type="button"
        variant="outline"
        size={compact ? "icon" : "sm"}
        className={cn("gap-2", className)}
        title={t("pwa.install")}
        aria-label={t("pwa.install")}
        aria-busy={installing}
        disabled={installing}
        onClick={() => void install()}
      >
        <Download className="h-4 w-4 shrink-0" />
        {!compact && t("pwa.install")}
      </Button>
      <dialog ref={guide} aria-labelledby={titleId}
        className="m-auto max-h-[85dvh] w-[calc(100%-1rem)] max-w-sm overflow-y-auto rounded-lg border border-border bg-card p-4 text-card-foreground shadow-lg backdrop:bg-black/60">
        <header className="flex items-start justify-between gap-2">
          <h2 id={titleId} className="pt-1 text-base font-semibold">{t("pwa.install")}</h2>
          <Button type="button" variant="ghost" size="icon" className="h-8 w-8 shrink-0"
            aria-label={t("pwa.close")} onClick={() => guide.current?.close()}><X className="h-4 w-4" /></Button>
        </header>
        <ol className="mt-2 list-decimal space-y-2 pl-5 text-sm text-muted-foreground">
          {(isAppleMobile ? ["appleOpen", "appleShare", "appleAdd"] : ["androidMenu", "androidAdd"]).map((step) => (
            <li key={step}>{t(`pwa.${step}`)}</li>
          ))}
        </ol>
      </dialog>
    </>
  );
}
