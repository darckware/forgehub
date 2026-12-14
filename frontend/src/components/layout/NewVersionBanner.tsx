import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNewVersionViewModel, type NewVersionViewModel } from "@/hooks/useNewVersionViewModel";

/** Darckware standard top-right new-version toast (APP_UPDATE_BANNER_STANDARD.md / MSG-052). */
export function NewVersionBanner({ viewModel }: { viewModel?: NewVersionViewModel }) {
  const own = useNewVersionViewModel();
  const vm = viewModel ?? own;
  const { t } = useTranslation("common");
  const [dismissed, setDismissed] = useState(false);

  if (vm.status !== "available" || dismissed) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed left-3 right-3 top-3 z-[90] flex items-start gap-3 rounded-[14px] border border-violet-500/50 bg-card/95 p-3.5 text-sm shadow-2xl backdrop-blur-md sm:left-auto sm:right-4 sm:top-4 sm:w-[min(380px,calc(100vw-2rem))]"
    >
      <span
        aria-hidden="true"
        className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-cyan-400 shadow-[0_0_8px_rgba(6,182,212,0.85)]"
      />
      <div className="min-w-0 flex-1">
        <p className="font-semibold leading-snug text-foreground">{t("newVersion.title")}</p>
        <p className="mt-0.5 break-words text-xs leading-relaxed text-muted-foreground">
          {t("newVersion.message")}
        </p>
        <div className="mt-2.5 flex items-center gap-2">
          <button
            type="button"
            onClick={vm.reload}
            className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-violet-500"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            {t("newVersion.reload")}
          </button>
          <button
            type="button"
            onClick={() => setDismissed(true)}
            className="rounded-lg border border-border px-2.5 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
          >
            {t("newVersion.dismiss")}
          </button>
        </div>
      </div>
    </div>
  );
}
