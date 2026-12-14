import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  ArrowLeft,
  Bot,
  Camera,
  ChevronDown,
  ExternalLink,
  Globe,
  Link2,
  Loader2,
  MousePointer2,
  Package,
  Plus,
  RefreshCw,
  Wand2,
  Workflow,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MacroInstructionsPanel } from "@/components/MacroInstructionsPanel";
import { WebAutomationPanel } from "@/components/WebAutomationPanel";
import type { Product } from "@/hooks/useProduct";
import { DEFAULT_WEB_APP_URL, type WebAppTarget } from "@/pages/workspace/workspaceState";
import {
  type AutomationTarget,
  useBackWorkspaceBrowser,
  useCreateStandaloneApp,
  useNavigateWorkspaceBrowser,
  useReloadWorkspaceBrowser,
  useResizeWorkspaceBrowser,
  useStandaloneApps,
  useStartWorkspaceBrowser,
  useStopWorkspaceBrowser,
  useWorkspaceBrowserPointer,
  useWorkspaceBrowserScroll,
  useWorkspaceBrowserState,
} from "@/hooks/useWorkspaceBrowser";

interface WebAppPaneProps {
  url: string;
  target?: WebAppTarget;
  products: Product[];
  onUrlChange: (url: string) => void;
  onTargetChange: (target: WebAppTarget) => void;
}

function normalizeUrl(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const candidate = /^https?:\/\//i.test(trimmed) ? trimmed : `http://${trimmed}`;
  try {
    const parsed = new URL(candidate);
    return ["http:", "https:"].includes(parsed.protocol) ? parsed.toString() : null;
  } catch {
    return null;
  }
}

function isGoogleHome(value: string) {
  const url = normalizeUrl(value);
  return url === "https://google.com/" || url === "https://www.google.com/";
}

function browserCoordinates(
  image: HTMLImageElement,
  clientX: number,
  clientY: number,
  viewportWidth: number,
  viewportHeight: number,
) {
  const bounds = image.getBoundingClientRect();
  const scale = Math.min(bounds.width / viewportWidth, bounds.height / viewportHeight);
  const offsetX = (bounds.width - viewportWidth * scale) / 2;
  const offsetY = (bounds.height - viewportHeight * scale) / 2;
  const x = (clientX - bounds.left - offsetX) / scale;
  const y = (clientY - bounds.top - offsetY) / scale;
  return x >= 0 && x <= viewportWidth && y >= 0 && y <= viewportHeight ? { x, y } : null;
}

