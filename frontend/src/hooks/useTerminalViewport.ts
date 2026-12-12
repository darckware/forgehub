import { useLayoutEffect, type RefObject } from "react";

/** Mobile browsers can shrink the visible viewport for the OS keyboard
 * without resizing the layout viewport used by the app shell. */
export function useTerminalViewport(workspaceRef: RefObject<HTMLElement>, active: boolean) {
  useLayoutEffect(() => {
    const workspace = workspaceRef.current;
    const viewport = window.visualViewport;
    if (!active || !workspace || !viewport) return;
    const touch = window.matchMedia("(pointer: coarse), (max-width: 767px)");

    function fitVisibleHeight() {
      if (!workspace || !viewport) return;
      if (!touch.matches || Math.abs(viewport.scale - 1) > 0.01) {
        workspace.style.removeProperty("max-height");
        return;
      }

      const visibleBottom = viewport.offsetTop + viewport.height;
      const available = Math.max(0, Math.floor(visibleBottom - workspace.getBoundingClientRect().top));
      workspace.style.maxHeight = `${available}px`;
    }

    fitVisibleHeight();
    viewport.addEventListener("resize", fitVisibleHeight);
    viewport.addEventListener("scroll", fitVisibleHeight);
    window.addEventListener("resize", fitVisibleHeight);
    touch.addEventListener("change", fitVisibleHeight);
    return () => {
      viewport.removeEventListener("resize", fitVisibleHeight);
      viewport.removeEventListener("scroll", fitVisibleHeight);
      window.removeEventListener("resize", fitVisibleHeight);
      touch.removeEventListener("change", fitVisibleHeight);
      workspace.style.removeProperty("max-height");
    };
  }, [active, workspaceRef]);
}
