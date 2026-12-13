import { useSyncExternalStore } from "react";

interface NativeInstallPrompt extends Event {
  prompt(): Promise<unknown>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

const installedDisplay = window.matchMedia("(display-mode: fullscreen), (display-mode: standalone), (display-mode: minimal-ui)");
const touchDevice = window.matchMedia("(pointer: coarse)");
const appleNavigator = navigator as Navigator & { standalone?: boolean };

export const isAppleMobile = /iPad|iPhone|iPod/i.test(navigator.userAgent)
  || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const isAndroid = /Android/i.test(navigator.userAgent);
const isForgeHubAndroid = /\bForgeHubAndroid\//.test(navigator.userAgent);
export const isAndroidBrowser = isAndroid && !isForgeHubAndroid;

function isInstallDevice() {
  return !isForgeHubAndroid && window.isSecureContext
    && (isAppleMobile || /Android|Mobile/i.test(navigator.userAgent) || touchDevice.matches);
}

type InstallState = {
  available: boolean;
  installing: boolean;
  hasNativePrompt: boolean;
};

let installed = false;
let installing = false;
let deferredPrompt: NativeInstallPrompt | null = null;
const listeners = new Set<() => void>();

function readState(): InstallState {
  return {
    available: isInstallDevice()
      && !installed
      && !installedDisplay.matches
      && !appleNavigator.standalone
      && (isAppleMobile || isAndroid || deferredPrompt !== null || installing),
    installing,
    hasNativePrompt: deferredPrompt !== null,
  };
}

let state = readState();

function refresh() {
  const next = readState();
  if (next.available === state.available && next.installing === state.installing
    && next.hasNativePrompt === state.hasNativePrompt) return;
  state = next;
  for (const listener of listeners) listener();
}

// Register once when the app loads. The browser may offer installation before
// the user opens the sidebar, and the same prompt can only be used once.
window.addEventListener("beforeinstallprompt", (event) => {
  if (!isInstallDevice() || installed || installedDisplay.matches || installing) return;
  const candidate = event as NativeInstallPrompt;
  if (typeof candidate.prompt !== "function") return;
  event.preventDefault();
  deferredPrompt = candidate;
  refresh();
});
window.addEventListener("appinstalled", () => {
  installed = true;
  deferredPrompt = null;
  refresh();
});
installedDisplay.addEventListener("change", refresh);
touchDevice.addEventListener("change", refresh);

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
};

export function usePwaInstall() {
  return useSyncExternalStore(subscribe, () => state);
}

/** Returns false when there is no native browser prompt available. */
export async function promptPwaInstallation(): Promise<boolean> {
  const prompt = deferredPrompt;
  if (installing) return true;
  if (!prompt || !state.available) return false;
  deferredPrompt = null;
  installing = true;
  refresh();
  try {
    await prompt.prompt();
    const { outcome } = await prompt.userChoice;
    if (outcome === "accepted") installed = true;
    return true;
  } catch {
    return false;
  } finally {
    installing = false;
    refresh();
  }
}