/** Live view of the shared Chromium CDP session used by agent browser tools. */
export function WebAppPane({ url, target: selectedTarget, products, onUrlChange, onTargetChange }: WebAppPaneProps) {
  const { t } = useTranslation("workspace");
  const state = useWorkspaceBrowserState(true);
  const start = useStartWorkspaceBrowser();
  const navigate = useNavigateWorkspaceBrowser();
  const pointer = useWorkspaceBrowserPointer();
  const scroll = useWorkspaceBrowserScroll();
  const reload = useReloadWorkspaceBrowser();
  const stop = useStopWorkspaceBrowser();
  const startupAttempted = useRef(false);
  const back = useBackWorkspaceBrowser();
  const resize = useResizeWorkspaceBrowser();
  const { data: standaloneApps = [] } = useStandaloneApps();
  const createApp = useCreateStandaloneApp();

  const [draftUrl, setDraftUrl] = useState(url);
  const [invalidUrl, setInvalidUrl] = useState(false);
  const [missingTargetUrl, setMissingTargetUrl] = useState(false);
  const [automationsOpen, setAutomationsOpen] = useState(false);
  const [macroOpen, setMacroOpen] = useState(false);
  const [addAppOpen, setAddAppOpen] = useState(false);
  const [newAppName, setNewAppName] = useState("");
  const [newAppUrl, setNewAppUrl] = useState("");
  const pointerStart = useRef<{ x: number; y: number } | null>(null);
  const imageRef = useRef<HTMLImageElement>(null);
  const viewportContainerRef = useRef<HTMLDivElement>(null);
  const [cursorPosition, setCursorPosition] = useState<{ left: number; top: number } | null>(null);
  const lastPointer = state.data?.last_pointer;

  // Keeps the shared headless browser's actual window size matched to
  // however big this pane is currently rendered, so the screenshot fills it
  // edge-to-edge (no `object-contain` letterboxing) and clicks stay 1:1 --
  // see the resize endpoint's own docstring in host-bridge/app.py. Debounced
  // (a drag-resize fires many times a second) and skips a resize that's
  // already within a few px of the last one requested, since
  // ResizeObserver's own rounding means every tick otherwise looks "new".
  const lastRequestedSize = useRef<{ width: number; height: number } | null>(null);
  useEffect(() => {
    const container = viewportContainerRef.current;
    if (!container) return;
    let debounceTimer: ReturnType<typeof setTimeout> | undefined;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width < 1 || height < 1) return;
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        const rounded = { width: Math.round(width), height: Math.round(height) };
        const last = lastRequestedSize.current;
        if (last && Math.abs(last.width - rounded.width) < 4 && Math.abs(last.height - rounded.height) < 4) return;
        lastRequestedSize.current = rounded;
        resize.mutate(rounded);
      }, 300);
    });
    observer.observe(container);
    return () => {
      if (debounceTimer) clearTimeout(debounceTimer);
      observer.disconnect();
    };
    // resize's identity changes every render (useMutation) -- only the
    // container's presence should re-arm the observer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const [targetMode, setTargetMode] = useState<"product" | "app">(
    selectedTarget?.mode === "product" ? "product" : "app"
  );
  const targetProductId = selectedTarget?.mode === "product" ? selectedTarget.id : "";
  const visibleUrl = state.data?.url;
  const googleHomeVisible = isGoogleHome(visibleUrl && visibleUrl !== "about:blank" ? visibleUrl : url);
  const googleApp = standaloneApps.find((app) => isGoogleHome(app.url));
  const targetAppId = selectedTarget?.mode === "app"
    ? selectedTarget.id
    : (visibleUrl && isGoogleHome(visibleUrl) ? googleApp?.id ?? "" : "");

  useLayoutEffect(() => {
    const image = imageRef.current;
    if (!image || !lastPointer || !state.data) {
      setCursorPosition(null);
      return;
    }
    const bounds = image.getBoundingClientRect();
    const viewportWidth = state.data.viewport_width || image.naturalWidth;
    const viewportHeight = state.data.viewport_height || image.naturalHeight;
    const scale = Math.min(bounds.width / viewportWidth, bounds.height / viewportHeight);
    const offsetX = (bounds.width - viewportWidth * scale) / 2;
    const offsetY = (bounds.height - viewportHeight * scale) / 2;
    setCursorPosition({ left: offsetX + lastPointer.x * scale, top: offsetY + lastPointer.y * scale });
  }, [lastPointer, state.data]);

  useEffect(() => {
    if (startupAttempted.current || state.isFetching) return;
    if (state.data && state.data.url !== "about:blank") return;
    startupAttempted.current = true;
    start.mutate({ url });
  }, [start, state.data, state.isFetching, url]);

  const browserUrl = state.data?.url;
  useEffect(() => {
    if (browserUrl && browserUrl !== "about:blank") setDraftUrl(browserUrl);
  }, [browserUrl]);

  useEffect(() => {
    if (browserUrl && browserUrl !== "about:blank" && browserUrl !== url) {
      onUrlChange(browserUrl);
    }
  }, [browserUrl, onUrlChange, url]);

  function downloadScreenshot() {
    if (!state.data?.image_base64) return;
    const link = document.createElement("a");
    link.href = `data:image/jpeg;base64,${state.data.image_base64}`;
    link.download = `workspace-browser-${new Date().toISOString().replace(/[:.]/g, "-")}.jpg`;
    link.click();
  }

  function go(value: string) {
    const normalized = normalizeUrl(value);
    if (!normalized) {
      setInvalidUrl(true);
      return;
    }
    setInvalidUrl(false);
    navigate.mutate({ url: normalized });
  }

  const selectedProduct = products.find((product) => product.id === targetProductId);
  const selectedApp = standaloneApps.find((app) => app.id === targetAppId);
  const target: AutomationTarget | undefined =
    targetMode === "product" && selectedProduct
      ? { type: "product", id: selectedProduct.id }
      : targetMode === "app" && selectedApp
        ? { type: "app", id: selectedApp.id }
        : undefined;
  const targetName = targetMode === "product" ? selectedProduct?.name : selectedApp?.name;

  function selectProduct(productId: string) {
    onTargetChange({ mode: "product", id: productId });
    const product = products.find((item) => item.id === productId);
    // Produção primeiro, dev como reserva: desde que a URL virou uma por
    // ambiente (2026-07-26) um produto pode ter só o ambiente de dev no ar --
    // exigir a de produção deixaria esse caso sem nada para abrir.
    const url = product?.application_url || product?.application_url_dev;
    if (!url) {
      setMissingTargetUrl(true);
      return;
    }
    setMissingTargetUrl(false);
    go(url);
  }

  function selectApp(appId: string) {
    onTargetChange({ mode: "app", id: appId });
    const app = standaloneApps.find((item) => item.id === appId);
    if (!app) return;
    setMissingTargetUrl(false);
    go(app.url);
  }

  function saveNewApp() {
    if (!newAppName.trim() || !newAppUrl.trim()) return;
    createApp.mutate(
      { name: newAppName.trim(), url: newAppUrl.trim() },
      {
        onSuccess: (app) => {
          setNewAppName("");
          setNewAppUrl("");
          setAddAppOpen(false);
          selectApp(app.id);
        },
      }
    );
  }

  const busy = start.isPending || navigate.isPending || pointer.isPending || reload.isPending || back.isPending || stop.isPending;
  const startupError = (!state.data || state.data.url === "about:blank") && (start.error ?? state.error);
  const canReload = !start.isPending && !reload.isPending && !navigate.isPending && !stop.isPending;

  function reloadPage() {
    if (state.isError || !state.data || state.data.url === "about:blank") {
      startupAttempted.current = true;
      start.mutate({ url });
      return;
    }
    reload.mutate({});
  }
  const error = start.error ?? state.error ?? stop.error ?? navigate.error ?? pointer.error ?? scroll.error ?? reload.error ?? back.error ?? resize.error ?? createApp.error;
  const currentUrl = state.data?.url ?? url;

  // Shows the most recent auto-resolved alert/confirm/prompt as a transient
  // toast (there's nothing to answer -- see WorkspaceBrowserLastDialog's
  // docstring) for a few seconds, keyed off `at` so the same one polled
  // repeatedly doesn't keep re-showing/re-extending itself.
  const lastDialog = state.data?.last_dialog;
  const [dialogToastAt, setDialogToastAt] = useState<number | null>(null);
  useEffect(() => {
    if (!lastDialog || lastDialog.at === dialogToastAt) return;
    setDialogToastAt(lastDialog.at);
    const timer = setTimeout(() => setDialogToastAt(null), 6_000);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastDialog]);

  return (
    <div className="absolute inset-0 flex min-h-0 bg-muted/20 p-2">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center gap-1.5 rounded-t-md border border-b-0 border-border bg-background p-1.5">
          <div className="flex items-center gap-1">
            <Button size="icon" variant="outline" className="h-8 w-8" title={t("webAppPane.back")} disabled={busy} onClick={() => back.mutate({})}>
              <ArrowLeft className="h-3.5 w-3.5" />
            </Button>
            <Button size="icon" variant="outline" className="h-8 w-8" title={t("webAppPane.stop")} aria-label={t("webAppPane.stop")}
              disabled={stop.isPending || (!state.data && !start.isPending && !navigate.isPending)} onClick={() => stop.mutate()}>
              <X className="h-3.5 w-3.5" />
            </Button>
            <Button size="icon" variant="outline" className="h-8 w-8" title={t("webAppPane.reload")} aria-label={t("webAppPane.reload")}
              disabled={!canReload} onClick={reloadPage}>
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
          </div>

          <div className="flex items-center rounded-md border border-input p-0.5">
            <Button
              size="icon" variant={targetMode === "product" ? "default" : "ghost"} className="h-7 w-7"
              title={t("webAppPane.product")} onClick={() => {
                setTargetMode("product");
                const fallback = products.find((product) => product.name.trim().toLowerCase() === "forgehub") ?? products[0];
                if (fallback) selectProduct(fallback.id);
              }}
            >
              <Package className="h-3.5 w-3.5" />
            </Button>
            <Button
              size="icon" variant={targetMode === "app" ? "default" : "ghost"} className="h-7 w-7"
              title={t("webAppPane.standaloneApp")} onClick={() => {
                setTargetMode("app");
                if (googleApp) selectApp(googleApp.id);
                else {
                  onTargetChange({ mode: "url" });
                  setMissingTargetUrl(false);
                  go(DEFAULT_WEB_APP_URL);
                }
              }}
            >
              <Globe className="h-3.5 w-3.5" />
            </Button>
          </div>

          {targetMode === "product" ? (
            <div className="relative">
              <select
                aria-label={t("webAppPane.selectedProduct")}
                value={targetProductId}
                className="h-8 max-w-56 appearance-none rounded-md border border-input bg-background py-1 pl-3 pr-8 text-sm font-medium"
                onChange={(event) => selectProduct(event.target.value)}
              >
                {products.length === 0 && <option value="">{t("webAppPane.noProductsRegistered")}</option>}
                {products.map((product) => <option key={product.id} value={product.id}>{product.name}</option>)}
              </select>
              <ChevronDown className="pointer-events-none absolute right-2 top-2 h-4 w-4 text-muted-foreground" />
            </div>
          ) : (
            <>
              <div className="relative">
                <select
                  aria-label={t("webAppPane.selectedApp")}
                  value={targetAppId}
                  className="h-8 max-w-56 appearance-none rounded-md border border-input bg-background py-1 pl-3 pr-8 text-sm font-medium"
                  onChange={(event) => {
                    if (event.target.value) selectApp(event.target.value);
                    else {
                      onTargetChange({ mode: "url" });
                      go(DEFAULT_WEB_APP_URL);
                    }
                  }}
                >
                  {!targetAppId && <option value="">{googleHomeVisible ? "Google" : t("webAppPane.sharedBrowserUrl")}</option>}
                  {standaloneApps.map((app) => <option key={app.id} value={app.id}>{app.name}</option>)}
                </select>
                <ChevronDown className="pointer-events-none absolute right-2 top-2 h-4 w-4 text-muted-foreground" />
              </div>
              <Button size="icon" variant="outline" className="h-8 w-8" title={t("webAppPane.addStandaloneApp")} onClick={() => setAddAppOpen((v) => !v)}>
                <Plus className="h-3.5 w-3.5" />
              </Button>
            </>
          )}
          {missingTargetUrl && selectedProduct && (
            <span className="text-xs text-destructive">{t("webAppPane.configureApplicationUrl", { name: selectedProduct.name })}</span>
          )}

          <form noValidate className="relative flex min-w-56 flex-1" onSubmit={(event) => { event.preventDefault(); go(draftUrl); }}>
            <Link2 aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <input
              value={draftUrl}
              aria-label={t("webAppPane.sharedBrowserUrl")}
              title={t("webAppPane.sharedBrowserUrl")}
              placeholder={t("webAppPane.addressPlaceholder")}
              inputMode="url"
              enterKeyHint="go"
              autoCapitalize="none"
              spellCheck={false}
              className={`h-8 w-full rounded-md border bg-background pl-9 pr-2 font-mono text-xs outline-none placeholder:text-muted-foreground focus:ring-1 focus:ring-ring ${invalidUrl ? "border-destructive" : "border-input"}`}
              onChange={(event) => setDraftUrl(event.target.value)}
            />
          </form>
          <div className="flex items-center gap-1">
            <Button size="icon" variant="outline" className="h-8 w-8" title={t("webAppPane.automations")} disabled={!target} onClick={() => setAutomationsOpen(true)}>
              <Workflow className="h-3.5 w-3.5" />
            </Button>
            <Button size="icon" variant="outline" className="h-8 w-8" title={t("webAppPane.macro")} disabled={!target} onClick={() => setMacroOpen(true)}>
              <Wand2 className="h-3.5 w-3.5" />
            </Button>
            <Button size="icon" variant="outline" className="h-8 w-8" title={t("webAppPane.saveScreenshot")} disabled={!state.data?.image_base64} onClick={downloadScreenshot}>
              <Camera className="h-3.5 w-3.5" />
            </Button>
            <Button size="icon" variant="outline" className="h-8 w-8" title={t("webAppPane.openExternally")} onClick={() => window.open(currentUrl, "_blank", "noopener,noreferrer")}>
              <ExternalLink className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>

        {addAppOpen && targetMode === "app" && (
          <div className="flex items-center gap-2 border border-b-0 border-t-0 border-border bg-background p-2">
            <Input className="h-8 max-w-48 text-xs" placeholder={t("webAppPane.appNamePlaceholder")} value={newAppName} onChange={(e) => setNewAppName(e.target.value)} />
            <Input className="h-8 flex-1 font-mono text-xs" placeholder={t("webAppPane.urlPlaceholder")} value={newAppUrl} onChange={(e) => setNewAppUrl(e.target.value)} />
            <Button size="sm" disabled={!newAppName.trim() || !newAppUrl.trim() || createApp.isPending} onClick={saveNewApp}>
              {createApp.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : t("webAppPane.add")}
            </Button>
            <Button size="icon" variant="ghost" className="h-8 w-8" onClick={() => setAddAppOpen(false)}><X className="h-3.5 w-3.5" /></Button>
          </div>
        )}

        <div
          ref={viewportContainerRef}
          className={`relative min-h-0 flex-1 overscroll-contain overflow-hidden border bg-zinc-950 transition-shadow ${
            state.data?.control_owner === "agent"
              ? "border-amber-400/70 shadow-[inset_0_0_0_2px_rgba(251,191,36,0.35),0_0_18px_rgba(251,191,36,0.35)]"
              : "border-border"
          }`}
        >
          {state.data?.control_owner === "agent" && (
            <span className="absolute left-2 top-2 z-10 flex items-center gap-1.5 rounded-full bg-amber-400/90 px-2.5 py-1 text-[11px] font-medium text-amber-950 shadow">
              <Bot className="h-3 w-3" /> {t("webAppPane.agentInControl")}
            </span>
          )}
          {state.data?.image_base64 ? (
            <img
              ref={imageRef}
              src={`data:image/jpeg;base64,${state.data.image_base64}`}
              alt={t("webAppPane.sharedBrowserShowing", { url: currentUrl })}
              draggable={false}
              className="h-full w-full cursor-default object-contain"
              onWheel={(event) => {
                event.preventDefault();
                if (scroll.isPending) return;
                const viewportWidth = state.data?.viewport_width ?? event.currentTarget.naturalWidth;
                const viewportHeight = state.data?.viewport_height ?? event.currentTarget.naturalHeight;
                const coordinates = browserCoordinates(
                  event.currentTarget,
                  event.clientX,
                  event.clientY,
                  viewportWidth,
                  viewportHeight,
                );
                if (!coordinates) return;
                const magnitude = Math.min(1_200, Math.max(120, Math.abs(event.deltaY)));
                scroll.mutate({ ...coordinates, delta_y: Math.sign(event.deltaY) * magnitude });
              }}
              onPointerDown={(event) => {
                const viewportWidth = state.data?.viewport_width ?? event.currentTarget.naturalWidth;
                const viewportHeight = state.data?.viewport_height ?? event.currentTarget.naturalHeight;
                pointerStart.current = browserCoordinates(
                  event.currentTarget,
                  event.clientX,
                  event.clientY,
                  viewportWidth,
                  viewportHeight,
                );
                if (pointerStart.current) event.currentTarget.setPointerCapture(event.pointerId);
              }}
              onPointerUp={(event) => {
                const startCoordinates = pointerStart.current;
                pointerStart.current = null;
                if (!startCoordinates) return;
                const viewportWidth = state.data?.viewport_width ?? event.currentTarget.naturalWidth;
                const viewportHeight = state.data?.viewport_height ?? event.currentTarget.naturalHeight;
                const endCoordinates = browserCoordinates(
                  event.currentTarget,
                  event.clientX,
                  event.clientY,
                  viewportWidth,
                  viewportHeight,
                );
                if (!endCoordinates) return;
                pointer.mutate({
                  ...startCoordinates,
                  end_x: endCoordinates.x,
                  end_y: endCoordinates.y,
                });
              }}
              onPointerCancel={() => { pointerStart.current = null; }}
            />
          ) : (
            <div className="flex h-full items-center justify-center px-4 text-center text-sm text-zinc-400">
              {startupError && !start.isPending ? (
                <p role="alert">{t("webAppPane.startFailed")}</p>
              ) : (
                <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> {t("webAppPane.startingSharedBrowser")}</>
              )}
            </div>
          )}
          {busy && <Loader2 className="absolute right-3 top-3 h-4 w-4 animate-spin text-white" />}
          {cursorPosition && lastPointer && state.data?.control_owner === "agent" && (
            <div
              key={lastPointer.at}
              className="pointer-events-none absolute z-10 animate-agent-cursor"
              style={{ left: cursorPosition.left, top: cursorPosition.top }}
            >
              <span className="absolute inset-0 -m-2 rounded-full bg-amber-400/40 animate-ping" />
              <MousePointer2 className="relative h-5 w-5 fill-amber-400 text-amber-950 drop-shadow" />
            </div>
          )}
          {dialogToastAt !== null && lastDialog && (
            // A native window.alert/confirm/prompt() the page just called --
            // already auto-accepted (see WorkspaceBrowserLastDialog's own
            // docstring for why: this headless browser can't reliably pause
            // for a real answer without risking freezing the shared session
            // for every viewer). Purely informational, self-dismisses.
            <div className="absolute left-1/2 top-3 z-20 w-full max-w-sm -translate-x-1/2 rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
              <span className="font-medium text-foreground">{t("webAppPane.dialogAutoAccepted")}</span>{" "}
              <span className="whitespace-pre-wrap text-muted-foreground">{lastDialog.message}</span>
            </div>
          )}
        </div>

        {error && <p className="px-2 py-1 text-xs text-destructive">{error.message}</p>}
      </div>

      {automationsOpen && target && targetName && (
        <WebAutomationPanel target={target} targetName={targetName} onClose={() => setAutomationsOpen(false)} />
      )}

      {macroOpen && target && targetName && (
        <MacroInstructionsPanel target={target} targetName={targetName} onClose={() => setMacroOpen(false)} />
      )}
    </div>
  );
}
